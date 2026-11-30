from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase
from rest_framework.test import APIClient

from apps.system_setting.models import BankTransferInfo
from apps.user.models import User


class BankTransferInfoTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_public_api_returns_the_details(self):
        # The migration creates the details checkout showed before
        response = self.client.get("/api/bank-info/")
        self.assertEqual(response.status_code, 200)
        data = response.data["data"]
        self.assertEqual((data["bank_name"], data["account_name"], data["account_number"]), ("QNB", "theGillery", "2031145324500"))
        self.assertEqual((data["iban"], data["instapay_address"]), ("", ""))

    def test_admin_change_shows_in_the_api(self):
        info = BankTransferInfo.get_solo()
        info.bank_name, info.account_number, info.instapay_address = "CIB", "100012345678", "giftkhana@instapay"
        info.save()
        data = self.client.get("/api/bank-info/").data["data"]
        self.assertEqual((data["bank_name"], data["account_number"], data["instapay_address"]), ("CIB", "100012345678", "giftkhana@instapay"))

    def test_only_one_record(self):
        BankTransferInfo(bank_name="NBE", account_name="X", account_number="1").save()
        self.assertEqual(BankTransferInfo.objects.count(), 1)
        self.assertEqual(BankTransferInfo.get_solo().bank_name, "NBE")

    def test_not_set_up(self):
        BankTransferInfo.objects.all().delete()
        response = self.client.get("/api/bank-info/")
        self.assertEqual(response.status_code, 404)

    # Every admin page reads the site title, logo and favicon from AboutSystem
    @patch("project.unfold_config.get_about_system", return_value=SimpleNamespace(
        title="Gift Khana", logo=SimpleNamespace(url="/logo.png"), favicon=SimpleNamespace(url="/favicon.png")))
    def test_admin_page(self, _about):
        admin = User.objects.create_superuser(email="bank-admin@test.com", password="x-Test-2026!")
        self.client.force_login(admin)
        # The list goes straight to the single record's form
        response = self.client.get("/system_setting/banktransferinfo/")
        self.assertRedirects(response, "/system_setting/banktransferinfo/1/change/", fetch_redirect_response=False)
        response = self.client.get("/system_setting/banktransferinfo/1/change/")
        self.assertContains(response, "2031145324500")
        response = self.client.post("/system_setting/banktransferinfo/1/change/", {
            "bank_name": "Banque Misr", "account_name": "Gift Khana", "account_number": "555", "iban": "", "instapay_address": "",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(BankTransferInfo.get_solo().bank_name, "Banque Misr")
        # No add or delete once it exists
        self.assertEqual(self.client.get("/system_setting/banktransferinfo/add/").status_code, 403)
        self.assertEqual(self.client.get("/system_setting/banktransferinfo/1/delete/").status_code, 403)
