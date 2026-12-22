.. _advanced_examples:

Advanced Examples
=================

This guide provides real-world examples and use cases for ``django-phone-verify`` beyond basic registration.

.. warning::

   When a flow acts on an existing account (login, password reset, phone number change), verify
   the code against the number and the session token that your server holds, as the examples
   below do. Never read either from the request. Anyone can get a valid code and session token
   for their own phone. All codes also share one table, so a session token from the request can
   belong to a code that was sent for something else.

   The examples leave out rate limiting. Every call that sends a code can cost you an SMS and
   allows new guesses, so limit those views before you go live, as shown in :doc:`security`.

   The examples look accounts up by phone number in E.164 form (``+13478379634``), so they
   expect your user model to store numbers that way, as ``PhoneNumberField`` from
   ``django-phonenumber-field`` does.

   They also return the errors of ``SMSVerificationSerializer`` instead of raising them with
   ``raise_exception=True``. If your database has ``ATOMIC_REQUESTS`` on, an exception rolls
   back everything the request wrote, including the failed attempt count that locks a code
   after too many wrong guesses.

Two-Factor Authentication (2FA)
--------------------------------

Use phone verification as a second authentication factor for login.

Backend Implementation
^^^^^^^^^^^^^^^^^^^^^^

.. code-block:: python

    # myapp/views.py
    from django.contrib.auth import authenticate, get_user_model
    from rest_framework import status, viewsets
    from rest_framework.authtoken.models import Token
    from rest_framework.decorators import action
    from rest_framework.permissions import AllowAny
    from rest_framework.response import Response
    from phone_verify.serializers import SMSVerificationSerializer
    from phone_verify.services import send_security_code_and_generate_session_token

    User = get_user_model()

    class TwoFactorViewSet(viewsets.ViewSet):
        permission_classes = [AllowAny]

        @action(detail=False, methods=['POST'])
        def login_step1(self, request):
            """Step 1: Verify username/password"""
            username = request.data.get('username')
            password = request.data.get('password')

            user = authenticate(username=username, password=password)

            if user is None:
                return Response(
                    {"error": "Invalid credentials"},
                    status=status.HTTP_401_UNAUTHORIZED
                )

            if not hasattr(user, 'phone_number') or not user.phone_number:
                return Response(
                    {"error": "Phone number not configured for this account"},
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Send verification code
            session_token = send_security_code_and_generate_session_token(user.phone_number)

            # Stays on the server, so that only the code sent for this login completes it
            request.session['pending_2fa'] = {
                'user_id': user.id,
                'session_token': session_token
            }

            return Response({"message": "Verification code sent"})

        @action(detail=False, methods=['POST'])
        def login_step2(self, request):
            """Step 2: Verify phone code and complete login"""
            # Get user from session
            pending = request.session.get('pending_2fa', {})
            user = User.objects.filter(id=pending.get('user_id')).first()
            if user is None:
                return Response(
                    {"error": "Invalid session"},
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Verify the code against the account's own number and the token from
            # step 1, never against values sent in the request
            serializer = SMSVerificationSerializer(data={
                'phone_number': user.phone_number,
                'security_code': request.data.get('security_code'),
                'session_token': pending['session_token'],
            })
            if not serializer.is_valid():
                return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

            # Clean up session
            del request.session['pending_2fa']

            # Create auth token
            token, _ = Token.objects.get_or_create(user=user)

            return Response({
                "token": token.key,
                "user_id": user.id,
                "username": user.username
            })

Frontend Flow
^^^^^^^^^^^^^

.. code-block:: javascript

    // Step 1: Username/Password
    async function loginStep1(username, password) {
        const response = await fetch('/api/auth/login_step1', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({username, password})
        });

        return response.ok;
    }

    // Step 2: Phone Verification
    async function loginStep2(securityCode) {
        const response = await fetch('/api/auth/login_step2', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({security_code: securityCode})
        });

        const data = await response.json();

        if (response.ok) {
            // Store auth token
            localStorage.setItem('auth_token', data.token);
            return true;
        }
        return false;
    }

Account Recovery / Password Reset
----------------------------------

Verify phone number before allowing password reset.

.. warning::

   With this example, whoever holds the phone can take over the account. Thieves get numbers moved
   to their own SIM card, and carriers give old numbers to new customers. It also undoes the
   two-factor login above, because the phone alone is then enough to log in. Where that matters,
   ask for a second proof, such as a link sent by email.

Implementation
^^^^^^^^^^^^^^

.. code-block:: python

    # myapp/views.py
    from django.contrib.auth import get_user_model
    from django.contrib.auth.password_validation import validate_password
    from rest_framework import serializers, viewsets
    from rest_framework.decorators import action
    from rest_framework.permissions import AllowAny
    from rest_framework.response import Response
    from phone_verify.backends import get_sms_backend
    from phone_verify.serializers import PhoneSerializer, SMSVerificationSerializer
    from phone_verify.services import send_security_code_and_generate_session_token

    User = get_user_model()

    class NewPasswordSerializer(serializers.Serializer):
        # Runs your AUTH_PASSWORD_VALIDATORS
        new_password = serializers.CharField(
            trim_whitespace=False, validators=[validate_password]
        )

    class PasswordResetViewSet(viewsets.ViewSet):
        permission_classes = [AllowAny]

        @action(detail=False, methods=['POST'])
        def request_reset(self, request):
            """Step 1: Request password reset via phone"""
            serializer = PhoneSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            phone_number = serializer.validated_data['phone_number'].as_e164

            # Don't reveal whether the number is registered. An unknown number gets the
            # same response and a real verification record, but no SMS
            if User.objects.filter(phone_number=phone_number).exists():
                session_token = send_security_code_and_generate_session_token(phone_number)
            else:
                backend = get_sms_backend(phone_number)
                _, session_token = backend.create_security_code_and_session_token(phone_number)

            # Stays on the server, so that only the code sent for this reset completes it
            request.session['password_reset'] = {
                'phone_number': phone_number,
                'session_token': session_token
            }

            return Response({
                "message": "If this phone number is registered, a code was sent"
            })

        @action(detail=False, methods=['POST'])
        def verify_and_reset(self, request):
            """Step 2: Verify code and set new password"""
            # Checked first, so a weak password does not use up the code
            password_serializer = NewPasswordSerializer(data=request.data)
            if not password_serializer.is_valid():
                return Response(password_serializer.errors, status=400)

            # Verify the code against the number and the token from step 1, never
            # against values sent in this request
            pending = request.session.get('password_reset', {})
            serializer = SMSVerificationSerializer(data={
                'phone_number': pending.get('phone_number'),
                'security_code': request.data.get('security_code'),
                'session_token': pending.get('session_token'),
            })
            if not serializer.is_valid():
                return Response(serializer.errors, status=400)

            del request.session['password_reset']
            user = User.objects.filter(phone_number=pending['phone_number']).first()
            # Like Django's own reset, set no password on an account that never had one
            if user is None or not user.has_usable_password():
                return Response({"error": "Security code is not valid"}, status=400)

            user.set_password(password_serializer.validated_data['new_password'])
            user.save()
            # This ends the user's sessions, but not API tokens like those of the two-factor
            # example. If you issue any, add: Token.objects.filter(user=user).delete()

            return Response({"message": "Password reset successful"})

Sending the SMS inside the request still makes the response slower for a registered number.
If that difference matters to you, send it from a task queue, as shown under
`Async/Celery Integration`_.

Marketing Opt-In / SMS Campaigns
---------------------------------

Verify phone numbers before adding to marketing lists.

Implementation
^^^^^^^^^^^^^^

.. code-block:: python

    # myapp/models.py
    from django.db import models

    class MarketingSubscriber(models.Model):
        phone_number = models.CharField(max_length=20, unique=True)
        opted_in_at = models.DateTimeField(auto_now_add=True)
        preferences = models.JSONField(default=dict)

        def __str__(self):
            return self.phone_number

.. code-block:: python

    # myapp/views.py
    from rest_framework import viewsets
    from rest_framework.decorators import action
    from rest_framework.permissions import AllowAny
    from rest_framework.response import Response
    from phone_verify.serializers import PhoneSerializer, SMSVerificationSerializer
    from phone_verify.services import send_security_code_and_generate_session_token
    from .models import MarketingSubscriber

    class MarketingOptInViewSet(viewsets.ViewSet):
        permission_classes = [AllowAny]

        @action(detail=False, methods=['POST'])
        def request_code(self, request):
            """Step 1: Send a code. Nothing changes before it is confirmed, because
            anyone can type in any phone number"""
            serializer = PhoneSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            session_token = send_security_code_and_generate_session_token(
                serializer.validated_data['phone_number']
            )

            return Response({
                "message": "Please verify your phone number",
                "session_token": session_token
            })

        @action(detail=False, methods=['POST'])
        def confirm_subscription(self, request):
            """Step 2: Verify the code and store the subscription"""
            serializer = SMSVerificationSerializer(data=request.data)
            if not serializer.is_valid():
                return Response(serializer.errors, status=400)

            # In E.164, so one phone has one spelling
            subscriber, _ = MarketingSubscriber.objects.update_or_create(
                phone_number=serializer.validated_data['phone_number'].as_e164,
                defaults={'preferences': request.data.get('preferences', {})}
            )

            return Response({
                "message": "Subscription confirmed!",
                "preferences": subscriber.preferences
            })

        @action(detail=False, methods=['POST'])
        def confirm_unsubscription(self, request):
            """Step 2 for leaving the list"""
            serializer = SMSVerificationSerializer(data=request.data)
            if not serializer.is_valid():
                return Response(serializer.errors, status=400)

            MarketingSubscriber.objects.filter(
                phone_number=serializer.validated_data['phone_number'].as_e164
            ).delete()

            return Response({"message": "Unsubscribed successfully"})

Multi-Tenant Application
-------------------------

Different verification settings per tenant/organization.

Implementation
^^^^^^^^^^^^^^

.. code-block:: python

    # myapp/models.py
    from django.db import models

    class Organization(models.Model):
        name = models.CharField(max_length=255)
        twilio_sid = models.CharField(max_length=255)
        twilio_secret = models.CharField(max_length=255)
        twilio_from_number = models.CharField(max_length=20)
        sms_message_template = models.TextField(
            default="Your {app} code is {security_code}"
        )

.. code-block:: python

    # myapp/backends.py
    from phone_verify.backends.twilio import TwilioBackend

    class MultiTenantBackend(TwilioBackend):
        def __init__(self, organization, **options):
            self.organization = organization

            # Use organization-specific settings
            options = {
                'SID': organization.twilio_sid,
                'SECRET': organization.twilio_secret,
                'FROM': organization.twilio_from_number,
            }

            super().__init__(**options)

        def generate_message(self, security_code, context=None):
            return self.organization.sms_message_template.format(
                app=self.organization.name,
                security_code=security_code,
                **(context or {})
            )

.. code-block:: python

    # myapp/services.py
    from phone_verify.services import PhoneVerificationService
    from .backends import MultiTenantBackend
    from .models import Organization

    def send_verification_for_org(organization_id, phone_number):
        """Send verification using organization-specific settings"""
        org = Organization.objects.get(id=organization_id)

        backend = MultiTenantBackend(organization=org)
        service = PhoneVerificationService(
            phone_number=phone_number,
            backend=backend
        )

        security_code, session_token = backend.create_security_code_and_session_token(
            phone_number
        )

        service.send_verification(phone_number, security_code)

        return session_token

Keep the returned session token on the server, together with the organization, and verify with
that copy. All organizations share one table of codes, and each can read the codes sent through
its own Twilio account. With a token from the request, a code that one organization sent to any
number is accepted by another.

Leave ``BACKEND`` in your settings on a plain backend such as ``TwilioBackend``.
``verify_security_code()`` and the built-in endpoints build the backend from ``OPTIONS`` alone, so
``MultiTenantBackend`` raises a ``TypeError`` there for the missing ``organization``.

Let only your own staff edit ``sms_message_template``. ``str.format()`` can read attributes, so if
``context`` holds a model instance, a template can print any of its fields, and even your
``SECRET_KEY``.

Async/Celery Integration
-------------------------

Send SMS asynchronously to improve API response times.

Implementation
^^^^^^^^^^^^^^

.. code-block:: python

    # myapp/tasks.py
    from celery import shared_task
    from phone_verify.models import SMSVerification
    from phone_verify.services import PhoneVerificationService

    @shared_task
    def send_verification_async(phone_number, session_token, language=None):
        """Send the stored security code by SMS, outside the request"""
        verification = SMSVerification.objects.filter(
            phone_number=phone_number, session_token=session_token
        ).first()
        if verification is None:
            return  # The code expired and was deleted before this task ran

        service = PhoneVerificationService(phone_number=phone_number, language=language)
        try:
            service.send_verification(phone_number, verification.security_code)
        except service.backend.exception_class as error:
            # Celery logs this text, and Twilio repeats the full number in it
            raise RuntimeError(str(error).replace(phone_number, "****")) from None

.. code-block:: python

    # myapp/views.py
    from django.db import transaction
    from django.utils.translation import get_language_from_request
    from rest_framework.decorators import action
    from rest_framework.permissions import AllowAny
    from rest_framework.response import Response
    from phone_verify.api import VerificationViewSet
    from phone_verify.backends import get_sms_backend
    from phone_verify.serializers import PhoneSerializer
    from .tasks import send_verification_async

    class AsyncVerificationViewSet(VerificationViewSet):

        @action(
            detail=False,
            methods=['POST'],
            permission_classes=[AllowAny],
            serializer_class=PhoneSerializer,
        )
        def register(self, request):
            """Send verification code asynchronously"""
            # Validate phone number first
            serializer = PhoneSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            phone_number = serializer.validated_data['phone_number'].as_e164

            # Create the code and session token now, so the response carries the token
            backend = get_sms_backend(phone_number=phone_number)
            _, session_token = backend.create_security_code_and_session_token(phone_number)

            # The worker does not see the request, so it needs the user's language
            language = get_language_from_request(request)

            # Queue the SMS once the new code is committed
            transaction.on_commit(
                lambda: send_verification_async.delay(phone_number, session_token, language)
            )

            # Return immediately
            return Response({"session_token": session_token})

Custom Message Per Context
---------------------------

Send different messages based on context (registration, login, etc.).

Implementation
^^^^^^^^^^^^^^

.. code-block:: python

    # myapp/backends.py
    from phone_verify.backends.twilio import TwilioBackend

    class ContextAwareBackend(TwilioBackend):
        MESSAGE_TEMPLATES = {
            'registration': 'Welcome to {app}! Your registration code is {security_code}.',
            'login': 'Your {app} login code is {security_code}. Valid for 5 minutes.',
            'password_reset': 'Your {app} password reset code is {security_code}. Did not request this? Ignore.',
            '2fa': '{app} security verification: {security_code}',
            'default': 'Your {app} verification code is {security_code}.',
        }

        def generate_message(self, security_code, context=None):
            context_type = context.get('type', 'default') if context else 'default'
            template = self.MESSAGE_TEMPLATES.get(context_type, self.MESSAGE_TEMPLATES['default'])

            from django.conf import settings
            return template.format(
                app=settings.PHONE_VERIFICATION['APP_NAME'],
                security_code=security_code,
                **(context or {})
            )

.. code-block:: python

    # Usage in views
    from phone_verify.services import PhoneVerificationService

    def send_registration_code(phone_number, username):
        service = PhoneVerificationService(phone_number)
        backend = service.backend

        security_code, session_token = backend.create_security_code_and_session_token(
            phone_number
        )

        service.send_verification(
            phone_number,
            security_code,
            context={'type': 'registration', 'username': username}
        )

        return session_token

Fallback SMS Provider
----------------------

Use multiple SMS providers with automatic fallback.

Implementation
^^^^^^^^^^^^^^

.. code-block:: python

    # myapp/backends.py
    from phone_verify.backends.base import BaseBackend
    from phone_verify.backends.twilio import TwilioBackend
    from phone_verify.backends.nexmo import NexmoBackend
    import logging

    logger = logging.getLogger(__name__)

    class FallbackBackend(BaseBackend):
        def __init__(self, **options):
            super().__init__(**options)

            # Initialize both backends
            self.primary = TwilioBackend(**options.get('primary', {}))
            self.fallback = NexmoBackend(**options.get('fallback', {}))

            # send_sms below re-raises a plain Exception once every provider has
            # failed, so the base default of Exception is the right catch here.
            self.exception_class = Exception

        def send_sms(self, number, message):
            # Twilio repeats the full number in its error text
            masked = f"{number[:3]}****{number[-2:]}"
            try:
                logger.info(f"Attempting to send SMS via primary provider")
                self.primary.send_sms(number, message)
                logger.info(f"SMS sent successfully via primary provider")
            except Exception as e:
                logger.warning(f"Primary provider failed: {str(e).replace(number, masked)}")
                logger.info(f"Attempting fallback provider")
                try:
                    self.fallback.send_sms(number, message)
                    logger.info(f"SMS sent successfully via fallback provider")
                except Exception as e2:
                    logger.error(f"Fallback provider also failed: {str(e2).replace(number, masked)}")
                    raise Exception("All SMS providers failed") from e2

        def send_bulk_sms(self, numbers, message):
            # Similar logic for bulk SMS
            failed_numbers = []

            for number in numbers:
                try:
                    self.send_sms(number, message)
                except Exception as e:
                    failed_numbers.append(number)
                    logger.error(f"Failed to send to {number[:3]}****{number[-2:]}: {e}")

            if failed_numbers:
                raise Exception(f"Failed to send to {len(failed_numbers)} numbers")

.. code-block:: python

    # settings.py
    import os

    PHONE_VERIFICATION = {
        "BACKEND": "myapp.backends.FallbackBackend",
        "OPTIONS": {
            "primary": {
                "SID": os.getenv("TWILIO_SID"),
                "SECRET": os.getenv("TWILIO_SECRET"),
                "FROM": os.getenv("TWILIO_FROM"),
            },
            "fallback": {
                "KEY": os.getenv("NEXMO_KEY"),
                "SECRET": os.getenv("NEXMO_SECRET"),
                "FROM": os.getenv("NEXMO_FROM"),
            },
        },
        ...
    }

Internationalization (i18n) Support
------------------------------------

Send verification messages in different languages based on user preferences.

Overview
^^^^^^^^

The library automatically detects the user's language from the ``Accept-Language`` HTTP header
and localizes the verification message accordingly. This is useful for applications serving
users in multiple countries or regions.

The library's own strings, such as API error messages and admin labels, use the translation
catalogs shipped in ``phone_verify/locale``. To add a language, see :ref:`adding-a-translation`.

Setup
^^^^^

First, ensure Django's internationalization is enabled in your ``settings.py``:

.. code-block:: python

    # settings.py
    USE_I18N = True
    LANGUAGE_CODE = 'en-us'

    LANGUAGES = [
        ('en', 'English'),
        ('es', 'Spanish'),
        ('fr', 'French'),
        ('zh-hant', 'Traditional Chinese'),
        # Add more languages as needed
    ]

    LOCALE_PATHS = [
        BASE_DIR / 'locale',
    ]

Create Translation Files
^^^^^^^^^^^^^^^^^^^^^^^^^

Mark the message with ``gettext_lazy`` in your settings, so that ``makemessages`` finds it:

.. code-block:: python

    # settings.py
    from django.utils.translation import gettext_lazy as _

    PHONE_VERIFICATION = {
        'MESSAGE': _('Welcome to {app}! Please use security code {security_code} to proceed.'),
        # ... other settings
    }

Do not add the ``msgid`` to the ``.po`` files by hand instead. The next ``makemessages`` run
comments out every entry it cannot find in your code.

Then create the translation files:

.. code-block:: bash

    # Create locale directories
    mkdir -p locale/es/LC_MESSAGES
    mkdir -p locale/fr/LC_MESSAGES
    mkdir -p locale/zh_Hant/LC_MESSAGES

    # Generate message files
    django-admin makemessages -l es
    django-admin makemessages -l fr
    django-admin makemessages -l zh_Hant

Edit the generated ``.po`` files to add translations:

.. code-block:: po

    # locale/es/LC_MESSAGES/django.po
    msgid "Welcome to {app}! Please use security code {security_code} to proceed."
    msgstr "¡Bienvenido a {app}! Por favor usa el código de seguridad {security_code} para continuar."

    # locale/fr/LC_MESSAGES/django.po
    msgid "Welcome to {app}! Please use security code {security_code} to proceed."
    msgstr "Bienvenue sur {app}! Veuillez utiliser le code de sécurité {security_code} pour continuer."

    # locale/zh_Hant/LC_MESSAGES/django.po
    msgid "Welcome to {app}! Please use security code {security_code} to proceed."
    msgstr "歡迎使用 {app}! 請使用安全碼 {security_code} 繼續。"

Compile the translations:

.. code-block:: bash

    django-admin compilemessages

Usage
^^^^^

The library automatically reads the ``Accept-Language`` header from HTTP requests and sends
the verification message in the user's preferred language:

.. code-block:: javascript

    // Frontend: Set Accept-Language header
    fetch('/api/phone/register', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            'Accept-Language': 'es'  // Spanish
        },
        body: JSON.stringify({
            phone_number: '+12025550123'
        })
    });

The SMS sent to the user will automatically be in Spanish if you've provided a translation.
The ``register`` endpoint negotiates the language as described under `Language Code Format`_.
Direct service calls use the ``language=`` you pass, or else the language that is active.

Programmatic Usage
^^^^^^^^^^^^^^^^^^

You can also specify the language programmatically when using the service directly:

.. code-block:: python

    from phone_verify.services import send_security_code_and_generate_session_token

    # Send verification in French
    session_token = send_security_code_and_generate_session_token(
        phone_number="+12025550123",
        language="fr"
    )

    # Or using the service class directly
    from phone_verify.services import PhoneVerificationService

    service = PhoneVerificationService(
        phone_number="+12025550123",
        language="zh-hant"  # Traditional Chinese
    )

    backend = service.backend
    security_code, session_token = backend.create_security_code_and_session_token("+12025550123")

    service.send_verification("+12025550123", security_code)

Language Code Format
^^^^^^^^^^^^^^^^^^^^

The library accepts standard language codes:

- Simple codes: ``en``, ``es``, ``fr``, ``de``, ``ja``, ``zh``
- Locale-specific: ``en-US``, ``en-GB``, ``zh-Hans`` (Simplified Chinese), ``zh-Hant`` (Traditional Chinese)

The ``register`` endpoint picks the language with Django's ``get_language_from_request()``, the
same negotiation ``LocaleMiddleware`` uses:

- A valid language cookie wins, then ``Accept-Language`` entries in order of their quality value (``q=``)
- Only languages listed in ``settings.LANGUAGES`` are used. A regional code such as ``en-US`` resolves to ``en`` when only the generic language is listed
- Without a usable cookie or header, the language falls back to ``settings.LANGUAGE_CODE``

Fallback Behavior
^^^^^^^^^^^^^^^^^

If a translation is not available for the requested language, the library falls back to
the default message defined in ``PHONE_VERIFICATION['MESSAGE']``.

Phone Number Update Flow
-------------------------

Allow users to change their phone number with verification.

Implementation
^^^^^^^^^^^^^^

.. code-block:: python

    # myapp/views.py
    from django.contrib.auth import get_user_model
    from rest_framework import viewsets
    from rest_framework.decorators import action
    from rest_framework.response import Response
    from rest_framework.permissions import IsAuthenticated
    from phone_verify.serializers import PhoneSerializer, SMSVerificationSerializer
    from phone_verify.services import send_security_code_and_generate_session_token

    User = get_user_model()

    class PhoneUpdateViewSet(viewsets.ViewSet):
        permission_classes = [IsAuthenticated]

        @action(detail=False, methods=['POST'])
        def request_change(self, request):
            """Step 1: Request phone number change"""
            # A session alone is not enough: whoever holds the new number can also
            # reset the password
            if not request.user.check_password(request.data.get('password')):
                return Response({"error": "Wrong password"}, status=400)

            serializer = PhoneSerializer(
                data={'phone_number': request.data.get('new_phone_number')}
            )
            serializer.is_valid(raise_exception=True)
            new_phone = serializer.validated_data['phone_number'].as_e164

            # Validate new phone is not already in use
            if User.objects.filter(phone_number=new_phone).exists():
                return Response(
                    {"error": "Phone number already in use"},
                    status=400
                )

            # Send verification to new number
            session_token = send_security_code_and_generate_session_token(new_phone)

            # Store in session
            request.session['pending_phone_change'] = {
                'user_id': request.user.id,
                'new_phone': new_phone,
                'session_token': session_token
            }

            return Response({"message": "Verification code sent to new number"})

        @action(detail=False, methods=['POST'])
        def confirm_change(self, request):
            """Step 2: Verify code and update phone"""
            # Get pending change
            pending = request.session.get('pending_phone_change')
            if not pending or pending['user_id'] != request.user.id:
                return Response({"error": "Invalid session"}, status=400)

            # Verify the code against the number and the token from step 1, never
            # against values sent in the request
            serializer = SMSVerificationSerializer(data={
                'phone_number': pending['new_phone'],
                'security_code': request.data.get('security_code'),
                'session_token': pending['session_token'],
            })
            if not serializer.is_valid():
                return Response(serializer.errors, status=400)

            # Update user's phone
            request.user.phone_number = pending['new_phone']
            request.user.save()

            del request.session['pending_phone_change']

            return Response({
                "message": "Phone number updated successfully",
                "new_phone": pending['new_phone']
            })

See Also
--------

- :doc:`integration` - Basic integration examples
- :doc:`api_reference` - Complete API documentation
- :doc:`security` - Security best practices
- :doc:`customization` - Creating custom backends
