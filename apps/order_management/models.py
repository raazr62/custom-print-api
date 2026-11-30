import secrets
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.conf import settings
from apps.psd_management.models import Product


class Cart(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='carts'
    )
    session_key = models.CharField(max_length=255, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        if self.user:
            return f"Cart ({self.user})"
        return f"Cart (Session: {self.session_key})"

    @property
    def total_price(self):
        return sum(item.subtotal for item in self.items.all())


class CartItem(models.Model):
    cart = models.ForeignKey(Cart, related_name='items', on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='cart_items')
    quantity = models.PositiveIntegerField(default=1)
    
    # Size and measurement specifications
    size = models.CharField(max_length=50, null=True, blank=True)
    measurements = models.JSONField(null=True, blank=True)

    # User provided source images
    user_front_image = models.ImageField(upload_to='cart_user_images/', null=True, blank=True)
    user_back_image = models.ImageField(upload_to='cart_user_images/', null=True, blank=True)

    # Generated customized mockup images
    customized_image = models.ImageField(upload_to='cart_customized_images/', null=True, blank=True)
    customized_front_image = models.ImageField(upload_to='cart_customized_images/', null=True, blank=True)
    customized_back_image = models.ImageField(upload_to='cart_customized_images/', null=True, blank=True)
    generated_images = models.JSONField(default=list, blank=True, null=True)

    custom_details = models.JSONField(null=True, blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def unit_price(self):
        if self.price is not None:
            return self.price
        return self.product.price or 0

    @property
    def subtotal(self):
        return self.unit_price * self.quantity

    def __str__(self):
        return f"{self.quantity}x {self.product.name} in {self.cart}"


# Order numbers: 6 characters, uppercase letters + digits. Look-alike characters
# (0/O, 1/I/L) are left out so customers can read them back without mistakes.
ORDER_NUMBER_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
ORDER_NUMBER_LENGTH = 6


def generate_order_number():
    """Random 6-char code that always mixes letters and digits (so it never looks like a numeric id)."""
    while True:
        code = "".join(secrets.choice(ORDER_NUMBER_ALPHABET) for _ in range(ORDER_NUMBER_LENGTH))
        if any(c.isalpha() for c in code) and any(c.isdigit() for c in code):
            return code


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING_PAYMENT = 'pending_payment', 'Awaiting payment'
        PROCESSING = 'processing', 'Processing'
        OUT_FOR_DELIVERY = 'out_for_delivery', 'Out for delivery'
        DELIVERED = 'delivered', 'Delivered'
        CANCELLED = 'cancelled', 'Cancelled'

    STATUS_CHOICES = Status.choices

    class PaymentMethod(models.TextChoices):
        PAYMOB = 'paymob', 'Card (Paymob)'
        INSTAPAY = 'instapay', 'InstaPay / bank transfer'

    # Lifecycle: pending_payment -> processing -> out_for_delivery -> delivered.
    # Cancelling is possible until the order is delivered. Delivered / cancelled are final.
    ALLOWED_TRANSITIONS = {
        Status.PENDING_PAYMENT: {Status.PROCESSING, Status.CANCELLED},
        Status.PROCESSING: {Status.OUT_FOR_DELIVERY, Status.CANCELLED},
        Status.OUT_FOR_DELIVERY: {Status.DELIVERED, Status.CANCELLED},
        Status.DELIVERED: set(),
        Status.CANCELLED: set(),
    }

    order_number = models.CharField(max_length=50, unique=True, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='orders'
    )
    # Items + shipping: the amount the customer pays (and Paymob charges)
    total_price = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    shipping_region = models.CharField(max_length=100, blank=True, default="")
    shipping_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING_PAYMENT)
    # How the customer chose to pay at checkout (empty for orders placed before this was recorded)
    payment_method = models.CharField(max_length=20, choices=PaymentMethod.choices, blank=True, default="")
    shipping_address = models.TextField(null=True, blank=True)
    notes = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Status as stored in the DB, used to validate and log status changes.
        self._loaded_status = self.status if self.pk else None
        self._changed_by = None
        self._status_note = ""

    # ── lifecycle ──────────────────────────────────────────────────────────
    def can_transition_to(self, new_status):
        if new_status == self.status:
            return True
        return new_status in self.ALLOWED_TRANSITIONS.get(self.status, set())

    def set_status(self, new_status, changed_by=None, note=""):
        """The one supported way to move an order along. Raises ValidationError on an invalid move."""
        if new_status == self.status:
            return False
        if not self.can_transition_to(new_status):
            raise ValidationError(
                f"Order {self.order_number} cannot move from "
                f"'{self.get_status_display()}' to '{self.Status(new_status).label}'."
            )
        self.status = new_status
        self._changed_by = changed_by
        self._status_note = note
        self.save()
        return True

    def clean(self):
        # Runs for admin forms (change page and the editable status column in the list).
        super().clean()
        previous = self._loaded_status
        if previous and self.status != previous and self.status not in self.ALLOWED_TRANSITIONS.get(previous, set()):
            allowed = ", ".join(self.Status(s).label for s in self.ALLOWED_TRANSITIONS.get(previous, set())) or "none (final status)"
            raise ValidationError({
                'status': f"Cannot change from '{self.Status(previous).label}' to "
                          f"'{self.Status(self.status).label}'. Allowed next: {allowed}."
            })

    def save(self, *args, **kwargs):
        if not self.order_number:
            self.order_number = generate_order_number()
            while Order.objects.filter(order_number=self.order_number).exists():
                self.order_number = generate_order_number()
        status_changed = self._loaded_status != self.status
        super().save(*args, **kwargs)
        if status_changed:
            OrderStatusHistory.objects.create(
                order=self,
                status=self.status,
                changed_by=self._changed_by if getattr(self._changed_by, "pk", None) else None,
                note=self._status_note or "",
            )
        self._loaded_status = self.status
        self._changed_by = None
        self._status_note = ""

    def __str__(self):
        return f"Order {self.order_number} ({self.get_status_display()})"


def get_order_by_reference(reference, queryset=None):
    """
    Find an order by what a customer or the frontend sends: the order number
    (case-insensitive, an optional leading '#' ignored, old 'ORD-…' numbers still work)
    or, for all-digit input, the numeric id. Raises Order.DoesNotExist.
    """
    qs = queryset if queryset is not None else Order.objects.all()
    ref = str(reference or "").strip().lstrip("#").upper()
    if not ref:
        raise Order.DoesNotExist
    order = qs.filter(order_number=ref).first()
    if order is None and ref.isdigit():
        order = qs.filter(id=int(ref)).first()
    if order is None:
        raise Order.DoesNotExist
    return order


class OrderStatusHistory(models.Model):
    """One row per status an order entered: powers the order timeline and tracking page."""
    order = models.ForeignKey(Order, related_name='status_history', on_delete=models.CASCADE)
    status = models.CharField(max_length=20, choices=Order.Status.choices)
    note = models.CharField(max_length=255, blank=True)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='order_status_changes'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'id']
        verbose_name_plural = 'Order status history'

    def __str__(self):
        return f"{self.order.order_number} → {self.get_status_display()}"


class OrderItem(models.Model):
    order = models.ForeignKey(Order, related_name='items', on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True)
    product_name = models.CharField(max_length=255, null=True, blank=True)
    quantity = models.PositiveIntegerField(default=1)
    price = models.DecimalField(max_digits=10, decimal_places=2)

    # Size and measurement specifications
    size = models.CharField(max_length=50, null=True, blank=True)
    measurements = models.JSONField(null=True, blank=True)

    # User provided source images
    user_front_image = models.ImageField(upload_to='order_user_images/', null=True, blank=True)
    user_back_image = models.ImageField(upload_to='order_user_images/', null=True, blank=True)

    # Generated customized mockup images
    customized_image = models.ImageField(upload_to='order_customized_images/', null=True, blank=True)
    customized_front_image = models.ImageField(upload_to='order_customized_images/', null=True, blank=True)
    customized_back_image = models.ImageField(upload_to='order_customized_images/', null=True, blank=True)
    generated_images = models.JSONField(default=list, blank=True, null=True)

    custom_details = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def subtotal(self):
        return self.price * self.quantity

    def __str__(self):
        name = self.product_name or (self.product.name if self.product else "Product")
        return f"{self.quantity}x {name} (Order {self.order.order_number})"


class ShippingRate(models.Model):
    """Delivery charge per region (Cairo, Giza), set by the admin. Added to the order total at checkout."""

    region = models.CharField(max_length=100, unique=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])
    is_active = models.BooleanField(default=True, help_text="Untick to stop taking orders for this region.")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["region"]
        verbose_name = "Shipping rate"
        verbose_name_plural = "Shipping rates"

    def clean(self):
        from apps.user.delivery_areas import REGIONS

        if self.region not in REGIONS:
            raise ValidationError({"region": f"Choose one of: {', '.join(REGIONS)}."})

    def __str__(self):
        return f"{self.region}: {self.price} EGP"
