import json
from datetime import timedelta

# Third party stuff
import pytest
from django.apps import apps
from django.db import connection, connections
from django.test import override_settings
from django.urls import path, reverse
from django.utils import timezone
from freezegun import freeze_time
from rest_framework.permissions import IsAuthenticated

from conftest import backends, sandbox_backends
from phone_verify.api import VerificationViewSet
from phone_verify.backends.base import BaseBackend

from . import factories as f
from .test_backends import _get_backend_cls

pytestmark = pytest.mark.django_db

SECURITY_CODE = "123456"
PHONE_NUMBER = "+13478379634"
SESSION_TOKEN = "phone-auth-session-token"


def test_package_urls_add_only_the_two_actions(client):
    """No API root view at the mount point, which would hide a project router's own."""
    assert [reverse("phone-register"), reverse("phone-verify")] == ["/phone/register", "/phone/verify"]
    assert client.get("/").status_code == 404
    assert client.post("/phone/register.json", {"phone_number": PHONE_NUMBER}).status_code == 404


def test_both_actions_stay_public_when_the_project_requires_login(client, mocker):
    """DRF reads DEFAULT_PERMISSION_CLASSES into this attribute when it creates the class."""
    mocker.patch.object(VerificationViewSet, "permission_classes", [IsAuthenticated])

    # The serializers answer 400. A permission check runs first and would answer 403.
    assert client.post(reverse("phone-register"), {}).status_code == 400
    assert client.post(reverse("phone-verify"), {}).status_code == 400


class ViewSetWithStatus(VerificationViewSet):
    """A project's own GET on the verify URL, which `@verify.mapping.get` adds to the same route."""

    def status(self, request):
        raise NotImplementedError


@pytest.mark.django_db(transaction=True, databases=["default", "other"])
@pytest.mark.parametrize("actions", [{"post": "verify"}, {"post": "verify", "get": "status"}])
@pytest.mark.parametrize("alias, routers", [
    ("default", []),
    ("other", ["tests.test_backends.OtherDatabaseRouter"]),
])
def test_failed_attempts_are_counted_with_atomic_requests(client, mocker, settings, actions, alias, routers):
    """DRF rolls an atomic request back when the view raises, which would undo the count."""
    mocker.patch.dict(connections[alias].settings_dict, {"ATOMIC_REQUESTS": True})
    # Built before the router is set, because a router may pick the database per request.
    view = ViewSetWithStatus.as_view(actions)
    settings.DATABASE_ROUTERS = routers
    settings.ROOT_URLCONF = (path("verify", view),)
    f.create_verification(
        security_code=SECURITY_CODE,
        phone_number=PHONE_NUMBER,
        session_token=SESSION_TOKEN,
    )
    url = "/verify"
    wrong = {"phone_number": PHONE_NUMBER, "security_code": "000000", "session_token": SESSION_TOKEN}

    messages = [client.json.post(url, data=wrong).data["non_field_errors"][0] for _ in range(6)]

    assert messages == ["Security code is not valid"] * 5 + [
        "Too many failed verification attempts. Please request a new code."
    ]
    # The record is locked, so the right code is refused as well.
    assert client.json.post(url, data=wrong | {"security_code": SECURITY_CODE}).status_code == 400


@pytest.mark.django_db(transaction=True)
def test_register_sends_outside_the_request_transaction(client, mocker):
    """A slow provider would otherwise keep one transaction open per sign-up."""
    mocker.patch.dict(connection.settings_dict, {"ATOMIC_REQUESTS": True})
    in_transaction = []
    mocker.patch(
        "phone_verify.backends.twilio.TwilioBackend.send_sms",
        side_effect=lambda *args: in_transaction.append(connection.in_atomic_block),
    )

    assert client.post(reverse("phone-register"), {"phone_number": PHONE_NUMBER}).status_code == 200
    assert in_transaction == [False]


def test_phone_registration_sends_message(client, mocker, backend):
    url = reverse("phone-register")
    phone_number = PHONE_NUMBER
    data = {"phone_number": phone_number}
    twilio_api = mocker.patch(
        "phone_verify.services.PhoneVerificationService.send_verification"
    )

    response = client.post(url, data)

    assert response.status_code == 200
    assert twilio_api.called
    assert "session_token" in response.data
    SMSVerification = apps.get_model("phone_verify", "SMSVerification")
    assert SMSVerification.objects.get(
        session_token=response.data["session_token"], phone_number=phone_number
    )


@override_settings(PHONENUMBER_DEFAULT_FORMAT="NATIONAL", PHONENUMBER_DEFAULT_REGION="IN")
def test_registration_sends_the_number_in_e164_whatever_the_display_format(client, mocker):
    """str() on the parsed number follows PHONENUMBER_DEFAULT_FORMAT, which drops the country code here."""
    send_sms = mocker.patch("phone_verify.backends.twilio.TwilioBackend.send_sms")

    response = client.post(reverse("phone-register"), {"phone_number": "+91 98765 43210"})

    assert response.status_code == 200
    assert send_sms.call_args[0][0] == "+919876543210"


def test_security_code_session_token_verification_api(client, backend):
    with override_settings(PHONE_VERIFICATION=backend):
        f.create_verification(
            security_code=SECURITY_CODE,
            phone_number=PHONE_NUMBER,
            session_token=SESSION_TOKEN,
        )
        url = reverse("phone-verify")
        data = {
            "phone_number": PHONE_NUMBER,
            "security_code": SECURITY_CODE,
            "session_token": SESSION_TOKEN,
        }
        response = client.json.post(url, data=data)
        assert response.status_code == 200
        assert response.data["message"] == "Security code is valid."


def test_phone_verification_with_incomplete_payload(client, backend):
    with override_settings(PHONE_VERIFICATION=backend):
        f.create_verification(
            security_code=SECURITY_CODE,
            phone_number=PHONE_NUMBER,
            session_token=SESSION_TOKEN,
        )
        url = reverse("phone-verify")
        data = {"phone_number": PHONE_NUMBER}
        response = client.json.post(url, data=data)
        assert response.status_code == 400
        response_data = json.loads(json.dumps(response.data))
        assert response_data["session_token"][0] == "This field is required."
        assert response_data["security_code"][0] == "This field is required."

        data = {"security_code": SECURITY_CODE}
        response = client.json.post(url, data=data)
        assert response.status_code == 400
        response_data = json.loads(json.dumps(response.data))
        assert response_data["phone_number"][0] == "This field is required."


def test_phone_verification_with_incorrect_payload(client, backend):
    with override_settings(PHONE_VERIFICATION=backend):
        f.create_verification(
            security_code=SECURITY_CODE,
            phone_number=PHONE_NUMBER,
            session_token=SESSION_TOKEN,
        )
        url = reverse("phone-verify")
        # Payload with wrong session token
        data = {
            "phone_number": PHONE_NUMBER,
            "security_code": SECURITY_CODE,
            "session_token": "wrong-session-token",
        }
        response = client.json.post(url, data=data)
        response_data = json.loads(json.dumps(response.data))

        backend_cls = _get_backend_cls(backend)

        if backend_cls in backends:
            assert response.status_code == 400
            assert response_data["non_field_errors"][0] == "Security code is not valid"
        elif backend_cls in sandbox_backends:
            # Sandbox Backend returns a 200 status code as it does not check the payload information
            assert response.status_code == 200

        # Payload with wrong security code
        data = {
            "phone_number": PHONE_NUMBER,
            "security_code": "999999",
            "session_token": SESSION_TOKEN,
        }
        response = client.json.post(url, data=data)
        response_data = json.loads(json.dumps(response.data))
        # All backends (including sandbox) now properly validate wrong codes
        assert response.status_code == 400
        assert response_data["non_field_errors"][0] == "Security code is not valid"

        # Payload with incorrect phone_number
        data = {
            "phone_number": "+13478379632",
            "security_code": SECURITY_CODE,
            "session_token": SESSION_TOKEN,
        }
        response = client.json.post(url, data=data)
        response_data = json.loads(json.dumps(response.data))
        if backend_cls in backends:
            assert response.status_code == 400
            assert response_data["non_field_errors"][0] == "Security code is not valid"
        elif backend_cls in sandbox_backends:
            # Sandbox Backend returns a 200 status code as it does not check the payload information
            assert response.status_code == 200


class UnknownStatusBackend(BaseBackend):
    """A custom backend returning a status that is not a `BaseBackend` constant."""

    def send_sms(self, number, message):
        pass

    def validate_security_code(self, security_code, phone_number, session_token):
        return object(), None


def test_verify_rejects_unrecognised_status(client, backend):
    """Anything other than SECURITY_CODE_VALID must fail verification."""
    backend["BACKEND"] = "tests.test_api.UnknownStatusBackend"
    with override_settings(PHONE_VERIFICATION=backend):
        data = {
            "phone_number": PHONE_NUMBER,
            "security_code": SECURITY_CODE,
            "session_token": SESSION_TOKEN,
        }
        response = client.json.post(reverse("phone-verify"), data=data)

    assert response.status_code == 400
    assert response.data["non_field_errors"][0] == "Security code is not valid"


def test_check_security_code_expiry(client, backend):
    with override_settings(PHONE_VERIFICATION=backend):
        f.create_verification(
            security_code=SECURITY_CODE,
            phone_number=PHONE_NUMBER,
            session_token=SESSION_TOKEN,
        )

        # Move time forward 2 seconds (past the 1-second expiration)
        two_seconds_later = timezone.now() + timedelta(seconds=2)
        with freeze_time(two_seconds_later):
            url = reverse("phone-verify")
            data = {
                "phone_number": PHONE_NUMBER,
                "security_code": SECURITY_CODE,
                "session_token": SESSION_TOKEN,
            }
            response = client.json.post(url, data=data)
            response_data = json.loads(json.dumps(response.data))

            backend_cls = _get_backend_cls(backend)

            if backend_cls in backends:
                assert response.status_code == 400
                assert response_data["non_field_errors"][0] == "Security code has expired"
            elif backend_cls in sandbox_backends:
                # Sandbox Backend returns a 200 status code when verifying security code expiry
                assert response.status_code == 200


def test_check_security_code_expiry_with_deprecated_setting(client, backend):
    """Test that expiry check works with deprecated SECURITY_CODE_EXPIRATION_TIME setting."""
    backend_copy = backend.copy()
    del backend_copy["SECURITY_CODE_EXPIRATION_SECONDS"]
    backend_copy["SECURITY_CODE_EXPIRATION_TIME"] = 1

    with override_settings(PHONE_VERIFICATION=backend_copy):
        f.create_verification(
            security_code=SECURITY_CODE,
            phone_number=PHONE_NUMBER,
            session_token=SESSION_TOKEN,
        )

        # Move time forward 2 seconds (past the 1-second expiration)
        two_seconds_later = timezone.now() + timedelta(seconds=2)
        with freeze_time(two_seconds_later):
            url = reverse("phone-verify")
            data = {
                "phone_number": PHONE_NUMBER,
                "security_code": SECURITY_CODE,
                "session_token": SESSION_TOKEN,
            }
            response = client.json.post(url, data=data)
            response_data = json.loads(json.dumps(response.data))

            backend_cls = _get_backend_cls(backend_copy)

            if backend_cls in backends:
                assert response.status_code == 400
                assert response_data["non_field_errors"][0] == "Security code has expired"
            elif backend_cls in sandbox_backends:
                # Sandbox Backend returns a 200 status code when verifying security code expiry
                assert response.status_code == 200


def test_verified_security_code(client, backend):
    with override_settings(PHONE_VERIFICATION=backend):
        f.create_verification(
            security_code=SECURITY_CODE,
            phone_number=PHONE_NUMBER,
            session_token=SESSION_TOKEN,
            is_verified=True,
        )
        url = reverse("phone-verify")
        data = {
            "phone_number": PHONE_NUMBER,
            "security_code": SECURITY_CODE,
            "session_token": SESSION_TOKEN,
        }

        backend_cls = _get_backend_cls(backend)

        # Security code verification is restricted to one time
        backend["VERIFY_SECURITY_CODE_ONLY_ONCE"] = True
        response = client.json.post(url, data=data)
        response_data = json.loads(json.dumps(response.data))
        if backend_cls in backends:
            assert response.status_code == 400
            assert (
                response_data["non_field_errors"][0]
                == "Security code is already verified"
            )
        elif backend_cls in sandbox_backends:
            # Sandbox Backend returns a 200 status code when verifying security code
            assert response.status_code == 200

        # Security code verification is not restricted to one time
        backend["VERIFY_SECURITY_CODE_ONLY_ONCE"] = False
        response = client.json.post(url, data=data)
        response_data = json.loads(json.dumps(response.data))
        assert response.status_code == 200
        assert response.data["message"] == "Security code is valid."


def test_phone_registration_with_accept_language_header(client, mocker, backend):
    with override_settings(PHONE_VERIFICATION=backend):
        zh_verification_message = "歡迎使用 {app}! 請使用安全碼 {security_code} 繼續。"
        mocker.patch('phone_verify.services.gettext', return_value=zh_verification_message)

        backend_service = backend.get("BACKEND")
        mock_backend_send_sms = mocker.patch(f"{backend_service}.send_sms")

        url = reverse("phone-register")
        phone_number = PHONE_NUMBER
        data = {"phone_number": phone_number}

        # Send request with Accept-Language header
        response = client.post(url, data, HTTP_ACCEPT_LANGUAGE="zh-hant")

        assert response.status_code == 200
        assert "session_token" in response.data
        SMSVerification = apps.get_model("phone_verify", "SMSVerification")
        sms_verification = SMSVerification.objects.get(
            session_token=response.data["session_token"], phone_number=phone_number
        )
        assert sms_verification
        actual_message = zh_verification_message.format(
            app=backend['APP_NAME'],
            security_code=sms_verification.security_code
        )
        mock_backend_send_sms.assert_called_with("+13478379634", actual_message)


@pytest.mark.parametrize(
    "accept_language, expected_language",
    [
        # Highest quality value wins, regardless of position in the header.
        ("de;q=0.5,en;q=0.9", "en"),
        # Equal or absent quality values keep the order of the header.
        ("fr,de", "fr"),
        ("es", "es"),
        # Anything outside settings.LANGUAGES falls back to LANGUAGE_CODE ("en-us", served
        # as "en"), so arbitrary header values never reach translation.override().
        ("en-US", "en"),
        ("zz-unknown", "en"),
        ("de;q=high", "en"),
        ("", "en"),
    ],
)
def test_register_negotiates_language_from_accept_language_header(
    client, mocker, accept_language, expected_language
):
    mock_send = mocker.patch(
        "phone_verify.api.send_security_code_and_generate_session_token",
        return_value=SESSION_TOKEN,
    )
    url = reverse("phone-register")

    response = client.post(
        url, {"phone_number": PHONE_NUMBER}, HTTP_ACCEPT_LANGUAGE=accept_language
    )

    assert response.status_code == 200
    assert mock_send.call_args.kwargs["language"] == expected_language
