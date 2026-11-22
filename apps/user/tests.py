from django.contrib.auth import get_user_model
from django.test import TestCase


class UsersManagersTests(TestCase):

    def test_create_user(self):
        User = get_user_model()
        user = User.objects.create_user(email="normal@user.com", password="foo")
        self.assertEqual(user.email, "normal@user.com")
        self.assertTrue(user.is_active)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        try:
            # username is None for the AbstractUser option
            # username does not exist for the AbstractBaseUser option
            self.assertIsNone(user.username)
        except AttributeError:
            pass
        with self.assertRaises(TypeError):
            User.objects.create_user()
        with self.assertRaises(TypeError):
            User.objects.create_user(email="")
        with self.assertRaises(ValueError):
            User.objects.create_user(email="", password="foo")

    def test_create_superuser(self):
        User = get_user_model()
        admin_user = User.objects.create_superuser(email="super@user.com", password="foo")
        self.assertEqual(admin_user.email, "super@user.com")
        self.assertTrue(admin_user.is_active)
        self.assertTrue(admin_user.is_staff)
        self.assertTrue(admin_user.is_superuser)
        try:
            # username is None for the AbstractUser option
            # username does not exist for the AbstractBaseUser option
            self.assertIsNone(admin_user.username)
        except AttributeError:
            pass
        with self.assertRaises(ValueError):
            User.objects.create_superuser(
                email="super@user.com", password="foo", is_superuser=False)

class ProfilePhoneTests(TestCase):
    """Phone number is stored and returned through profile-update / profile-get."""

    def setUp(self):
        from rest_framework.test import APIClient
        from apps.user.models import UserProfile

        self.user = get_user_model().objects.create_user(email="phone@user.com", password="foo12345")
        self.profile = UserProfile.objects.create(user=self.user, first_name="Phone", last_name="User",
                                                  linkedin="https://linkedin.com/in/x")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def update(self, payload):
        from django.urls import reverse
        return self.client.put(reverse("profile-update"), payload, format="json")

    def test_add_phone_is_normalised_and_returned(self):
        from django.urls import reverse
        res = self.update({"phone": "+880 1712-345 678"})
        self.assertEqual(res.status_code, 200, res.content)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.phone, "+8801712345678")
        got = self.client.get(reverse("profile-get")).json()["data"]
        self.assertEqual(got["phone"], "+8801712345678")

    def test_phone_only_update_keeps_other_fields(self):
        self.update({"phone": "01712345678"})
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.first_name, "Phone")
        self.assertEqual(self.profile.linkedin, "https://linkedin.com/in/x")

    def test_invalid_phone_rejected(self):
        for bad in ("abc123", "12345", "+1234567890123456", "++8801712345678"):
            with self.subTest(bad=bad):
                self.assertEqual(self.update({"phone": bad}).status_code, 400)

    def test_blank_phone_removes_number(self):
        self.update({"phone": "01712345678"})
        self.update({"phone": ""})
        self.profile.refresh_from_db()
        self.assertIsNone(self.profile.phone)
