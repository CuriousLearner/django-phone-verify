# Standard Library
import uuid
from datetime import timedelta

# Third Party Stuff
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from phonenumber_field.modelfields import PhoneNumberField

# phone_verify stuff
from .constants import get_security_code_expiration


class UUIDModel(models.Model):
    """ An abstract base class model that makes primary key `id` as UUID
    instead of default auto incremented number.
    """

    id = models.UUIDField(primary_key=True, editable=False, default=uuid.uuid4)

    class Meta:
        abstract = True


class TimeStampedUUIDModel(UUIDModel):
    """An abstract base class model that provides self-updating
    ``created`` and ``modified`` fields with UUID as primary_key field.
    """

    created_at = models.DateTimeField(auto_now_add=True, editable=False)
    modified_at = models.DateTimeField(auto_now=True, editable=False)

    class Meta:
        abstract = True


class SMSVerification(TimeStampedUUIDModel):
    security_code = models.CharField(_("Security Code"), max_length=120)
    phone_number = PhoneNumberField(_("Phone Number"))
    session_token = models.CharField(_("Device Session Token"), max_length=500)
    is_verified = models.BooleanField(_("Security Code Verified"), default=False)
    failed_attempts = models.PositiveIntegerField(_("Failed Attempts"), default=0)

    class Meta:
        db_table = "sms_verification"
        verbose_name = _("SMS Verification")
        verbose_name_plural = _("SMS Verifications")
        ordering = ("-modified_at",)
        unique_together = ("security_code", "phone_number", "session_token")
        # Every register and verify looks a row up by phone number. The unique index above
        # starts with the security code, so it cannot serve that lookup.
        indexes = [models.Index(fields=["phone_number"], name="sms_verification_phone_idx")]

    def __str__(self):
        # Not the security code: this string ends up in admin pages and the admin log.
        return str(self.phone_number)

    @property
    def is_expired(self):
        """Check if the security code has expired.

        Uses SECURITY_CODE_EXPIRATION_SECONDS (preferred) or
        SECURITY_CODE_EXPIRATION_TIME (deprecated) setting.
        Issues a deprecation warning if the old setting name is used.
        """
        expiration_time = get_security_code_expiration()
        expiration_datetime = self.created_at + timedelta(seconds=expiration_time)
        return timezone.now() > expiration_datetime
