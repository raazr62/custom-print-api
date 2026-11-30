import hashlib
import hmac
import io
import os
import shutil
import tempfile
from decimal import Decimal
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from PIL import Image
from rest_framework.test import APITestCase

from apps.order_management.models import Cart, CartItem, Order, OrderStatusHistory, ShippingRate
from apps.psd_management.models import Product
from apps.user.models import User
from .models import Transaction
from .services.paymob_service import HMAC_FIELDS, PaymobService

HMAC_SECRET = "test-hmac-secret"
MEDIA = tempfile.mkdtemp(prefix="gk-test-media-")


def png(size=(40, 30)):
    buf = io.BytesIO()
    Image.new("RGB", size, (200, 30, 30)).save(buf, "PNG")
    return SimpleUploadedFile("transfer.png", buf.getvalue(), content_type="image/png")


def sign(obj):
    message = "".join(PaymobService._hmac_value(obj, field) for field in HMAC_FIELDS)
    return hmac.new(HMAC_SECRET.encode(), message.encode(), hashlib.sha512).hexdigest()


def paymob_callback(paymob_order_id, amount_cents, success=True, pending=False, merchant_order_id=None):
    obj = {
        "id": 900001, "pending": pending, "amount_cents": amount_cents, "success": success,
        "is_auth": False, "is_capture": False, "is_standalone_payment": True, "is_voided": False,
        "is_refunded": False, "is_3d_secure": True, "integration_id": 123, "has_parent_transaction": False,
        "owner": 1, "currency": "EGP", "created_at": "2026-11-30T10:00:00", "error_occured": False,
        "source_data": {"pan": "2346", "type": "card", "sub_type": "MasterCard"},
        "order": {"id": paymob_order_id, "merchant_order_id": merchant_order_id},
    }
    return {"type": "TRANSACTION", "obj": obj}


@override_settings(MEDIA_ROOT=MEDIA)
@patch.dict(os.environ, {"PAYMOB_HMAC_SECRET": HMAC_SECRET, "PAYMOB_MOCK": "True"})
class PaymentFlowTests(APITestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        ShippingRate.objects.update_or_create(region="Cairo", defaults={"price": Decimal("50.00"), "is_active": True})
        self.user = User.objects.create_user(email="buyer@test.com", password="pass12345")
        self.other = User.objects.create_user(email="other@test.com", password="pass12345")
        self.admin = User.objects.create_superuser(email="admin@test.com", password="pass12345")
        self.product = Product.objects.create(name="Mug", price=Decimal("100.00"))
        self.webhook_url = reverse("payment-webhook")

    # ---------------------------------------------------------------- helpers
    def checkout(self, **data):
        cart, _ = Cart.objects.get_or_create(user=self.user)
        CartItem.objects.create(cart=cart, product=self.product, quantity=1, price=self.product.price)
        self.client.force_authenticate(self.user)
        return self.client.post("/api/orders/checkout/", {"shipping_address": "Building: 1", "shipping_region": "Cairo", **data}, format="multipart")

    def paymob_order(self):
        order_number = self.checkout(payment_method="paymob").data["data"]["order_number"]
        response = self.client.post(reverse("payment-initiate"), {"order_id": order_number, "payment_gateway": "paymob"}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return Order.objects.get(order_number=order_number), Transaction.objects.get(transaction_id=response.data["data"]["transaction"]["transaction_id"])

    def send_callback(self, body, signature=None):
        self.client.force_authenticate(None)
        signature = sign(body["obj"]) if signature is None else signature
        return self.client.post(f"{self.webhook_url}?hmac={signature}" if signature else self.webhook_url, body, format="json")

    # ---------------------------------------------------------------- InstaPay / bank transfer
    def test_instapay_needs_a_number_or_screenshot(self):
        response = self.checkout(payment_method="instapay")
        self.assertEqual(response.status_code, 400)
        self.assertIn("transfer_reference", response.data["errors"])
        self.assertFalse(Order.objects.exists())

    def test_instapay_with_number_saves_proof_and_waits(self):
        response = self.checkout(payment_method="instapay", transfer_reference="  IPN-778899  ")
        self.assertEqual(response.status_code, 201, response.data)
        data = response.data["data"]
        self.assertEqual((data["status"], data["payment_method"], data["transfer_submitted"], data["transfer_reference"]),
                         ("pending_payment", "instapay", True, "IPN-778899"))
        trx = Transaction.objects.get(order__order_number=data["order_number"])
        self.assertEqual((trx.payment_gateway, trx.status, trx.amount, trx.user), ("instapay", "pending", Decimal("150.00"), self.user))
        # The customer already paid: "Payment under review", not "Awaiting payment" (also on public tracking)
        self.assertEqual((data["status_label"], data["payment_under_review"]), ("Payment under review", True))
        self.client.force_authenticate(None)
        tracked = self.client.get(f"/api/orders/track/{data['order_number']}/").data["data"]
        self.assertEqual((tracked["status"], tracked["status_label"], tracked["payment_under_review"]), ("pending_payment", "Payment under review", True))
        self.assertNotIn("transfer_reference", tracked)
        # Rejected by the admin -> back to "Awaiting payment"
        trx.mark_failed()
        tracked = self.client.get(f"/api/orders/track/{data['order_number']}/").data["data"]
        self.assertEqual((tracked["status_label"], tracked["payment_under_review"]), ("Awaiting payment", False))

    def test_instapay_with_screenshot(self):
        response = self.checkout(payment_method="instapay", transfer_screenshot=png())
        self.assertEqual(response.status_code, 201, response.data)
        trx = Transaction.objects.get(order__order_number=response.data["data"]["order_number"])
        self.assertTrue(trx.transfer_screenshot.name.startswith("transfer_proofs/"))
        self.assertNotIn("transfer", os.path.basename(trx.transfer_screenshot.name))  # random file name
        self.assertTrue(os.path.exists(trx.transfer_screenshot.path))

    def test_instapay_rejects_non_images_and_big_files(self):
        fake = SimpleUploadedFile("proof.png", b"not an image", content_type="image/png")
        response = self.checkout(payment_method="instapay", transfer_screenshot=fake)
        self.assertEqual(response.status_code, 400)
        self.assertIn("transfer_screenshot", response.data["errors"])
        with patch("apps.order_management.serializers.MAX_TRANSFER_SCREENSHOT_MB", 0):
            response = self.checkout(payment_method="instapay", transfer_screenshot=png())
        self.assertEqual(response.status_code, 400)
        self.assertIn("smaller than", str(response.data["errors"]["transfer_screenshot"]))
        self.assertFalse(Order.objects.exists())

    def test_paymob_checkout_ignores_transfer_fields(self):
        response = self.checkout(payment_method="paymob", transfer_reference="X")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["data"]["payment_method"], "paymob")
        self.assertFalse(Transaction.objects.exists())

    def test_admin_confirms_transfer_from_order_list(self):
        order = Order.objects.get(order_number=self.checkout(payment_method="instapay", transfer_reference="A1").data["data"]["order_number"])
        order.items.update(size="M", measurements={"chest": "<b>40</b>"})
        self.client.force_login(self.admin)
        with patch("project.unfold_config.get_about_system") as about:
            about.return_value.title = "Gift Khana"
            # the order page opens (items with measurements, blank item row) and shows the proof
            page = self.client.get(f"/order_management/order/{order.pk}/change/")
            self.assertContains(page, "A1")
            self.assertContains(page, "&quot;chest&quot;")
            self.assertNotContains(page, "<b>40</b>")  # customer text is escaped
            response = self.client.post("/order_management/order/", {"action": "confirm_transfer", "_selected_action": [order.pk]})
        self.assertEqual(response.status_code, 302)
        order.refresh_from_db()
        self.assertEqual(order.status, "processing")
        self.assertEqual(order.transactions.get().status, "successful")
        last = OrderStatusHistory.objects.filter(order=order).latest("created_at")
        self.assertEqual((last.status, last.changed_by), ("processing", self.admin))
        self.assertIn("InstaPay transfer confirmed", last.note)

    def test_admin_setting_processing_marks_transfer_received(self):
        from django.contrib.admin.sites import site
        from django.test import RequestFactory
        order = Order.objects.get(order_number=self.checkout(payment_method="instapay", transfer_reference="B2").data["data"]["order_number"])
        request = RequestFactory().post("/")
        request.user = self.admin
        order.status = "processing"
        site._registry[Order].save_model(request, order, None, True)
        self.assertEqual(order.transactions.get().status, "successful")
        # ... and cancelling an order rejects a transfer still waiting
        other = Order.objects.get(order_number=self.checkout(payment_method="instapay", transfer_reference="C3").data["data"]["order_number"])
        other.status = "cancelled"
        site._registry[Order].save_model(request, other, None, True)
        self.assertEqual(other.transactions.get().status, "failed")

    # ---------------------------------------------------------------- Paymob
    def test_paymob_payment_stored_with_its_order_id(self):
        order, trx = self.paymob_order()
        self.assertEqual(trx.gateway_order_id, "1234567")  # PAYMOB_MOCK
        self.assertEqual(order.payment_method, "paymob")

    def test_webhook_success_moves_order_to_processing(self):
        order, trx = self.paymob_order()
        response = self.send_callback(paymob_callback("1234567", 15000))
        self.assertEqual(response.status_code, 200, response.data)
        trx.refresh_from_db(); order.refresh_from_db()
        self.assertEqual((trx.status, order.status), ("successful", "processing"))
        self.assertEqual(OrderStatusHistory.objects.filter(order=order).latest("created_at").note, "Paid by card (Paymob)")
        # Paymob retries: nothing changes, no extra history
        count = OrderStatusHistory.objects.filter(order=order).count()
        self.assertEqual(self.send_callback(paymob_callback("1234567", 15000)).data["data"]["result"], "already_paid")
        # A later failure notice never undoes a payment
        self.send_callback(paymob_callback("1234567", 15000, success=False))
        trx.refresh_from_db()
        self.assertEqual((trx.status, OrderStatusHistory.objects.filter(order=order).count()), ("successful", count))

    def test_webhook_by_our_reference(self):
        order, trx = self.paymob_order()
        body = paymob_callback("999", 15000, merchant_order_id=trx.transaction_id)
        self.assertEqual(self.send_callback(body).status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, "processing")

    def test_webhook_requires_a_valid_hmac(self):
        order, trx = self.paymob_order()
        body = paymob_callback("1234567", 15000)
        self.assertEqual(self.send_callback(body, signature="").status_code, 403)          # none
        self.assertEqual(self.send_callback(body, signature="0" * 128).status_code, 403)   # wrong
        tampered = paymob_callback("1234567", 15000)
        signature = sign(paymob_callback("1234567", 15000, success=False)["obj"])
        self.assertEqual(self.send_callback(tampered, signature=signature).status_code, 403)
        # the old insecure body format no longer works either
        self.client.force_authenticate(None)
        self.assertEqual(self.client.post(self.webhook_url, {"transaction_id": trx.transaction_id, "status": "successful"}, format="json").status_code, 403)
        trx.refresh_from_db(); order.refresh_from_db()
        self.assertEqual((trx.status, order.status), ("initiated", "pending_payment"))

    def test_webhook_failed_pending_and_wrong_amount(self):
        order, trx = self.paymob_order()
        self.assertEqual(self.send_callback(paymob_callback("1234567", 15000, success=False, pending=True)).data["data"]["result"], "pending")
        trx.refresh_from_db()
        self.assertEqual(trx.status, "initiated")
        self.assertEqual(self.send_callback(paymob_callback("1234567", 100)).data["data"]["result"], "amount_mismatch")
        trx.refresh_from_db(); order.refresh_from_db()
        self.assertEqual((trx.status, order.status), ("failed", "pending_payment"))
        order2, trx2 = self.paymob_order()
        Transaction.objects.filter(pk=trx.pk).update(gateway_order_id="other")
        self.assertEqual(self.send_callback(paymob_callback("1234567", 15000, success=False)).data["data"]["result"], "failed")
        trx2.refresh_from_db(); order2.refresh_from_db()
        self.assertEqual((trx2.status, order2.status), ("failed", "pending_payment"))

    def test_webhook_unknown_payment_and_token_callbacks(self):
        self.assertEqual(self.send_callback(paymob_callback("555", 15000)).status_code, 404)
        self.client.force_authenticate(None)
        response = self.client.post(self.webhook_url, {"type": "TOKEN", "obj": {"token": "x"}}, format="json")
        self.assertEqual(response.status_code, 200)

    def test_payment_only_for_own_unpaid_order(self):
        order_number = self.checkout(payment_method="paymob").data["data"]["order_number"]
        self.client.force_authenticate(self.other)
        response = self.client.post(reverse("payment-initiate"), {"order_id": order_number, "payment_gateway": "paymob"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.client.force_authenticate(self.user)
        response = self.client.post(reverse("payment-initiate"), {"order_id": order_number, "payment_gateway": "instapay"}, format="json")
        self.assertEqual(response.status_code, 400)  # InstaPay goes through checkout with proof
        Order.objects.filter(order_number=order_number).update(status="processing")
        response = self.client.post(reverse("payment-initiate"), {"order_id": order_number, "payment_gateway": "paymob"}, format="json")
        self.assertEqual(response.status_code, 400)

    # ---------------------------------------------------------------- who can see / change payments
    def test_verify_is_admin_only(self):
        order, trx = self.paymob_order()
        body = {"transaction_id": trx.transaction_id, "status": "successful"}
        self.client.force_authenticate(None)
        self.assertIn(self.client.post(reverse("payment-verify"), body, format="json").status_code, (401, 403))
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.post(reverse("payment-verify"), body, format="json").status_code, 403)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.post(reverse("payment-verify"), body, format="json").status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, "processing")

    def test_transactions_are_private(self):
        self.checkout(payment_method="instapay", transfer_reference="MINE")
        self.client.force_authenticate(None)
        self.assertIn(self.client.get(reverse("transaction-list")).status_code, (401, 403))
        trx = Transaction.objects.get()
        detail = reverse("transaction-detail", kwargs={"trx_id": trx.transaction_id})
        self.assertEqual(self.client.get(detail).status_code, 404)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(reverse("transaction-list")).data["data"], [])
        self.assertEqual(self.client.get(detail).status_code, 404)
        self.client.force_authenticate(self.user)
        self.assertEqual([t["transfer_reference"] for t in self.client.get(reverse("transaction-list")).data["data"]], ["MINE"])
        self.assertEqual(self.client.get(detail).status_code, 200)
