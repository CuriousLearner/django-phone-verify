from base64 import b64encode
from datetime import timedelta
from http.client import RemoteDisconnected
from unittest.mock import patch
from urllib.parse import parse_qs

import pytest
import requests
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.module_loading import import_string
from phonenumber_field.phonenumber import PhoneNumber
from twilio.http.response import Response
from vonage_sms import SmsMessage

from conftest import backends, sandbox_backends
from phone_verify.backends import get_sms_backend
from phone_verify.backends.base import BaseBackend, SandboxMixin
from phone_verify.backends.nexmo import NexmoBackend
from phone_verify.backends.twilio import TwilioBackend
from phone_verify.models import SMSVerification
from phone_verify.services import (
    PhoneVerificationService,
    send_security_code_and_generate_session_token,
)

PHONE_NUMBER = "+13478379634"
OTHER_NUMBER = "+13478379633"
SECURITY_CODE = "123456"
SESSION_TOKEN = "phone-auth-session-token"

pytestmark = pytest.mark.django_db

PROVIDERS = [
    (TwilioBackend, {"SID": "fake", "SECRET": "fake", "FROM": "+14755292729"}),
    (NexmoBackend, {"KEY": "fake", "SECRET": "fake", "FROM": "+14755292729"}),
]


class OtherDatabaseRouter:
    """Keeps SMSVerification out of the default database."""

    def db_for_read(self, model, **hints):
        return "other" if model is SMSVerification else None

    db_for_write = db_for_read


def _get_backend_cls(backend):
    backend_import_path = backend.get("BACKEND")
    backend_cls = backend_import_path.split("phone_verify.backends.")[1]
    return backend_cls


def test_backends(client, mocker, backend):
    with override_settings(PHONE_VERIFICATION=backend):
        url = reverse("phone-register")
        phone_number = PHONE_NUMBER
        data = {"phone_number": phone_number}

        mocker.patch(
            "phone_verify.backends.base.BaseBackend.generate_session_token",
            return_value=SESSION_TOKEN,
        )
        mocker.patch(
            "phone_verify.backends.base.BaseBackend.generate_security_code",
            return_value=SECURITY_CODE,
        )
        message = "Welcome to Phone Verify! Please use security code 123456 to proceed."
        from_number = settings.PHONE_VERIFICATION["OPTIONS"]["FROM"]

        backend_cls = _get_backend_cls(backend)

        if (
            backend_cls == "nexmo.NexmoBackend"
            or backend_cls == "nexmo.NexmoSandboxBackend"
        ):
            # Mock the Vonage SDK's send
            mock_nexmo_send_message = mocker.patch("vonage_sms.Sms.send")
            test_data = SmsMessage(to=phone_number, from_=from_number, text=message)
        elif (
            backend_cls == "twilio.TwilioBackend"
            or backend_cls == "twilio.TwilioSandboxBackend"
        ):
            # Mock the twilio client
            mock_twilio_send_message = mocker.patch(
                "phone_verify.backends.twilio.TwilioRestClient.messages"
            )
            mock_twilio_send_message.create = mocker.MagicMock()

        response = client.post(url, data)
        assert response.status_code == 200

        if backend_cls == "nexmo.NexmoBackend":
            mock_nexmo_send_message.assert_called_once_with(test_data)
        elif backend_cls == "twilio.TwilioBackend":
            mock_twilio_send_message.create.assert_called_once_with(
                to=phone_number, body=message, from_=from_number
            )

        # Get the last part of the backend and check if that is a Sandbox Backend
        if backend_cls in sandbox_backends:
            url = reverse("phone-verify")
            data = {
                "phone_number": phone_number,
                "session_token": SESSION_TOKEN,
                "security_code": SECURITY_CODE,
            }

            response = client.post(url, data)
            assert response.status_code == 200
            response_data = {"message": "Security code is valid."}
            assert response.data == response_data


def test_error_raised_when_no_backend_specified(client, backend):
    with override_settings(PHONE_VERIFICATION=backend):
        settings.PHONE_VERIFICATION["BACKEND"] = None
        url = reverse("phone-register")
        phone_number = PHONE_NUMBER
        data = {"phone_number": phone_number}
        with pytest.raises(
            ImproperlyConfigured,
            match="Please specify BACKEND in PHONE_VERIFICATION within your settings",
        ):
            client.post(url, data)


def test_send_bulk_sms(client, mocker, backend):
    with override_settings(PHONE_VERIFICATION=backend):
        backend_import = settings.PHONE_VERIFICATION["BACKEND"]
        backend_cls = import_string(backend_import)
        cls_obj = backend_cls(**settings.PHONE_VERIFICATION["OPTIONS"])

        mock_send_sms = mocker.patch(f"{backend_import}.send_sms")
        numbers = ["+13478379634", "+13478379633", "+13478379632"]
        message = "Fake message"

        cls_obj.send_bulk_sms(numbers, message)
        assert mock_send_sms.called
        assert mock_send_sms.call_count == 3
        mock_send_sms.assert_has_calls(
            [
                mocker.call(numbers[0], message),
                mocker.call(numbers[1], message),
                mocker.call(numbers[2], message),
            ]
        )


def test_send_bulk_sms_with_renamed_send_sms_params():
    """The inherited default must work for backends that rename `send_sms` params."""

    class RenamedParamsBackend(BaseBackend):
        def __init__(self):
            self.sent = []

        def send_sms(self, phone_number, body):
            self.sent.append((phone_number, body))

    numbers = ["+13478379634", "+13478379633"]
    cls_obj = RenamedParamsBackend()
    cls_obj.send_bulk_sms(numbers, "Fake message")

    assert cls_obj.sent == [(numbers[0], "Fake message"), (numbers[1], "Fake message")]


class TestBaseBackend(BaseBackend):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)


def test_base_backend_abstract_methods(mocker):
    abstract_methods = BaseBackend.__abstractmethods__
    TestBaseBackend.__abstractmethods__ = frozenset()
    cls_obj = TestBaseBackend()

    for method in abstract_methods:
        with pytest.raises(NotImplementedError):
            # This might fail in case, we have methods having different
            # number of arguments
            getattr(cls_obj, method)(mocker.Mock(), mocker.Mock())


@pytest.mark.parametrize("backend_path, cause", [
    # A typo in the class name, with the provider SDK installed.
    ("phone_verify.backends.twilio.TwilioBackendd", 'does not define a "TwilioBackendd" attribute'),
    # A module that cannot be imported, which is also what a missing provider SDK looks like.
    ("myproject.fake.CustomBackend", "No module named 'myproject'"),
])
def test_backend_import_error_names_the_path_and_the_cause(settings, backend_path, cause):
    settings.PHONE_VERIFICATION = {"BACKEND": backend_path, "OPTIONS": {}}

    with pytest.raises(RuntimeError) as exc_info:
        get_sms_backend("+1234567890")

    assert str(exc_info.value).startswith(f"Could not import backend {backend_path!r}: ")
    assert cause in str(exc_info.value)


@pytest.mark.parametrize("backend_cls, options", PROVIDERS)
def test_provider_requests_have_a_timeout(mocker, backend_cls, options):
    """Neither provider SDK sets a timeout of its own. A subclass can change the default."""
    send = mocker.patch("requests.adapters.HTTPAdapter.send", side_effect=requests.ConnectionError)
    patient = type("PatientBackend", (backend_cls,), {"request_timeout": 3})

    for cls, timeout in ((backend_cls, 10), (patient, 3)):
        with pytest.raises(requests.ConnectionError):
            cls(**options).send_sms(PHONE_NUMBER, "Your code is 123456")
        assert send.call_args.kwargs["timeout"] == timeout


@pytest.mark.parametrize("backend_cls, options", PROVIDERS)
def test_a_provider_that_hangs_up_gets_the_request_once(mocker, backend_cls, options):
    """It may have sent the SMS before it hung up, so a second request is a second paid SMS."""
    hang_up = requests.ConnectionError(RemoteDisconnected("no response"))
    send = mocker.patch("requests.adapters.HTTPAdapter.send", side_effect=hang_up)

    with pytest.raises(requests.ConnectionError):
        backend_cls(**options).send_sms(PHONE_NUMBER, "Your code is 123456")

    assert send.call_count == 1


@pytest.mark.parametrize("backend", backends, indirect=True)
def test_a_network_failure_is_not_hidden(mocker, backend):
    """Only the provider's own error type is logged. Anything else reaches the caller."""
    mocker.patch("requests.adapters.HTTPAdapter.send", side_effect=requests.ConnectionError)

    with override_settings(PHONE_VERIFICATION=backend):
        with pytest.raises(requests.ConnectionError):
            send_security_code_and_generate_session_token(PHONE_NUMBER)


@override_settings(PHONENUMBER_DEFAULT_FORMAT="NATIONAL", PHONENUMBER_DEFAULT_REGION="US")
@pytest.mark.parametrize("backend_cls, options", PROVIDERS)
def test_providers_get_a_phone_number_object_in_e164(mocker, backend_cls, options):
    """A PhoneNumberField returns an object, and its str() has no country code in this format."""
    send = mocker.patch("requests.adapters.HTTPAdapter.send", side_effect=requests.ConnectionError)

    with pytest.raises(requests.ConnectionError):
        backend_cls(**options).send_sms(PhoneNumber.from_string(PHONE_NUMBER), "Your code is 123456")

    request = {key.lower(): value for key, value in parse_qs(send.call_args.args[0].body).items()}
    assert request["to"] == [PHONE_NUMBER]


@pytest.mark.parametrize("options", [
    {"SID": "AC123", "SECRET": "auth-token"},
    {"SID": "SK123", "SECRET": "key-secret", "ACCOUNT_SID": "AC123"},
])
def test_twilio_logs_in_with_the_auth_token_or_an_api_key(mocker, options):
    """The URL names the account either way. An API key only replaces the login."""
    send = mocker.patch("requests.adapters.HTTPAdapter.send", side_effect=requests.ConnectionError)

    with pytest.raises(requests.ConnectionError):
        TwilioBackend(**options).send_sms(PHONE_NUMBER, "Your code is 123456")

    request = send.call_args.args[0]
    login = b64encode(f"{options['SID']}:{options['SECRET']}".encode()).decode()
    assert "/Accounts/AC123/Messages.json" in request.url
    assert request.headers["Authorization"] == f"Basic {login}"


def test_twilio_closes_its_connection_when_the_backend_is_gone(mocker):
    """The SDK's client refers to itself, so only the garbage collector would close it otherwise."""
    mocker.patch("phone_verify.backends.twilio.TwilioHttpClient.request", return_value=Response(201, "{}"))
    close = mocker.patch("requests.Session.close")
    backend = TwilioBackend(SID="fake", SECRET="fake")

    backend.send_bulk_sms([PHONE_NUMBER, OTHER_NUMBER], "Fake message")
    # Still open: the next SMS of a bulk send uses the same connection.
    close.assert_not_called()

    del backend
    close.assert_called_once_with()


@pytest.mark.parametrize("backend", sandbox_backends, indirect=True)
def test_a_sandbox_backend_never_contacts_the_provider(mocker, backend):
    send = mocker.patch("requests.adapters.HTTPAdapter.send", side_effect=requests.ConnectionError)

    with override_settings(PHONE_VERIFICATION=backend):
        assert send_security_code_and_generate_session_token(PHONE_NUMBER)

    send.assert_not_called()


def test_sandbox_mixin_silences_a_native_bulk_send_too():
    """A custom backend may override send_bulk_sms() with one call to its provider."""

    class BulkBackend(BaseBackend):
        def send_sms(self, number, message):
            raise AssertionError("contacted the provider")

        send_bulk_sms = send_sms

    class BulkSandboxBackend(SandboxMixin, BulkBackend):
        pass

    BulkSandboxBackend(SANDBOX_TOKEN=SECURITY_CODE).send_bulk_sms([PHONE_NUMBER], "Fake message")


@pytest.mark.parametrize("backend", sandbox_backends, indirect=True)
def test_a_sandbox_backend_needs_its_token(backend):
    """Without one, a missing code would match the missing token."""
    del backend["OPTIONS"]["SANDBOX_TOKEN"]

    with override_settings(PHONE_VERIFICATION=backend):
        with pytest.raises(ImproperlyConfigured, match="SANDBOX_TOKEN"):
            get_sms_backend(PHONE_NUMBER)


@pytest.mark.parametrize("backend", sandbox_backends, indirect=True)
def test_a_sandbox_backend_marks_the_record_verified(backend):
    """Code that looks for a verified record works the same with a sandbox backend."""
    with override_settings(PHONE_VERIFICATION=backend):
        sms_backend = get_sms_backend(PHONE_NUMBER)
        security_code, session_token = sms_backend.create_security_code_and_session_token(PHONE_NUMBER)

        verification, status = sms_backend.validate_security_code(security_code, PHONE_NUMBER, session_token)

    assert status == BaseBackend.SECURITY_CODE_VALID
    assert verification == SMSVerification.objects.get(is_verified=True)


def test_brute_force_protection_max_attempts(client, mocker, backend):
    """Test that verification is blocked after MAX_FAILED_ATTEMPTS."""
    with override_settings(PHONE_VERIFICATION=backend):
        settings.PHONE_VERIFICATION["MAX_FAILED_ATTEMPTS"] = 3
        mocker.patch(f"{backend['BACKEND']}.send_sms")

        # Register phone number
        url = reverse("phone-register")
        response = client.post(url, {"phone_number": PHONE_NUMBER})
        assert response.status_code == 200
        session_token = response.data["session_token"]

        # Get the actual security code from database
        verification = SMSVerification.objects.get(session_token=session_token)
        correct_code = verification.security_code

        # Make 3 failed attempts with wrong codes
        verify_url = reverse("phone-verify")
        for i in range(3):
            response = client.post(verify_url, {
                "phone_number": PHONE_NUMBER,
                "security_code": "wrong" + str(i),
                "session_token": session_token
            })
            # Should return error for wrong code
            assert response.status_code == 400

        # Refresh from database to check failed_attempts
        verification.refresh_from_db()
        assert verification.failed_attempts == 3

        # Next attempt with correct code should be blocked
        response = client.post(verify_url, {
            "phone_number": PHONE_NUMBER,
            "security_code": correct_code,
            "session_token": session_token
        })
        assert response.status_code == 400
        assert "Too many failed verification attempts" in str(response.data)


def test_brute_force_protection_reset_on_success(client, mocker, backend):
    """Test that failed_attempts resets to 0 on successful verification."""
    with override_settings(PHONE_VERIFICATION=backend):
        settings.PHONE_VERIFICATION["MAX_FAILED_ATTEMPTS"] = 5
        mocker.patch(f"{backend['BACKEND']}.send_sms")

        # Register phone number
        url = reverse("phone-register")
        response = client.post(url, {"phone_number": PHONE_NUMBER})
        session_token = response.data["session_token"]

        verification = SMSVerification.objects.get(session_token=session_token)
        correct_code = verification.security_code

        # Make 2 failed attempts
        verify_url = reverse("phone-verify")
        for i in range(2):
            client.post(verify_url, {
                "phone_number": PHONE_NUMBER,
                "security_code": "wrong" + str(i),
                "session_token": session_token
            })

        verification.refresh_from_db()
        assert verification.failed_attempts == 2

        # Successful verification should reset failed_attempts
        response = client.post(verify_url, {
            "phone_number": PHONE_NUMBER,
            "security_code": correct_code,
            "session_token": session_token
        })
        assert response.status_code == 200

        verification.refresh_from_db()
        assert verification.failed_attempts == 0


@pytest.mark.parametrize("used, second_status", [
    (1, BaseBackend.SECURITY_CODE_INVALID),
    (2, BaseBackend.SECURITY_CODE_TOO_MANY_ATTEMPTS),
])
def test_interleaved_guesses_cannot_exceed_max_failed_attempts(backend, used, second_status):
    """Request B completes after request A loaded the record but before A's guess was counted.

    That is the window a burst of parallel guesses hits: with one attempt left, only one of
    the two guesses may be evaluated. With two left, both are, and both are counted.
    """
    backend["MAX_FAILED_ATTEMPTS"] = 3
    with override_settings(PHONE_VERIFICATION=backend):
        request_a, request_b = get_sms_backend(PHONE_NUMBER), get_sms_backend(PHONE_NUMBER)
        request_a.create_security_code_and_session_token(OTHER_NUMBER)
        security_code, session_token = request_a.create_security_code_and_session_token(PHONE_NUMBER)
        wrong_code = "000000" if security_code != "000000" else "111111"
        SMSVerification.objects.filter(session_token=session_token).update(failed_attempts=used)

        statuses = []
        bypass_check = type(request_a)._should_bypass_code_check

        def run_request_b_first(self, code):
            if self is request_a and not statuses:
                statuses.append(request_b.validate_security_code(wrong_code, PHONE_NUMBER, session_token)[1])
            return bypass_check(self, code)

        with patch.object(type(request_a), "_should_bypass_code_check", run_request_b_first):
            statuses.append(request_a.validate_security_code(wrong_code, PHONE_NUMBER, session_token)[1])

        assert statuses == [BaseBackend.SECURITY_CODE_INVALID, second_status]
        attempts = dict(SMSVerification.objects.values_list("phone_number", "failed_attempts"))
        assert attempts == {PHONE_NUMBER: 3, OTHER_NUMBER: 0}


def test_interleaved_requests_cannot_both_use_a_one_time_code(backend):
    """Request B runs after request A found the code unused, just before A saves it as verified.

    That is the last moment a parallel request could still see the code as unused.
    """
    if _get_backend_cls(backend) in sandbox_backends:
        pytest.skip("A sandbox backend accepts its token any number of times")
    backend["VERIFY_SECURITY_CODE_ONLY_ONCE"] = True
    with override_settings(PHONE_VERIFICATION=backend):
        request_a, request_b = get_sms_backend(PHONE_NUMBER), get_sms_backend(PHONE_NUMBER)
        security_code, session_token = request_a.create_security_code_and_session_token(PHONE_NUMBER)

        statuses = []
        save = SMSVerification.save

        def run_request_b_first(self, *args, **kwargs):
            if not statuses:
                statuses.append(None)  # Reserve the slot, so B's own save does not start a third request.
                statuses[0] = request_b.validate_security_code(security_code, PHONE_NUMBER, session_token)[1]
            return save(self, *args, **kwargs)

        with patch.object(SMSVerification, "save", run_request_b_first):
            statuses.append(request_a.validate_security_code(security_code, PHONE_NUMBER, session_token)[1])

        assert statuses == [BaseBackend.SECURITY_CODE_VERIFIED, BaseBackend.SECURITY_CODE_VALID]


def test_a_request_that_loses_a_one_time_code_reports_it_as_verified(backend):
    """Request A loaded the record, then request B used the code before A got to it."""
    if _get_backend_cls(backend) in sandbox_backends:
        pytest.skip("A sandbox backend accepts its token any number of times")
    backend["VERIFY_SECURITY_CODE_ONLY_ONCE"] = True
    with override_settings(PHONE_VERIFICATION=backend):
        request_a, request_b = get_sms_backend(PHONE_NUMBER), get_sms_backend(PHONE_NUMBER)
        security_code, session_token = request_a.create_security_code_and_session_token(PHONE_NUMBER)
        bypass_check = type(request_a)._should_bypass_code_check

        def run_request_b_first(self, code):
            if self is request_a:
                request_b.validate_security_code(security_code, PHONE_NUMBER, session_token)
            return bypass_check(self, code)

        with patch.object(type(request_a), "_should_bypass_code_check", run_request_b_first):
            verification, status = request_a.validate_security_code(security_code, PHONE_NUMBER, session_token)

        assert status == BaseBackend.SECURITY_CODE_VERIFIED
        assert verification.is_verified


@pytest.mark.django_db(databases=["default", "other"])
@pytest.mark.parametrize("routers", [[], ["tests.test_backends.OtherDatabaseRouter"]])
def test_a_failed_save_does_not_use_up_a_one_time_code(backend, settings, routers):
    """Claiming the code and saving the record are one transaction, on the database that holds it."""
    if _get_backend_cls(backend) in sandbox_backends:
        pytest.skip("A sandbox backend accepts its token any number of times")
    backend["VERIFY_SECURITY_CODE_ONLY_ONCE"] = True
    settings.DATABASE_ROUTERS = routers
    with override_settings(PHONE_VERIFICATION=backend):
        sms_backend = get_sms_backend(PHONE_NUMBER)
        security_code, session_token = sms_backend.create_security_code_and_session_token(PHONE_NUMBER)

        with patch.object(SMSVerification, "save", side_effect=RuntimeError("connection lost")):
            with pytest.raises(RuntimeError):
                sms_backend.validate_security_code(security_code, PHONE_NUMBER, session_token)

        assert not SMSVerification.objects.get(session_token=session_token).is_verified
        status = sms_backend.validate_security_code(security_code, PHONE_NUMBER, session_token)[1]
        assert status == BaseBackend.SECURITY_CODE_VALID


@pytest.mark.parametrize("only_once, second_status", [
    (True, BaseBackend.SECURITY_CODE_VERIFIED),
    (False, BaseBackend.SECURITY_CODE_VALID),
])
def test_a_code_is_marked_verified_and_reused_only_if_allowed(backend, only_once, second_status):
    if _get_backend_cls(backend) in sandbox_backends:
        pytest.skip("A sandbox backend accepts its token any number of times")
    backend["VERIFY_SECURITY_CODE_ONLY_ONCE"] = only_once
    with override_settings(PHONE_VERIFICATION=backend):
        sms_backend = get_sms_backend(PHONE_NUMBER)
        security_code, session_token = sms_backend.create_security_code_and_session_token(PHONE_NUMBER)

        verification, first_status = sms_backend.validate_security_code(security_code, PHONE_NUMBER, session_token)
        assert first_status == BaseBackend.SECURITY_CODE_VALID
        assert verification.is_verified
        assert SMSVerification.objects.get(session_token=session_token).is_verified

        status = sms_backend.validate_security_code(security_code, PHONE_NUMBER, session_token)[1]
        assert status == second_status


def test_verifying_a_code_leaves_every_other_record_alone(backend):
    """The code is claimed by an UPDATE. Without its filter, one success would use up everyone's code."""
    backend["VERIFY_SECURITY_CODE_ONLY_ONCE"] = True
    with override_settings(PHONE_VERIFICATION=backend):
        sms_backend = get_sms_backend(PHONE_NUMBER)
        sms_backend.create_security_code_and_session_token(OTHER_NUMBER)
        security_code, session_token = sms_backend.create_security_code_and_session_token(PHONE_NUMBER)

        sms_backend.validate_security_code(security_code, PHONE_NUMBER, session_token)

        verified = dict(SMSVerification.objects.values_list("phone_number", "is_verified"))
        assert verified == {PHONE_NUMBER: True, OTHER_NUMBER: False}


@pytest.mark.parametrize("only_once", [True, False])
def test_a_code_deleted_while_it_is_checked_is_refused(backend, only_once):
    """The cleanup command deletes the record after the code was compared, just before it is saved."""
    if _get_backend_cls(backend) in sandbox_backends:
        pytest.skip("A sandbox backend accepts its token without a record")
    backend["VERIFY_SECURITY_CODE_ONLY_ONCE"] = only_once
    with override_settings(PHONE_VERIFICATION=backend):
        sms_backend = get_sms_backend(PHONE_NUMBER)
        security_code, session_token = sms_backend.create_security_code_and_session_token(PHONE_NUMBER)

        def delete_the_record(self):
            SMSVerification.objects.all().delete()
            return False

        with patch.object(SMSVerification, "is_expired", property(delete_the_record)):
            result = sms_backend.validate_security_code(security_code, PHONE_NUMBER, session_token)

        assert result == (None, BaseBackend.SESSION_TOKEN_INVALID)


def test_verifying_a_code_updates_modified_at(backend):
    with override_settings(PHONE_VERIFICATION=backend):
        sms_backend = get_sms_backend(PHONE_NUMBER)
        security_code, session_token = sms_backend.create_security_code_and_session_token(PHONE_NUMBER)
        an_hour_ago = timezone.now() - timedelta(hours=1)
        SMSVerification.objects.update(modified_at=an_hour_ago)

        sms_backend.validate_security_code(security_code, PHONE_NUMBER, session_token)

        assert SMSVerification.objects.get().modified_at > an_hour_ago


@pytest.mark.parametrize("age, status", [
    (300, BaseBackend.SECURITY_CODE_VALID),
    (601, BaseBackend.SESSION_TOKEN_INVALID),
])
def test_a_new_code_deletes_only_expired_ones_of_the_same_number(backend, age, status):
    """Anyone can ask for a code for any number. That must not cancel a code its owner still needs."""
    if _get_backend_cls(backend) in sandbox_backends:
        pytest.skip("A sandbox backend accepts its token without a record")
    backend["SECURITY_CODE_EXPIRATION_SECONDS"] = 600
    with override_settings(PHONE_VERIFICATION=backend):
        sms_backend = get_sms_backend(PHONE_NUMBER)
        sms_backend.create_security_code_and_session_token(OTHER_NUMBER)
        old_code, old_token = sms_backend.create_security_code_and_session_token(PHONE_NUMBER)
        SMSVerification.objects.update(created_at=timezone.now() - timedelta(seconds=age))

        _, new_token = sms_backend.create_security_code_and_session_token(PHONE_NUMBER)

        assert new_token != old_token
        assert sms_backend.validate_security_code(old_code, PHONE_NUMBER, old_token)[1] == status
        # The record of another number stays, however old it is.
        assert SMSVerification.objects.filter(phone_number=OTHER_NUMBER).exists()


def test_security_code_has_token_length_digits_out_of_all_ten(settings):
    settings.PHONE_VERIFICATION = {"TOKEN_LENGTH": 8}

    codes = [BaseBackend.generate_security_code() for _ in range(100)]

    assert {len(code) for code in codes} == {8}
    assert set("".join(codes)) == set("0123456789")


def test_session_token_is_32_random_bytes():
    # 32 bytes are 43 URL-safe characters.
    assert len(BaseBackend.generate_session_token(PHONE_NUMBER)) == 43


def test_lookup_by_phone_number_uses_an_index():
    """The unique index starts with the security code, so it cannot serve this lookup."""
    lookup = SMSVerification.objects.filter(phone_number=PHONE_NUMBER, session_token=SESSION_TOKEN)

    assert "sms_verification_phone_idx" in lookup.explain()


@pytest.mark.parametrize("lengths, error", [
    ({"TOKEN_LENGTH": 7, "MIN_TOKEN_LENGTH": 8}, "TOKEN_LENGTH (7) cannot be less than MIN_TOKEN_LENGTH (8)"),
    # MIN_TOKEN_LENGTH is 6 when it is not set.
    ({"TOKEN_LENGTH": 5}, "TOKEN_LENGTH (5) cannot be less than MIN_TOKEN_LENGTH (6)"),
])
def test_min_token_length_validation(backend, lengths, error):
    """Test that TOKEN_LENGTH cannot be less than MIN_TOKEN_LENGTH."""
    with override_settings(PHONE_VERIFICATION=backend | lengths):
        with pytest.raises(ImproperlyConfigured) as exc:
            PhoneVerificationService(phone_number=PHONE_NUMBER)
        assert error in str(exc.value)


def test_console_backend_prints_sms_instead_of_sending(capsys):
    from phone_verify.backends.console import ConsoleBackend

    ConsoleBackend().send_sms(PHONE_NUMBER, "Your code is 123456")

    assert capsys.readouterr().out == f"SMS to {PHONE_NUMBER}: Your code is 123456\n"
