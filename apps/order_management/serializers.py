import os
from django.core.files.base import ContentFile
from django.conf import settings
from rest_framework import serializers
from apps.psd_management.models import Product
from .models import Cart, CartItem, Order, OrderItem


class SimpleProductSerializer(serializers.ModelSerializer):
    class Meta:
        model = Product
        fields = ['id', 'name', 'price', 'thumbnail']


class CartItemSerializer(serializers.ModelSerializer):
    product = SimpleProductSerializer(read_only=True)
    customized_image_url = serializers.SerializerMethodField()
    subtotal = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = CartItem
        fields = [
            'id',
            'product',
            'quantity',
            'price',
            'customized_image',
            'customized_image_url',
            'custom_details',
            'subtotal',
            'created_at'
        ]

    def get_customized_image_url(self, obj):
        if obj.customized_image:
            request = self.context.get('request')
            if request:
                return request.build_absolute_uri(obj.customized_image.url)
            return obj.customized_image.url
        return None


class CartSerializer(serializers.ModelSerializer):
    items = CartItemSerializer(many=True, read_only=True)
    total_price = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = Cart
        fields = ['id', 'user', 'session_key', 'items', 'total_price', 'created_at', 'updated_at']


class AddToCartSerializer(serializers.Serializer):
    product_id = serializers.IntegerField()
    quantity = serializers.IntegerField(default=1, min_value=1)
    customized_image = serializers.ImageField(required=False, allow_null=True)
    generated_image_path = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    custom_details = serializers.JSONField(required=False, allow_null=True)

    def validate_product_id(self, value):
        if not Product.objects.filter(id=value).exists():
            raise serializers.ValidationError("Product with this ID does not exist.")
        return value

    def save(self, cart):
        product_id = self.validated_data['product_id']
        quantity = self.validated_data['quantity']
        customized_image_file = self.validated_data.get('customized_image')
        generated_image_path = self.validated_data.get('generated_image_path')
        custom_details = self.validated_data.get('custom_details')

        product = Product.objects.get(id=product_id)
        unit_price = product.price or 0.00

        cart_item = CartItem(
            cart=cart,
            product=product,
            quantity=quantity,
            price=unit_price,
            custom_details=custom_details
        )

        # Handle customized image upload or file reference from generated/
        if customized_image_file:
            cart_item.customized_image = customized_image_file
        elif generated_image_path:
            # If path or URL like "/media/generated/filename.png" is provided
            cleaned_path = generated_image_path.split('/media/')[-1]
            full_path = os.path.join(settings.MEDIA_ROOT, cleaned_path.lstrip('/'))
            if os.path.exists(full_path):
                with open(full_path, 'rb') as f:
                    filename = os.path.basename(full_path)
                    cart_item.customized_image.save(filename, ContentFile(f.read()), save=False)

        cart_item.save()
        return cart_item


class OrderItemSerializer(serializers.ModelSerializer):
    customized_image_url = serializers.SerializerMethodField()
    subtotal = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = OrderItem
        fields = [
            'id',
            'product',
            'product_name',
            'quantity',
            'price',
            'customized_image',
            'customized_image_url',
            'custom_details',
            'subtotal'
        ]

    def get_customized_image_url(self, obj):
        if obj.customized_image:
            request = self.context.get('request')
            if request:
                return request.build_absolute_uri(obj.customized_image.url)
            return obj.customized_image.url
        return None


class OrderSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)

    class Meta:
        model = Order
        fields = [
            'id',
            'order_number',
            'user',
            'total_price',
            'status',
            'shipping_address',
            'notes',
            'items',
            'created_at',
            'updated_at'
        ]


class CheckoutSerializer(serializers.Serializer):
    shipping_address = serializers.CharField(required=False, allow_blank=True)
    notes = serializers.CharField(required=False, allow_blank=True)

    def create_order(self, cart, user=None):
        cart_items = cart.items.all()
        if not cart_items.exists():
            raise serializers.ValidationError("Cannot checkout with an empty cart.")

        total_price = cart.total_price

        order = Order.objects.create(
            user=user if (user and user.is_authenticated) else None,
            total_price=total_price,
            shipping_address=self.validated_data.get('shipping_address', ''),
            notes=self.validated_data.get('notes', ''),
            status='pending'
        )

        for item in cart_items:
            order_item = OrderItem(
                order=order,
                product=item.product,
                product_name=item.product.name,
                quantity=item.quantity,
                price=item.unit_price,
                custom_details=item.custom_details
            )

            # Copy customized image file to OrderItem
            if item.customized_image:
                try:
                    filename = os.path.basename(item.customized_image.name)
                    item.customized_image.open('rb')
                    order_item.customized_image.save(filename, ContentFile(item.customized_image.read()), save=False)
                    item.customized_image.close()
                except Exception:
                    pass

            order_item.save()

        # Clear cart after successful checkout
        cart_items.delete()

        return order
