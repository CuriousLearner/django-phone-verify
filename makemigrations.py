#!/usr/bin/env python3

import django
from django.conf import settings
from django.core.management import call_command

from tests.test_settings import DJANGO_SETTINGS

# The command connects to the database, which the test settings leave to the test runner to name.
DJANGO_SETTINGS["DATABASES"]["default"]["NAME"] = ":memory:"

settings.configure(**DJANGO_SETTINGS)
django.setup()
call_command("makemigrations", "phone_verify")
