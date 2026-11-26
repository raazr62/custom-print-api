from rest_framework.test import APITestCase

from apps.user.models import Address, User

ADDRESS = {
    "label": "Home",
    "receiver_first_name": "Abdelrahman",
    "receiver_last_name": "Mohamed",
    "phone": "+20 100 123 4567",
    "building": "12",
    "street": "90 Street",
    "floor": "3",
    "apartment": "7",
    "city": "New Cairo",
    "region": "Cairo",
}


class AddressApiTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="owner@test.com", password="pass12345")
        self.other = User.objects.create_user(email="other@test.com", password="pass12345")
        self.client.force_authenticate(self.user)

    def add(self, **changes):
        response = self.client.post("/api/addresses/", {**ADDRESS, **changes}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return response.data["data"]

    def listed(self):
        response = self.client.get("/api/addresses/")
        self.assertEqual(response.status_code, 200)
        return response.data["data"]

    def test_requires_sign_in(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get("/api/addresses/").status_code, 401)

    def test_add_and_list(self):
        created = self.add()
        self.assertEqual(created["phone"], "01001234567")
        self.assertTrue(created["is_default"])  # the first address becomes the default
        self.assertEqual([a["id"] for a in self.listed()], [created["id"]])

    def test_required_fields_and_phone_are_checked(self):
        response = self.client.post("/api/addresses/", {**ADDRESS, "street": "   ", "phone": "abc"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("phone", response.data["errors"])
        response = self.client.post("/api/addresses/", {"label": "Work"}, format="json")
        self.assertEqual(response.status_code, 400)
        for field in ("building", "street", "floor", "apartment", "city", "region"):
            self.assertIn(field, response.data["errors"])

    def test_one_default_at_a_time(self):
        first = self.add()
        second = self.add(label="Work", is_default=True)
        addresses = self.listed()
        self.assertEqual([a["id"] for a in addresses if a["is_default"]], [second["id"]])
        self.assertEqual(addresses[0]["id"], second["id"])  # the default is listed first

        response = self.client.post(f"/api/addresses/{first['id']}/default/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual([a["id"] for a in response.data["data"] if a["is_default"]], [first["id"]])

    def test_edit(self):
        created = self.add()
        response = self.client.patch(f"/api/addresses/{created['id']}/", {"street": "  Road 9 ", "label": ""}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["data"]["street"], "Road 9")
        self.assertEqual(response.data["data"]["label"], "Home")
        self.assertEqual(response.data["data"]["building"], "12")  # untouched fields stay

    def test_deleting_the_default_promotes_another(self):
        first = self.add()
        second = self.add(label="Work")
        response = self.client.delete(f"/api/addresses/{first['id']}/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual([(a["id"], a["is_default"]) for a in response.data["data"]], [(second["id"], True)])

    def test_other_customers_addresses_are_invisible(self):
        theirs = Address.objects.create(user=self.other, **{**ADDRESS, "phone": ""})
        self.assertEqual(self.listed(), [])
        for method, url in (
            ("get", f"/api/addresses/{theirs.id}/"),
            ("patch", f"/api/addresses/{theirs.id}/"),
            ("delete", f"/api/addresses/{theirs.id}/"),
            ("post", f"/api/addresses/{theirs.id}/default/"),
        ):
            self.assertEqual(getattr(self.client, method)(url, {}, format="json").status_code, 404, (method, url))
        self.assertTrue(Address.objects.filter(pk=theirs.id).exists())

    def test_only_cairo_and_giza_areas(self):
        response = self.client.post("/api/addresses/", {**ADDRESS, "region": "Alexandria", "city": "Alexandria"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("region", response.data["errors"])
        response = self.client.post("/api/addresses/", {**ADDRESS, "region": "Giza", "city": "New Cairo"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("city", response.data["errors"])
        created = self.add(region="Giza", city="Sheikh Zayed – First District")
        # Changing only the region has to bring an area of that region with it
        response = self.client.patch(f"/api/addresses/{created['id']}/", {"region": "Cairo"}, format="json")
        self.assertEqual(response.status_code, 400)
        response = self.client.patch(f"/api/addresses/{created['id']}/", {"region": "Cairo", "city": "Maadi"}, format="json")
        self.assertEqual(response.status_code, 200)

    def test_mobile_is_required_and_egyptian(self):
        payload = {**ADDRESS}
        del payload["phone"]
        response = self.client.post("/api/addresses/", payload, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("phone", response.data["errors"])
        for bad in ("01312345678", "0101234567", "010123456789", "11012345678", "abc"):
            response = self.client.post("/api/addresses/", {**ADDRESS, "phone": bad}, format="json")
            self.assertEqual(response.status_code, 400, bad)
            self.assertIn("phone", response.data["errors"])
        for good, stored in (("010 1234 5678", "01012345678"), ("011-1234-5678", "01112345678"),
                             ("+201212345678", "01212345678"), ("01512345678", "01512345678")):
            self.assertEqual(self.add(phone=good)["phone"], stored)

    def test_floor_is_a_number(self):
        for bad in ("3rd", "ground", "", "1234"):
            response = self.client.post("/api/addresses/", {**ADDRESS, "floor": bad}, format="json")
            self.assertEqual(response.status_code, 400, bad)
            self.assertIn("floor", response.data["errors"])
        self.assertEqual(self.add(floor=" 0 ")["floor"], "0")

    def test_text_and_name_formats(self):
        # "Text/No" fields: letters and numbers, Arabic or English, with address punctuation
        created = self.add(building="12B", street="شارع التحرير 9", apartment="Apt. 4/2")
        self.assertEqual(created["street"], "شارع التحرير 9")
        for field in ("building", "street", "apartment"):
            for bad in ("!!!", "12 @ 3", "--", "😀"):
                response = self.client.post("/api/addresses/", {**ADDRESS, field: bad}, format="json")
                self.assertEqual(response.status_code, 400, (field, bad))
                self.assertIn(field, response.data["errors"])
        # names: letters only (optional), Arabic or English
        self.assertEqual(self.add(receiver_first_name="عبد الرحمن", receiver_last_name="O'Neil-Smith")["receiver_first_name"], "عبد الرحمن")
        for bad in ("Ahmed2", "123", "Ali!"):
            response = self.client.post("/api/addresses/", {**ADDRESS, "receiver_first_name": bad}, format="json")
            self.assertEqual(response.status_code, 400, bad)
            self.assertIn("receiver_first_name", response.data["errors"])
        self.assertEqual(self.add(receiver_first_name="", receiver_last_name="")["receiver_first_name"], "")

    def test_arabic_digits_accepted(self):
        created = self.add(phone="٠١٠١٢٣٤٥٦٧٨", floor="٣")
        self.assertEqual((created["phone"], created["floor"]), ("01012345678", "3"))

    def test_delivery_areas_list_is_public(self):
        self.client.force_authenticate(None)
        response = self.client.get("/api/delivery-areas/")
        self.assertEqual(response.status_code, 200)
        regions = response.data["data"]
        self.assertEqual([r["value"] for r in regions], ["Cairo", "Giza"])
        cairo_areas = [a["value"] for g in regions[0]["groups"] for a in g["areas"]]
        self.assertIn("New Cairo", cairo_areas)
        self.assertEqual(len(cairo_areas), len(set(cairo_areas)))
        self.assertEqual(regions[1]["ar"], "الجيزة")

    def test_limit(self):
        for _ in range(Address.MAX_PER_USER):
            self.add()
        response = self.client.post("/api/addresses/", ADDRESS, format="json")
        self.assertEqual(response.status_code, 400)
