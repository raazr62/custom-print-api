import os
from django.core.files.base import ContentFile
from django.core.validators import FileExtensionValidator
from django.conf import settings
from rest_framework import serializers
from apps.psd_management.models import Product
from .models import Cart, CartItem, Order, OrderItem, ShippingRate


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


def copy_image_field(source_field, target_field):
    if source_field:
        try:
            filename = os.path.basename(source_field.name)
            source_field.open('rb')
            target_field.save(filename, ContentFile(source_field.read()), save=False)
            source_field.close()
        except Exception:
            pass


def process_image_input(image_field, file_input=None, path_input=None):
    if file_input:
        image_field.save(file_input.name, file_input, save=False)
    elif path_input:
        cleaned_path = path_input.split('/media/')[-1]
        full_path = os.path.join(settings.MEDIA_ROOT, cleaned_path.lstrip('/'))
        if os.path.exists(full_path):
            with open(full_path, 'rb') as f:
                filename = os.path.basename(full_path)
                image_field.save(filename, ContentFile(f.read()), save=False)


def clean_and_split_image_links(val):
    if not val:
        return []
    if isinstance(val, str):
        val = val.strip()
        if not val:
            return []
        try:
            import json
            parsed = json.loads(val)
            return clean_and_split_image_links(parsed)
        except Exception:
            if ',' in val:
                return [p.strip() for p in val.split(',') if p.strip()]
            elif '\n' in val:
                return [p.strip() for p in val.split('\n') if p.strip()]
            return [val]
    elif isinstance(val, list):
        result = []
        for item in val:
            cleaned = clean_and_split_image_links(item)
            result.extend(cleaned)
        return result
    elif isinstance(val, dict):
        return [val]
    return []


class FlexibleJSONField(serializers.JSONField):
    def to_internal_value(self, data):
        if data is None:
            return data
        if isinstance(data, str):
            data = data.strip()
            if not data:
                return []
            try:
                import json
                return json.loads(data)
            except Exception:
                if ',' in data or '\n' in data:
                    return clean_and_split_image_links(data)
                return [data]
        return super().to_internal_value(data)


class SimpleProductSerializer(serializers.ModelSerializer):
    class Meta:
        model = Product
        fields = ['id', 'name', 'price', 'thumbnail']


class CartItemSerializer(serializers.ModelSerializer):
    product = SimpleProductSerializer(read_only=True)
    customized_image_url = serializers.SerializerMethodField()
    customized_front_image_url = serializers.SerializerMethodField()
    customized_back_image_url = serializers.SerializerMethodField()
    user_front_image_url = serializers.SerializerMethodField()
    user_back_image_url = serializers.SerializerMethodField()
    generated_images = serializers.SerializerMethodField()
    subtotal = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = CartItem
        fields = [
            'id',
            'product',
            'quantity',
            'price',
            'size',
            'measurements',
            'user_front_image',
            'user_front_image_url',
            'user_back_image',
            'user_back_image_url',
            'customized_image',
            'customized_image_url',
            'customized_front_image',
            'customized_front_image_url',
            'customized_back_image',
            'customized_back_image_url',
            'generated_images',
            'custom_details',
            'subtotal',
            'created_at'
        ]

    def get_customized_image_url(self, obj):
        return get_absolute_media_url(obj.customized_image, self.context.get('request'))

    def get_customized_front_image_url(self, obj):
        return get_absolute_media_url(obj.customized_front_image, self.context.get('request'))

    def get_customized_back_image_url(self, obj):
        return get_absolute_media_url(obj.customized_back_image, self.context.get('request'))

    def get_user_front_image_url(self, obj):
        return get_absolute_media_url(obj.user_front_image, self.context.get('request'))

    def get_user_back_image_url(self, obj):
        return get_absolute_media_url(obj.user_back_image, self.context.get('request'))

    def get_generated_images(self, obj):
        request = self.context.get('request')
        raw_images = clean_and_split_image_links(obj.generated_images)
        result = []

        if raw_images:
            for img in raw_images:
                if isinstance(img, str) and img:
                    if request and img.startswith('/'):
                        result.append(request.build_absolute_uri(img))
                    else:
                        result.append(img)
                elif isinstance(img, (dict, list)):
                    result.append(img)
            return result

        fallback_urls = []
        for img_field in [obj.customized_front_image, obj.customized_back_image, obj.customized_image]:
            url = get_absolute_media_url(img_field, request)
            if url and url not in fallback_urls:
                fallback_urls.append(url)

        return fallback_urls


class CartSerializer(serializers.ModelSerializer):
    items = CartItemSerializer(many=True, read_only=True)
    total_price = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = Cart
        fields = ['id', 'user', 'session_key', 'items', 'total_price', 'created_at', 'updated_at']


class AddToCartSerializer(serializers.Serializer):
    product_id = serializers.IntegerField()
    quantity = serializers.IntegerField(default=1, min_value=1)
    
    size = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    measurements = FlexibleJSONField(required=False, allow_null=True)

    user_front_image = serializers.ImageField(required=False, allow_null=True)
    user_back_image = serializers.ImageField(required=False, allow_null=True)

    customized_image = serializers.ImageField(required=False, allow_null=True)
    customized_front_image = serializers.ImageField(required=False, allow_null=True)
    customized_back_image = serializers.ImageField(required=False, allow_null=True)

    generated_image_path = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    generated_front_image_path = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    generated_back_image_path = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    generated_images = FlexibleJSONField(required=False, allow_null=True)
    custom_details = FlexibleJSONField(required=False, allow_null=True)

    def validate_product_id(self, value):
        if not Product.objects.filter(id=value).exists():
            raise serializers.ValidationError("Product with this ID does not exist.")
        return value

    def validate_generated_images(self, value):
        if value is None:
            return value
        return clean_and_split_image_links(value)

    def save(self, cart):
        vdata = self.validated_data
        product = Product.objects.get(id=vdata['product_id'])
        unit_price = product.price or 0.00

        gen_imgs = clean_and_split_image_links(vdata.get('generated_images'))

        if not gen_imgs:
            paths = [
                vdata.get('generated_front_image_path'),
                vdata.get('generated_back_image_path'),
                vdata.get('generated_image_path')
            ]
            gen_imgs = clean_and_split_image_links([p for p in paths if p])

        cart_item = CartItem(
            cart=cart,
            product=product,
            quantity=vdata['quantity'],
            price=unit_price,
            size=vdata.get('size'),
            measurements=vdata.get('measurements'),
            generated_images=gen_imgs,
            custom_details=vdata.get('custom_details')
        )

        # Process user source images
        process_image_input(cart_item.user_front_image, file_input=vdata.get('user_front_image'))
        process_image_input(cart_item.user_back_image, file_input=vdata.get('user_back_image'))

        # Process customized mockup images
        process_image_input(
            cart_item.customized_image,
            file_input=vdata.get('customized_image'),
            path_input=vdata.get('generated_image_path')
        )
        process_image_input(
            cart_item.customized_front_image,
            file_input=vdata.get('customized_front_image'),
            path_input=vdata.get('generated_front_image_path') or vdata.get('generated_image_path')
        )
        process_image_input(
            cart_item.customized_back_image,
            file_input=vdata.get('customized_back_image'),
            path_input=vdata.get('generated_back_image_path')
        )

        if not cart_item.generated_images:
            fallback = []
            if cart_item.customized_front_image:
                fallback.append(cart_item.customized_front_image.url)
            if cart_item.customized_back_image:
                fallback.append(cart_item.customized_back_image.url)
            if cart_item.customized_image and not cart_item.customized_front_image:
                fallback.append(cart_item.customized_image.url)
            cart_item.generated_images = fallback

        cart_item.save()
        return cart_item


class OrderItemSerializer(serializers.ModelSerializer):
    # Product photo: the image shown for items ordered without a custom design
    thumbnail = serializers.SerializerMethodField()
    customized_image_url = serializers.SerializerMethodField()
    customized_front_image_url = serializers.SerializerMethodField()
    customized_back_image_url = serializers.SerializerMethodField()
    user_front_image_url = serializers.SerializerMethodField()
    user_back_image_url = serializers.SerializerMethodField()
    generated_images = serializers.SerializerMethodField()
    subtotal = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = OrderItem
        fields = [
            'id',
            'product',
            'product_name',
            'thumbnail',
            'quantity',
            'price',
            'size',
            'measurements',
            'user_front_image',
            'user_front_image_url',
            'user_back_image',
            'user_back_image_url',
            'customized_image',
            'customized_image_url',
            'customized_front_image',
            'customized_front_image_url',
            'customized_back_image',
            'customized_back_image_url',
            'generated_images',
            'custom_details',
            'subtotal'
        ]

    def get_thumbnail(self, obj):
        return get_absolute_media_url(obj.product.thumbnail, self.context.get('request')) if obj.product_id else None

    def get_customized_image_url(self, obj):
        return get_absolute_media_url(obj.customized_image, self.context.get('request'))

    def get_customized_front_image_url(self, obj):
        return get_absolute_media_url(obj.customized_front_image, self.context.get('request'))

    def get_customized_back_image_url(self, obj):
        return get_absolute_media_url(obj.customized_back_image, self.context.get('request'))

    def get_user_front_image_url(self, obj):
        return get_absolute_media_url(obj.user_front_image, self.context.get('request'))

    def get_user_back_image_url(self, obj):
        return get_absolute_media_url(obj.user_back_image, self.context.get('request'))

    def get_generated_images(self, obj):
        request = self.context.get('request')
        raw_images = obj.generated_images
        result = []

        if isinstance(raw_images, list) and raw_images:
            for img in raw_images:
                if isinstance(img, str) and img:
                    if request and img.startswith('/'):
                        result.append(request.build_absolute_uri(img))
                    else:
                        result.append(img)
                elif isinstance(img, (dict, list)):
                    result.append(img)
            return result
        elif isinstance(raw_images, str) and raw_images:
            if request and raw_images.startswith('/'):
                return [request.build_absolute_uri(raw_images)]
            return [raw_images]

        fallback_urls = []
        for img_field in [obj.customized_front_image, obj.customized_back_image, obj.customized_image]:
            url = get_absolute_media_url(img_field, request)
            if url and url not in fallback_urls:
                fallback_urls.append(url)

        return fallback_urls


TIMELINE_STEPS = [
    ('placed', 'Placed'),
    (Order.Status.PROCESSING, 'Processing'),
    (Order.Status.OUT_FOR_DELIVERY, 'Out for delivery'),
    (Order.Status.DELIVERED, 'Delivered'),
]
# How far along the steps above each status is (index of the current step).
STEP_INDEX = {
    Order.Status.PENDING_PAYMENT: 0,
    Order.Status.PROCESSING: 1,
    Order.Status.OUT_FOR_DELIVERY: 2,
    Order.Status.DELIVERED: 3,
}


def build_order_timeline(order):
    """
    Steps for the progress tracker: [{key, label, completed, current, date}].
    `date` is when the order first reached that step (null for steps not reached,
    or for steps an old order passed before history was recorded).
    """
    reached_at = {}
    for entry in order.status_history.all():  # prefetched by the views
        reached_at.setdefault(entry.status, entry.created_at)

    if order.status == Order.Status.CANCELLED:
        # Show the steps the order really reached, then the cancellation.
        reached = {k for k in reached_at if k in STEP_INDEX}
        last = max((STEP_INDEX[k] for k in reached), default=0)
        steps = [
            {'key': key, 'label': label, 'completed': True, 'current': False,
             'date': order.created_at if key == 'placed' else reached_at.get(key)}
            for i, (key, label) in enumerate(TIMELINE_STEPS) if i <= last
        ]
        steps.append({'key': 'cancelled', 'label': 'Cancelled', 'completed': True, 'current': True,
                      'date': reached_at.get(Order.Status.CANCELLED)})
        return steps

    current = STEP_INDEX.get(order.status, 0)
    return [
        {
            'key': key,
            'label': label,
            'completed': i <= current,
            'current': i == current,
            'date': order.created_at if key == 'placed' else (reached_at.get(key) if i <= current else None),
        }
        for i, (key, label) in enumerate(TIMELINE_STEPS)
    ]


PAYMENT_UNDER_REVIEW_LABEL = "Payment under review"


def payment_under_review(order):
    """Awaiting payment, but the customer sent an InstaPay transfer that the admin hasn't checked yet."""
    return order.status == Order.Status.PENDING_PAYMENT and any(
        t.payment_gateway == "instapay" and t.status == "pending" for t in order.transactions.all()
    )


class OrderTimelineMixin(serializers.Serializer):
    status_label = serializers.SerializerMethodField()
    payment_under_review = serializers.SerializerMethodField()
    timeline = serializers.SerializerMethodField()

    def get_status_label(self, obj):
        return PAYMENT_UNDER_REVIEW_LABEL if payment_under_review(obj) else obj.get_status_display()

    def get_payment_under_review(self, obj):
        return payment_under_review(obj)

    def get_timeline(self, obj):
        return [
            {**step, 'date': step['date'].isoformat() if step['date'] else None}
            for step in build_order_timeline(obj)
        ]


class OrderSerializer(OrderTimelineMixin, serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)
    items_count = serializers.SerializerMethodField()
    items_total = serializers.SerializerMethodField()
    transfer_submitted = serializers.SerializerMethodField()
    transfer_reference = serializers.SerializerMethodField()

    class Meta:
        model = Order
        fields = [
            'id',
            'order_number',
            'user',
            'total_price',
            'items_total',
            'shipping_fee',
            'shipping_region',
            'status',
            'status_label',
            'payment_under_review',
            'timeline',
            'payment_method',
            'transfer_submitted',
            'transfer_reference',
            'shipping_address',
            'notes',
            'items',
            'items_count',
            'created_at',
            'updated_at'
        ]

    def get_items_count(self, obj):
        return sum(item.quantity for item in obj.items.all())

    def get_items_total(self, obj):
        return f"{obj.total_price - obj.shipping_fee:.2f}"

    def _transfer(self, obj):
        # Latest InstaPay proof the customer sent for this order (not a rejected one)
        transfers = [t for t in obj.transactions.all() if t.payment_gateway == "instapay" and t.status in ("pending", "successful")]
        return max(transfers, key=lambda t: t.created_at) if transfers else None

    def get_transfer_submitted(self, obj):
        return self._transfer(obj) is not None

    def get_transfer_reference(self, obj):
        transfer = self._transfer(obj)
        return transfer.transfer_reference if transfer else ""


class TrackOrderItemSerializer(serializers.ModelSerializer):
    name = serializers.SerializerMethodField()

    class Meta:
        model = OrderItem
        fields = ['name', 'quantity', 'size']

    def get_name(self, obj):
        return obj.product_name or (obj.product.name if obj.product else "Product")


class TrackOrderSerializer(OrderTimelineMixin, serializers.ModelSerializer):
    """Public tracking result: status only. No address, prices, images or customer data."""
    items = TrackOrderItemSerializer(many=True, read_only=True)

    class Meta:
        model = Order
        fields = ['order_number', 'status', 'status_label', 'payment_under_review', 'timeline', 'items', 'created_at', 'updated_at']


class ShippingRateSerializer(serializers.ModelSerializer):
    region_ar = serializers.SerializerMethodField()

    class Meta:
        model = ShippingRate
        fields = ["region", "region_ar", "price", "is_active", "updated_at"]
        read_only_fields = ["region", "region_ar", "updated_at"]

    def get_region_ar(self, obj):
        from apps.user.delivery_areas import REGIONS

        return REGIONS.get(obj.region, {}).get("ar", "")


MAX_TRANSFER_SCREENSHOT_MB = 5


class CheckoutSerializer(serializers.Serializer):
    shipping_address = serializers.CharField(required=False, allow_blank=True)
    # Region of the delivery address: its shipping rate is added to the order total
    shipping_region = serializers.CharField()
    notes = serializers.CharField(required=False, allow_blank=True)
    payment_method = serializers.ChoiceField(choices=Order.PaymentMethod.choices, default=Order.PaymentMethod.PAYMOB)
    # InstaPay / bank transfer proof: the transaction number and/or a screenshot (at least one)
    transfer_reference = serializers.CharField(required=False, allow_blank=True, max_length=100)
    transfer_screenshot = serializers.ImageField(
        required=False, allow_null=True,
        validators=[FileExtensionValidator(["jpg", "jpeg", "png", "webp"])],
    )

    def validate_transfer_screenshot(self, image):
        if image and image.size > MAX_TRANSFER_SCREENSHOT_MB * 1024 * 1024:
            raise serializers.ValidationError(f"The screenshot must be smaller than {MAX_TRANSFER_SCREENSHOT_MB} MB.")
        return image

    def validate(self, attrs):
        if attrs.get("payment_method") == Order.PaymentMethod.INSTAPAY:
            attrs["transfer_reference"] = (attrs.get("transfer_reference") or "").strip()
            if not attrs["transfer_reference"] and not attrs.get("transfer_screenshot"):
                raise serializers.ValidationError({
                    "transfer_reference": "Add the transaction number or a screenshot of your transfer."
                })
        else:
            attrs.pop("transfer_reference", None)
            attrs.pop("transfer_screenshot", None)
        return attrs

    def validate_shipping_region(self, value):
        rate = ShippingRate.objects.filter(region=value.strip(), is_active=True).first()
        if not rate:
            raise serializers.ValidationError("We don't deliver to this region yet.")
        self._shipping_rate = rate
        return rate.region

    def save(self, cart=None, user=None, **kwargs):
        cart = cart or kwargs.get('cart') or self.context.get('cart')
        user = user or kwargs.get('user') or (self.context.get('request').user if self.context.get('request') else None)
        return self.create_order(cart=cart, user=user)

    def create_order(self, cart, user=None):
        if not cart:
            raise serializers.ValidationError("Cart is required for checkout.")

        cart_items = cart.items.all()
        if not cart_items.exists():
            raise serializers.ValidationError("Cannot checkout with an empty cart.")

        # The fee comes from the admin's rate for the region, never from the browser
        shipping_fee = self._shipping_rate.price
        total_price = cart.total_price + shipping_fee

        order = Order.objects.create(
            user=user if (user and user.is_authenticated) else None,
            total_price=total_price,
            shipping_region=self.validated_data['shipping_region'],
            shipping_fee=shipping_fee,
            shipping_address=self.validated_data.get('shipping_address', ''),
            notes=self.validated_data.get('notes', ''),
            payment_method=self.validated_data['payment_method'],
            status=Order.Status.PENDING_PAYMENT
        )

        for item in cart_items:
            order_item = OrderItem(
                order=order,
                product=item.product,
                product_name=item.product.name,
                quantity=item.quantity,
                price=item.unit_price,
                size=item.size,
                measurements=item.measurements,
                generated_images=item.generated_images,
                custom_details=item.custom_details
            )

            # Copy image files from CartItem to OrderItem
            copy_image_field(item.user_front_image, order_item.user_front_image)
            copy_image_field(item.user_back_image, order_item.user_back_image)
            copy_image_field(item.customized_image, order_item.customized_image)
            copy_image_field(item.customized_front_image, order_item.customized_front_image)
            copy_image_field(item.customized_back_image, order_item.customized_back_image)

            order_item.save()

        if order.payment_method == Order.PaymentMethod.INSTAPAY:
            # The transfer proof waits for the admin: the order stays "Awaiting payment"
            # until the admin confirms the money arrived (then it moves to Processing).
            from apps.payment_management.models import Transaction

            Transaction.objects.create(
                order=order,
                user=order.user,
                amount=order.total_price,
                currency="EGP",
                payment_gateway="instapay",
                status="pending",
                transfer_reference=self.validated_data.get('transfer_reference', ''),
                transfer_screenshot=self.validated_data.get('transfer_screenshot') or None,
            )

        # Clear cart after successful checkout
        cart_items.delete()

        return order

