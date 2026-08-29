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
