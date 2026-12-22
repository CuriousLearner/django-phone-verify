# Third Party Stuff
from vonage import Auth, HttpClientOptions, Vonage, VonageError
from vonage_sms import SmsMessage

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

        # max_retries=0: the SDK otherwise retries a failed connection three times, each try
        # with its own timeout, so a provider that is down would hold the worker four times
        # as long.
        self.client = Vonage(
            Auth(api_key=self._key, api_secret=self._secret),
            HttpClientOptions(timeout=self.request_timeout, max_retries=0),
        )
        # Base of every error the SDK raises, for a rejected message as well as an HTTP error.
        self.exception_class = VonageError

    def send_sms(self, number, message):
        try:
            self.client.sms.send(SmsMessage(to=str(number), from_=self._from, text=message))
        except (TypeError, LookupError, ValueError) as e:
            # What the SDK's own validation raises: for a missing sender, and for a reply
            # that is not the documented JSON, such as an error page from a proxy.
            raise VonageError(f"Could not send through Vonage: {e}") from e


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
