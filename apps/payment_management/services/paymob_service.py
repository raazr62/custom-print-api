import hashlib
import hmac
import json
import urllib.request
from decouple import config


class PaymobService:
    BASE_URL = "https://accept.paymob.com/api"

    def __init__(self):
        self.api_key = config('PAYMOB_API_KEY', default='')
        self.public_key = config('PAYMOB_PUBLIC_KEY', default='')
        self.secret_key = config('PAYMOB_SECRET_KEY', default='')
        self.integration_id = str(config('PAYMOB_INTEGRATION_ID', default='6020369')).strip()
        if not self.integration_id or self.integration_id in ['your_paymob_integration_id_here', '1183786', '2573332']:
            self.integration_id = '6020369'

        self.iframe_id = str(config('PAYMOB_IFRAME_ID', default='446386')).strip()
        if not self.iframe_id or self.iframe_id == 'your_paymob_iframe_id_here':
            self.iframe_id = '446386'

        self.hmac_secret = config('PAYMOB_HMAC_SECRET', default='')

    def _post_request(self, endpoint, payload):
        url = f"{self.BASE_URL}/{endpoint.lstrip('/')}"
        data = json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(
            url,
            data=data,
            headers={'Content-Type': 'application/json'}
        )
        try:
            with urllib.request.urlopen(req) as res:
                return json.loads(res.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            err_body = e.read().decode('utf-8', errors='ignore')
            print(f"[Paymob Error] {endpoint} (HTTP {e.code}): {err_body}")
            raise Exception(f"Paymob {endpoint} failed: {err_body}")
        except Exception as e:
            print(f"[Paymob Error] {endpoint}: {str(e)}")
            raise
    
    # Step 1: Obtain Paymob Auth Token
    def get_auth_token(self):
        if not self.api_key or self.api_key == 'your_paymob_api_key_here':
            return "mock_paymob_auth_token"

        res = self._post_request("auth/tokens", {"api_key": self.api_key})
        return res.get("token")

    # Step 2: Register Order with Paymob
    def register_order(self, auth_token, amount_cents, merchant_order_id, currency="EGP"):
        if auth_token == "mock_paymob_auth_token":
            return "1234567"

        payload = {
            "auth_token": auth_token,
            "delivery_needed": "false",
            "amount_cents": str(int(amount_cents)),
            "currency": currency,
            "merchant_order_id": str(merchant_order_id),
            "items": []
        }
        res = self._post_request("ecommerce/orders", payload)
        return str(res.get("id"))

    # Step 3: Get Payment Key Token
    def get_payment_key(self, auth_token, paymob_order_id, amount_cents, billing_data=None, currency="EGP"):
        if auth_token == "mock_paymob_auth_token":
            return "mock_payment_key_token"

        default_billing = {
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
            "state": "NA"
        }

        if billing_data and isinstance(billing_data, dict):
            default_billing.update({k: v for k, v in billing_data.items() if v})

        payload = {
            "auth_token": auth_token,
            "amount_cents": str(int(amount_cents)),
            "expiration": 3600,
            "order_id": str(paymob_order_id),
            "billing_data": default_billing,
            "currency": currency,
            "integration_id": int(self.integration_id) if str(self.integration_id).isdigit() else 2573332,
            "lock_order_when_paid": "true"
        }
        res = self._post_request("acceptance/payment_keys", payload)
        return res.get("token")

    # Construct Paymob Hosted Checkout / iFrame URL
    def get_hosted_checkout_url(self, payment_token):
        iframe = self.iframe_id if self.iframe_id and self.iframe_id != 'your_paymob_iframe_id_here' else '446386'
        return f"https://accept.paymob.com/api/acceptance/iframes/{iframe}?payment_token={payment_token}"

    # Full Paymob 3-step checkout initiation handshake
    def initiate_checkout(self, amount, merchant_order_id, billing_data=None, currency="EGP"):
        amount_cents = int(float(amount) * 100)
        auth_token = self.get_auth_token()
        paymob_order_id = self.register_order(auth_token, amount_cents, merchant_order_id, currency=currency)
        payment_token = self.get_payment_key(auth_token, paymob_order_id, amount_cents, billing_data=billing_data, currency=currency)
        checkout_url = self.get_hosted_checkout_url(payment_token)

        return {
            "paymob_order_id": paymob_order_id,
            "payment_token": payment_token,
            "checkout_url": checkout_url
        }

    # Verify Paymob HMAC SHA512 signature
    @staticmethod
    def verify_hmac(data_dict, hmac_secret):
        
        if not hmac_secret or hmac_secret == 'your_paymob_hmac_secret_here':
            return True

        # Paymob HMAC field concatenation order as specified in official docs:
        fields = [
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
            "order.id",
            "owner",
            "pending",
            "source_data.pan",
            "source_data.sub_type",
            "source_data.type",
            "success"
        ]

        obj = data_dict.get('obj', data_dict)
        received_hmac = data_dict.get('hmac') or obj.get('hmac')

        if not received_hmac:
            return False

        concatenated_string = ""
        for field in fields:
            parts = field.split('.')
            val = obj
            for p in parts:
                if isinstance(val, dict):
                    val = val.get(p)
                else:
                    val = None
                    break

            if isinstance(val, bool):
                val_str = "true" if val else "false"
            elif val is None:
                val_str = ""
            else:
                val_str = str(val)

            concatenated_string += val_str

        calculated_hmac = hmac.new(
            hmac_secret.encode('utf-8'),
            concatenated_string.encode('utf-8'),
            hashlib.sha512
        ).hexdigest()

        return hmac.compare_digest(calculated_hmac.lower(), received_hmac.lower())
