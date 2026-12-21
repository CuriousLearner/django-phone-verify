# -*- coding: utf-8 -*-
from __future__ import absolute_import, unicode_literals

# Third Party Stuff
from django.contrib import admin

from .models import SMSVerification


@admin.register(SMSVerification)
class SMSVerificationAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "phone_number",
        "is_verified",
        "is_valid",
        "failed_attempts",
        "created_at",
    )
    search_fields = ("phone_number",)
    ordering = ("phone_number",)
    list_filter = ("is_verified", "created_at")
    # The security code and session token are left out on purpose. Together they are all
    # the verify endpoint asks for, so showing them would let any staff user with view
    # permission complete a verification for someone else's number.
    fields = readonly_fields = (
        "phone_number",
        "is_verified",
        "is_valid",
        "failed_attempts",
        "created_at",
        "modified_at",
    )

    def has_add_permission(self, request):
        # Records are only ever written by the register endpoint.
        return False

    def lookup_allowed(self, lookup, value, request):
        # The list page filters on any model field named in the query string, shown or not.
        # ?security_code__startswith=1 would read a hidden value back one character at a time.
        return not lookup.startswith(("security_code", "session_token")) and super().lookup_allowed(
            lookup, value, request
        )

    @admin.display(description="Is Valid", boolean=True)
    def is_valid(self, obj):
        """Display whether the security code is still valid (not expired)."""
        return not obj.is_expired
