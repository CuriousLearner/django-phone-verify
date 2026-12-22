django-phone-verify
===================

.. image:: https://github.com/CuriousLearner/django-phone-verify/actions/workflows/main.yml/badge.svg?branch=master
    :target: https://github.com/CuriousLearner/django-phone-verify/actions/workflows/main.yml

.. image:: https://img.shields.io/pypi/l/django-phone-verify
    :target: https://pypi.python.org/pypi/django-phone-verify/
    :alt: License

.. image:: https://static.pepy.tech/badge/django-phone-verify?period=total&units=international_system&left_color=black&right_color=darkgreen&left_text=Downloads
    :target: https://pepy.tech/project/django-phone-verify

.. image:: https://img.shields.io/badge/Made%20with-Python-1f425f.svg
    :target: https://www.python.org/

.. image:: https://img.shields.io/badge/Maintained%3F-yes-green.svg
    :target: https://GitHub.com/CuriousLearner/django-phone-verify/graphs/commit-activity

.. image:: https://img.shields.io/pypi/v/django-phone-verify
    :target: https://pypi.python.org/pypi/django-phone-verify/

.. image:: https://img.shields.io/badge/PRs-welcome-brightgreen.svg?style=flat-square
    :target: http://makeapullrequest.com


A Django app to support **phone number verification** using a security code sent via SMS.

``django-phone-verify`` provides a simple, secure way to verify phone numbers for user authentication, 2FA, account recovery, and more. It works seamlessly with Django and Django REST Framework, supports multiple SMS providers (Twilio, Nexmo/Vonage), and is fully extensible with custom backends.

📖 **Full Documentation:** `https://django-phone-verify.readthedocs.io/ <https://django-phone-verify.readthedocs.io/>`_

What It Does
------------

``django-phone-verify`` handles the complete phone verification flow:

1. **Send Verification Code** - User requests verification, receives SMS with security code
2. **Verify Code** - User submits code, system validates and confirms phone number
3. **Session Management** - A session token ties the verify step to the device that registered
4. **Multiple Use Cases** - Registration, 2FA, password reset, marketing opt-in, and more

Key Features
------------

**Security & Flexibility**

- 🔐 **Secure verification flow** - Per-device session tokens, configurable code expiration, brute-force lockout, one-time use options
- 🔧 **Highly customizable** - Token length, expiration time, message templates, custom backends
- 🔒 **Production guidance** - Rate limiting recipes, security best practices, GDPR/CCPA compliance

**Easy Integration**

- 🚀 **Django REST Framework** - Pre-built viewsets and serializers for instant API setup
- 🔌 **Pluggable backends** - Use Twilio, Nexmo/Vonage, or write your own (AWS SNS, MessageBird, etc.)
- ✅ **Non-intrusive** - Works with any ``AUTH_USER_MODEL``, no database changes required to your user model
- 🧪 **Sandbox mode** - Test flows without sending real SMS messages

**Multiple Use Cases**

- 👤 User registration phone verification
- 🔑 Two-factor authentication (2FA)
- 🔄 Account recovery / password reset
- 📧 Marketing opt-in verification
- 📱 Phone number update flows

Installation
------------

Install the package with all supported backends:

.. code-block:: shell

    pip install "django-phone-verify[all]"

Or install with just the backend you need:

.. code-block:: shell

    pip install "django-phone-verify[twilio]"
    pip install "django-phone-verify[nexmo]"

Configuration
-------------

1. Add ``rest_framework`` and ``phone_verify`` to ``INSTALLED_APPS``:

.. code-block:: python

    INSTALLED_APPS = [
        ...
        "rest_framework",
        "phone_verify",
        ...
    ]

2. Run migrations:

.. code-block:: shell

    python manage.py migrate

3. Include the API URLs in your project's ``urls.py``:

.. code-block:: python

    from django.urls import path, include

    urlpatterns = [
        # ... your other URLs
        path("api/", include("phone_verify.urls")),
    ]

The router registers the ``phone`` prefix itself, so mounting at ``api/`` gives
``POST /api/phone/register`` and ``POST /api/phone/verify``. The router is built with
``trailing_slash=False``, so these URLs have no trailing slash.

Both endpoints are public, and every ``register`` call can send a paid SMS. The package does not
limit how often a client calls them, so add `rate limiting
<https://django-phone-verify.readthedocs.io/en/stable/security.html#rate-limiting>`_ before you go
live.

4. Configure ``PHONE_VERIFICATION`` settings in your ``settings.py``:

**For Twilio:**

.. code-block:: python

    PHONE_VERIFICATION = {
        "BACKEND": "phone_verify.backends.twilio.TwilioBackend",
        "OPTIONS": {
            "SID": "your-twilio-account-sid",
            "SECRET": "your-twilio-auth-token",
            "FROM": "+15551234567",  # Your Twilio phone number
        },
        "TOKEN_LENGTH": 6,
        "MESSAGE": "Welcome to {app}! Please use security code {security_code} to proceed.",
        "APP_NAME": "Phone Verify",
        "SECURITY_CODE_EXPIRATION_SECONDS": 600,  # in seconds
        "VERIFY_SECURITY_CODE_ONLY_ONCE": True,
    }

**For Nexmo (Vonage):**

.. code-block:: python

    PHONE_VERIFICATION = {
        "BACKEND": "phone_verify.backends.nexmo.NexmoBackend",
        "OPTIONS": {
            "KEY": "your-nexmo-api-key",
            "SECRET": "your-nexmo-api-secret",
            "FROM": "YourApp",  # Sender ID
        },
        "TOKEN_LENGTH": 6,
        "MESSAGE": "Welcome to {app}! Please use security code {security_code} to proceed.",
        "APP_NAME": "Phone Verify",
        "SECURITY_CODE_EXPIRATION_SECONDS": 600,
        "VERIFY_SECURITY_CODE_ONLY_ONCE": True,
    }

Quick Start
-----------

**Step 1: Send verification code**

.. code-block:: bash

    curl -X POST http://localhost:8000/api/phone/register \
      -H "Content-Type: application/json" \
      -d '{"phone_number": "+12025550123"}'

    # Response:
    # {
    #   "session_token": "kR3vXq0pZ8fLw2nYc..."
    # }

**Step 2: Verify the code**

.. code-block:: bash

    curl -X POST http://localhost:8000/api/phone/verify \
      -H "Content-Type: application/json" \
      -d '{
        "phone_number": "+12025550123",
        "security_code": "123456",
        "session_token": "kR3vXq0pZ8fLw2nYc..."
      }'

    # Response:
    # {
    #   "message": "Security code is valid."
    # }

This tells the client, not your own views, that the number is verified. To create an account or log
someone in, check the code in the request that does it, with ``verify_security_code()`` as shown
below. The `integration guide
<https://django-phone-verify.readthedocs.io/en/stable/integration.html>`_ has complete examples.

**Using in Python/Django code:**

.. code-block:: python

    from phone_verify.backends.base import BaseBackend
    from phone_verify.services import (
        send_security_code_and_generate_session_token,
        verify_security_code,
    )

    # Send verification code via SMS
    session_token = send_security_code_and_generate_session_token(
        phone_number="+12025550123"
    )
    # User receives SMS: "Welcome to Phone Verify! Please use security code 847291 to proceed."

    # Verify the code user entered. Returns a (verification, status) tuple
    # where status is one of the BaseBackend status constants.
    verification, status = verify_security_code(
        phone_number="+12025550123",
        security_code="847291",
        session_token=session_token,
    )
    if status == BaseBackend.SECURITY_CODE_VALID:
        print("✓ Phone number verified successfully!")
    else:
        print(f"✗ Verification failed with status {status}")

Documentation
-------------

Full documentation is available at `https://django-phone-verify.readthedocs.io/ <https://django-phone-verify.readthedocs.io/>`_

**Quick Links:**

- 📘 `Getting Started Guide <https://django-phone-verify.readthedocs.io/en/stable/getting_started.html>`_
- ⚙️ `Configuration Reference <https://django-phone-verify.readthedocs.io/en/stable/configuration.html>`_
- 🔌 `Integration Examples <https://django-phone-verify.readthedocs.io/en/stable/integration.html>`_
- 🚀 `Advanced Examples <https://django-phone-verify.readthedocs.io/en/stable/advanced_examples.html>`_ (2FA, password reset, marketing opt-in)
- 🔧 `Custom Backend Guide <https://django-phone-verify.readthedocs.io/en/stable/customization.html>`_
- 🔒 `Security Best Practices <https://django-phone-verify.readthedocs.io/en/stable/security.html>`_
- 📖 `API Reference <https://django-phone-verify.readthedocs.io/en/stable/api_reference.html>`_
- 🐛 `Troubleshooting Guide <https://django-phone-verify.readthedocs.io/en/stable/troubleshooting.html>`_

Compatibility
-------------

- Python 3.11+ (Python 3.10 and below are EOL)
- Django 5.2+
- Django REST Framework 3.16+

Contributing
------------

Found a bug? Want to suggest an improvement or submit a patch?

We welcome contributions! Here's how you can help:

1. 🐛 **Report bugs** via `GitHub Issues <https://github.com/CuriousLearner/django-phone-verify/issues>`_
2. 💡 **Suggest features** or improvements
3. 🔧 **Submit pull requests** - please check the `contributing guide <https://github.com/CuriousLearner/django-phone-verify/blob/master/docs/contributing.rst>`_ first
4. 📖 **Improve documentation**

Before submitting a PR:

- Write tests for new features
- Ensure all tests pass: ``pytest``
- Follow the existing code style
- Update documentation if needed

License
-------

This project is licensed under the **GPLv3** license.

Changelog
---------

See the full changelog here:
📄 `CHANGELOG.rst <https://github.com/CuriousLearner/django-phone-verify/blob/master/CHANGELOG.rst>`_
