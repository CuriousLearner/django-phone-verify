# Third Party Stuff
from django.db import connections, transaction
from django.utils.translation import get_language_from_request
from django.utils.translation import gettext as _
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .serializers import PhoneSerializer, SMSVerificationSerializer
from .services import send_security_code_and_generate_session_token


class VerificationViewSet(viewsets.GenericViewSet):
    @classmethod
    def as_view(cls, actions=None, **initkwargs):
        view = super().as_view(actions, **initkwargs)
        if actions and {"register", "verify"} & set(actions.values()):
            # Keep both routes out of the ATOMIC_REQUESTS transaction. DRF rolls it back when
            # verify raises its ValidationError. That would undo the failed attempt count, so
            # no number of wrong codes would ever lock a record. Register would hold it open
            # for as long as the SMS provider takes to answer. On every database, because a
            # router may pick a different one for each request.
            for alias in connections:
                view = transaction.non_atomic_requests(using=alias)(view)
        return view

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
            serializer.validated_data["phone_number"],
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
