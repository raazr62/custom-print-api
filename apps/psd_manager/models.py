from django.db import models
from django.core.validators import FileExtensionValidator
from apps.product_management.models import ProductCategory

class Product(models.Model):
    category = models.ForeignKey(ProductCategory, related_name='products', on_delete=models.CASCADE, null=True, blank=True)
    name = models.CharField(max_length=255, null=True, blank=True)
    description = models.CharField(max_length=255, null=True, blank=True)
    thumbnail = models.ImageField(upload_to='thumbnails/', null=True, blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    order = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['order']

    def __str__(self):
        return self.name

class ProductPSD(models.Model):
    product = models.ForeignKey(Product, related_name='psd_files', on_delete=models.CASCADE)
    psd_name = models.CharField(max_length=255, choices=[('front', 'Front'), ('back', 'Back')], null=True, blank=True)
    psd_file = models.FileField(upload_to='psds/', null=True, blank=True, validators=[FileExtensionValidator(allowed_extensions=['psd'])])
    preview_image = models.ImageField(upload_to='psd_previews/', null=True, blank=True)
    public_preview_image = models.ImageField(upload_to='psd_previews/', null=True, blank=True)
    psd_type = models.CharField(max_length=20, choices=[('preview', 'Preview'), ('mockup', 'Mockup')], default='preview')
    order = models.PositiveIntegerField(default=1)
    mesh_json = models.JSONField(null=True, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['order']

    def __str__(self):
        return f"PSD: {self.psd_name} for {self.product.name}"