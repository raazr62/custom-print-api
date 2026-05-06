from rest_framework import serializers
from .models import Product, ProductPSD

class ProductSerializer(serializers.ModelSerializer):
    class Meta:
        model = Product
        fields = [
            'id',
            'name',
            'thumbnail',
        ]
