# Third party
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.utils.module_loading import import_string
from phonenumber_field.phonenumber import PhoneNumber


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


def to_e164(number):
    """
    Returns a `PhoneNumber` object as the E.164 text that providers expect.

    str() follows PHONENUMBER_DEFAULT_FORMAT, which can drop the country code. A number that
    does not parse has no E.164 form, so it is returned as the text it came from.
    """
    if not isinstance(number, PhoneNumber):
        return number
    return number.as_e164 if number.is_valid() else str(number)
