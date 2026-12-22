Getting Started
===============

This guide will walk you through installing and configuring ``django-phone-verify`` in your Django project.
By the end, you'll have a working phone verification system ready to use.

Prerequisites
-------------

Before you begin, make sure you have:

- **Python 3.11+** installed
- **Django 5.2+** in your project
- **Django REST Framework 3.16+** (if using the API viewsets)
- An account with **Twilio** or **Nexmo/Vonage** (for sending SMS in production)

Installation
------------

You can install ``django-phone-verify`` using ``pip``. The package supports optional extras
for different SMS backends:

.. code-block:: shell

    # Install with Twilio support (recommended for most users)
    pip install "django-phone-verify[twilio]"

    # Or install with Nexmo/Vonage support
    pip install "django-phone-verify[nexmo]"

    # Install with all supported backends
    pip install "django-phone-verify[all]"

    # Core only (if you're writing a custom backend)
    pip install django-phone-verify

.. note::
    We recommend installing with ``[twilio]`` or ``[nexmo]`` extras to ensure all required
    dependencies are installed for your chosen SMS provider.


Configuration
-------------

Follow these steps to configure ``django-phone-verify`` in your Django project:

Step 1: Add to INSTALLED_APPS
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Add ``phone_verify`` to your ``INSTALLED_APPS`` in ``settings.py``, with ``rest_framework`` if you
use the API endpoints:

.. code-block:: python

    # settings.py

    INSTALLED_APPS = [
        ...
        'rest_framework',
        'phone_verify',
        ...
    ]

Step 2: Run Migrations
^^^^^^^^^^^^^^^^^^^^^^

Create the necessary database tables:

.. code-block:: shell

    python manage.py migrate

This creates the ``SMSVerification`` table to store phone numbers, session tokens, and security codes.

Step 3: Add URLs (if using DRF API)
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Include the phone verification URLs in your project's ``urls.py``:

.. code-block:: python

    # urls.py
    from django.urls import path, include

    urlpatterns = [
        # ... your other URLs
        path('api/', include('phone_verify.urls')),
    ]

This provides the ``POST /api/phone/register`` and ``POST /api/phone/verify`` endpoints.

.. note::
    ``phone_verify.urls`` already registers the ``phone`` prefix on its router, so mount it
    at ``api/`` rather than ``api/phone/``. The router uses ``trailing_slash=False``, so the
    endpoints have no trailing slash; requesting ``/api/phone/register/`` returns a ``404``.

.. warning::
    Both endpoints are public, and every ``register`` call can send a paid SMS. The package does
    not limit how often a client calls them, so add rate limiting before you go live, as shown in
    :doc:`security`.

Step 4: Configure PHONE_VERIFICATION Settings
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Add the ``PHONE_VERIFICATION`` configuration to your ``settings.py``.

**For Twilio:**

.. code-block:: python

    # settings.py
    import os

    PHONE_VERIFICATION = {
        'BACKEND': 'phone_verify.backends.twilio.TwilioBackend',
        'OPTIONS': {
            'SID': os.environ.get('TWILIO_ACCOUNT_SID'),      # Your Twilio Account SID
            'SECRET': os.environ.get('TWILIO_AUTH_TOKEN'),    # Your Twilio Auth Token
            'FROM': os.environ.get('TWILIO_PHONE_NUMBER'),    # Your Twilio phone number (e.g., '+15551234567')
        },
        'TOKEN_LENGTH': 6,                                     # Length of security code
        'MIN_TOKEN_LENGTH': 6,                                 # Minimum allowed token length for security
        'MAX_FAILED_ATTEMPTS': 5,                             # Maximum failed verification attempts before locking session
        'MESSAGE': 'Welcome to {app}! Please use security code {security_code} to proceed.',
        'APP_NAME': 'MyApp',                                   # Your app name (used in MESSAGE)
        'SECURITY_CODE_EXPIRATION_SECONDS': 600,                 # 10 minutes (in seconds)
        'VERIFY_SECURITY_CODE_ONLY_ONCE': True,               # Code can only be used once
    }

**For Nexmo/Vonage:**

.. code-block:: python

    # settings.py
    import os

    PHONE_VERIFICATION = {
        'BACKEND': 'phone_verify.backends.nexmo.NexmoBackend',
        'OPTIONS': {
            'KEY': os.environ.get('NEXMO_API_KEY'),           # Your Nexmo API Key
            'SECRET': os.environ.get('NEXMO_API_SECRET'),     # Your Nexmo API Secret
            'FROM': 'MyApp',                                   # Sender ID (alphanumeric or phone number)
        },
        'TOKEN_LENGTH': 6,
        'MIN_TOKEN_LENGTH': 6,                                 # Minimum allowed token length for security
        'MAX_FAILED_ATTEMPTS': 5,                             # Maximum failed verification attempts before locking session
        'MESSAGE': 'Welcome to {app}! Please use security code {security_code} to proceed.',
        'APP_NAME': 'MyApp',
        'SECURITY_CODE_EXPIRATION_SECONDS': 600,
        'VERIFY_SECURITY_CODE_ONLY_ONCE': True,
    }

.. important::
    **Security Best Practice**: Never hardcode credentials in your settings file. Use environment
    variables or a secrets management system. See :doc:`security` for more details.

Step 5: Set Up Environment Variables
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Create a ``.env`` file in your project root (and add it to ``.gitignore``):

.. code-block:: bash

    # .env (for Twilio)
    TWILIO_ACCOUNT_SID=your_account_sid_here
    TWILIO_AUTH_TOKEN=your_auth_token_here
    TWILIO_PHONE_NUMBER=+15551234567

Load environment variables in your ``settings.py``, for example with ``python-dotenv``
(``pip install python-dotenv``):

.. code-block:: python

    # settings.py
    from dotenv import load_dotenv
    load_dotenv()  # Load .env file

Configuration Options Explained
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Here's what each setting does:

- **BACKEND**: The SMS backend class to use (Twilio, Nexmo, or custom)
- **OPTIONS**: Provider-specific credentials and settings

  - Twilio: ``SID``, ``SECRET``, ``FROM``
  - Nexmo: ``KEY``, ``SECRET``, ``FROM``

- **TOKEN_LENGTH**: Number of digits in the security code (recommended: 6)
- **MIN_TOKEN_LENGTH**: Minimum allowed token length for security (default: 6). Prevents setting TOKEN_LENGTH to insecure low values
- **MAX_FAILED_ATTEMPTS**: Maximum failed verification attempts before session lockout (default: 5). Protects against brute force attacks
- **MESSAGE**: SMS message template. Variables: ``{app}`` and ``{security_code}``
- **APP_NAME**: Your application name (used in MESSAGE template)
- **SECURITY_CODE_EXPIRATION_SECONDS**: How long codes are valid (in seconds). Recommended: 300-600 (5-10 minutes)
- **VERIFY_SECURITY_CODE_ONLY_ONCE**: If ``True``, codes can only be used once

For detailed configuration options, see the :doc:`configuration` reference.


Testing Your Setup
------------------

You can quickly test if everything is working using the Django shell:

.. code-block:: python

    python manage.py shell

    >>> from phone_verify.backends.base import BaseBackend
    >>> from phone_verify.services import (
    ...     send_security_code_and_generate_session_token,
    ...     verify_security_code,
    ... )
    >>>
    >>> # Send verification code
    >>> phone = "+12025550123"  # Use your real phone number for testing
    >>> session_token = send_security_code_and_generate_session_token(phone)
    >>> print(f"Session token: {session_token}")
    >>>
    >>> # Check your phone for the SMS, then verify. verify_security_code
    >>> # returns a (verification, status) tuple.
    >>> code = "123456"  # Enter the code you received
    >>> verification, status = verify_security_code(phone, code, session_token)
    >>> status == BaseBackend.SECURITY_CODE_VALID
    True
    >>> status  # SECURITY_CODE_VALID is the integer 0
    0

If ``status`` equals ``BaseBackend.SECURITY_CODE_VALID`` (the integer ``0``),
congratulations! Your setup is working correctly.

.. tip::
    **Developing Without Real SMS**: Set ``BACKEND`` to ``phone_verify.backends.console.ConsoleBackend``
    to print each message to the console instead of sending it, with ``"OPTIONS": {}``.
    For a fixed code in automated tests, see :doc:`customization` for sandbox backends.

Next Steps
----------

Now that you have ``django-phone-verify`` installed and configured, you can:

1. **Integrate into your app** - See :doc:`integration` for examples of integrating phone verification into user registration, login, etc.
2. **Explore advanced use cases** - Check out :doc:`advanced_examples` for 2FA, password reset, and more
3. **Customize the backend** - Write your own SMS backend in :doc:`customization`
4. **Secure your implementation** - Review :doc:`security` for production best practices
5. **Troubleshoot issues** - Visit :doc:`troubleshooting` if you encounter any problems
