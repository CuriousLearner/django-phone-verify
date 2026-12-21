# -*- coding: utf-8 -*-
from __future__ import absolute_import

import logging

# Third Party Stuff
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.utils.translation import gettext, override
from phonenumber_field.phonenumber import PhoneNumber

# phone_verify stuff
from .backends import get_sms_backend
from .constants import DEFAULT_MIN_TOKEN_LENGTH, DEFAULT_TOKEN_LENGTH

logger = logging.getLogger(__name__)


class PhoneVerificationService(object):

    def __init__(self, phone_number, backend=None, language=None):
        try:
            self.phone_settings = settings.PHONE_VERIFICATION
        except AttributeError as e:
            raise ImproperlyConfigured("Please define PHONE_VERIFICATION in settings") from e
        self._check_required_settings()
        if backend is None:
            self.backend = get_sms_backend(phone_number=phone_number)
        else:
            self.backend = backend

        self.verification_message = self.phone_settings["MESSAGE"]
        self.language = language

    def send_verification(self, number, security_code, context=None):
        """
        Send a verification text to the given number to verify.

        :param number: the phone number of recipient.
        :param security_code: generated code to verify
        :param context: optional dictionary for custom message formatting
        """
        message = self._generate_message(security_code, context)
        self.backend.send_sms(number, message)

    def _generate_message(self, security_code, context=None):
        # If the backend has its own message generator, prefer it. Backends
        # inheriting `BaseBackend` always do; duck-typed ones may not.
        generate_message = getattr(self.backend, "generate_message", None)
        if generate_message:
            message = generate_message(security_code, context=context)
            if message:
                return message

        # Default fallback
        format_context = {
            "app": settings.PHONE_VERIFICATION["APP_NAME"],
            "security_code": security_code,
        }
        if context:
            format_context.update(context)

        # Apply i18n if language is specified
        verification_message = self.verification_message
        if self.language:
            with override(self.language):
                verification_message = gettext(self.verification_message)

        return verification_message.format(**format_context)

    def _check_required_settings(self):
        required_settings = {
            "BACKEND",
            "OPTIONS",
            "TOKEN_LENGTH",
            "MESSAGE",
            "APP_NAME",
            "VERIFY_SECURITY_CODE_ONLY_ONCE",
        }
        user_settings = set(settings.PHONE_VERIFICATION.keys())
        if not required_settings.issubset(user_settings):
            raise ImproperlyConfigured(
                "Please specify following settings in settings.py: {}".format(
                    ", ".join(required_settings - user_settings)
                )
            )

        # Check for expiration time setting (either old or new name)
        has_expiration_setting = (
            "SECURITY_CODE_EXPIRATION_SECONDS" in user_settings
            or "SECURITY_CODE_EXPIRATION_TIME" in user_settings
        )
        if not has_expiration_setting:
            raise ImproperlyConfigured(
                "Please specify either SECURITY_CODE_EXPIRATION_SECONDS (recommended) "
                "or SECURITY_CODE_EXPIRATION_TIME in settings.py"
            )

        # Validate minimum token length
        token_length = settings.PHONE_VERIFICATION.get("TOKEN_LENGTH", DEFAULT_TOKEN_LENGTH)
        min_token_length = settings.PHONE_VERIFICATION.get("MIN_TOKEN_LENGTH", DEFAULT_MIN_TOKEN_LENGTH)
        if token_length < min_token_length:
            raise ImproperlyConfigured(
                f"TOKEN_LENGTH ({token_length}) cannot be less than MIN_TOKEN_LENGTH ({min_token_length})"
            )


def send_security_code_and_generate_session_token(phone_number, language=None):
    if isinstance(phone_number, PhoneNumber):
        # str() follows PHONENUMBER_DEFAULT_FORMAT, which can drop the country code. A number
        # that does not parse has no E.164 form, so it goes through as the text it came from.
        phone_number = phone_number.as_e164 if phone_number.is_valid() else str(phone_number)
    sms_backend = get_sms_backend(phone_number)
    security_code, session_token = sms_backend.create_security_code_and_session_token(
        phone_number
    )
    service = PhoneVerificationService(phone_number=phone_number, language=language)
    try:
        service.send_verification(phone_number, security_code)
    except service.backend.exception_class as exc:
        # Masked, as docs/security.rst asks of integrators. The provider's own text is logged as is.
        logger.error(
            "Error in sending verification code to {phone_number}: "
            "{error}".format(phone_number=phone_number[:3] + "****" + phone_number[-2:], error=exc)
        )
    return session_token


def verify_security_code(phone_number, security_code, session_token):
    """Verify a security code for a phone number + session token.

    Thin wrapper over the configured backend's validation. Returns a tuple of
    ``(verification, status)`` where ``status`` is one of the ``BaseBackend``
    status constants (e.g. ``BaseBackend.SECURITY_CODE_VALID``).
    """
    backend = get_sms_backend(phone_number)
    return backend.validate_security_code(
        security_code=security_code,
        phone_number=phone_number,
        session_token=session_token,
    )
