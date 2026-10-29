import hashlib
import hmac
import logging
from decimal import Decimal, ROUND_HALF_UP

import requests
from decouple import config

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT = 15  # seconds

DEFAULT_BILLING = {
    "first_name": "Customer",
    "last_name": "User",
    "email": "customer@example.com",
    "phone_number": "+201000000000",
    "apartment": "NA",
    "floor": "NA",
    "street": "NA",
    "building": "NA",
    "shipping_method": "NA",
    "postal_code": "NA",
    "city": "Cairo",
    "country": "EG",
    "state": "NA",
}

# Order matters. Verify against Paymob's "Manage Callback" (HMAC) docs.
HMAC_FIELDS = (
    "amount_cents",
    "created_at",
    "currency",
    "error_occured",
    "has_parent_transaction",
    "id",
    "integration_id",
    "is_3d_secure",
    "is_auth",
    "is_capture",
    "is_refunded",
    "is_standalone_payment",
    "is_voided",
    "order.id",
    "owner",
    "pending",
    "source_data.pan",
    "source_data.sub_type",
    "source_data.type",
    "success",
)


class PaymobError(Exception):
    """Raised when a Paymob API call fails."""


class PaymobService:
    def __init__(self):
        self.base_url = config("PAYMOB_BASE_URL", default="https://accept.paymob.com").rstrip("/")
        self.mock = config("PAYMOB_MOCK", default=False, cast=bool)
        self.use_payment_link = config("PAYMOB_USE_PAYMENT_LINK", default=True, cast=bool)
        self.api_key = config("PAYMOB_API_KEY").strip()
        self.public_key = config("PAYMOB_PUBLIC_KEY", default="").strip()
        self.integration_id = int(config("PAYMOB_INTEGRATION_ID", default=0))
        self.iframe_id = config("PAYMOB_IFRAME_ID", default="").strip()
        self.hmac_secret = config("PAYMOB_HMAC_SECRET", default="").strip()
        self.return_url = config("PAYMOB_RETURN_URL", default="").strip()
        self.callback_url = config("PAYMOB_CALLBACK_URL", default="").strip()

    # ---------------------------------------------------------------- helpers
    @staticmethod
    def to_cents(amount):
        """Convert 19.99 -> 1999 without float rounding errors."""
        cents = Decimal(str(amount)) * 100
        return int(cents.quantize(Decimal("1"), rounding=ROUND_HALF_UP))

    def _post(self, endpoint, payload, headers=None):
        url = f"{self.base_url}/api/{endpoint.lstrip('/')}"
        try:
            response = requests.post(url, json=payload, headers=headers, timeout=REQUEST_TIMEOUT)
            response.raise_for_status()
            return response.json()
        except requests.HTTPError as exc:
            body = exc.response.text if exc.response is not None else ""
            status = exc.response.status_code if exc.response is not None else "?"
            logger.error("Paymob %s failed (HTTP %s): %s", endpoint, status, body)
            raise PaymobError(f"{endpoint} failed: {body}") from exc
        except (requests.RequestException, ValueError) as exc:
            logger.error("Paymob %s request error: %s", endpoint, exc)
            raise PaymobError(f"{endpoint} request error: {exc}") from exc

    # ------------------------------------------------------------------ steps
    def get_auth_token(self):
        data = self._post("auth/tokens", {"api_key": self.api_key})
        return self._require(data, "token", "auth/tokens")

    def register_order(self, auth_token, amount_cents, merchant_order_id, currency):
        data = self._post("ecommerce/orders", {
            "auth_token": auth_token,
            "delivery_needed": "false",
            "amount_cents": str(amount_cents),
            "currency": currency,
            "merchant_order_id": str(merchant_order_id),
            "items": [],
        })
        return str(self._require(data, "id", "ecommerce/orders"))

    def get_payment_key(self, auth_token, paymob_order_id, amount_cents, currency, billing_data=None):
        billing = dict(DEFAULT_BILLING)
        if isinstance(billing_data, dict):
            billing.update({k: v for k, v in billing_data.items() if v})

        data = self._post("acceptance/payment_keys", {
            "auth_token": auth_token,
            "amount_cents": str(amount_cents),
            "expiration": 3600,
            "order_id": str(paymob_order_id),
            "billing_data": billing,
            "currency": currency,
            "integration_id": self.integration_id,
            "lock_order_when_paid": "true",
        })
        return self._require(data, "token", "acceptance/payment_keys")

    def create_payment_link(self, auth_token, amount_cents, merchant_order_id, billing_data=None):
        """Creates a dynamic customer payment link via Paymob ecommerce/payment-links."""
        billing = dict(DEFAULT_BILLING)
        if isinstance(billing_data, dict):
            billing.update({k: v for k, v in billing_data.items() if v})

        # Payment links use live integration ID (e.g. 2580919)
        is_live = self.public_key.startswith("egy_pk_live") or (self.integration_id == 2580919)

        first_name = billing.get("first_name", "")
        last_name = billing.get("last_name", "")
        full_name = f"{first_name} {last_name}".strip() or "Customer"

        payload = {
            "is_live": is_live,
            "amount_cents": amount_cents,
            "payment_methods": [self.integration_id],
            "full_name": full_name,
            "email": billing.get("email", "customer@example.com"),
            "phone_number": billing.get("phone_number", "+201000000000"),
            "description": f"Order {merchant_order_id}",
        }
        if self.return_url:
            payload["redirection_url"] = self.return_url
        if self.callback_url:
            payload["notification_url"] = self.callback_url

        headers = {"Authorization": f"Bearer {auth_token}"}
        return self._post("ecommerce/payment-links", payload, headers=headers)

    def get_hosted_checkout_url(self, payment_token):
        return f"{self.base_url}/api/acceptance/iframes/{self.iframe_id}?payment_token={payment_token}"

    @staticmethod
    def _require(data, key, endpoint):
        value = data.get(key)
        if not value:
            raise PaymobError(f"{endpoint} response has no '{key}'")
        return value

    # ------------------------------------------------------------ public API
    def initiate_checkout(self, amount, merchant_order_id, billing_data=None, currency="EGP"):
        if self.mock:
            token = "mock_payment_key_token"
            return {
                "paymob_order_id": "1234567",
                "payment_token": token,
                "checkout_url": self.get_hosted_checkout_url(token),
            }

        amount_cents = self.to_cents(amount)
        auth_token = self.get_auth_token()

        if self.use_payment_link:
            link_data = self.create_payment_link(
                auth_token, amount_cents, merchant_order_id, billing_data=billing_data
            )
            paymob_order_id = str(link_data.get("order") or link_data.get("id"))
            checkout_url = link_data.get("shorten_url") or link_data.get("client_url")
            return {
                "paymob_order_id": paymob_order_id,
                "payment_token": str(link_data.get("id")),
                "checkout_url": checkout_url,
                "payment_link_id": link_data.get("id"),
            }

        paymob_order_id = self.register_order(auth_token, amount_cents, merchant_order_id, currency)
        payment_token = self.get_payment_key(
            auth_token, paymob_order_id, amount_cents, currency, billing_data=billing_data
        )
        return {
            "paymob_order_id": paymob_order_id,
            "payment_token": payment_token,
            "checkout_url": self.get_hosted_checkout_url(payment_token),
        }

    # ------------------------------------------------------------------ HMAC
    @staticmethod
    def _hmac_value(obj, path):
        value = obj
        for part in path.split("."):
            if not isinstance(value, dict):
                return ""
            value = value.get(part)
        if value is None:
            return ""
        if isinstance(value, bool):
            return "true" if value else "false"
        return str(value)

    @classmethod
    def verify_hmac(cls, data_dict, hmac_secret, received_hmac=None):
        """Verify a Paymob transaction callback.

        `received_hmac` is normally the ?hmac= query parameter of the callback.
        Fails closed: no secret configured -> reject.
        """
        if not hmac_secret:
            logger.error("PAYMOB_HMAC_SECRET is not configured; rejecting callback.")
            return False

        obj = data_dict.get("obj", data_dict)
        received_hmac = received_hmac or data_dict.get("hmac") or obj.get("hmac")
        if not received_hmac:
            return False

        message = "".join(cls._hmac_value(obj, field) for field in HMAC_FIELDS)
        calculated = hmac.new(
            hmac_secret.encode("utf-8"), message.encode("utf-8"), hashlib.sha512
        ).hexdigest()
        return hmac.compare_digest(calculated.lower(), received_hmac.lower())
