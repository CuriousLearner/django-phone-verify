# -*- coding: utf-8 -*-

from datetime import timedelta

import pytest
from django.contrib import admin
from django.contrib.admin.exceptions import DisallowedModelAdminLookup
from django.contrib.admin.sites import AdminSite
from freezegun import freeze_time

from phone_verify.admin import SMSVerificationAdmin
from phone_verify.models import SMSVerification

from . import factories as f

pytestmark = pytest.mark.django_db

SECURITY_CODE = "123456"
PHONE_NUMBER = "+13478379634"
SESSION_TOKEN = "phone-auth-session-token"


def test_sms_verification_is_registered_in_admin():
    model_admin = admin.site._registry[SMSVerification]

    assert isinstance(model_admin, SMSVerificationAdmin)
    for field in ("id", "phone_number", "is_verified", "is_valid"):
        assert field in model_admin.list_display


def test_admin_shows_no_code_or_token_and_nothing_editable(rf, admin_user):
    """The code and session token are all the verify endpoint asks for."""
    verification = f.create_verification(
        security_code=SECURITY_CODE,
        phone_number=PHONE_NUMBER,
        session_token=SESSION_TOKEN,
    )
    model_admin = admin.site._registry[SMSVerification]
    request = rf.get("/")
    request.user = admin_user

    shown = {*model_admin.get_list_display(request), *model_admin.get_fields(request, verification)}
    assert not shown & {"security_code", "session_token"}
    assert SECURITY_CODE not in str(verification)
    # A field that is neither read-only nor excluded would be an editable form input.
    assert model_admin.get_form(request, verification).base_fields == {}


@pytest.mark.parametrize("lookup", ["security_code", "security_code__startswith", "session_token__regex"])
def test_admin_list_cannot_be_filtered_on_the_code_or_token(rf, admin_user, lookup):
    """The list page filters on any field named in the query string, shown or not.

    A row that stays listed for ?security_code__startswith=1 gives the hidden code away.
    """
    f.create_verification(
        security_code=SECURITY_CODE,
        phone_number=PHONE_NUMBER,
        session_token=SESSION_TOKEN,
    )
    model_admin = admin.site._registry[SMSVerification]
    request = rf.get("/", {lookup: "1"})
    request.user = admin_user

    with pytest.raises(DisallowedModelAdminLookup):
        model_admin.changelist_view(request)


def test_admin_list_keeps_its_filters_and_offers_no_add_page(rf, admin_user):
    model_admin = admin.site._registry[SMSVerification]
    request = rf.get("/")
    request.user = admin_user

    assert model_admin.lookup_allowed("is_verified__exact", "0", request)
    # A blank record is all the add page could save, and it has no created_at to render.
    assert not model_admin.has_add_permission(request)


def test_is_valid_tracks_security_code_expiry():
    """`is_valid` is the inverse of the model's expiry check."""
    verification = f.create_verification(
        security_code=SECURITY_CODE,
        phone_number=PHONE_NUMBER,
        session_token=SESSION_TOKEN,
    )
    model_admin = SMSVerificationAdmin(SMSVerification, AdminSite())

    # Test settings expire security codes after 1 second.
    with freeze_time(verification.created_at):
        assert model_admin.is_valid(verification) is True

    with freeze_time(verification.created_at + timedelta(seconds=2)):
        assert model_admin.is_valid(verification) is False
