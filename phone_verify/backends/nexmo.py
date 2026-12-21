# -*- coding: utf-8 -*-
from __future__ import absolute_import

# Third Party Stuff
import nexmo
from requests.adapters import HTTPAdapter

# Local
from .base import BaseBackend


class _TimeoutAdapter(HTTPAdapter):
    """Gives every request a timeout. The nexmo SDK has no option for one."""

    def __init__(self, timeout):
        super().__init__()
        self.timeout = timeout

    def send(self, request, **kwargs):
        kwargs["timeout"] = self.timeout
        return super().send(request, **kwargs)


class NexmoBackend(BaseBackend):
    def __init__(self, **options):
        super().__init__(**options)

        # Lower case it just to be sure
        options = {key.lower(): value for key, value in options.items()}
        self._key = options.get("key", None)
        self._secret = options.get("secret", None)
        self._from = options.get("from", None)

        self.client = nexmo.Client(key=self._key, secret=self._secret)
        self.client.session.mount("https://", _TimeoutAdapter(self.request_timeout))
        # Base of ClientError and ServerError, so a 5xx is logged like a 4xx.
        self.exception_class = nexmo.Error

    def send_sms(self, number, message):
        response = self.client.send_message({"from": self._from, "to": number, "text": message})
        # Nexmo answers a rejected message with HTTP 200 and a non-zero status on the message.
        try:
            rejected = [part for part in response["messages"] if part["status"] != "0"]
        except (TypeError, KeyError) as e:
            # Not the documented JSON, such as an error page from a proxy.
            raise nexmo.Error(f"Unexpected reply from Nexmo: {response!r:.200}") from e
        if rejected:
            raise nexmo.Error(rejected[0].get("error-text", rejected[0]["status"]))


class NexmoSandboxBackend(NexmoBackend):
    def __init__(self, **options):
        super().__init__(**options)
        # Lower case it just to be sure
        options = {key.lower(): value for key, value in options.items()}
        self._token = options.get("sandbox_token", None)

    def generate_security_code(self):
        """
        Returns a fixed security code
        """
        return self._token

    def _should_bypass_code_check(self, security_code):
        """
        Sandbox mode: bypass code validation if the security code matches the sandbox token.
        This allows testing without real SMS while still enforcing brute force protection.
        """
        return security_code == self._token
