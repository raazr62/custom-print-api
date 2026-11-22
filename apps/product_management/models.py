from django.conf import settings
from django.db import models

# Product Category
class ProductCategory(models.Model):
    PRODUCT_CATEGORY_CHOICES = [
        ('create_your_own', 'Create Your Own'),
        ('ready_made_gifts', 'Ready Made Gifts'),
        ('shop_by_design', 'Shop by Design'),
        ('home_decoration', 'Home Decoration'),
        ('gadgets_and_accessories', 'Gadgets and Accessories')
    ]
    title = models.CharField(max_length=255, null=True, blank=True)
    description = models.CharField(max_length=255, null=True, blank=True)
    product_category = models.CharField(max_length=255, choices=PRODUCT_CATEGORY_CHOICES, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return self.title

# Product table in psd_management app will have a foreign key to this ProductCategory model.

# Product Image
class ProductImage(models.Model):
    product = models.ForeignKey('psd_management.Product', related_name='product_images', on_delete=models.CASCADE)
    image = models.ImageField(upload_to='product_images/', null=True, blank=True)
    order = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['order']

    def __str__(self):
        return f"Image for {self.product.name}"


# Wishlist (a user's favorite products)
class Wishlist(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, related_name='wishlist_items', on_delete=models.CASCADE)
    product = models.ForeignKey('psd_management.Product', related_name='wishlisted_by', on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(fields=['user', 'product'], name='unique_wishlist_user_product'),
        ]

    def __str__(self):
        return f"{self.user} ♥ {self.product}"
