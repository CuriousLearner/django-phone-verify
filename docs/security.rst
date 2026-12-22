.. _security:

Security Best Practices
========================

Phone number verification is often used for security-sensitive operations like authentication and account recovery. This guide covers security best practices when using ``django-phone-verify``.

Built-in Brute-Force Protection
-------------------------------

``django-phone-verify`` ships a per-record failed-attempt lockout, enabled by default. You do
not have to build it, but you do need to know its limits.

How It Works
^^^^^^^^^^^^

Every ``SMSVerification`` row carries a ``failed_attempts`` counter:

- Every attempt is counted before the code is compared, by one conditional ``UPDATE`` that
  only matches while the counter is below the limit, so parallel guesses cannot exceed it. A
  wrong, expired or already-verified code keeps its attempt counted
- Once it reaches ``MAX_FAILED_ATTEMPTS`` (default ``5``), ``validate_security_code()``
  short-circuits and returns ``SECURITY_CODE_TOO_MANY_ATTEMPTS`` before even comparing the
  code. The record is dead; the user must request a new one
- A successful verification resets the counter to ``0``
- Sandbox backends are subject to the same check when a matching record exists. For the
  sandbox token they skip everything else, including expiry, one-time use and the session
  token match, so never enable one in production

.. code-block:: python

    PHONE_VERIFICATION = {
        "MAX_FAILED_ATTEMPTS": 5,  # default
        # ... other settings
    }

Raising this weakens the guarantee directly: with a 6-digit code, 5 attempts means roughly a
1 in 200,000 chance per issued code.

What It Does Not Cover
^^^^^^^^^^^^^^^^^^^^^^

The lockout is scoped to a single verification record. It does nothing about:

- Repeated calls to ``register``, each of which adds a row with a counter of its own and sends a
  billable SMS
- An attacker spreading guesses across many phone numbers
- Phone number enumeration

Those need request rate limiting, which is your responsibility. Configure both.

The counter is also a database write inside your request. If your database has
``ATOMIC_REQUESTS`` on and a view of yours raises after a failed check, for example through
``SMSVerificationSerializer(...).is_valid(raise_exception=True)``, the request is rolled back
and the failed attempt is not counted. In your own views, return the serializer's errors
instead of raising them, as the examples in :doc:`advanced_examples` do. The built-in
``verify`` endpoint raises, so its route is exempt from ``ATOMIC_REQUESTS``. The ``register``
route is exempt as well, because it would hold the transaction open while the SMS provider
answers. Both stay exempt when a subclass overrides the method, so wrap the rows your override
writes in ``transaction.atomic()`` if they belong together.

Rate Limiting
-------------

Why Rate Limiting is Critical
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Without rate limiting on your endpoints, attackers can:

1. **Reset the lockout at will** by re-registering to get a fresh record and counter
2. **Abuse SMS sending** to rack up costs or spam users
3. **Enumerate phone numbers** to discover which are registered

Implementing Rate Limiting
^^^^^^^^^^^^^^^^^^^^^^^^^^^

Whichever option you pick, back it with Redis or Memcached, shared by all your server
processes. A per-process cache keeps a separate count in every worker, and Django's database
and file caches neither count atomically nor keep the expiry of a counter.

Each option is a ``CustomVerificationViewSet``. It does nothing until you route it **in place of**
``include('phone_verify.urls')``. If that line stays in your ``urls.py``, requests can still reach
the endpoints without a limit. The same goes for every other viewset in this guide:

.. code-block:: python

    # urls.py
    from django.urls import include, path
    from rest_framework.routers import SimpleRouter
    from yourapp.api import CustomVerificationViewSet

    router = SimpleRouter(trailing_slash=False)
    router.register('phone', CustomVerificationViewSet, basename='phone')

    urlpatterns = [
        # ... your other URLs
        path('api/', include(router.urls)),  # replaces include('phone_verify.urls')
    ]

To test it, call ``register`` more often than the limit allows. The calls over the limit have to
get a ``403`` with option 1, and a ``429`` with options 2 and 3.

**Option 1: Django Ratelimit**

Install the package:

.. code-block:: shell

    pip install django-ratelimit

Apply rate limiting to your endpoints:

.. code-block:: python

    from django.utils.decorators import method_decorator
    from django_ratelimit.decorators import ratelimit
    from phone_verify.api import VerificationViewSet

    # 3 code requests and 10 verification attempts per hour per IP; further requests get a 403.
    # Behind a proxy, set RATELIMIT_IP_META_KEY so that 'ip' is the client's address.
    @method_decorator(ratelimit(key='ip', rate='3/h', method='POST'), name='register')
    @method_decorator(ratelimit(key='ip', rate='10/h', method='POST'), name='verify')
    class CustomVerificationViewSet(VerificationViewSet):
        pass

**Option 2: Django REST Framework Throttling**

.. code-block:: python

    from rest_framework.throttling import UserRateThrottle
    from phone_verify.api import VerificationViewSet

    # UserRateThrottle counts logged-in users by user ID and everyone else by IP.
    # Each throttle needs its own scope, or they all share one counter.
    # Set REST_FRAMEWORK["NUM_PROXIES"] to the number of proxies in front of your app
    # (0 if there are none). By default DRF takes the IP from the X-Forwarded-For
    # header, which the client controls, so each made-up value gets its own allowance.
    class PhoneRegisterThrottle(UserRateThrottle):
        scope = 'phone_register'
        rate = '3/hour'

    class PhoneVerifyThrottle(UserRateThrottle):
        scope = 'phone_verify'
        rate = '10/hour'

    class CustomVerificationViewSet(VerificationViewSet):
        throttle_classes = [PhoneRegisterThrottle]

        def get_throttles(self):
            if self.action == 'verify':
                return [PhoneVerifyThrottle()]
            return super().get_throttles()

DRF's throttles read the request history and write it back in two steps, so requests that
arrive together can exceed the limit. They also count every IPv6 address on its own, while one
client usually has a whole ``/64`` network of them. Option 1 counts such a network as one client.
Use option 1 or 3 where the limit has to hold.

**Option 3: Phone Number-Based Rate Limiting**

.. code-block:: python

    from django.core.cache import cache
    from rest_framework.decorators import action
    from rest_framework.exceptions import Throttled
    from rest_framework.permissions import AllowAny
    from phone_verify.api import VerificationViewSet
    from phone_verify.serializers import PhoneSerializer

    class CustomVerificationViewSet(VerificationViewSet):

        # Redeclaring the action replaces its options, so repeat the library's
        @action(
            detail=False,
            methods=['POST'],
            permission_classes=[AllowAny],
            serializer_class=PhoneSerializer,
        )
        def register(self, request):
            serializer = PhoneSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)

            # Key on the parsed number: "+1 347 837 9634" and "+13478379634" are one phone
            phone_number = serializer.validated_data['phone_number'].as_e164
            key = f"phone_verify:{phone_number}:register"

            # add() starts the one hour window; incr() counts without a read-then-write gap
            cache.add(key, 0, timeout=3600)
            if cache.incr(key) > 3:
                raise Throttled(detail="Too many requests. Try again later.")

            return super().register(request)

This class does not limit ``verify``, nor a client that sends codes to many numbers. Put the two
decorators of option 1 on it as well.

**Recommended Limits:**

- **Code requests**: 3-5 per hour per phone number. A stranger can use up this limit too, but
  without it they can send the owner any number of texts, and you pay for each one
- **Verification attempts**: 5-10 per hour per IP address, on every view that checks a code. With
  a limit per phone number, a stranger can use up the attempts of the number's owner
- **Failed verifications**: already handled by ``MAX_FAILED_ATTEMPTS`` (default ``5``); leave
  it at the default rather than reimplementing it

Security Code Settings
----------------------

Token Length
^^^^^^^^^^^^

Use an appropriate token length based on your threat model:

.. code-block:: python

    PHONE_VERIFICATION = {
        "TOKEN_LENGTH": 6,  # Recommended minimum (1 million combinations)
        ...
    }

**Security Analysis:**

- **4 digits**: 10,000 combinations → Too weak, brute-forceable
- **6 digits**: 1,000,000 combinations → Standard, secure with rate limiting
- **8 digits**: 100,000,000 combinations → Very secure but harder for users

.. warning::
   Tokens of 4 digits or less are **not recommended** for production use.

Expiration Time
^^^^^^^^^^^^^^^

Use short expiration times for security-sensitive operations:

.. code-block:: python

    PHONE_VERIFICATION = {
        # Security-sensitive (login, 2FA, password reset)
        "SECURITY_CODE_EXPIRATION_SECONDS": 300,  # 5 minutes

        # Standard registration flows
        "SECURITY_CODE_EXPIRATION_SECONDS": 600,  # 10 minutes

        # Avoid longer times in production
        ...
    }

**Trade-offs:**

- **Shorter (5-10 min)**: Better security, may frustrate slow users
- **Longer (30-60 min)**: Better UX, higher security risk

One-Time Codes
^^^^^^^^^^^^^^

Always use one-time codes in production:

.. code-block:: python

    PHONE_VERIFICATION = {
        "VERIFY_SECURITY_CODE_ONLY_ONCE": True,  # Recommended for production
        ...
    }

This prevents:

- Code reuse by attackers
- Replay attacks
- Unauthorized verification attempts

Secure Storage
--------------

Credential Management
^^^^^^^^^^^^^^^^^^^^^

**Never hard-code credentials:**

.. code-block:: python

    # ❌ BAD - Credentials in source code
    PHONE_VERIFICATION = {
        "OPTIONS": {
            "SID": "AC1234567890abcdef",
            "SECRET": "my_secret_token",
        },
        ...
    }

**Use environment variables:**

.. code-block:: python

    # ✅ GOOD - Credentials from environment
    import os

    PHONE_VERIFICATION = {
        "OPTIONS": {
            "SID": os.getenv("TWILIO_ACCOUNT_SID"),
            "SECRET": os.getenv("TWILIO_AUTH_TOKEN"),
        },
        ...
    }

**Use a secrets manager (production):**

.. code-block:: python

    # ✅ BETTER - Use AWS Secrets Manager, HashiCorp Vault, etc.
    import boto3
    import json

    def get_secret(secret_name):
        client = boto3.client('secretsmanager')
        response = client.get_secret_value(SecretId=secret_name)
        return json.loads(response['SecretString'])

    twilio_creds = get_secret("production/twilio")

    PHONE_VERIFICATION = {
        "OPTIONS": {
            "SID": twilio_creds["sid"],
            "SECRET": twilio_creds["secret"],
        },
        ...
    }

**Use a Twilio API key instead of the Auth Token:** the Auth Token gives full access to your
Twilio account. A restricted API key only reaches the Twilio resources you choose, such as
messages, and you can revoke it without affecting your other applications. See
:doc:`configuration` for the options.

Database Security
^^^^^^^^^^^^^^^^^

1. **Encrypt sensitive data at rest** with your database's or disk's encryption. Django has none
2. **Limit access** to the ``sms_verification`` table
3. **Store numbers with their country code.** If you set ``PHONENUMBER_DB_FORMAT`` of
   ``django-phonenumber-field``, do not use ``NATIONAL``. The phones ``+61412345678`` and
   ``+94412345678`` are the same text in that format, so a code sent to one is accepted for the
   other
4. **Regularly clean up** old verification records with the shipped management command:

.. code-block:: shell

    # Deletes rows older than RECORD_RETENTION_DAYS (default 30)
    python manage.py cleanup_phone_verifications

    # Check the blast radius before deleting
    python manage.py cleanup_phone_verifications --dry-run

    # Override the window for a single run
    python manage.py cleanup_phone_verifications --days 7

Set the retention window in settings and schedule the command with cron or Celery beat:

.. code-block:: python

    PHONE_VERIFICATION = {
        "RECORD_RETENTION_DAYS": 30,
        # ... other settings
    }

Session Token Security
^^^^^^^^^^^^^^^^^^^^^^^

Session tokens are 32 random bytes from Python's ``secrets`` module. A token is matched as a
plain string against the ``session_token`` column, so treat it as an opaque bearer value:

1. **Don't expose session tokens** in URLs, logs, or client storage that outlives the flow.
   Anyone holding one can attempt the verify step for that phone number
2. **Serve the endpoints over HTTPS only**, since the token travels in both responses and
   requests
3. Tokens do not depend on ``SECRET_KEY``, so rotating it does not invalidate them. Clearing
   them means deleting the rows, which ``cleanup_phone_verifications`` does on your retention
   schedule

Phone Number Privacy
--------------------

Minimize PII Exposure
^^^^^^^^^^^^^^^^^^^^^

1. **Log carefully** - Don't log full phone numbers:

.. code-block:: python

    import logging

    logger = logging.getLogger(__name__)

    # ❌ BAD
    logger.info(f"Verification sent to {phone_number}")

    # ✅ GOOD - Mask phone number
    masked = phone_number[:3] + "****" + phone_number[-2:]
    logger.info(f"Verification sent to {masked}")

Twilio repeats the full number in its error text, so mask it there as well if you log the error.

The ``vonage`` SDK, which the Nexmo backend uses, logs every request at ``DEBUG`` level on its
``vonage`` logger, with the phone number and the message text, security code included. Keep
that logger above ``DEBUG`` in production.

An error tracker can hold the same data. ``sentry-sdk`` records local variables and request bodies
by default, and version 3 also records SQL parameters. An error in a request that sent a code then
reports the phone number, the security code and the session token. Turn all three off, or filter
the reports:

.. code-block:: python

    sentry_sdk.init(
        dsn="...",
        data_collection={
            "stack_frame_variables": False,
            "http_bodies": [],
            "database_query_data": False,
        },
    )

Older releases of version 2 do not start with ``data_collection``. Pass
``include_local_variables=False`` and ``max_request_body_size="never"`` there instead.

2. **Limit database retention** - Delete old verifications
3. **Encrypt phone numbers** if required by regulations (GDPR, CCPA)

User Consent
^^^^^^^^^^^^

Ensure you have user consent before sending SMS:

.. code-block:: python

    class PhoneVerificationForm(forms.Form):
        phone_number = forms.CharField()
        consent = forms.BooleanField(
            required=True,
            label="I consent to receive SMS messages for verification"
        )

Avoiding Information Disclosure
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Don't reveal whether a phone number is registered:

.. code-block:: python

    # ❌ BAD - Reveals if phone is registered
    if User.objects.filter(phone_number=phone_number).exists():
        return Response({"error": "Phone number already registered"}, status=400)

.. code-block:: python

    # ✅ GOOD - Same response either way, but only send SMS if not registered
    import secrets

    from django.contrib.auth import get_user_model
    from rest_framework.decorators import action
    from rest_framework.permissions import AllowAny
    from rest_framework.response import Response
    from phone_verify.api import VerificationViewSet
    from phone_verify.backends import get_sms_backend
    from phone_verify.models import SMSVerification
    from phone_verify.serializers import PhoneSerializer

    class CustomVerificationViewSet(VerificationViewSet):

        # Redeclaring the action replaces its options, so repeat the library's
        @action(
            detail=False,
            methods=['POST'],
            permission_classes=[AllowAny],
            serializer_class=PhoneSerializer,
        )
        def register(self, request):
            serializer = PhoneSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            phone_number = serializer.validated_data['phone_number'].as_e164

            if not get_user_model().objects.filter(phone_number=phone_number).exists():
                return super().register(request)

            # A real verification record, so later requests behave the same, but no SMS.
            # Nobody receives its code, so make it one that nobody can guess
            backend = get_sms_backend(phone_number)
            _, session_token = backend.create_security_code_and_session_token(phone_number)
            SMSVerification.objects.filter(
                phone_number=phone_number, session_token=session_token
            ).update(security_code=secrets.token_hex())
            return Response({"session_token": session_token})

Message Content Security
-------------------------

Avoid Phishing Risks
^^^^^^^^^^^^^^^^^^^^

Use clear, consistent branding in messages:

.. code-block:: python

    PHONE_VERIFICATION = {
        "MESSAGE": "Your Acme Corp verification code is {security_code}. "
                   "Never share this code with anyone, including Acme staff.",
        ...
    }

**Best Practices:**

- Include your app/company name
- Warn users not to share the code
- Don't include links (phishing risk)
- Keep messages concise

Prevent Message Injection
^^^^^^^^^^^^^^^^^^^^^^^^^^

If you put text from a user into a message, strip it first. HTML escaping does not help here: an
SMS app turns ``evil.example/login`` into a link either way.

.. code-block:: python

    import re

    from phone_verify.services import PhoneVerificationService

    def send_custom_verification(phone_number, security_code, username):
        service = PhoneVerificationService(phone_number)

        # ❌ BAD - The user can put a link in a message that comes from you
        context = {"username": username}

        # ✅ GOOD - Keep letters, digits and spaces, and limit the length
        context = {"username": re.sub(r"[^\w ]", "", username)[:20]}

        service.send_verification(phone_number, security_code, context=context)

Testing and Sandbox Mode
-------------------------

Never Test in Production
^^^^^^^^^^^^^^^^^^^^^^^^^

Use sandbox backends for testing:

.. code-block:: python

    # Development settings
    PHONE_VERIFICATION = {
        "BACKEND": "phone_verify.backends.twilio.TwilioSandboxBackend",
        "OPTIONS": {
            "SANDBOX_TOKEN": "123456",
            ...
        },
        ...
    }

Separate Test Phone Numbers
^^^^^^^^^^^^^^^^^^^^^^^^^^^^

If you must test with real SMS:

1. Use dedicated test phone numbers
2. Never use real user numbers
3. Document all test numbers
4. Monitor costs closely

Monitoring and Alerting
------------------------

Monitor for Abuse
^^^^^^^^^^^^^^^^^

Set up alerts for:

1. **High SMS volume** - Unusual number of verification requests
2. **Failed verifications** - Many failed attempts (potential attack)
3. **Expensive operations** - SMS to international numbers
4. **API errors** - Twilio/Nexmo failures

.. code-block:: python

    # Example: Log suspicious activity
    import logging

    from django.core.cache import cache
    from rest_framework.decorators import action
    from rest_framework.exceptions import ValidationError
    from rest_framework.permissions import AllowAny
    from phone_verify.api import VerificationViewSet
    from phone_verify.serializers import PhoneSerializer, SMSVerificationSerializer

    logger = logging.getLogger(__name__)

    class CustomVerificationViewSet(VerificationViewSet):

        # Redeclaring the action replaces its options, so repeat the library's
        @action(
            detail=False,
            methods=['POST'],
            permission_classes=[AllowAny],
            serializer_class=SMSVerificationSerializer,
        )
        def verify(self, request):
            serializer = PhoneSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            phone = serializer.validated_data['phone_number'].as_e164

            # Check for repeated failures
            key = f"failed_verifications:{phone}"
            failures = cache.get(key, 0)

            try:
                response = super().verify(request)
                cache.delete(key)  # Reset on success
                return response
            except ValidationError:
                failures += 1
                cache.set(key, failures, timeout=3600)

                if failures >= 5:
                    logger.warning(
                        f"Suspicious activity: {failures} failed verifications for {phone[:3]}****"
                    )

                raise

Audit Logging
^^^^^^^^^^^^^

Log security-relevant events:

.. code-block:: python

    import logging

    logger = logging.getLogger('phone_verify.audit')

    def audit_log(event, phone_number, metadata=None):
        masked_phone = phone_number[:3] + "****" + phone_number[-2:]
        logger.info(f"{event} | phone={masked_phone} | metadata={metadata}")

    # Usage
    audit_log("code_sent", phone_number, {"ip": request.META['REMOTE_ADDR']})
    audit_log("verification_success", phone_number)
    audit_log("verification_failed", phone_number, {"reason": "expired"})

Cost Management
---------------

SMS costs can add up quickly. Implement safeguards:

Spending Limits
^^^^^^^^^^^^^^^

1. Set **spending limits** in your Twilio/Nexmo account
2. Monitor daily/monthly costs
3. Alert when approaching limits

Prevent SMS Spam
^^^^^^^^^^^^^^^^

.. code-block:: python

    from django.core.cache import cache

    def check_global_rate_limit():
        """Prevent application-wide SMS abuse"""
        key = "global_sms_count"

        # Max 1000 SMS per hour across the application
        cache.add(key, 0, timeout=3600)
        if cache.incr(key) > 1000:
            raise Exception("Global SMS limit reached. Possible abuse.")

International Numbers
^^^^^^^^^^^^^^^^^^^^^

International SMS can be expensive. Consider:

.. code-block:: python

    import phonenumbers
    from rest_framework.decorators import action
    from rest_framework.permissions import AllowAny
    from rest_framework.response import Response
    from phone_verify.api import VerificationViewSet
    from phone_verify.serializers import PhoneSerializer

    def is_allowed_country(phone_number):
        """Only allow specific countries"""
        try:
            parsed = phonenumbers.parse(phone_number, None)
            country = phonenumbers.region_code_for_number(parsed)
            # Allow only US and Canada
            return country in ['US', 'CA']
        except:
            return False

    class CustomVerificationViewSet(VerificationViewSet):

        # Redeclaring the action replaces its options, so repeat the library's
        @action(
            detail=False,
            methods=['POST'],
            permission_classes=[AllowAny],
            serializer_class=PhoneSerializer,
        )
        def register(self, request):
            phone = request.data.get('phone_number')

            if not is_allowed_country(phone):
                return Response(
                    {"error": "Phone number country not supported"},
                    status=400
                )

            return super().register(request)

Compliance
----------

GDPR / CCPA
^^^^^^^^^^^

If you operate in the EU or California:

1. **Get explicit consent** before sending SMS
2. **Allow users to delete** their phone verification data
3. **Provide data export** functionality
4. **Document data retention** policies

.. code-block:: python

    # Example: GDPR data deletion
    from phone_verify.models import SMSVerification

    def delete_user_phone_data(phone_number):
        """Delete all verification data for a phone number"""
        SMSVerification.objects.filter(phone_number=phone_number).delete()

TCPA (US)
^^^^^^^^^

The Telephone Consumer Protection Act regulates automated messages:

1. Obtain **prior express consent**
2. Provide **opt-out mechanism**
3. **Identify your business** in messages
4. Only send to numbers that opted in

Do Not Call Registries
^^^^^^^^^^^^^^^^^^^^^^^

Check numbers against do-not-call registries if legally required in your jurisdiction.

Security Checklist
------------------

Use this checklist before going to production:

.. code-block:: text

    ☐ Rate limiting implemented (per IP and per phone number)
    ☐ MAX_FAILED_ATTEMPTS left at 5, or lowered (never disabled)
    ☐ Sandbox backends use SandboxMixin and do not override validate_security_code
    ☐ TOKEN_LENGTH >= 6
    ☐ SECURITY_CODE_EXPIRATION_SECONDS <= 600 (10 minutes)
    ☐ VERIFY_SECURITY_CODE_ONLY_ONCE = True
    ☐ Credentials stored in environment variables or secrets manager
    ☐ Django SECRET_KEY is strong and secret
    ☐ Session tokens kept out of URLs and logs
    ☐ Sandbox backend used in development/test
    ☐ Production backend used in production
    ☐ Phone numbers masked in logs
    ☐ cleanup_phone_verifications scheduled, RECORD_RETENTION_DAYS set
    ☐ Monitoring and alerting set up
    ☐ Spending limits configured with SMS provider
    ☐ User consent obtained before sending SMS
    ☐ Messages include clear branding
    ☐ HTTPS enforced for all API endpoints
    ☐ CSRF protection enabled
    ☐ Audit logging implemented
    ☐ Security testing performed

Reporting Security Issues
--------------------------

If you discover a security vulnerability in ``django-phone-verify``:

1. **Do not** open a public GitHub issue
2. Email the maintainer. The address is in the `security policy
   <https://github.com/CuriousLearner/django-phone-verify/security/policy>`_
3. Include:
   - Description of the vulnerability
   - Steps to reproduce
   - Potential impact
   - Suggested fix (if available)

The maintainer will work with you to address the issue and coordinate disclosure.

Further Reading
---------------

- `OWASP Mobile Security Guide <https://owasp.org/www-project-mobile-security-testing-guide/>`_
- `Twilio Security Best Practices <https://www.twilio.com/docs/usage/security>`_
- `Django Security Documentation <https://docs.djangoproject.com/en/stable/topics/security/>`_
- :doc:`configuration` - Secure configuration options
- :doc:`troubleshooting` - Common security-related issues
