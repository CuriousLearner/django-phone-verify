Release Notes
-------------

[4.1.0] - 2026-12-23
^^^^^^^^^^^^^^^^^^^^

Upgrading
"""""""""
- **Everyone**: There is no new migration.
- **Nexmo**: Upgrade from 4.0.0 soon. It can send one code as up to ten paid SMS.
- **Your own code**: A phone number can have several records now, so a lookup by phone number alone can fail. The Pending Codes entry below says what to change. If you override ``register``, read the Register Endpoint entry as well.
- **Your tests**: The Sandbox Backends and Register Endpoint entries say which tests need a change.
- **Documentation examples**: Several examples were unsafe: two-factor login, password reset, phone number change, sign-up, marketing messages, rate limiting, Celery and environment variables. If you built on one, make the changes that the Documentation entries under Fixed describe.

Added
"""""
- **Sandbox Mixin**: Added ``phone_verify.backends.base.SandboxMixin``. Put it before any backend to issue and accept the fixed ``SANDBOX_TOKEN`` and send nothing. ``TwilioSandboxBackend`` and ``NexmoSandboxBackend`` now use it.
- **Twilio API Keys**: ``TwilioBackend`` can log in with a Twilio API key instead of the Auth Token. Set ``SID`` and ``SECRET`` to those of the key and the new option ``ACCOUNT_SID`` to your Account SID. A restricted key only reaches the Twilio resources you choose, and you can revoke it without affecting your other applications.

Changed
"""""""
- **Pending Codes**: Asking for a new code no longer cancels the codes of the same number that are still valid. Anyone who knew a phone number could call ``register`` and keep its owner from logging in, because every call deleted the owner's code. ``register`` now deletes only expired records, so a number can have several at once. If your project calls ``SMSVerification.objects.get(phone_number=...)``, add the session token to that lookup.
- **Sandbox Backends**: The sandbox backends no longer contact the provider, so real credentials cannot send a paid SMS and tests run without a network. The sandbox token now also marks the matching record as verified, like a real code does. If a test of yours checks the call to the provider, use the production backend with a mock there. A sandbox backend without ``SANDBOX_TOKEN`` now raises ``ImproperlyConfigured``. ``register`` failed with a database error before.
- **Register Endpoint**: The ``register`` route runs outside the ``ATOMIC_REQUESTS`` transaction, as ``verify`` already did. It used to hold a transaction open until the SMS provider answered. If your project overrides ``register`` and relies on ``ATOMIC_REQUESTS`` to undo its own writes on an error, wrap them in ``transaction.atomic()``. With ``ATOMIC_REQUESTS`` on, a ``TestCase`` that posts an invalid number to ``register`` now gets a ``TransactionManagementError`` on its next query. Use ``TransactionTestCase`` there.
- **Admin**: The "Is Valid" column is now called "Not Expired", which is all it checks. It showed a green tick for used and locked codes as well.

Fixed
"""""
- **Nexmo**: One code is sent as one SMS. When Vonage ended the connection without an answer, the ``vonage`` SDK posted the same request up to ten times, so one code could go out, and be billed, as ten SMS. Only 4.0.0 is affected.
- **Nexmo**: Messages with characters outside the GSM alphabet, such as Chinese, Arabic or Hindi, are sent as Unicode. Vonage replaces these characters with question marks otherwise. A Unicode SMS fits 70 characters instead of 160, so a longer text is split and costs more. One curly quote in ``MESSAGE`` is enough for that.
- **Twilio**: Every ``register`` call closes its connection to Twilio. It stayed open until Python's garbage collector ran, so a busy server process could hold hundreds of them.
- **Twilio**: A rejection in Twilio's newer error format (RFC 9457) is logged like any other. Recent releases of the ``twilio`` SDK raise ``TwilioServiceException`` for it, which would have turned the ``register`` response into a 500. ``TwilioBackend.exception_class`` is now ``TwilioException``, the base class of both errors.
- **Brute Force Protection**: With ``ATOMIC_REQUESTS`` on, failed attempts are also counted when a project adds another HTTP method to the ``verify`` route, and when a database router picks the database per request, as projects with one database per tenant do.
- **Verification**: Asking for a new code while the old one is being checked no longer turns the ``verify`` response into a 500 when ``VERIFY_SECURITY_CODE_ONLY_ONCE`` is off.
- **Verification**: ``modified_at`` changes when a number is verified. It kept the time of registration.
- **Settings**: ``send_security_code_and_generate_session_token()`` checks ``PHONE_VERIFICATION`` before it changes any record, and a missing ``OPTIONS`` raises ``ImproperlyConfigured`` instead of ``KeyError``.
- **Phone Number Format**: ``send_sms()`` of the Twilio and Nexmo backends accepts a ``PhoneNumber`` object and sends it in E.164. Twilio raised a ``TypeError``, and Nexmo used ``PHONENUMBER_DEFAULT_FORMAT``, which can drop the country code.
- **Multiple Databases**: If a database router keeps ``SMSVerification`` out of the default database, a failure while a code is being marked as verified no longer uses up a one-time code.
- **Translations**: The app name and the expiry column in the admin can be translated.
- **Logging**: The error log for a failed SMS masks the phone number in the provider's text as well. Twilio repeats the number when it cannot use it, so the full number followed the masked one.
- **Documentation**: The marketing example changes nothing until a code is confirmed, for unsubscribing as well. Anyone could unsubscribe another person's number before. If you built on it, make the same change in your views.
- **Documentation**: The security guide strips punctuation from user text in an SMS. It used HTML escaping, which does not stop a link.
- **Documentation**: The sign-up examples check the username before they use up the code, and the forms example rejects text that is not a phone number.
- **Documentation**: The examples that override ``register`` or ``verify`` in the security guide keep the endpoint public in a project that requires login by default, and the two-factor login example works when ``PHONENUMBER_DEFAULT_FORMAT`` is a national format.
- **Documentation**: The translation guide marks ``MESSAGE`` with ``gettext_lazy``. A message added to the translation files by hand is commented out by the next ``makemessages`` run.
- **Documentation**: The two-factor login, password reset and phone number change examples keep the session token on the server. They took it from the request, and all codes share one table, so a code sent for something else, or through another tenant's SMS account, was accepted too. If you built on them, make the same change in your views.
- **Documentation**: The phone number change example asks for the password. A borrowed session was enough to move an account to another phone, and then to reset its password.
- **Documentation**: The README, the getting started page and the guides say that both endpoints need rate limiting before you go live. The security guide recommends a ``verify`` limit per IP address, because a limit per phone number lets a stranger use up the owner's attempts.
- **Documentation**: The sign-up and password reset examples run your ``AUTH_PASSWORD_VALIDATORS``. The forms example no longer puts the phone number in the URL, and the fallback example masks it in the log.
- **Documentation**: The security guide shows how to keep codes and phone numbers out of Sentry. Its example for hiding registered numbers no longer removes the ``register`` route, and nobody can guess the code of a number that gets no SMS.
- **Documentation**: The security guide shows how to route its rate limiting examples. With ``include('phone_verify.urls')`` still in your ``urls.py``, requests can reach the endpoints without a limit. If you use one of the examples, call ``register`` more often than the limit allows and check that it is refused.
- **Documentation**: The README and the integration guide say that the answer of ``verify`` tells your own views nothing, so check the code in the request that uses the number. The sign-up examples save the verified number and refuse one that already has an account.
- **Documentation**: The password reset example warns that the phone alone is enough to take over an account. It no longer sets a password on an account that never had one, such as one with social login.
- **Documentation**: The FAQ sends every number a code of its own. Its bulk example sent one shared code and stored no record of it.
- **Documentation**: The troubleshooting guide explains the ``TransactionManagementError`` that a ``TestCase`` gets after ``register`` or ``verify`` refuses a request while ``ATOMIC_REQUESTS`` is on. Tests of ``verify`` fail like this since 4.0.0, which took it out of the request transaction.
- **Documentation**: The Celery example sends the SMS in the user's language and keeps the full phone number out of the worker's log.
- **Documentation**: The environment variable example keeps one-time codes on unless ``PHONE_VERIFY_ONCE`` is ``False``. Any value but ``True`` turned them off, even ``true``. If you copied it, check the value you set.
- **Documentation**: The guides warn against message templates that your customers can edit, and against storing phone numbers in national format, where two phones in different countries can be the same text.

[4.0.0] - 2026-12-22
^^^^^^^^^^^^^^^^^^^^

Upgrading
"""""""""
- **Everyone**: Run ``python manage.py migrate``. If ``sms_verification`` holds many millions of rows, read the Database entry below first.
- **Your own views**: The two-factor login, password reset and phone number change examples in the documentation accepted a code sent to any phone, so an attacker could pass them with their own. If you built on them, or raise on ``SMSVerificationSerializer`` with ``ATOMIC_REQUESTS`` on, update your views as the Documentation entries under Fixed describe.
- **Nexmo**: Replace ``nexmo`` with ``vonage>=4.0.0`` in your requirements. A frozen requirements file lists ``nexmo`` even if you only asked for the ``nexmo`` extra. Without ``vonage``, the ``register`` and ``verify`` endpoints answer with a 500.
- **Twilio**: Use ``twilio>=7.0.0``.
- **Custom code**: Read the entries below if you subclass a backend, decode session tokens, read codes in the admin, call the API root view, import ``jwt`` or listen to ``pre_save`` on ``SMSVerification``.

Changed
"""""""
- **Timeouts**: The Twilio and Nexmo backends wait at most ``BaseBackend.request_timeout`` seconds (10 by default) for each connection attempt to the provider and for each part of its reply. The provider SDKs set no timeout of their own, so a stalled provider used to hold the web worker.
- **Nexmo**: ``NexmoBackend`` and ``NexmoSandboxBackend`` send through Vonage's current ``vonage`` SDK. The ``nexmo`` package they used has had no release since 2020. Your settings stay the same, and the ``nexmo`` extra now installs ``vonage>=4.0.0``. ``backend.client`` is now a ``vonage.Vonage`` instance and ``exception_class`` is ``vonage.VonageError``, which matters only if you subclass the backend.
- **Twilio**: The ``twilio`` extra now requires ``twilio>=7.0.0``. It had no minimum before, and the request timeout fails with a ``TypeError`` on early 6.x releases.
- **Logging**: The error logged when a send fails shows a masked phone number, such as ``+13****34``.
- **Session Tokens**: A session token is now 32 random bytes from Python's ``secrets`` module instead of a JWT. The JWT was never decoded, and its random part came from ``random.random()``, which is not meant for security. Tokens issued before the upgrade keep working, because tokens are only ever compared with the stored copy. If your clients decode the token, override ``generate_session_token()`` in a custom backend to keep the old format.
- **Admin**: The admin no longer shows security codes or session tokens, and ``str()`` of an ``SMSVerification`` is its phone number alone. A code and its session token are all the ``verify`` endpoint asks for, so read-only admin access was enough to complete a verification for another number. List URLs that filter on either field now get a 400, and the add page, which failed with a 500, is gone. To read codes during development, use ``ConsoleBackend`` or a sandbox backend.
- **URLs**: ``phone_verify.urls`` is built with Django REST Framework's ``SimpleRouter``, so it adds only the ``register`` and ``verify`` routes. It used to add an API root view at the mount point as well, which hid the root view of a project router mounted on the same prefix, and format suffix routes such as ``/phone/register.json``, which answered with a 500.
- **Database**: Added an index on the ``phone_number`` column of ``sms_verification``. Every ``register`` and ``verify`` call looks a record up by phone number, and no index served that lookup. PostgreSQL blocks writes to the table while the migration builds the index, which takes under a second for a million rows. For a much larger table, run ``CREATE INDEX CONCURRENTLY sms_verification_phone_idx ON sms_verification (phone_number)`` first and then ``python manage.py migrate phone_verify 0004 --fake``.

Fixed
"""""
- **Brute Force Protection**: With ``ATOMIC_REQUESTS`` on, the ``verify`` endpoint did not count failed attempts, so ``MAX_FAILED_ATTEMPTS`` never locked a code. Django REST Framework rolls an atomic request back when a view raises, and the count was rolled back along with the validation error. The ``verify`` route now runs outside the request transaction. A view of your own that raises after a failed check is still affected, see the security guide.
- **Phone Number Format**: The register endpoint passes the number to the backend in E.164. It used ``str()`` on the parsed number, which follows ``PHONENUMBER_DEFAULT_FORMAT``, so a project that displays national numbers sent them to the provider without a country code. ``send_security_code_and_generate_session_token()`` now accepts a ``PhoneNumber`` object as well as a string.
- **Nexmo**: A message that Nexmo rejects is now logged as a failed send. Nexmo reports a rejection, such as bad credentials or an empty balance, with HTTP 200 and a non-zero message status, which the backend ignored. ``send_bulk_sms()`` therefore stops at the first rejected number, as it always did with Twilio, and ``NexmoSandboxBackend`` with placeholder credentials now logs a ``Bad Credentials`` error on every ``register``.
- **One-Time Codes**: With ``VERIFY_SECURITY_CODE_ONLY_ONCE``, parallel requests can no longer verify the same code more than once. The code is claimed by a single conditional database update. The record is therefore already marked verified in the database when ``pre_save`` fires, so a receiver that detects a verification by comparing the stored row with the instance should listen to ``post_save`` instead.
- **Cleanup Command**: ``cleanup_phone_verifications`` rejects a negative retention period. A negative ``--days`` or ``RECORD_RETENTION_DAYS`` put the cutoff in the future, so the command deleted every record.
- **Packaging**: The translation catalogs are declared as package data. A wheel built from a source tree without git metadata, such as a downloaded archive, used to leave them out.
- **Backend Import Errors**: The error for a backend that cannot be imported names the path and the underlying cause. It used to guess from the path, so a typo in the class name was reported as a missing provider package.
- **Documentation**: The two-factor login, password reset and phone number change examples verified a code for whichever phone number the request sent. They now take the number from the account or the session, never from the request, so a code sent to another phone is rejected. If you built on these examples, make the same change in your views.
- **Documentation**: Corrected the rate limiting examples in the security guide. The ``django-ratelimit`` example failed on every request, the throttle classes shared one counter and skipped logged-in users, and the per-number example counted each spelling of a number separately.
- **Documentation**: The examples return the errors of ``SMSVerificationSerializer`` instead of raising them with ``raise_exception=True``. If your database has ``ATOMIC_REQUESTS`` on, an exception rolls the request back, and the failed attempt count that locks a code is rolled back with it. If your own views raise on that serializer, change them the same way.
- **Documentation**: The Celery example returns the session token in the response, the marketing example stores numbers in E.164, and the example settings use a 10 minute expiry with one-time codes, as the security guide recommends.

Removed
"""""""
- **Dependencies**: ``PyJWT`` is no longer a dependency. If your project imports ``jwt`` itself, add ``PyJWT`` to your own requirements.

[3.6.0] - 2026-12-20
^^^^^^^^^^^^^^^^^^^^

Added
"""""
- **Translations**: Added ``phone_verify/locale`` with the English source catalog, so translations of the library's messages and admin labels can be contributed and ship with the package. The contributing guide explains how to add a language.

Changed
"""""""
- **Packaging**: The license is declared as the SPDX expression ``GPL-3.0-only``, and building from source now requires setuptools 77 or newer.

Fixed
"""""
- **Verify Endpoint**: The ``Security code is valid.`` response message is now marked for translation.

[3.5.0] - 2026-12-20
^^^^^^^^^^^^^^^^^^^^

Added
"""""
- **Console Backend**: Added ``phone_verify.backends.console.ConsoleBackend``, which prints each SMS to standard output instead of sending it, for local development without an SMS provider.

[3.4.0] - 2026-12-18
^^^^^^^^^^^^^^^^^^^^

Added
"""""
- **Django 6.1 and Python 3.15 Support**: Added official support for Django 6.1 and Python 3.15. Python 3.15 requires Django 6.1, the first Django release that supports it.
- **Verification Service**: Added ``phone_verify.services.verify_security_code(phone_number, security_code, session_token)``, which checks a code through the configured backend and returns its ``(verification, status)`` tuple.

Changed
"""""""
- **Python Support**: Dropped support for Python 3.8, 3.9 and 3.10, which have all reached end of life. Minimum Python version is now 3.11.
- **Django Support**: Dropped support for Django versions older than 5.2, which no longer receive security fixes. The minimum versions are now Django 5.2, Django REST Framework 3.16.0 and ``django-phonenumber-field`` 8.1.0.
- **SMS Language**: The register endpoint picks the SMS language with Django's ``get_language_from_request()``, which honours the language cookie, ranks ``Accept-Language`` entries by quality value and only returns a language from ``settings.LANGUAGES``. Requests without a usable language get ``LANGUAGE_CODE``.
- **Backends**: ``BaseBackend.send_bulk_sms()`` now has a default implementation that calls ``send_sms()`` for each number, so custom backends only need to implement ``send_sms()``. The sandbox backends now subclass their production backends.
- **Packaging**: ``pyproject.toml`` is now the only packaging configuration. ``setup.py`` and ``setup.cfg`` are removed.
- **Documentation**: Corrected the API endpoint URLs, the integration, sandbox, Celery and OAuth examples, and the descriptions of session tokens, the failed-attempt lockout and the sandbox token.
- **Development**: Updated the development and test dependencies to their latest releases, repaired the pre-commit hooks and moved CI to Ubuntu 26.04.

Fixed
"""""
- **Brute Force Protection**: Parallel verification requests can no longer exceed ``MAX_FAILED_ATTEMPTS``. Each attempt is now counted before the code is compared, in a single conditional database update. The private ``BaseBackend`` methods ``_increment_failed_attempts()`` and ``_has_exceeded_failed_attempts()`` are replaced by ``_consume_attempt()``.
- **Verification**: The verify endpoint rejects every status other than ``SECURITY_CODE_VALID``, so an unrecognised status from a custom backend no longer passes verification.
- **Nexmo**: ``NexmoBackend`` catches ``nexmo.Error``, so a 5xx response from Nexmo is logged like a 4xx one instead of turning into a 500 from the register endpoint.
- **Custom Backends**: ``BaseBackend.exception_class`` defaults to ``Exception``, so a custom backend that does not set it has send failures logged instead of raising ``TypeError``.
- **Translation Cache**: Arbitrary ``Accept-Language`` values no longer grow the process-wide translation cache.

Removed
"""""""
- The ``phone_verify.base`` package. Its ``Response`` class only duplicated Django REST Framework's ``Response``.
- The ``DEFAULT_MESSAGE`` and ``DEFAULT_APP_NAME`` constants in ``phone_verify.services``. The ``MESSAGE`` and ``APP_NAME`` settings are required, so the defaults were never used.

[3.3.0] - 2025-12-21
^^^^^^^^^^^^^^^^^^^^

Added
"""""
- **Django 6.0 Support**: Added official support for Django 6.0. Note that Django 6.0 requires Python 3.12+.
- **Admin Interface Enhancements**: Added expiration status display in Django admin with ``is_valid`` column showing intuitive boolean indicators (green checkmark for valid codes, red X for expired codes). Added ``is_expired`` property to ``SMSVerification`` model for easy expiration checking.
- **Database Cleanup**: Added ``cleanup_phone_verifications`` management command to automatically delete old verification records. Supports ``--days`` parameter to customize retention period and ``--dry-run`` mode for previewing deletions. New ``RECORD_RETENTION_DAYS`` setting (default: 30 days) for configuring default retention period.

Changed
"""""""
- **Settings**: ``SECURITY_CODE_EXPIRATION_TIME`` is now deprecated in favor of the more explicit ``SECURITY_CODE_EXPIRATION_SECONDS``. Both settings are supported for backward compatibility, with ``SECURITY_CODE_EXPIRATION_SECONDS`` taking precedence. A deprecation warning is issued when the old setting name is used. The old name will be removed in a future major version.

[3.2.0] - 2025-10-19
^^^^^^^^^^^^^^^^^^^^

Added
"""""
- **Brute Force Protection**: Added comprehensive brute force protection for SMS verification codes to prevent automated attacks. New settings: ``MAX_FAILED_ATTEMPTS`` (default: 5) for session lockout threshold and ``MIN_TOKEN_LENGTH`` (default: 6) to enforce minimum security code length. Added ``failed_attempts`` field to ``SMSVerification`` model with migration for backward compatibility. Contributed by `Harsh <https://github.com/Kaos599>`_. Closes `#100 <https://github.com/CuriousLearner/django-phone-verify/issues/100>`_.
- **Internationalization (i18n)**: Added support for localizing verification messages based on the ``Accept-Language`` HTTP header. The library now automatically detects the user's preferred language and sends verification messages in that language using Django's translation system. Contributed by `Hari Mahadevan <https://github.com/harikvpy>`_.
- **Documentation**: Completely overhauled documentation to professional, enterprise-grade quality:

  - **Getting Started Guide** - Expanded with prerequisites, step-by-step configuration, environment variables, and testing instructions
  - **Architecture & Flow** - New comprehensive guide explaining system architecture, verification flow diagrams, security features, and extension points
  - **Security Best Practices** - Detailed guide covering rate limiting, credential storage, compliance (GDPR, CCPA, TCPA), and production deployment
  - **API Reference** - Complete documentation of all services, backends, models, serializers, and viewsets with code examples
  - **Advanced Examples** - 8 real-world implementations: 2FA, password reset, marketing opt-in, multi-tenant, async/Celery, custom messages, fallback providers, phone number updates
  - **Configuration Reference** - Detailed explanations of all settings with security recommendations and examples
  - **Troubleshooting Guide** - Common issues and solutions for installation, configuration, SMS, verification, and performance
  - **FAQ** - 30+ frequently asked questions covering all aspects of the library
  - **Enhanced README** - Added "What It Does" section, improved features list, better Quick Start with response examples

- **Security**: Added ``SECURITY.md`` file with vulnerability reporting process, supported versions, and security best practices summary
- **Package Metadata**: Added ``__version__`` attribute to ``phone_verify`` module for programmatic version checking
- **Modern Packaging**: Added ``pyproject.toml`` for PEP 518 compliance with modern Python tooling and consolidated configuration

Changed
"""""""
- **Python Support**: Officially dropped support for Python 3.6 and 3.7 (both EOL). Minimum Python version is now 3.8
- **README**: Improved with Quick Start section showing actual usage examples, better configuration examples, and fixed documentation links
- **CI/CD**: Updated GitHub Actions workflow to test Python 3.8-3.13 for full coverage
- **Testing**: Updated tox configuration to include Python 3.8 in test matrix

[3.1.0]
^^^^^^^

Added
"""""
- Allow custom backends to override ``generate_message(security_code, context=None)`` for dynamic message generation at runtime
- ``context`` parameter support added to ``send_verification()`` for passing additional formatting data dynamically

Changed
"""""""
- ``PhoneVerificationService`` now delegates message generation to the backend if ``generate_message()`` is implemented
- Moved ``phone_settings`` inside ``__init__`` for better error handling when ``PHONE_VERIFICATION`` is missing from settings

[3.0.1]
^^^^^^^

Added
"""""
- Optional dependencies (``twilio``, ``nexmo``) are now only required if explicitly used in the ``PHONE_VERIFICATION["BACKEND"]`` setting.
- Improved error messaging to guide users to install the required backend package (e.g., ``twilio``, ``nexmo``) only when needed.
- Custom backends now raise a clear ``RuntimeError`` if the import fails, instead of misleading dependency errors.
- Support for Python 3.11, 3.12, 3.13
- CI tests for Py{311,312,313}-Django{2x,3x,4x,5x}.

Changed
"""""""

- ``phonenumbers`` dependency is replaced with ``phonenumberslite`` to reduce the package size.

[3.0.0]
^^^^^^^

Added
"""""
- Support for Django 4.x.
- Support for Django 3.2.

Changed
"""""""
- Method ``phone_verify.backends.nexmo.NexmoBackend.send_sms`` changes parameter name from ``numbers`` to ``number`` to be consistent with rest of the inherited classes.

[2.0.1]
^^^^^^^

Added
"""""
- Support for Python 3.8 & Python 3.9.
- CI tests for Py{36,37,38,39}-Django{20,21,22,30,31}.

Changed
"""""""
- Fixed issue ``generate_session_token`` to handle cases in Py38, Py39 when the ``session_token`` is already ``string`` instead of ``bytes``.

[2.0.0]
^^^^^^^

**NOTE**: The previous version of this library provided the ``security_code`` in the JWT ``session_token``. You would have to re-verify ``phone_numbers`` in *this* version to ensure they are authentically verified.

Added
"""""

- Tests added to provide 100% coverage on the package.
- Add ``nexmo.errors.ClientError`` as exception class in ``phone_verify.backends.nexmo.NexmoBackend`` & ``phone_verify.backends.nexmo.NexmoSandboxBackend``.

Changed
"""""""

- Method signature changed for ``phone_verify.backends.BaseBackend.generate_session_token``. It now accepts only ``phone_number`` instead of combination of ``phone_number`` and ``security_code``.
- Remove the ``security_code`` from JWT ``session_token`` to avoid leaking information.
- Add nonce in ``session_token`` to generate unique tokens for each ``phone_number``.
- Fixes call to ``phone_verify.backends.nexmo.NexmoBackend.send_sms`` method.

[1.1.0]
^^^^^^^

Added
"""""

- Support ``Nexmo`` as a backend service along with ``Twilio``.
- Add docs for writing a custom backend.

Changed
"""""""

- Update ``backends.base.BaseBackend.validate_security_code`` to use ``save()`` instead of ``update()`` to allow Django to emit its ``post_save()`` signal.

[1.0.0]
^^^^^^^

Added
"""""

- Add coverage report through ``coveralls``.
- Support for One-Time Passwords (OTP) using ``VERIFY_SECURITY_CODE_ONLY_ONCE`` as ``True`` in the settings.
- Script to support makemigrations for development.
- ``BaseBackend`` status now have ``SECURITY_CODE_VERIFIED`` and ``SESSION_TOKEN_INVALID`` status to support new states.

Changed
"""""""

- Rename ``TWILIO_SANDBOX_TOKEN`` to ``SANDBOX_TOKEN``.
- Fix signature for ``send_bulk_sms`` method in ``TwilioBackend`` and ``TwilioSandboxBackend``.
- Response for ``/api/phone/register`` contains key ``session_token`` instead of ``session_code``.
- Request payload for ``/api/phone/verify`` now expects ``session_token`` key instead of ``session_code``.
- Response for ``/api/phone/verify`` now sends additional response of ``Security code is already verified`` in case ``VERIFY_SECURITY_CODE_ONLY_ONCE`` is set to ``True``.
- Rename ``otp`` to ``security_code`` in code and docs to be more consistent.
- Rename ``BaseBackend`` status from ``VALID``, ``INVALID``, ``EXPIRED`` to ``SECURITY_CODE_VALID``, ``SECURITY_CODE_INVALID``, and ``SECURITY_CODE_EXPIRED`` respectively.
- Rename ``session_code`` to ``session_token`` to be consistent in code and naming across the app.
- Rename service ``send_otp_and_generate_session_code`` to ``send_security_code_and_generate_session_token``.
- Rename method ``BaseBackend.generate_token`` to ``BaseBackend.generate_security_code``.
- Rename method ``create_otp_and_session_token`` to ``create_security_code_and_session_token``.
- Rename method ``BaseBackend.validate_token`` to ``BaseBackend.validate_security_code`` with an additional parameter of ``session_token``.

[0.2.0]
^^^^^^^

Added
"""""

- ``pre-commit-config`` to maintain code quality using black and other useful tools.
- Docs for integration and usage in :doc:`getting_started`
- Tox for testing on `py{37}-django{20,21,22}`.
- Travis CI for testing builds.

Changed
"""""""

- Convert ``*.md`` docs to reST Markup.
- Fix issue with installing required package dependencies via ``install_requires``.

[0.1.1]
^^^^^^^

Added
"""""

- README and documentation of API endpoints.
- ``setup.cfg`` to manage coverage.
- ``phone_verify`` app including backends, requirements, tests.
- Initial app setup.
