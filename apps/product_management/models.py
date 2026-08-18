from django.db import models

# Product Category
class ProductCategory(models.Model):
    PRODUCT_CATEGORY_CHOICES = [
        ('create_your_own', 'Create Your Own'),
        ('ready_made_gifts', 'Ready Made Gifts'),
        ('shop_by_design', 'Shop by Design'),
        ('home_decoration', 'Home Decoration'),
        ('gadgets_and_accessories', 'Gadgets and Accessories'),
        ('explore_all_items', 'Explore All Items')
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
