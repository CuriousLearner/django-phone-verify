# -*- coding: utf-8 -*-
from __future__ import absolute_import

# Third Party Stuff
import nexmo

# Local
from .base import BaseBackend


class NexmoBackend(BaseBackend):
    def __init__(self, **options):
        super().__init__(**options)

        # Lower case it just to be sure
        options = {key.lower(): value for key, value in options.items()}
        self._key = options.get("key", None)
        self._secret = options.get("secret", None)
        self._from = options.get("from", None)

        self.client = nexmo.Client(key=self._key, secret=self._secret)
        # Base of ClientError and ServerError, so a 5xx is logged like a 4xx.
        self.exception_class = nexmo.Error

    def send_sms(self, number, message):
        self.client.send_message({"from": self._from, "to": number, "text": message})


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
