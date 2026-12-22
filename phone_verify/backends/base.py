import secrets
from abc import ABCMeta, abstractmethod
from datetime import timedelta

# Third Party Stuff
from django.conf import settings as django_settings
from django.core.exceptions import ImproperlyConfigured
from django.db import models, router, transaction
from django.utils import timezone
from django.utils.crypto import get_random_string

from ..constants import (
    DEFAULT_MAX_FAILED_ATTEMPTS,
    DEFAULT_TOKEN_LENGTH,
    get_security_code_expiration,
)
from ..models import SMSVerification


class BaseBackend(metaclass=ABCMeta):
    SECURITY_CODE_VALID = 0
    SECURITY_CODE_INVALID = 1
    SECURITY_CODE_EXPIRED = 2
    SECURITY_CODE_VERIFIED = 3
    SESSION_TOKEN_INVALID = 4
    SECURITY_CODE_TOO_MANY_ATTEMPTS = 5

    # Exception a provider raises from `send_sms`, caught and logged when
    # sending a verification. Concrete backends narrow this to their provider's
    # error type. Defaults to `Exception` so backends that never set it still
    # get their errors logged rather than raising from the `except` clause.
    exception_class = Exception

    # Seconds the built-in backends wait for each connection attempt to their provider and
    # for each part of its reply. The provider SDKs set no limit of their own, so a stalled
    # connection would hold the web worker until it is killed.
    request_timeout = 10

    # Accepts and discards `**settings` so concrete backends can call
    # `super().__init__(**options)`. Not abstract: there is nothing to override.
    def __init__(self, **settings):  # noqa: B027
        pass

    @abstractmethod
    def send_sms(self, number, message):
        raise NotImplementedError()

    def send_bulk_sms(self, numbers, message):
        # Called positionally so backends that rename `send_sms` parameters
        # still work with the inherited default.
        for number in numbers:
            self.send_sms(number, message)

    @classmethod
    def generate_security_code(cls):
        """
        Returns a unique random `security_code` for given `TOKEN_LENGTH` in the settings.
        """
        token_length = django_settings.PHONE_VERIFICATION.get(
            "TOKEN_LENGTH", DEFAULT_TOKEN_LENGTH
        )
        return get_random_string(token_length, allowed_chars="0123456789")

    @classmethod
    def generate_session_token(cls, phone_number):
        """
        Returns a unique session_token for
        identifying a particular device in subsequent calls.
        """
        # An opaque random value: it is only ever compared with the stored copy, never decoded.
        return secrets.token_urlsafe(32)

    def create_security_code_and_session_token(self, number):
        """
        Creates a temporary `security_code` and `session_token` inside the DB.

        `security_code` is the code that user would enter to verify their phone_number.
        `session_token` is used to verify if the subsequent call for verification is
        by the same device that initiated a phone number verification in the
        first place.

        :param number: Phone number of recipient

        :return security_code: string of sha security_code
        :return session_token: string of session_token
        """
        security_code = self.generate_security_code()
        session_token = self.generate_session_token(number)

        # Only the expired ones. Anyone can ask for a code for any number, and that must not
        # cancel the code its owner is about to enter.
        expired = timezone.now() - timedelta(seconds=get_security_code_expiration())
        SMSVerification.objects.filter(phone_number=number, created_at__lt=expired).delete()

        # Default security_code generated of 6 digits
        SMSVerification.objects.create(
            phone_number=number,
            security_code=security_code,
            session_token=session_token,
        )
        return security_code, session_token

    def _should_bypass_code_check(self, security_code):
        """
        Hook for sandbox backends to bypass security code validation.
        Returns True if the code check should be bypassed.

        :param security_code: The security code to check
        :return: Boolean indicating whether to bypass code validation
        """
        return False

    def _consume_attempt(self, verification):
        """Count one attempt against MAX_FAILED_ATTEMPTS, returning False once none are left.

        The limit check and the increment are one conditional UPDATE, so parallel requests
        cannot all pass the check before any of them is counted.
        """
        max_failed_attempts = django_settings.PHONE_VERIFICATION.get(
            "MAX_FAILED_ATTEMPTS", DEFAULT_MAX_FAILED_ATTEMPTS
        )
        consumed = SMSVerification.objects.filter(
            pk=verification.pk, failed_attempts__lt=max_failed_attempts
        ).update(failed_attempts=models.F("failed_attempts") + 1)
        if consumed:
            verification.failed_attempts += 1
        return bool(consumed)

    def _mark_verified(self, verification):
        verification.is_verified = True
        verification.failed_attempts = 0
        # save(update_fields=...) skips an auto_now field that is not named.
        verification.save(update_fields=["is_verified", "failed_attempts", "modified_at"])

    def validate_security_code(self, security_code, phone_number, session_token):
        """
        A utility method to verify if the `security_code` entered is valid for
        a given `phone_number` along with the `session_token` used.

        :param security_code: Security code entered for verification
        :param phone_number: Phone number to be verified
        :param session_token: Session token to identify the device

        :return stored_verification: Contains the verification object
        corresponding to the phone_number if found, else None.
        :return status: Status for the stored_verification object.
        Can be one of the following:
            - `BaseBackend.SECURITY_CODE_VALID`
            - `BaseBackend.SECURITY_CODE_INVALID`
            - `BaseBackend.SECURITY_CODE_EXPIRED`
            - `BaseBackend.SECURITY_CODE_VERIFIED`
            - `BaseBackend.SESSION_TOKEN_INVALID`
            - `BaseBackend.SECURITY_CODE_TOO_MANY_ATTEMPTS`
        """
        stored_verification = SMSVerification.objects.filter(
            phone_number=phone_number, session_token=session_token
        ).first()

        # Allow sandbox backends to bypass validation (but check brute force first if verification exists)
        if self._should_bypass_code_check(security_code):
            if stored_verification is None:
                return SMSVerification.objects.none(), self.SECURITY_CODE_VALID

            # Even for sandbox, check brute force limit first
            if not self._consume_attempt(stored_verification):
                return stored_verification, self.SECURITY_CODE_TOO_MANY_ATTEMPTS

            self._mark_verified(stored_verification)
            return stored_verification, self.SECURITY_CODE_VALID

        # check verification exists
        if stored_verification is None:
            return stored_verification, self.SESSION_TOKEN_INVALID

        # Count the attempt before comparing anything; a valid code resets the counter below.
        if not self._consume_attempt(stored_verification):
            return stored_verification, self.SECURITY_CODE_TOO_MANY_ATTEMPTS

        # check security_code matches
        if stored_verification.security_code != security_code:
            return stored_verification, self.SECURITY_CODE_INVALID

        # check security_code is not expired
        if stored_verification.is_expired:
            return stored_verification, self.SECURITY_CODE_EXPIRED

        record = claimable = SMSVerification.objects.filter(pk=stored_verification.pk)
        if django_settings.PHONE_VERIFICATION.get("VERIFY_SECURITY_CODE_ONLY_ONCE"):
            claimable = record.filter(is_verified=False)

        # One transaction, so a failure between the two writes does not use up a code that
        # nobody got to use.
        with transaction.atomic(using=router.db_for_write(SMSVerification)):
            # One conditional UPDATE both checks and claims the code, so parallel requests
            # cannot all read is_verified as False before any of them sets it.
            if claimable.update(is_verified=True):
                self._mark_verified(stored_verification)
                return stored_verification, self.SECURITY_CODE_VALID

        if record.exists():
            stored_verification.is_verified = True
            return stored_verification, self.SECURITY_CODE_VERIFIED

        # The record was deleted after the lookup above, for example by the cleanup command.
        return None, self.SESSION_TOKEN_INVALID

    def generate_message(self, security_code, context=None):
        """
        Optionally override this method to customize the verification message.

        If this method returns None, the PhoneVerificationService will fall back
        to the default message defined in settings.

        :param security_code: The generated verification code.
        :param context: Optional dictionary with runtime values.
        :return: A string message or None to trigger fallback.
        """
        return None


class SandboxMixin:
    """
    Makes a backend issue and accept one fixed code, `SANDBOX_TOKEN`, and send nothing.

    It goes before the backend it changes: `class MySandboxBackend(SandboxMixin, MyBackend)`.
    """

    def __init__(self, **options):
        super().__init__(**options)
        # Lower case it just to be sure
        options = {key.lower(): value for key, value in options.items()}
        self._token = options.get("sandbox_token")
        if not self._token:
            raise ImproperlyConfigured(
                "Please specify SANDBOX_TOKEN in the OPTIONS of PHONE_VERIFICATION within your settings"
            )

    def send_sms(self, number, message):
        pass

    # Loops over send_sms() above. A backend's own version could reach the provider.
    send_bulk_sms = BaseBackend.send_bulk_sms

    def generate_security_code(self):
        """
        Returns a fixed security code
        """
        return self._token

    def _should_bypass_code_check(self, security_code):
        """
        Accepts the sandbox token as a valid code. Attempts are still counted, so a locked
        record stays locked.
        """
        return security_code == self._token
