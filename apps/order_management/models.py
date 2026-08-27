import uuid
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


class Order(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('processing', 'Processing'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    ]

    order_number = models.CharField(max_length=50, unique=True, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='orders'
    )
    total_price = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    shipping_address = models.TextField(null=True, blank=True)
    notes = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def save(self, *args, **kwargs):
        if not self.order_number:
            self.order_number = f"ORD-{uuid.uuid4().hex[:8].upper()}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Order {self.order_number} ({self.status})"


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
