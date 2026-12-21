# -*- coding: utf-8 -*-

# Third party
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.utils.module_loading import import_string


def get_sms_backend(phone_number):
    if settings.PHONE_VERIFICATION.get("BACKEND", None):
        backend_import_path = settings.PHONE_VERIFICATION["BACKEND"]
    else:
        raise ImproperlyConfigured(
            "Please specify BACKEND in PHONE_VERIFICATION within your settings"
        )

    try:
        backend_cls = import_string(backend_import_path)
    except ImportError as e:
        # The cause tells a provider SDK that is not installed apart from a wrong path.
        raise RuntimeError(f"Could not import backend {backend_import_path!r}: {e}") from e

    return backend_cls(**settings.PHONE_VERIFICATION["OPTIONS"])
