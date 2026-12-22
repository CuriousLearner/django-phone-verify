import re

# Third Party Stuff
from vonage import Auth, HttpClientOptions, Vonage, VonageError
from vonage_sms import SmsMessage

# Local
from . import to_e164
from .base import BaseBackend, SandboxMixin

# What Vonage's default message type cannot carry: everything outside the GSM alphabet.
# https://developer.vonage.com/en/messaging/sms/guides/concatenation-and-encoding
NOT_GSM = re.compile(r"[^\x00-\x7F¡£¤¥§¿ÄÅÆÇÉÑÖØÜßàäåæèéìñòöøùüΓΔΘΛΞΠΣΦΨΩ€]|`")


class NexmoBackend(BaseBackend):
    def __init__(self, **options):
        super().__init__(**options)

        # Lower case it just to be sure
        options = {key.lower(): value for key, value in options.items()}
        self._key = options.get("key", None)
        self._secret = options.get("secret", None)
        self._from = options.get("from", None)

        # max_retries=0: the SDK otherwise retries a failed connection three times, each try
        # with its own timeout, so a provider that is down would hold the worker four times
        # as long.
        # pool_maxsize=1: also how often the SDK posts a request when Vonage hangs up without
        # an answer. With its default of 10, one code could go out as ten paid SMS.
        self.client = Vonage(
            Auth(api_key=self._key, api_secret=self._secret),
            HttpClientOptions(timeout=self.request_timeout, max_retries=0, pool_maxsize=1),
        )
        # Base of every error the SDK raises, for a rejected message as well as an HTTP error.
        self.exception_class = VonageError

    def send_sms(self, number, message):
        try:
            # Unicode fits 70 characters in one SMS, not 160, so only a text that needs it uses it.
            sms_type = "unicode" if NOT_GSM.search(message) else None
            self.client.sms.send(
                SmsMessage(to=str(to_e164(number)), from_=self._from, text=message, type=sms_type)
            )
        except (TypeError, LookupError, ValueError) as e:
            # What the SDK's own validation raises: for a missing sender, and for a reply
            # that is not the documented JSON, such as an error page from a proxy.
            raise VonageError(f"Could not send through Vonage: {e}") from e


class NexmoSandboxBackend(SandboxMixin, NexmoBackend):
    """Tests a Nexmo setup without sending any SMS."""
