.. _customization:

Customization Guide
===================

``django-phone-verify`` allows you to plug in your own SMS backend by extending the base backend interface.
This lets you use any third-party service such as AWS SNS, MessageBird, Plivo, etc.

This guide walks you through creating:

1. A custom SMS backend (example: Nexmo)
2. A sandbox version for testing


Creating a Custom SMS Backend
-----------------------------

This example demonstrates how to integrate Nexmo (now Vonage) with its ``vonage`` SDK. The same
pattern applies to any other provider.

Step 1: Create the Backend File
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Create a new Python file in one of your apps, e.g., ``yourapp/sms_backends.py``. Do not name
it after the SDK it imports: a top-level ``vonage.py`` would be imported in place of the
``vonage`` package.

Step 2: Configure Django Settings
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Update your ``settings.py``:

.. code-block:: python

    PHONE_VERIFICATION = {
        'BACKEND': 'yourapp.sms_backends.NexmoBackend',
        'OPTIONS': {
            'KEY': 'Fake Key',
            'SECRET': 'Fake Secret',
            'FROM': '+1234567890',
            'SANDBOX_TOKEN': '123456',
        },
        'TOKEN_LENGTH': 6,
        'MESSAGE': 'Welcome to {app}! Please use security code {security_code} to proceed.',
        'APP_NAME': 'Phone Verify',
        'SECURITY_CODE_EXPIRATION_SECONDS': 600,
        'VERIFY_SECURITY_CODE_ONLY_ONCE': True,
    }

.. note::
   You can use an official client library like ``vonage``, or make raw API calls.

Step 3: Implement the Backend Class
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

.. code-block:: python

    from vonage import Auth, HttpClientOptions, Vonage, VonageError
    from vonage_sms import SmsMessage
    from phone_verify.backends.base import BaseBackend

    class NexmoBackend(BaseBackend):
        def __init__(self, **options):
            super().__init__(**options)
            options = {key.lower(): value for key, value in options.items()}
            self._key = options.get("key")
            self._secret = options.get("secret")
            self._from = options.get("from")
            self.client = Vonage(
                Auth(api_key=self._key, api_secret=self._secret),
                # Without a timeout, a stalled provider holds the web worker
                HttpClientOptions(timeout=self.request_timeout, max_retries=0),
            )
            # Logged and swallowed when sending. VonageError covers a rejected
            # message as well as 4xx and 5xx responses.
            self.exception_class = VonageError

        def send_sms(self, number, message):
            self.client.sms.send(
                SmsMessage(to=number, from_=self._from, text=message)
            )

        def generate_message(self, security_code, context=None):
            """You can optionally override the message formatting by
            defining a `generate_message()` method in your backend.
            This method receives the `security_code` and an optional
            `context` dictionary passed at runtime, giving you more
            flexibility than using a static `MESSAGE` template."""
            username = context.get("username", "User") if context else "User"
            return f"Hi {username}, your OTP is {security_code}."

``send_sms`` is the only abstract method on ``BaseBackend``; it is the one method every
backend must implement.

What ``exception_class`` Is For
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

``send_security_code_and_generate_session_token()`` wraps the send call in
``except backend.exception_class``, logging the failure rather than letting it bubble up to
the caller. Set ``exception_class`` to your provider client's exception type so that only
provider errors are swallowed. ``BaseBackend`` defaults it to ``Exception``, which catches
everything, including bugs in your own code, so it is worth narrowing.

Some providers report a failed send in the body of a successful HTTP response. Nexmo does,
and the ``vonage`` SDK raises for it. If your provider's client does not, raise from
``send_sms`` yourself, or the failure is never logged. Give your client a timeout as well, so
that a stalled provider cannot hold a web worker. The built-in backends use
``BaseBackend.request_timeout``.

Do You Need ``send_bulk_sms``?
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

No. ``BaseBackend.send_bulk_sms()`` is concrete: it loops over the numbers and calls your
``send_sms()`` for each one. Override it only if your provider exposes a native bulk send
endpoint, so that one API call replaces N. An override whose body is just that same loop is
redundant and should be deleted.


Creating a Sandbox SMS Backend
------------------------------

A sandbox backend is useful for testing flows without sending real SMS messages.

Step 1: Implement the Sandbox Backend
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Subclass your production backend and override only two hooks. This is the pattern the
shipped ``TwilioSandboxBackend`` and ``NexmoSandboxBackend`` use.

.. code-block:: python

    class NexmoSandboxBackend(NexmoBackend):
        def __init__(self, **options):
            super().__init__(**options)
            options = {key.lower(): value for key, value in options.items()}
            self._token = options.get("sandbox_token")

        def generate_security_code(self):
            """Always issue the fixed sandbox token instead of a random code."""
            return self._token

        def _should_bypass_code_check(self, security_code):
            """Accept the sandbox token; only the failed-attempt lockout still applies."""
            return security_code == self._token

Because it subclasses ``NexmoBackend``, the sandbox inherits ``send_sms``,
``generate_message`` and ``exception_class`` unchanged. Nothing else needs restating.

.. warning::
   Never enable a sandbox backend in production. For the sandbox token,
   ``validate_security_code()`` checks only the ``MAX_FAILED_ATTEMPTS`` lockout, and only
   when a record matches the phone number and session token. Expiry, one-time use and the
   session token match are all skipped, so the token is accepted for any phone number and
   any session token.

   Even so, prefer ``_should_bypass_code_check()`` over overriding
   ``validate_security_code()`` wholesale to return ``SECURITY_CODE_VALID``. That override
   accepts *any* code, not just the sandbox token, and drops the lockout as well, so the
   sandbox stops exercising the real flow.

Step 2: Configure Django to Use the Sandbox Backend
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

.. code-block:: python

    PHONE_VERIFICATION = {
        'BACKEND': 'yourapp.sms_backends.NexmoSandboxBackend',
        'OPTIONS': {
            'KEY': 'Fake Key',
            'SECRET': 'Fake Secret',
            'FROM': '+1234567890',
            'SANDBOX_TOKEN': '123456',
        },
        'TOKEN_LENGTH': 6,
        'MESSAGE': 'Welcome to {app}! Please use security code {security_code} to proceed.',
        'APP_NAME': 'Phone Verify',
        'SECURITY_CODE_EXPIRATION_SECONDS': 600,
        'VERIFY_SECURITY_CODE_ONLY_ONCE': True,
    }

----

You’re now ready to use your own backend with ``django-phone-verify``.
In production, configure the ``BACKEND`` setting to point to your real backend class.
