from rest_framework import serializers
from .models import ProductCategory
from apps.psd_management.models import Product
from apps.psd_management.serializers import ProductSerializer

# ProductCategory Serializer
class ProductCategorySerializer(serializers.ModelSerializer):
    products = serializers.SerializerMethodField()

    class Meta:
        model = ProductCategory
        fields = [
            'id',
            'title',
            'description',
            'product_category',
            'products',
        ]

    def get_products(self, obj):
        products = Product.objects.filter(category=obj)
        serializer = ProductSerializer(products, many=True, context=self.context)
        return serializer.data

