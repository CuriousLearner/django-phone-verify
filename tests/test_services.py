import json
import warnings
from base64 import b64encode
from urllib.parse import parse_qs

# Third Party Stuff
import pytest
import requests
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.test import override_settings
from django.utils.translation import get_language
from phonenumber_field.phonenumber import PhoneNumber, to_python
from twilio.base.exceptions import TwilioRestException
from twilio.http.response import Response
from vonage import VonageError

# phone_verify Stuff
from phone_verify.backends import get_sms_backend
from phone_verify.backends.base import BaseBackend
from phone_verify.backends.nexmo import NexmoBackend
from phone_verify.constants import (
    DEFAULT_SECURITY_CODE_EXPIRATION_SECONDS,
    get_security_code_expiration,
)
from phone_verify.models import SMSVerification
from phone_verify.services import (
    PhoneVerificationService,
    send_security_code_and_generate_session_token,
    verify_security_code,
)

from . import factories as f
from .test_backends import _get_backend_cls

pytestmark = pytest.mark.django_db


def test_message_generation_and_sending_service(client, mocker, backend):
    with override_settings(PHONE_VERIFICATION=backend):
        service = PhoneVerificationService(phone_number="+13478379634")
        backend_service = backend.get("BACKEND")
        mock_api = mocker.patch(f"{backend_service}.send_sms")
        service.send_verification("+13478379634", "123456")

        assert mock_api.called


def test_exception_is_logged_when_raised(client, mocker, backend):
    with override_settings(PHONE_VERIFICATION=backend):
        mock_send_verification = mocker.patch(
            "phone_verify.services.PhoneVerificationService.send_verification"
        )
        mock_logger = mocker.patch("phone_verify.services.logger")
        backend_cls = _get_backend_cls(backend)
        if (
            backend_cls == "nexmo.NexmoBackend"
            or backend_cls == "nexmo.NexmoSandboxBackend"
        ):
            exc = VonageError("rejected")
            mock_send_verification.side_effect = exc
        elif (
            backend_cls == "twilio.TwilioBackend"
            or backend_cls == "twilio.TwilioSandboxBackend"
        ):
            exc = TwilioRestException(status=mocker.Mock(), uri=mocker.Mock())
            mock_send_verification.side_effect = exc
        send_security_code_and_generate_session_token(phone_number="+13478379634")
        mock_logger.error.assert_called_once_with(
            f"Error in sending verification code to +13****34: {exc}"
        )


@pytest.mark.parametrize("phone_number, provider_text, logged", [
    ("+13478379634", "The 'To' number +13478379634 is not valid.", "The 'To' number +13****34 is not valid."),
    # Every text contains the empty string, so replacing it would put stars between all letters.
    ("", "A 'To' phone number is required.", "A 'To' phone number is required."),
])
def test_a_number_in_the_provider_text_is_masked_too(mocker, phone_number, provider_text, logged):
    """Twilio repeats the number when it cannot use it."""
    error = TwilioRestException(status=400, uri="/Messages.json", msg=provider_text)
    mocker.patch("phone_verify.backends.twilio.TwilioBackend.send_sms", side_effect=error)
    mock_logger = mocker.patch("phone_verify.services.logger")

    send_security_code_and_generate_session_token(phone_number)

    assert logged in mock_logger.error.call_args[0][0]


@pytest.mark.parametrize("reply", [
    {"code": 21211, "message": "Invalid 'To' number", "status": 400},
    # RFC 9457, the newer format of some Twilio APIs. The SDK has an error class of its own for it.
    {"code": 21211, "title": "Invalid 'To' number", "status": 400, "type": "https://www.twilio.com/docs/errors/21211"},
])
def test_twilio_rejection_is_logged_in_both_reply_formats(mocker, reply):
    mocker.patch(
        "phone_verify.backends.twilio.TwilioHttpClient.request", return_value=Response(400, json.dumps(reply))
    )
    mock_logger = mocker.patch("phone_verify.services.logger")

    assert send_security_code_and_generate_session_token("+13478379634")
    mock_logger.error.assert_called_once()


@override_settings(
    PHONE_VERIFICATION={
        "BACKEND": "phone_verify.backends.twilio.TwilioBackend",
        "MESSAGE": "Welcome to {app}! Please use security code {security_code} to proceed.",
        "APP_NAME": "Phone Verify",
        "SECURITY_CODE_EXPIRATION_SECONDS": 1,
        "VERIFY_SECURITY_CODE_ONLY_ONCE": False,
    }
)
def test_exception_is_raised_when_improper_settings(client):
    # The missing names come from a set difference, so their order is not fixed.
    with pytest.raises(
        ImproperlyConfigured,
        match=r"Please specify following settings in settings\.py: (OPTIONS, TOKEN_LENGTH|TOKEN_LENGTH, OPTIONS)$",
    ):
        PhoneVerificationService(phone_number="+13478379634")


def test_exception_is_raised_when_no_settings(client, backend):
    with override_settings(PHONE_VERIFICATION=backend):
        del settings.PHONE_VERIFICATION
        with pytest.raises(ImproperlyConfigured, match="Please define PHONE_VERIFICATION in settings"):
            PhoneVerificationService(phone_number="+13478379634")


def test_settings_validation_accepts_deprecated_expiration_time(backend):
    """Test that settings validation accepts deprecated SECURITY_CODE_EXPIRATION_TIME."""
    backend_copy = backend.copy()
    del backend_copy["SECURITY_CODE_EXPIRATION_SECONDS"]
    backend_copy["SECURITY_CODE_EXPIRATION_TIME"] = 600

    with override_settings(PHONE_VERIFICATION=backend_copy):
        # Should not raise ImproperlyConfigured
        service = PhoneVerificationService(phone_number="+13478379634")
        assert service is not None


def test_settings_validation_accepts_new_expiration_seconds(backend):
    """Test that settings validation accepts new SECURITY_CODE_EXPIRATION_SECONDS."""
    with override_settings(PHONE_VERIFICATION=backend):
        # Should not raise ImproperlyConfigured
        service = PhoneVerificationService(phone_number="+13478379634")
        assert service is not None


def test_settings_validation_fails_without_expiration_setting(backend):
    """Test that settings validation fails when neither expiration setting is present."""
    backend_copy = backend.copy()
    if "SECURITY_CODE_EXPIRATION_SECONDS" in backend_copy:
        del backend_copy["SECURITY_CODE_EXPIRATION_SECONDS"]
    if "SECURITY_CODE_EXPIRATION_TIME" in backend_copy:
        del backend_copy["SECURITY_CODE_EXPIRATION_TIME"]

    with override_settings(PHONE_VERIFICATION=backend_copy):
        with pytest.raises(ImproperlyConfigured) as exc:
            PhoneVerificationService(phone_number="+13478379634")
        assert "SECURITY_CODE_EXPIRATION" in str(exc.value)


@override_settings(
    PHONE_VERIFICATION={
        "BACKEND": "phone_verify.backends.twilio.TwilioBackend",
        "OPTIONS": {},
        "TOKEN_LENGTH": 6,
        "MESSAGE": "Welcome to {app}, use {security_code}.",
        "APP_NAME": "Phone Verify",
        "VERIFY_SECURITY_CODE_ONLY_ONCE": False,
    }
)
def test_expiration_falls_back_to_default_when_unset():
    """Neither expiration setting configured, so the library default applies."""
    assert get_security_code_expiration() == DEFAULT_SECURITY_CODE_EXPIRATION_SECONDS


def test_deprecation_warning_for_old_expiration_setting(backend):
    """Test that a deprecation warning is issued when using SECURITY_CODE_EXPIRATION_TIME."""
    backend_copy = backend.copy()
    del backend_copy["SECURITY_CODE_EXPIRATION_SECONDS"]
    backend_copy["SECURITY_CODE_EXPIRATION_TIME"] = 600

    with override_settings(PHONE_VERIFICATION=backend_copy):
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            # Call the utility function that should issue the warning
            expiration = get_security_code_expiration()
            assert expiration == 600
            assert len(w) == 1
            assert issubclass(w[0].category, DeprecationWarning)
            assert "SECURITY_CODE_EXPIRATION_TIME is deprecated" in str(w[0].message)


class BackendWithoutExceptionClass(BaseBackend):
    """A custom backend shaped like the ones in docs/customization.rst.

    It never sets `exception_class`, so it relies on the BaseBackend default.
    """

    def send_sms(self, number, message):
        raise RuntimeError("provider is down")


def test_provider_error_is_logged_when_backend_omits_exception_class(mocker):
    """A backend that never sets `exception_class` must still log, not raise TypeError."""
    settings_dict = {
        "BACKEND": "tests.test_services.BackendWithoutExceptionClass",
        "OPTIONS": {},
        "TOKEN_LENGTH": 6,
        "MESSAGE": "Your code is {security_code}",
        "APP_NAME": "Phone Verify",
        "SECURITY_CODE_EXPIRATION_SECONDS": 600,
        "VERIFY_SECURITY_CODE_ONLY_ONCE": True,
    }
    with override_settings(PHONE_VERIFICATION=settings_dict):
        mock_logger = mocker.patch("phone_verify.services.logger")
        session_token = send_security_code_and_generate_session_token("+13478379634")

    assert session_token
    mock_logger.error.assert_called_once()
    assert "provider is down" in mock_logger.error.call_args[0][0]


NEXMO_SETTINGS = {
    "BACKEND": "phone_verify.backends.nexmo.NexmoBackend",
    "OPTIONS": {"KEY": "fake", "SECRET": "fake", "FROM": "+14755292729"},
    "TOKEN_LENGTH": 6,
    "MESSAGE": "Your code is {security_code}",
    "APP_NAME": "Phone Verify",
    "SECURITY_CODE_EXPIRATION_SECONDS": 600,
    "VERIFY_SECURITY_CODE_ONLY_ONCE": True,
}


def fake_nexmo_reply(mocker, status_code, body):
    """Hand this HTTP reply to the Vonage SDK, so that its own parsing runs."""
    response = requests.Response()
    response.status_code = status_code
    response.url = "https://rest.nexmo.com/sms/json"
    response.headers["Content-Type"] = "text/html" if isinstance(body, bytes) else "application/json"
    response._content = body if isinstance(body, bytes) else json.dumps(body).encode()
    response._content_consumed = True
    return mocker.patch("requests.adapters.HTTPAdapter.send", return_value=response)


ACCEPTED = {
    "to": "13478379634",
    "message-id": "0A0000000123ABCD1",
    "status": "0",
    "remaining-balance": "3.14159265",
    "message-price": "0.03330000",
    "network": "12345",
}
REJECTED = {"status": "4", "error-text": "Bad Credentials"}


@pytest.mark.parametrize("status_code, body, logged", [
    (200, {"message-count": "1", "messages": [ACCEPTED]}, None),
    # Nexmo answers a rejected message with HTTP 200 and a non-zero status on the message.
    (200, {"message-count": "1", "messages": [REJECTED]}, "Bad Credentials"),
    # A long text goes out in parts, and any one of them can be rejected.
    (200, {"message-count": "2", "messages": [ACCEPTED, REJECTED]}, "partially failed"),
    (401, {"title": "Unauthorized"}, "401 response"),
    (503, b"Service Unavailable", "503 response"),
    # Replies that are not the documented JSON, such as an error page from a proxy.
    (200, b"<html>Bad Gateway</html>", "Could not send through Vonage"),
    (200, {"message-count": "1", "messages": []}, "Could not send through Vonage"),
    (200, {"messages": [ACCEPTED]}, "Could not send through Vonage"),
])
def test_nexmo_reply_decides_whether_the_send_failed(mocker, status_code, body, logged):
    fake_nexmo_reply(mocker, status_code, body)
    with override_settings(PHONE_VERIFICATION=NEXMO_SETTINGS):
        mock_logger = mocker.patch("phone_verify.services.logger")
        session_token = send_security_code_and_generate_session_token("+13478379634")

    assert session_token
    if logged is None:
        mock_logger.error.assert_not_called()
    else:
        mock_logger.error.assert_called_once()
        assert logged in mock_logger.error.call_args[0][0]


def test_nexmo_request_carries_the_message_and_basic_auth(mocker):
    send = fake_nexmo_reply(mocker, 200, {"message-count": "1", "messages": [ACCEPTED]})

    NexmoBackend(**NEXMO_SETTINGS["OPTIONS"]).send_sms("+13478379634", "Your code is 123456")

    request = send.call_args.args[0]
    assert (request.method, request.url) == ("POST", "https://rest.nexmo.com/sms/json")
    assert parse_qs(request.body) == {
        "to": ["+13478379634"],
        "from": ["+14755292729"],
        "text": ["Your code is 123456"],
    }
    assert request.headers["Authorization"] == "Basic " + b64encode(b"fake:fake").decode()


def test_nexmo_accepts_a_phone_number_object_and_tries_once(mocker):
    send = fake_nexmo_reply(mocker, 200, {"message-count": "1", "messages": [ACCEPTED]})
    backend = NexmoBackend(**NEXMO_SETTINGS["OPTIONS"])

    backend.send_sms(PhoneNumber.from_string("+13478379634"), "Your code is 123456")

    assert parse_qs(send.call_args.args[0].body)["to"] == ["+13478379634"]
    # A retry would wait for the full timeout again, and the SDK's default is three of them.
    assert backend.client.http_client.http_client_options.max_retries == 0


@pytest.mark.parametrize("text, sms_type", [
    # Vonage's default type also carries these accents, and fits 160 characters in one SMS.
    # Unicode fits 70, so it would send and bill a long text in more parts.
    ("Ihr Bestätigungscode für Café Ñ: 123456 €", None),
    ("Su código es 123456", ["unicode"]),
    ("您的驗證碼是 123456", ["unicode"]),
    # The only printable ASCII character that the default type leaves out.
    ("Your code is `123456`", ["unicode"]),
])
def test_nexmo_sends_a_text_the_default_type_cannot_carry_as_unicode(mocker, text, sms_type):
    send = fake_nexmo_reply(mocker, 200, {"message-count": "1", "messages": [ACCEPTED]})

    NexmoBackend(**NEXMO_SETTINGS["OPTIONS"]).send_sms("+13478379634", text)

    request = parse_qs(send.call_args.args[0].body)
    assert (request["text"], request.get("type")) == ([text], sms_type)


def test_nexmo_missing_sender_is_logged_not_raised(mocker):
    """The SDK validates the message before sending it."""
    send = fake_nexmo_reply(mocker, 200, {"message-count": "1", "messages": [ACCEPTED]})
    settings_dict = NEXMO_SETTINGS | {"OPTIONS": {"KEY": "fake", "SECRET": "fake"}}
    with override_settings(PHONE_VERIFICATION=settings_dict):
        mock_logger = mocker.patch("phone_verify.services.logger")
        send_security_code_and_generate_session_token("+13478379634")

    send.assert_not_called()
    assert "Could not send through Vonage" in mock_logger.error.call_args[0][0]


@pytest.mark.parametrize("missing", ["OPTIONS", "MESSAGE"])
def test_a_missing_setting_is_reported_before_any_record_changes(missing):
    settings_dict = {key: value for key, value in NEXMO_SETTINGS.items() if key != missing}
    f.create_verification(phone_number="+13478379634", security_code="123456", session_token="old-token")

    with override_settings(PHONE_VERIFICATION=settings_dict):
        with pytest.raises(ImproperlyConfigured, match=missing):
            send_security_code_and_generate_session_token("+13478379634")

    assert SMSVerification.objects.get().session_token == "old-token"


def test_send_security_code_accepts_a_phone_number_object(mocker):
    send_sms = mocker.patch("phone_verify.backends.twilio.TwilioBackend.send_sms")

    session_token = send_security_code_and_generate_session_token(PhoneNumber.from_string("+13478379634"))

    assert session_token
    number = send_sms.call_args[0][0]
    # A PhoneNumber object equals its own text, so compare the type as well.
    assert (number, type(number)) == ("+13478379634", str)


def test_send_security_code_passes_an_unparsable_phone_number_object_through_as_text(mocker):
    """A model field returns a PhoneNumber object even for stored text that is not a number."""
    send_sms = mocker.patch("phone_verify.backends.twilio.TwilioBackend.send_sms")

    send_security_code_and_generate_session_token(to_python("12345"))

    assert send_sms.call_args[0][0] == "12345"


class DummyBackend:
    def __init__(self):
        self.sent_messages = []

    def send_sms(self, number, message):
        self.sent_messages.append((number, message))


class CustomBackendWithMessage(DummyBackend):
    def generate_message(self, security_code, context=None):
        return f"Custom: {security_code} / {context.get('extra', '')}"


@pytest.mark.django_db
def test_generate_message_default_fallback(settings):
    settings.PHONE_VERIFICATION = {
        'BACKEND': 'tests.test_services.DummyBackend',
        'OPTIONS': {},
        'TOKEN_LENGTH': 6,
        'MESSAGE': 'Code: {security_code} from {app}, note: {extra}',
        'APP_NAME': 'TestApp',
        'SECURITY_CODE_EXPIRATION_SECONDS': 300,
        'VERIFY_SECURITY_CODE_ONLY_ONCE': True,
    }

    svc = PhoneVerificationService(phone_number="+1234567890", backend=DummyBackend())
    msg = svc._generate_message("123456", context={"extra": "extra-info"})

    assert msg == "Code: 123456 from TestApp, note: extra-info"


@pytest.mark.django_db
def test_generate_message_from_custom_backend(settings):
    settings.PHONE_VERIFICATION = {
        'BACKEND': 'tests.test_services.CustomBackendWithMessage',
        'OPTIONS': {},
        'TOKEN_LENGTH': 6,
        'MESSAGE': 'SHOULD NOT BE USED',
        'APP_NAME': 'TestApp',
        'SECURITY_CODE_EXPIRATION_SECONDS': 300,
        'VERIFY_SECURITY_CODE_ONLY_ONCE': True,
    }

    svc = PhoneVerificationService(phone_number="+1234567890", backend=CustomBackendWithMessage())
    msg = svc._generate_message("999999", context={"extra": "runtime"})

    assert msg == "Custom: 999999 / runtime"


def test_verify_security_code_valid(client, backend):
    with override_settings(PHONE_VERIFICATION=backend):
        phone_number = "+13478379634"
        sms_backend = get_sms_backend(phone_number)
        security_code, session_token = (
            sms_backend.create_security_code_and_session_token(phone_number)
        )

        verification, status = verify_security_code(
            phone_number=phone_number,
            security_code=security_code,
            session_token=session_token,
        )

        assert status == BaseBackend.SECURITY_CODE_VALID
        assert verification is not None


def test_verify_security_code_invalid(client, backend):
    with override_settings(PHONE_VERIFICATION=backend):
        phone_number = "+13478379634"
        sms_backend = get_sms_backend(phone_number)
        _, session_token = sms_backend.create_security_code_and_session_token(
            phone_number
        )

        _, status = verify_security_code(
            phone_number=phone_number,
            security_code="000000",
            session_token=session_token,
        )

        assert status == BaseBackend.SECURITY_CODE_INVALID


@pytest.mark.django_db
def test_i18n_message_generation_and_sending_service(client, mocker, backend):
    with override_settings(PHONE_VERIFICATION=backend):
        zh_verification_message = "歡迎使用 {app}! 請使用安全碼 {security_code} 繼續。"
        mocker.patch(
            'phone_verify.services.gettext',
            side_effect=lambda text: zh_verification_message if get_language() == 'zh-hant' else text,
        )
        service = PhoneVerificationService(phone_number="+13478379634", language='zh-hant')
        backend_service = backend.get("BACKEND")
        mock_api = mocker.patch(f"{backend_service}.send_sms")
        service.send_verification("+13478379634", "123456")
        actual_message = zh_verification_message.format(
            app=backend['APP_NAME'], security_code="123456"
        )
        mock_api.assert_called_with("+13478379634", actual_message)
