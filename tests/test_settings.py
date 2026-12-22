DJANGO_SETTINGS = {
    "SECRET_KEY": "test-only-secret-key-that-is-at-least-32-bytes",
    "DATABASES": {
        "default": {"ENGINE": "django.db.backends.sqlite3"},
        # Only used by the tests that route SMSVerification away from the default database.
        "other": {"ENGINE": "django.db.backends.sqlite3"},
    },
    "ROOT_URLCONF": "phone_verify.urls",
    "INSTALLED_APPS": [
        "django.contrib.admin",
        "django.contrib.auth",
        "django.contrib.contenttypes",
        "phone_verify",
    ],
    # PHONE VERIFICATION
    "PHONE_VERIFICATION": {
        "BACKEND": "phone_verify.backends.twilio.TwilioBackend",
        "OPTIONS": {
            "SID": "fake",
            "SECRET": "fake",
            "FROM": "+14755292729",
            "SANDBOX_TOKEN": "123456",
        },
        "TOKEN_LENGTH": 6,
        "MESSAGE": "Welcome to {app}! Please use security code {security_code} to proceed.",
        "APP_NAME": "Phone Verify",
        "SECURITY_CODE_EXPIRATION_SECONDS": 1,
        "VERIFY_SECURITY_CODE_ONLY_ONCE": False,
    },
}
