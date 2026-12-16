# -*- coding: utf-8 -*-

# Standard Library
import logging

# Third Party Stuff
try:
    from django.utils.translation import ugettext_lazy as _
except ImportError:
    from django.utils.translation import gettext_lazy as _
from phonenumber_field.serializerfields import PhoneNumberField
from rest_framework import serializers

# Phone Auth Stuff
from .backends import get_sms_backend

logger = logging.getLogger(__name__)


class PhoneSerializer(serializers.Serializer):
    phone_number = PhoneNumberField()


class SMSVerificationSerializer(serializers.Serializer):
    phone_number = PhoneNumberField(required=True)
    session_token = serializers.CharField(required=True)
    security_code = serializers.CharField(required=True)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        phone_number = attrs.get("phone_number", None)
        security_code, session_token = (
            attrs.get("security_code", None),
            attrs.get("session_token", None),
        )
        backend = get_sms_backend(phone_number=phone_number)
        verification, token_validatation = backend.validate_security_code(
            security_code=security_code,
            phone_number=phone_number,
            session_token=session_token,
        )

        if token_validatation == backend.SECURITY_CODE_EXPIRED:
            raise serializers.ValidationError(_("Security code has expired"))
        elif token_validatation == backend.SECURITY_CODE_VERIFIED:
            raise serializers.ValidationError(_("Security code is already verified"))
        elif token_validatation == backend.SECURITY_CODE_TOO_MANY_ATTEMPTS:
            raise serializers.ValidationError(_("Too many failed verification attempts. Please request a new code."))
        elif verification is None or token_validatation != backend.SECURITY_CODE_VALID:
            # Covers SESSION_TOKEN_INVALID, SECURITY_CODE_INVALID and any unknown status, without
            # naming which of phone_number, session_token or security_code was rejected.
            raise serializers.ValidationError(_("Security code is not valid"))

        return attrs
