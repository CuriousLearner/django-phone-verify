# -*- coding: utf-8 -*-

# Local
from .base import BaseBackend


class ConsoleBackend(BaseBackend):
    """Writes each SMS to stdout instead of sending it. For local development only."""

    def send_sms(self, number, message):
        print(f"SMS to {number}: {message}")
