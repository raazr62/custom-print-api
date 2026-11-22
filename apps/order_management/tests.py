from django.urls import reverse
from django.core.exceptions import ValidationError
from rest_framework import status
from rest_framework.test import APITestCase
from apps.psd_management.models import Product
from .models import Cart, CartItem, Order, OrderItem


class OrderManagementAPITestCase(APITestCase):

    def setUp(self):
        # Create 10 sample products
        self.products = []
        for i in range(1, 11):
            p = Product.objects.create(
                name=f"Product {i}",
                price=10.00 * i,
                is_top_selling=(i in [1, 2, 3])  # Products 1, 2, 3 manually marked as top selling
            )
            self.products.append(p)

        # Create orders to simulate genuine sales
        self.order = Order.objects.create(total_price=100.00, status='processing')
        # Product 4 sold 20 items, Product 5 sold 15 items
        OrderItem.objects.create(order=self.order, product=self.products[3], product_name="Product 4", quantity=20, price=40.00)
        OrderItem.objects.create(order=self.order, product=self.products[4], product_name="Product 5", quantity=15, price=50.00)

        self.top_selling_url = reverse('product-top-selling')

    def test_01_top_selling_products_api_structure(self):
        response = self.client.get(self.top_selling_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data.get('success'))
        data = response.data['data']

        # Must contain 'products' array
        self.assertIn('products', data)
        products_list = data['products']

        # Must not exceed 8 items
        self.assertLessEqual(len(products_list), 8)

        # Verify element structure: id, name, thumbnail, price
        first_item = products_list[0]
        self.assertIn('id', first_item)
        self.assertIn('name', first_item)
        self.assertIn('thumbnail', first_item)
        self.assertIn('price', first_item)

        returned_ids = [item['id'] for item in products_list]
        self.assertIn(self.products[0].id, returned_ids)
        self.assertIn(self.products[1].id, returned_ids)
        self.assertIn(self.products[2].id, returned_ids)
        self.assertIn(self.products[3].id, returned_ids)
        self.assertIn(self.products[4].id, returned_ids)

    def test_02_max_8_top_selling_admin_restriction(self):
        # Mark 8 products as top selling
        for p in self.products[3:8]:  # Now 1, 2, 3, 4, 5, 6, 7, 8 (total 8) are top selling
            p.is_top_selling = True
            p.save()

        self.assertEqual(Product.objects.filter(is_top_selling=True).count(), 8)

        # Try to mark a 9th product as top selling -> Should raise ValidationError
        p9 = self.products[8]
        p9.is_top_selling = True
        with self.assertRaises(ValidationError):
            p9.save()


import re as _re

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.forms import modelform_factory

from .models import OrderStatusHistory, get_order_by_reference

S = Order.Status


class OrderLifecycleTests(APITestCase):

    def setUp(self):
        cache.clear()  # reset throttling between tests
        User = get_user_model()
        self.owner = User.objects.create_user(email="owner@test.com", password="pass12345")
        self.other = User.objects.create_user(email="other@test.com", password="pass12345")
        self.product = Product.objects.create(name="Tote Bag", price=25.00)
        self.order = Order.objects.create(user=self.owner, total_price=50, shipping_address="Secret street 1")
        OrderItem.objects.create(order=self.order, product=self.product, product_name="Tote Bag", quantity=2, price=25)

    # ── order number ────────────────────────────────────────────────────
    def test_order_number_is_6_chars_letters_and_digits(self):
        for _ in range(30):
            number = Order.objects.create(total_price=1).order_number
            self.assertRegex(number, r"^[A-Z2-9]{6}$")
            self.assertTrue(_re.search(r"[A-Z]", number) and _re.search(r"\d", number))
            self.assertFalse(set(number) & set("01OIL"))

    def test_lookup_accepts_lowercase_and_hash(self):
        ref = self.order.order_number
        self.assertEqual(get_order_by_reference(f"  #{ref.lower()} "), self.order)
        self.assertEqual(get_order_by_reference(str(self.order.id)), self.order)

    # ── lifecycle ───────────────────────────────────────────────────────
    def test_new_order_awaits_payment_and_is_logged(self):
        self.assertEqual(self.order.status, S.PENDING_PAYMENT)
        self.assertEqual(list(self.order.status_history.values_list("status", flat=True)), [S.PENDING_PAYMENT])

    def test_full_lifecycle_is_logged_in_order(self):
        for status_ in (S.PROCESSING, S.OUT_FOR_DELIVERY, S.DELIVERED):
            self.order.set_status(status_, changed_by=self.owner)
        self.assertEqual(
            list(self.order.status_history.values_list("status", flat=True)),
            [S.PENDING_PAYMENT, S.PROCESSING, S.OUT_FOR_DELIVERY, S.DELIVERED],
        )

    def test_invalid_transitions_rejected(self):
        with self.assertRaises(ValidationError):
            self.order.set_status(S.DELIVERED)  # skipping steps
        self.order.set_status(S.CANCELLED)
        with self.assertRaises(ValidationError):
            self.order.set_status(S.PROCESSING)  # cancelled is final
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, S.CANCELLED)

    def test_admin_form_blocks_invalid_status_change(self):
        Form = modelform_factory(Order, fields=["status"])
        self.assertFalse(Form({"status": S.DELIVERED}, instance=Order.objects.get(pk=self.order.pk)).is_valid())
        self.assertTrue(Form({"status": S.PROCESSING}, instance=Order.objects.get(pk=self.order.pk)).is_valid())

    # ── customer API ────────────────────────────────────────────────────
    def test_owner_sees_order_with_timeline(self):
        self.order.set_status(S.PROCESSING)
        self.client.force_authenticate(self.owner)
        data = self.client.get(reverse("order-detail", args=[self.order.order_number])).data["data"]
        self.assertEqual(data["status_label"], "Processing")
        self.assertEqual(data["items_count"], 2)
        steps = {s["key"]: s for s in data["timeline"]}
        self.assertEqual([s["key"] for s in data["timeline"]], ["placed", "processing", "out_for_delivery", "delivered"])
        self.assertTrue(steps["processing"]["current"] and steps["processing"]["date"])
        self.assertFalse(steps["delivered"]["completed"])

    def test_other_user_cannot_see_order(self):
        self.client.force_authenticate(self.other)
        for ref in (self.order.order_number, str(self.order.id)):
            self.assertEqual(self.client.get(reverse("order-detail", args=[ref])).status_code, 404)
        self.assertEqual(self.client.get(reverse("order-list")).data["data"], [])

    def test_list_filter_by_status(self):
        self.client.force_authenticate(self.owner)
        url = reverse("order-list")
        self.assertEqual(len(self.client.get(url, {"status": "processing"}).data["data"]), 0)
        self.assertEqual(len(self.client.get(url, {"status": "pending_payment,processing"}).data["data"]), 1)

    # ── public tracking ─────────────────────────────────────────────────
    def test_anyone_can_track_by_order_number_without_personal_data(self):
        self.order.set_status(S.PROCESSING)
        self.order.set_status(S.OUT_FOR_DELIVERY)
        res = self.client.get(reverse("order-track", args=[self.order.order_number.lower()]),
                              HTTP_AUTHORIZATION="Bearer expired.or.invalid")
        self.assertEqual(res.status_code, 200)
        data = res.data["data"]
        self.assertEqual(data["status"], S.OUT_FOR_DELIVERY)
        self.assertEqual(data["items"], [{"name": "Tote Bag", "quantity": 2, "size": None}])
        flat = str(data)
        for private in ("Secret street", "owner@test.com", "total_price", "shipping_address"):
            self.assertNotIn(private, flat)

    def test_track_unknown_number_404(self):
        self.assertEqual(self.client.get(reverse("order-track", args=["ZZZ999"])).status_code, 404)

    def test_track_is_rate_limited(self):
        url = reverse("order-track", args=["ZZZ999"])
        codes = [self.client.get(url).status_code for _ in range(21)]
        self.assertEqual(codes[-1], 429)

    def test_cancelled_timeline_shows_reached_steps_then_cancelled(self):
        self.order.set_status(S.PROCESSING)
        self.order.set_status(S.CANCELLED)
        data = self.client.get(reverse("order-track", args=[self.order.order_number])).data["data"]
        self.assertEqual([s["key"] for s in data["timeline"]], ["placed", "processing", "cancelled"])
        self.assertTrue(data["timeline"][-1]["current"])
