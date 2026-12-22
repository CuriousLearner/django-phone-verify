.. _integration:

Integration Guide
=================

This guide explains how to integrate ``django-phone-verify`` into your user signup process.
It includes two approaches:

1. Using Django REST Framework (DRF)
2. Using standard Django views and forms (non-DRF)


Approach 1: Integration with Django REST Framework (DRF)
--------------------------------------------------------

This method is ideal if your project uses APIs for registration.

1. **Create a custom ViewSet**

.. code-block:: python

    from rest_framework.decorators import action
    from rest_framework.permissions import AllowAny
    from rest_framework.response import Response
    from phone_verify.api import VerificationViewSet
    from phone_verify import serializers as phone_serializers

    from . import services, serializers

    class YourCustomViewSet(VerificationViewSet):

        @action(
            detail=False,
            methods=['POST'],
            permission_classes=[AllowAny],
            serializer_class=serializers.YourCustomSerializer,
        )
        def verify_and_register(self, request):
            # Check the user fields first, so a typo or a taken username does not use up a
            # one-time code
            user_serializer = serializers.YourUserSerializer(data=request.data)
            user_serializer.is_valid(raise_exception=True)

            # Returned, not raised: with ATOMIC_REQUESTS an exception would roll back the
            # failed attempt count along with the rest of the request
            phone_serializer = phone_serializers.SMSVerificationSerializer(data=request.data)
            if not phone_serializer.is_valid():
                return Response(phone_serializer.errors, status=400)

            user = services.create_user_account(**user_serializer.validated_data)

            return Response(user_serializer.data)

2. **Create serializers**

.. code-block:: python

    from django.contrib.auth import get_user_model
    from rest_framework import serializers
    from rest_framework.validators import UniqueValidator
    from phone_verify.serializers import SMSVerificationSerializer

    class YourUserSerializer(serializers.Serializer):
        username = serializers.CharField(
            max_length=150,
            validators=[UniqueValidator(get_user_model().objects.all())],
        )
        email = serializers.EmailField()
        password = serializers.CharField(write_only=True)

    class YourCustomSerializer(YourUserSerializer, SMSVerificationSerializer):
        pass

3. **Create service for user creation**

.. code-block:: python

    from django.contrib.auth import get_user_model

    def create_user_account(username, email, password, **extra):
        return get_user_model().objects.create_user(
            username=username,
            email=email,
            password=password,
            **extra,
        )

4. **Register viewset in urls.py**

.. code-block:: python

    from rest_framework.routers import SimpleRouter
    from yourapp.api import YourCustomViewSet

    # SimpleRouter: DefaultRouter also adds format suffix routes such as
    # /phone/register.json, which these actions do not accept
    router = SimpleRouter(trailing_slash=False)
    router.register('phone', YourCustomViewSet, basename='phone')
    urlpatterns = router.urls


Approach 2: Integration Without DRF (Using Django Views & Forms)
----------------------------------------------------------------

If you're using Django templates and standard views, you can integrate phone verification manually using the core service API.

This process happens in **two steps**:

1. First, the user submits their phone number to request a verification code.
2. Then, on a second form, they enter the code they received to verify their number and proceed with registration.

The two steps are linked by a session token. ``send_security_code_and_generate_session_token()``
returns it, and ``verify_security_code()`` needs it back, so stash it in the Django session
between the two requests.

1. **Forms**

.. code-block:: python

    from django import forms
    from django.contrib.auth import get_user_model
    from phonenumber_field.formfields import PhoneNumberField

    class PhoneRequestForm(forms.Form):
        phone_number = PhoneNumberField()

    class VerificationForm(forms.Form):
        phone_number = PhoneNumberField(widget=forms.HiddenInput)
        security_code = forms.CharField()
        username = forms.CharField(max_length=150)
        email = forms.EmailField()
        password = forms.CharField(widget=forms.PasswordInput)

        def clean_username(self):
            # Checked here, before the view uses up the code
            username = self.cleaned_data['username']
            if get_user_model().objects.filter(username=username).exists():
                raise forms.ValidationError('This username is taken.')
            return username

2. **Views**

.. code-block:: python

    from urllib.parse import urlencode

    from django.contrib import messages
    from django.contrib.auth import get_user_model
    from django.shortcuts import redirect, render

    from phone_verify.backends.base import BaseBackend
    from phone_verify.services import (
        send_security_code_and_generate_session_token,
        verify_security_code,
    )

    from .forms import PhoneRequestForm, VerificationForm

    def request_code_view(request):
        if request.method == 'POST':
            form = PhoneRequestForm(request.POST)
            if form.is_valid():
                phone = form.cleaned_data['phone_number']
                # Sends the SMS and returns the session token for this device.
                session_token = send_security_code_and_generate_session_token(phone)
                # Keep the token server-side so the verify step can reuse it.
                request.session['phone_verify_session_token'] = session_token
                # Encode the number: an unencoded '+' arrives as a space.
                return redirect('/verify/?' + urlencode({'phone_number': phone.as_e164}))
        else:
            form = PhoneRequestForm()
        return render(request, 'request_code.html', {'form': form})

    def verify_and_register_view(request):
        if request.method == 'POST':
            form = VerificationForm(request.POST)
            if form.is_valid():
                phone = form.cleaned_data['phone_number']
                code = form.cleaned_data['security_code']
                session_token = request.session.get('phone_verify_session_token')

                # Returns a (verification, status) tuple; status is a
                # BaseBackend constant.
                verification, status = verify_security_code(phone, code, session_token)
                if status == BaseBackend.SECURITY_CODE_VALID:
                    request.session.pop('phone_verify_session_token', None)
                    get_user_model().objects.create_user(
                        username=form.cleaned_data['username'],
                        email=form.cleaned_data['email'],
                        password=form.cleaned_data['password'],
                    )
                    return redirect('login')
                if status == BaseBackend.SECURITY_CODE_TOO_MANY_ATTEMPTS:
                    messages.error(request, 'Too many failed attempts. Request a new code.')
                else:
                    messages.error(request, 'That code is not valid.')
        else:
            phone = request.GET.get('phone_number', '')
            form = VerificationForm(initial={'phone_number': phone})
        return render(request, 'verify_and_register.html', {'form': form})

3. **Templates**

**request_code.html**

.. code-block:: html
    :force:

    <form method="post">
        {% csrf_token %}
        {{ form.as_p }}
        <button type="submit">Send Verification Code</button>
    </form>

**verify_and_register.html**

.. code-block:: html
    :force:

    <form method="post">
        {% csrf_token %}
        {{ form.as_p }}
        <button type="submit">Verify & Register</button>
    </form>


Save the Verified Number
------------------------

Once a code is accepted, save the number on your own user model. Do not look it up in
``SMSVerification`` later. The next ``register`` call for that number deletes its row, whoever
makes the call, and ``cleanup_phone_verifications`` deletes old rows.

----

Choose the approach that best fits your architecture. For APIs, use DRF. For standard form submissions, follow the manual integration path.

For sandbox or custom backend support, see the :doc:`customization` guide.
