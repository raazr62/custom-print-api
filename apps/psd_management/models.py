from django.db import models
from django.core.validators import FileExtensionValidator
from django.core.exceptions import ValidationError
from apps.product_management.models import ProductCategory

class Product(models.Model):
    category = models.ForeignKey(ProductCategory, related_name='products', on_delete=models.CASCADE, null=True, blank=True)
    name = models.CharField(max_length=255, null=True, blank=True)
    description = models.CharField(max_length=255, null=True, blank=True)
    thumbnail = models.ImageField(upload_to='thumbnails/', null=True, blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    order = models.PositiveIntegerField(default=1)
    is_top_selling = models.BooleanField(default=False, verbose_name="Top Selling")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['order']

    def clean(self):
        super().clean()
        if self.is_top_selling:
            query = Product.objects.filter(is_top_selling=True)
            if self.pk:
                query = query.exclude(pk=self.pk)
            if query.count() >= 8:
                raise ValidationError({
                    'is_top_selling': 'Maximum 8 products can be selected as Top Selling. Please deselect another product first.'
                })

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name or f"Product #{self.id}"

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