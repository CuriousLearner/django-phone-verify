import weakref

# Third Party Stuff
from twilio.base.exceptions import TwilioException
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

        http_client = TwilioHttpClient(timeout=self.request_timeout)
        # The SDK's client refers to itself, so its connection would stay open until the garbage
        # collector runs. Every request makes a new client, and hundreds of connections pile up.
        weakref.finalize(self, http_client.session.close)
        self.client = TwilioRestClient(
            self._sid,
            self._secret,
            # Only needed when the two above belong to an API key. The SDK uses the SID otherwise.
            account_sid=options.get("account_sid"),
            http_client=http_client,
        )
        # Base of both errors the SDK raises for a rejected request, one per reply format.
        self.exception_class = TwilioException

    def send_sms(self, number, message):
        self.client.messages.create(to=to_e164(number), body=message, from_=self._from)


class TwilioSandboxBackend(SandboxMixin, TwilioBackend):
    """Tests a Twilio setup without sending any SMS."""
