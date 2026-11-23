from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from apps.psd_management.models import Product
from apps.order_management.models import Order, OrderItem
from .models import Transaction


class PaymentManagementAPITestCase(APITestCase):

    def setUp(self):
        self.product = Product.objects.create(name="Custom Shirt", price=30.00)
        self.order = Order.objects.create(
            total_price=60.00,
            status='pending_payment',
            shipping_address="123 Main St, New York"
        )
        self.order_item = OrderItem.objects.create(
            order=self.order,
            product=self.product,
            product_name=self.product.name,
            quantity=2,
            price=30.00
        )

        self.initiate_url = reverse('payment-initiate')
        self.verify_url = reverse('payment-verify')
        self.webhook_url = reverse('payment-webhook')
        self.list_url = reverse('transaction-list')

    def test_01_initiate_payment(self):
        payload = {
            "order_id": self.order.order_number,
            "payment_gateway": "stripe",
            "currency": "USD"
        }
        response = self.client.post(self.initiate_url, data=payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(response.data.get('success'))
        trx_data = response.data['data']['transaction']
        self.assertTrue(trx_data['transaction_id'].startswith("TRX-"))
        self.assertEqual(float(trx_data['amount']), 60.00)
        self.assertEqual(trx_data['payment_gateway'], "stripe")
        self.assertEqual(trx_data['status'], "initiated")

    def test_02_verify_payment_updates_order_status(self):
        # Initiate payment first
        init_res = self.client.post(self.initiate_url, data={
            "order_id": self.order.id,
            "payment_gateway": "sslcommerz"
        }, format='json')
        trx_id = init_res.data['data']['transaction']['transaction_id']

        # Verify payment as successful
        verify_payload = {
            "transaction_id": trx_id,
            "status": "successful",
            "gateway_response": {"val_id": "2026082912345", "card_type": "VISA"}
        }
        verify_res = self.client.post(self.verify_url, data=verify_payload, format='json')
        self.assertEqual(verify_res.status_code, status.HTTP_200_OK)
        self.assertEqual(verify_res.data['data']['status'], "successful")

        # Verify Order status was automatically updated to 'processing'
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "processing")

    def test_03_payment_webhook(self):
        init_res = self.client.post(self.initiate_url, data={
            "order_id": self.order.order_number,
            "payment_gateway": "bkash"
        }, format='json')
        trx_id = init_res.data['data']['transaction']['transaction_id']

        # Send webhook event
        webhook_payload = {
            "transaction_id": trx_id,
            "status": "successful",
            "trx_ref": "BKASH987654321"
        }
        wb_res = self.client.post(self.webhook_url, data=webhook_payload, format='json')
        self.assertEqual(wb_res.status_code, status.HTTP_200_OK)

        trx = Transaction.objects.get(transaction_id=trx_id)
        self.assertEqual(trx.status, "successful")
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "processing")

    def test_04_get_transactions_list_and_detail(self):
        # Create transaction
        trx = Transaction.objects.create(
            order=self.order,
            amount=60.00,
            payment_gateway="paypal",
            status="successful"
        )

        # GET list
        list_res = self.client.get(self.list_url)
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(list_res.data['data']), 1)

        # GET detail
        detail_url = reverse('transaction-detail', kwargs={'trx_id': trx.transaction_id})
        detail_res = self.client.get(detail_url)
        self.assertEqual(detail_res.status_code, status.HTTP_200_OK)
        self.assertEqual(detail_res.data['data']['transaction_id'], trx.transaction_id)

    def test_05_paymob_initiation(self):
        payload = {
            "order_id": self.order.order_number,
            "payment_gateway": "paymob",
            "currency": "EGP"
        }
        response = self.client.post(self.initiate_url, data=payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(response.data.get('success'))
        data = response.data['data']
        self.assertEqual(data['payment_gateway'], "paymob")
        self.assertIn("paymob", data['checkout_url'])
