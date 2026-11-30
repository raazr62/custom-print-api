from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APITestCase

from apps.order_management.models import ShippingRate
from apps.psd_management.models import Product
from apps.user.models import User


class OrderItemImageTests(APITestCase):
    """Items added without a custom design (Add to Cart on the product page) show the product photo."""

    def setUp(self):
        ShippingRate.objects.update_or_create(region="Cairo", defaults={"price": Decimal("50.00"), "is_active": True})
        self.user = User.objects.create_user(email="buyer@test.com", password="pass12345")
        self.product = Product.objects.create(name="White Cap", price=Decimal("90.00"))
        self.product.thumbnail.save("cap_thumb.jpg", SimpleUploadedFile("cap_thumb.jpg", b"jpg-bytes"), save=True)
        self.client.force_authenticate(self.user)

    def tearDown(self):
        self.product.thumbnail.delete(save=False)

    def test_plain_add_to_cart_order_has_product_photo(self):
        # What the product page sends: no design, no previews
        self.client.post("/api/cart/add/", {"product_id": self.product.id, "quantity": 1, "size": "M"}, format="multipart")
        order = self.client.post("/api/orders/checkout/", {"shipping_region": "Cairo", "shipping_address": "x"}, format="json").data["data"]
        item = order["items"][0]
        self.assertEqual(item["generated_images"], [])
        self.assertTrue(item["thumbnail"].startswith("http://testserver/media/thumbnails/cap_thumb"), item["thumbnail"])
        # same in the orders list and the order details
        listed = self.client.get("/api/orders/").data["data"]
        listed = listed.get("results", listed) if isinstance(listed, dict) else listed
        self.assertEqual(listed[0]["items"][0]["thumbnail"], item["thumbnail"])
        detail = self.client.get(f"/api/orders/{order['order_number']}/").data["data"]
        self.assertEqual(detail["items"][0]["thumbnail"], item["thumbnail"])
