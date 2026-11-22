from rest_framework import serializers
from .models import ProductCategory
from apps.psd_management.models import Product
from apps.psd_management.serializers import ProductSerializer


def get_absolute_media_url(image_field, request):
    if not image_field:
        return None
    try:
        url = image_field.url
        if request:
            return request.build_absolute_uri(url)
        return url
    except Exception:
        return None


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


class TopSellingProductSerializer(serializers.ModelSerializer):
    thumbnail = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            'id',
            'name',
            'thumbnail',
            'price'
        ]

    def get_thumbnail(self, obj):
        return get_absolute_media_url(obj.thumbnail, self.context.get('request'))


# Wishlist: validates the product a user wants to add
class WishlistAddSerializer(serializers.Serializer):
    product_id = serializers.IntegerField()

    def validate_product_id(self, value):
        if not Product.objects.filter(id=value).exists():
            raise serializers.ValidationError("Product not found.")
        return value
