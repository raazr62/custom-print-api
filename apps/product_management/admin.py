from django.contrib import admin
from django.db.models import Count
from apps.psd_manager.models import Product
from unfold.admin import ModelAdmin, TabularInline
from .models import ProductCategory

class ProductAdmin(TabularInline):
    model = Product
    extra = 0

@admin.register(ProductCategory)
class ProductCategoryAdmin(ModelAdmin):
    inlines = [ProductAdmin]
    fields = ("title", "description", "product_category")
    list_display = ("title", "product_category", "total_products", "created_at")

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        return queryset.annotate(total_products_count=Count("products"))

    @admin.display(description="Total Products", ordering="total_products_count")
    def total_products(self, obj):
        return obj.total_products_count

