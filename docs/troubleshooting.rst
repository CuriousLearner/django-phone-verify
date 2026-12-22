.. _troubleshooting:

Troubleshooting
===============

This guide covers common issues and their solutions when using ``django-phone-verify``.

Installation Issues
-------------------

Could not import backend: No module named 'twilio' or 'vonage'
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

**Problem:** You get an import error when the backend tries to load. The Nexmo backend uses
the ``vonage`` SDK, which replaced the ``nexmo`` package.

**Solution:** Install the required backend package:

.. code-block:: shell

    # For Twilio
    pip install "django-phone-verify[twilio]"

    # For Nexmo
    pip install "django-phone-verify[nexmo]"

    # For both
    pip install "django-phone-verify[all]"

The core package doesn't include SMS provider libraries by default to keep it lightweight.

Configuration Errors
--------------------

ImproperlyConfigured: Please define PHONE_VERIFICATION in settings
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

**Problem:** Django can't find the ``PHONE_VERIFICATION`` configuration.

**Solution:** Add the configuration dictionary to your ``settings.py``:

.. code-block:: python

    PHONE_VERIFICATION = {
        "BACKEND": "phone_verify.backends.twilio.TwilioBackend",
        "OPTIONS": {
            "SID": "your-sid",
            "SECRET": "your-secret",
            "FROM": "+15551234567",
        },
        "TOKEN_LENGTH": 6,
        "MESSAGE": "Your code is {security_code}",
        "APP_NAME": "MyApp",
        "SECURITY_CODE_EXPIRATION_SECONDS": 600,
        "VERIFY_SECURITY_CODE_ONLY_ONCE": True,
    }

ImproperlyConfigured: Please specify following settings
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

**Problem:** Some required settings keys are missing.

**Solution:** Ensure all required keys are present:

- ``BACKEND``
- ``OPTIONS``
- ``TOKEN_LENGTH``
- ``MESSAGE``
- ``APP_NAME``
- ``SECURITY_CODE_EXPIRATION_SECONDS``
- ``VERIFY_SECURITY_CODE_ONLY_ONCE``

Even if you don't need to customize them, you must include all keys with at least their default values.

SMS Sending Issues
------------------

SMS Not Being Received
^^^^^^^^^^^^^^^^^^^^^^^

**Possible Causes and Solutions:**

1. **Wrong phone number format**

   Ensure phone numbers are in E.164 format (``+<country_code><number>``):

   .. code-block:: python

      # ✅ Correct
      "+14155551234"

      # ❌ Incorrect
      "4155551234"
      "(415) 555-1234"

2. **Twilio/Nexmo credentials are incorrect**

   Verify your credentials in the provider's dashboard. Test with a simple script:

   .. code-block:: python

      from twilio.rest import Client

      client = Client("your_sid", "your_secret")
      message = client.messages.create(
          body="Test",
          from_="+15551234567",
          to="+15559876543"
      )
      print(message.sid)

3. **Phone number not verified (Sandbox mode)**

   If you're using a trial account, you may need to verify recipient numbers in your provider dashboard first.

4. **Rate limiting**

   Check if your SMS provider is rate-limiting your requests. Implement exponential backoff or contact your provider.

5. **Network/Firewall issues**

   Ensure your server can make outbound HTTPS requests to your SMS provider's API.

TwilioRestException or VonageError
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

**Problem:** SMS sending raises an exception from the provider.

**Solution:**

1. Check the exception message for specific error codes
2. Verify account balance/credits
3. Check that your ``FROM`` number is SMS-capable
4. Review provider-specific error documentation:
   - `Twilio Error Codes <https://www.twilio.com/docs/api/errors>`_
   - `Vonage Error Codes <https://developer.vonage.com/api-errors>`_

Verification Issues
-------------------

"Security code is not valid"
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

**Possible Causes:**

1. **Typo in the code** - User entered wrong code
2. **Code expired** - Check ``SECURITY_CODE_EXPIRATION_SECONDS`` setting
3. **Database was cleared** - Security codes were deleted
4. **Different phone number** - Verification and code request used different numbers

**Solution:**

- Implement a "resend code" feature
- Increase expiration time if appropriate
- Log verification attempts to debug

Session token does not match
^^^^^^^^^^^^^^^^^^^^^^^^^^^^

**Problem:** The session token provided doesn't match the one in the database.

The API reports this as ``"Security code is not valid"``. The same error covers a
wrong ``phone_number``, a wrong ``session_token``, and a wrong ``security_code``,
so that a caller cannot tell which of the three was rejected. When calling
``verify_security_code()`` directly, the returned status distinguishes them:
this case is ``BaseBackend.SESSION_TOKEN_INVALID``.

**Causes:**

1. **Session token not stored correctly** on the client side
2. **Multiple registration attempts** - Old token being used with new code
3. **Token corruption** during transmission

**Solution:**

- Ensure client stores the full session token from ``/api/phone/register``
- Use the same token for verification that was returned during registration
- Check for any string truncation or encoding issues

"Security code has expired"
^^^^^^^^^^^^^^^^^^^^^^^^^^^

**Problem:** User took too long to enter the code.

**Solution:**

1. **Increase expiration time:**

   .. code-block:: python

      PHONE_VERIFICATION = {
          ...
          "SECURITY_CODE_EXPIRATION_SECONDS": 900,  # 15 minutes instead of 10
      }

2. **Implement resend functionality** - Let users request a new code

3. **Show countdown timer** in your UI to indicate remaining time

"Security code is already verified"
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

**Problem:** Code was already used and ``VERIFY_SECURITY_CODE_ONLY_ONCE`` is ``True``.

**Causes:**

1. **Double submission** - User clicked verify button twice
2. **Code reuse attempt** - User trying to verify multiple times

**Solution:**

- This is expected behavior for one-time codes
- If you need reusable codes, set ``VERIFY_SECURITY_CODE_ONLY_ONCE`` to ``False``
- Implement proper form/button disabling to prevent double submission

"Too many failed verification attempts. Please request a new code."
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

**Problem:** The verification record hit ``MAX_FAILED_ATTEMPTS`` (default ``5``) and is locked.
Every wrong, expired or already-verified code increments the counter, so a user who mistyped
several times will see this even once they finally type the right code.

**Solution:**

- This is the built-in brute-force protection working as intended. A locked record stays
  locked, so the user has to request a new code, which gets a record of its own
- Surface a "resend code" action as soon as this error appears
- Raise ``MAX_FAILED_ATTEMPTS`` only if you have a concrete usability reason; it is the only
  guard against guessing a single code

Database Issues
---------------

Unique Constraint Violation
^^^^^^^^^^^^^^^^^^^^^^^^^^^^

**Problem:** Error about unique constraint on ``(security_code, phone_number, session_token)``.

**Cause:** The library gives every record a random session token, so this only happens to records
that you create yourself with a token you have used before.

**Solution:** Let the backend create the record:

.. code-block:: python

    from phone_verify.backends import get_sms_backend

    backend = get_sms_backend(phone_number)
    security_code, session_token = backend.create_security_code_and_session_token(phone_number)

Custom Backend Issues
---------------------

Backend Not Found
^^^^^^^^^^^^^^^^^

**Problem:** ``ModuleNotFoundError`` when loading your custom backend.

**Solution:**

1. Ensure the module path in ``BACKEND`` setting is correct
2. Check that your backend class inherits from ``BaseBackend``
3. Verify the Python module is in your ``PYTHONPATH``

Example for a backend in ``myapp/backends/sms.py``:

.. code-block:: python

    PHONE_VERIFICATION = {
        "BACKEND": "myapp.backends.sms.CustomBackend",
        ...
    }

"send_sms() missing required argument"
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

**Problem:** Your custom backend's ``send_sms`` method signature is incorrect.

**Solution:** ``send_sms`` is the only abstract method on ``BaseBackend``. Implement it with
exactly this signature:

.. code-block:: python

    from phone_verify.backends.base import BaseBackend

    class CustomBackend(BaseBackend):
        def __init__(self, **options):
            super().__init__(**options)
            # Restrict what the service swallows when sending fails. Without this,
            # the base default of Exception hides bugs in your own send_sms.
            self.exception_class = MyProviderError

        def send_sms(self, number, message):
            # number is a single phone number string
            # message is the SMS content
            pass

There is no need to define ``send_bulk_sms``. ``BaseBackend`` provides it and it loops over
your ``send_sms``. Only override it if your provider has a native bulk send endpoint.

Integration Issues
------------------

DRF ViewSet Not Found
^^^^^^^^^^^^^^^^^^^^^

**Problem:** 404 errors when accessing ``/api/phone/register`` or ``/api/phone/verify``.

**Solution:** Ensure you've registered the ViewSet in your URLs:

.. code-block:: python

    # urls.py
    from rest_framework.routers import SimpleRouter
    from phone_verify.api import VerificationViewSet

    # SimpleRouter: DefaultRouter also adds format suffix routes such as
    # /phone/register.json, which these actions do not accept
    router = SimpleRouter(trailing_slash=False)
    router.register('phone', VerificationViewSet, basename='phone')

    urlpatterns = [
        path('api/', include(router.urls)),
    ]

Serializer Validation Fails Silently
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

**Problem:** Validation errors not being shown to the user.

**Solution:** Check the result of ``is_valid()`` and return the errors:

.. code-block:: python

    serializer = SMSVerificationSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(serializer.errors, status=400)

Prefer this to ``raise_exception=True`` for this serializer. If your database has
``ATOMIC_REQUESTS`` on, an exception rolls the request back, and the failed attempt count
that locks a code after too many wrong guesses is rolled back with it.

Testing Issues
--------------

Tests Sending Real SMS
^^^^^^^^^^^^^^^^^^^^^^

**Problem:** Your test suite is sending actual SMS messages and consuming credits.

**Solution:** Use a sandbox backend or mock the SMS sending:

**Option 1: Sandbox Backend**

.. code-block:: python

    # test_settings.py
    PHONE_VERIFICATION = {
        "BACKEND": "phone_verify.backends.twilio.TwilioSandboxBackend",
        "OPTIONS": {
            "SANDBOX_TOKEN": "123456",  # Fixed code for tests
            ...
        },
        ...
    }

**Option 2: Mock with pytest**

.. code-block:: python

    from unittest.mock import patch

    @patch('phone_verify.backends.twilio.TwilioBackend.send_sms')
    def test_verification(mock_send_sms):
        # Your test code here
        mock_send_sms.assert_called_once()

**Option 3: Custom Test Backend**

.. code-block:: python

    from phone_verify.backends.base import BaseBackend

    class TestBackend(BaseBackend):
        def send_sms(self, number, message):
            pass  # No-op

``send_bulk_sms`` is inherited and calls this no-op ``send_sms`` per number, so there is
nothing to override.

TransactionManagementError After a Refused Request
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

**Problem:** Your database has ``ATOMIC_REQUESTS`` on, and a test posts a wrong code to ``verify``
or an invalid number to ``register``. The next query of that test fails with "You can't execute
queries until the end of the 'atomic' block".

**Cause:** Both endpoints run outside the request transaction. Django REST Framework rolls back on
an error all the same, and in a ``TestCase`` it finds the transaction around the test. There is no
such transaction in production.

**Solution:** Use ``TransactionTestCase`` for these tests, or
``@pytest.mark.django_db(transaction=True)`` with ``pytest-django``.

Performance Issues
------------------

Slow API Responses
^^^^^^^^^^^^^^^^^^

**Problem:** ``/api/phone/register`` takes too long to respond.

**Causes and Solutions:**

1. **SMS provider latency** - Send the SMS from a task queue, see "Async/Celery Integration" in
   :doc:`advanced_examples`

2. **Database queries** - The lookup by phone number that every ``register`` and ``verify``
   call makes is served by the ``sms_verification_phone_idx`` index, so run ``migrate`` after
   upgrading. The ``created_at`` column used by cleanup has no index. If the
   ``sms_verification`` table is large enough for that to matter, add one in your own
   project's migrations

3. **Network issues** - Check connectivity to your SMS provider

Too Many Database Records
^^^^^^^^^^^^^^^^^^^^^^^^^^

**Problem:** ``sms_verification`` table growing too large.

**Solution:** Run the shipped ``cleanup_phone_verifications`` management command:

.. code-block:: shell

    # Uses RECORD_RETENTION_DAYS (default 30)
    python manage.py cleanup_phone_verifications

    # Preview first
    python manage.py cleanup_phone_verifications --dry-run

    # Trim harder for one run
    python manage.py cleanup_phone_verifications --days 7

Set the default window with ``RECORD_RETENTION_DAYS`` in ``PHONE_VERIFICATION``, and run the
command periodically with a cron job or Celery beat task.

Getting Help
------------

If your issue isn't covered here:

1. **Check GitHub Issues**: `<https://github.com/CuriousLearner/django-phone-verify/issues>`_
2. **Review Recent Changes**: :doc:`changelog`
3. **Enable Debug Logging**:

   .. code-block:: python

      LOGGING = {
          'version': 1,
          'disable_existing_loggers': False,
          'handlers': {
              'console': {
                  'class': 'logging.StreamHandler',
              },
          },
          'loggers': {
              'phone_verify': {
                  'handlers': ['console'],
                  'level': 'DEBUG',
              },
          },
      }

4. **Open a new issue** with:
   - Django version
   - Python version
   - ``django-phone-verify`` version
   - Backend being used
   - Full traceback
   - Minimal reproducible example
