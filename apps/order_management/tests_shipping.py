from decimal import Decimal
from unittest.mock import patch

from rest_framework.test import APITestCase

from apps.order_management.models import Cart, CartItem, Order, ShippingRate
from apps.psd_management.models import Product
from apps.user.models import User


class ShippingRateTests(APITestCase):
    def setUp(self):
        # 0005 creates Cairo and Giza at 85; set known prices
        ShippingRate.objects.update_or_create(region="Cairo", defaults={"price": Decimal("60.00"), "is_active": True})
        ShippingRate.objects.update_or_create(region="Giza", defaults={"price": Decimal("75.50"), "is_active": True})
        self.user = User.objects.create_user(email="buyer@test.com", password="pass12345")
        self.admin = User.objects.create_user(email="admin@test.com", password="pass12345")
        self.admin.is_staff = True
        self.admin.save()
        self.product = Product.objects.create(name="Mug", price=Decimal("100.00"))

    def fill_cart(self, quantity=2):
        cart, _ = Cart.objects.get_or_create(user=self.user)
        CartItem.objects.create(cart=cart, product=self.product, quantity=quantity, price=self.product.price)
        return cart

    def checkout(self, **data):
        self.client.force_authenticate(self.user)
        return self.client.post("/api/orders/checkout/", {"shipping_address": "Building: 1", **data}, format="json")

    def test_public_list(self):
        response = self.client.get("/api/shipping-rates/")
        self.assertEqual(response.status_code, 200)
        rates = {r["region"]: r["price"] for r in response.data["data"]}
        self.assertEqual(rates, {"Cairo": "60.00", "Giza": "75.50"})
        self.assertEqual(response.data["data"][1]["region_ar"], "الجيزة")

    def test_inactive_region_hidden_and_not_orderable(self):
        ShippingRate.objects.filter(region="Giza").update(is_active=False)
        regions = [r["region"] for r in self.client.get("/api/shipping-rates/").data["data"]]
        self.assertEqual(regions, ["Cairo"])
        self.fill_cart()
        response = self.checkout(shipping_region="Giza")
        self.assertEqual(response.status_code, 400)
        self.assertIn("shipping_region", response.data["errors"])

    def test_checkout_adds_the_regions_fee_to_the_total(self):
        self.fill_cart(quantity=2)  # 200.00 of items
        response = self.checkout(shipping_region="Giza")
        self.assertEqual(response.status_code, 201, response.data)
        data = response.data["data"]
        self.assertEqual((data["items_total"], data["shipping_fee"], data["total_price"]), ("200.00", "75.50", "275.50"))
        self.assertEqual(data["shipping_region"], "Giza")
        order = Order.objects.get(order_number=data["order_number"])
        self.assertEqual(order.total_price, Decimal("275.50"))

    def test_fee_comes_from_the_server_not_the_browser(self):
        self.fill_cart(quantity=1)
        response = self.checkout(shipping_region="Cairo", shipping_fee="0", total_price="1")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["data"]["total_price"], "160.00")

    def test_region_is_required(self):
        self.fill_cart()
        for data in ({}, {"shipping_region": "Alexandria"}):
            response = self.checkout(**data)
            self.assertEqual(response.status_code, 400, data)
            self.assertIn("shipping_region", response.data["errors"])
        self.assertFalse(Order.objects.exists())

    def test_admin_sets_a_price(self):
        self.client.force_authenticate(self.admin)
        response = self.client.patch("/api/shipping-rates/Cairo/", {"price": "90.00"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(ShippingRate.objects.get(region="Cairo").price, Decimal("90.00"))
        response = self.client.patch("/api/shipping-rates/Cairo/", {"price": "-5"}, format="json")
        self.assertEqual(response.status_code, 400)
        response = self.client.patch("/api/shipping-rates/Alexandria/", {"price": "10"}, format="json")
        self.assertEqual(response.status_code, 404)
        # the new price applies to the next order
        self.fill_cart(quantity=1)
        self.assertEqual(self.checkout(shipping_region="Cairo").data["data"]["total_price"], "190.00")

    def test_only_admins_can_set_prices(self):
        for user in (None, self.user):
            self.client.force_authenticate(user)
            response = self.client.patch("/api/shipping-rates/Cairo/", {"price": "1.00"}, format="json")
            self.assertIn(response.status_code, (401, 403))
        self.assertEqual(ShippingRate.objects.get(region="Cairo").price, Decimal("60.00"))

    def test_payment_amount_includes_shipping(self):
        self.fill_cart(quantity=1)
        order_number = self.checkout(shipping_region="Giza").data["data"]["order_number"]
        self.client.force_authenticate(self.user)
        response = self.client.post(
            "/api/payments/initiate/", {"order_id": order_number, "payment_gateway": "cash_on_delivery"}, format="json"
        )
        self.assertIn(response.status_code, (200, 201), response.data)
        self.assertEqual(Decimal(str(response.data["data"]["transaction"]["amount"])), Decimal("175.50"))

    def test_paymob_is_asked_for_items_plus_shipping(self):
        self.fill_cart(quantity=3)  # 300 + Cairo 60
        order_number = self.checkout(shipping_region="Cairo").data["data"]["order_number"]
        with patch("apps.payment_management.views.PaymobService") as service:
            service.return_value.initiate_checkout.return_value = {"checkout_url": "https://paymob.test/pay"}
            response = self.client.post(
                "/api/payments/initiate/", {"order_id": order_number, "payment_gateway": "paymob"}, format="json"
            )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(service.return_value.initiate_checkout.call_args.kwargs["amount"], Decimal("360.00"))
