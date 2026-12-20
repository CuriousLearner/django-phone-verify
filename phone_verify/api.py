# -*- coding: utf-8 -*-

# Third Party Stuff
from django.utils.translation import get_language_from_request
from django.utils.translation import gettext as _
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .serializers import PhoneSerializer, SMSVerificationSerializer
from .services import send_security_code_and_generate_session_token


class VerificationViewSet(viewsets.GenericViewSet):
    @action(
        detail=False,
        methods=["POST"],
        permission_classes=[AllowAny],
        serializer_class=PhoneSerializer,
    )
    def register(self, request):
        serializer = PhoneSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        session_token = send_security_code_and_generate_session_token(
            str(serializer.validated_data["phone_number"]),
            # LocaleMiddleware's negotiation, which only returns settings.LANGUAGES or LANGUAGE_CODE.
            # translation.override() caches every code it is given for the life of the process.
            language=get_language_from_request(request),
        )
        return Response({"session_token": session_token})

    @action(
        detail=False,
        methods=["POST"],
        permission_classes=[AllowAny],
        serializer_class=SMSVerificationSerializer,
    )
    def verify(self, request):
        serializer = SMSVerificationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response({"message": _("Security code is valid.")})
