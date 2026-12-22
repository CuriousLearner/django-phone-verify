# Third Party Stuff
from twilio.base.exceptions import TwilioRestException
from twilio.http.http_client import TwilioHttpClient
from twilio.rest import Client as TwilioRestClient

# Local
from . import to_e164
from .base import BaseBackend, SandboxMixin


class TwilioBackend(BaseBackend):
    def __init__(self, **options):
        super().__init__(**options)
        # Lower case it just to be sure
        options = {key.lower(): value for key, value in options.items()}
        self._sid = options.get("sid", None)
        self._secret = options.get("secret", None)  # auth_token
        self._from = options.get("from", None)

        self.client = TwilioRestClient(
            self._sid,
            self._secret,
            # Only needed when the two above belong to an API key. The SDK uses the SID otherwise.
            account_sid=options.get("account_sid"),
            http_client=TwilioHttpClient(timeout=self.request_timeout),
        )
        self.exception_class = TwilioRestException

    def send_sms(self, number, message):
        self.client.messages.create(to=to_e164(number), body=message, from_=self._from)


class TwilioSandboxBackend(SandboxMixin, TwilioBackend):
    """Tests a Twilio setup without sending any SMS."""
