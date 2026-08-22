from rest_framework import serializers
from .models import Product

# Product Serialzer
class ProductSerializer(serializers.ModelSerializer):
    thumbnail = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            'id',
            'name',
            'thumbnail',
            'price',
        ]

    def get_thumbnail(self, obj):
        if not getattr(obj, "thumbnail", None):
            return None

        try:
            url = obj.thumbnail.url
        except Exception:
            return None

        request = self.context.get("request")
        if request and url and url.startswith("/"):
            return request.build_absolute_uri(url)
        return url
