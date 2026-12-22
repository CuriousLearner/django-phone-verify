from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class PhoneVerificationConfig(AppConfig):
    name = "phone_verify"
    verbose_name = _("Phone Verification")
