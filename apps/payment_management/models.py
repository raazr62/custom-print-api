import os
import uuid
from django.core.validators import FileExtensionValidator
from django.db import models
from django.utils import timezone
from django.conf import settings
from apps.order_management.models import Order


def transfer_proof_path(instance, filename):
    """Random file name: screenshots hold bank details, so the URL shouldn't be guessable."""
    ext = os.path.splitext(filename)[1].lower() or ".jpg"
    return f"transfer_proofs/{timezone.now():%Y/%m}/{uuid.uuid4().hex}{ext}"


class Transaction(models.Model):
    GATEWAY_CHOICES = [
        ('paymob', 'Paymob'),
        ('instapay', 'InstaPay / bank transfer'),
        ('stripe', 'Stripe'),
        ('sslcommerz', 'SSLCommerz'),
        ('bkash', 'bKash'),
        ('paypal', 'PayPal'),
        ('shurjopay', 'Shurjopay'),
        ('cash_on_delivery', 'Cash on Delivery'),
    ]

    STATUS_CHOICES = [
        ('initiated', 'Initiated'),
        ('pending', 'Pending'),
        ('successful', 'Successful'),
        ('failed', 'Failed'),
        ('refunded', 'Refunded'),
    ]

    transaction_id = models.CharField(max_length=100, unique=True, editable=False)
    order = models.ForeignKey(
        Order,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='transactions'
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='transactions'
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=10, default='USD')
    payment_gateway = models.CharField(max_length=50, choices=GATEWAY_CHOICES, default='stripe')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='initiated')
    gateway_response = models.JSONField(null=True, blank=True)
    # Paymob's own order id: its webhook refers to the payment by this id
    gateway_order_id = models.CharField(max_length=64, blank=True, default="", db_index=True)

    # InstaPay / bank transfer: what the customer sent as proof (the admin checks it)
    transfer_reference = models.CharField("Transaction number", max_length=100, blank=True, default="")
    transfer_screenshot = models.ImageField(
        "Transfer screenshot",
        upload_to=transfer_proof_path,
        blank=True,
        validators=[FileExtensionValidator(["jpg", "jpeg", "png", "webp"])],
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def save(self, *args, **kwargs):
        if not self.transaction_id:
            self.transaction_id = f"TRX-{uuid.uuid4().hex[:10].upper()}"
        super().save(*args, **kwargs)

    def mark_successful(self, response_data=None, changed_by=None, note=""):
        self.status = 'successful'
        if response_data:
            self.gateway_response = response_data
        self.save()

        # A paid order moves on to processing (only from "awaiting payment", never backwards).
        if self.order and self.order.status == Order.Status.PENDING_PAYMENT:
            self.order.set_status(
                Order.Status.PROCESSING,
                changed_by=changed_by,
                note=note or f"Paid via {self.get_payment_gateway_display()}",
            )

    def mark_failed(self, response_data=None):
        self.status = 'failed'
        if response_data:
            self.gateway_response = response_data
        self.save()

    def __str__(self):
        return f"Transaction {self.transaction_id} ({self.payment_gateway} - {self.status})"
