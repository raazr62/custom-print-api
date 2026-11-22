from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APITestCase

from apps.psd_management.models import Product
from .models import ProductCategory, Wishlist


class WishlistAPITests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(email="buyer@example.com", password="pass12345")
        self.other_user = User.objects.create_user(email="other@example.com", password="pass12345")
        self.cap = Product.objects.create(name="White Cap", price="5.00")
        self.mug = Product.objects.create(name="Mug", price="20.00")
        self.list_url = reverse("wishlist")

    def item_url(self, product_id):
        return reverse("wishlist-item", args=[product_id])

    def test_requires_authentication(self):
        self.assertEqual(self.client.get(self.list_url).status_code, 401)
        self.assertEqual(self.client.post(self.list_url, {"product_id": self.cap.id}).status_code, 401)
        self.assertEqual(self.client.delete(self.item_url(self.cap.id)).status_code, 401)

    def test_empty_wishlist(self):
        self.client.force_authenticate(self.user)
        res = self.client.get(self.list_url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["data"], {"product_ids": [], "products": []})

    def test_add_product(self):
        self.client.force_authenticate(self.user)
        res = self.client.post(self.list_url, {"product_id": self.cap.id}, format="json")
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data["data"]["product_ids"], [self.cap.id])
        product = res.data["data"]["products"][0]
        self.assertEqual(product["name"], "White Cap")
        self.assertEqual(set(product), {"id", "name", "thumbnail", "price", "category"})
        self.assertIsNone(product["category"])

    def test_product_category_is_included(self):
        category = ProductCategory.objects.create(title="Create your own", product_category="create_your_own")
        self.cap.category = category
        self.cap.save()
        self.client.force_authenticate(self.user)
        res = self.client.post(self.list_url, {"product_id": self.cap.id}, format="json")
        self.assertEqual(res.data["data"]["products"][0]["category"], "create_your_own")

    def test_adding_twice_is_a_no_op(self):
        self.client.force_authenticate(self.user)
        self.client.post(self.list_url, {"product_id": self.cap.id}, format="json")
        res = self.client.post(self.list_url, {"product_id": self.cap.id}, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(Wishlist.objects.filter(user=self.user).count(), 1)

    def test_newest_first(self):
        self.client.force_authenticate(self.user)
        self.client.post(self.list_url, {"product_id": self.cap.id}, format="json")
        self.client.post(self.list_url, {"product_id": self.mug.id}, format="json")
        res = self.client.get(self.list_url)
        self.assertEqual(res.data["data"]["product_ids"], [self.mug.id, self.cap.id])

    def test_unknown_or_missing_product(self):
        self.client.force_authenticate(self.user)
        res = self.client.post(self.list_url, {"product_id": 999999}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("product_id", res.data["errors"])
        self.assertEqual(self.client.post(self.list_url, {}, format="json").status_code, 400)

    def test_remove_product(self):
        self.client.force_authenticate(self.user)
        self.client.post(self.list_url, {"product_id": self.cap.id}, format="json")
        res = self.client.delete(self.item_url(self.cap.id))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["data"]["product_ids"], [])
        # removing again is harmless
        self.assertEqual(self.client.delete(self.item_url(self.cap.id)).status_code, 200)

    def test_users_only_see_and_change_their_own_wishlist(self):
        Wishlist.objects.create(user=self.other_user, product=self.cap)
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.get(self.list_url).data["data"]["product_ids"], [])
        self.client.delete(self.item_url(self.cap.id))
        self.assertTrue(Wishlist.objects.filter(user=self.other_user, product=self.cap).exists())

    def test_deleting_product_removes_it_from_wishlists(self):
        Wishlist.objects.create(user=self.user, product=self.cap)
        self.cap.delete()
        self.assertFalse(Wishlist.objects.exists())
