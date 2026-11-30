from django.db import transaction as db_transaction
from django.db.models import Sum
from django.db.models.functions import Coalesce
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.throttling import AnonRateThrottle
from apps.utils.helpers import success, error
from apps.psd_management.models import Product
from .models import Cart, CartItem, Order, OrderItem, get_order_by_reference
from .serializers import (
    CartSerializer,
    AddToCartSerializer,
    CartItemSerializer,
    OrderSerializer,
    CheckoutSerializer,
    TrackOrderSerializer,
)


def get_or_create_cart(request):
    if request.user and request.user.is_authenticated:
        cart, _ = Cart.objects.get_or_create(user=request.user)
    else:
        if not request.session.session_key:
            request.session.create()
        session_key = request.session.session_key
        cart, _ = Cart.objects.get_or_create(session_key=session_key)
    return cart


from rest_framework.permissions import IsAdminUser
from .models import ShippingRate
from .serializers import ShippingRateSerializer

class CartView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        cart = get_or_create_cart(request)
        serializer = CartSerializer(cart, context={'request': request})
        return success(
            data=serializer.data,
            message="Cart retrieved successfully.",
            status_code=200
        )


class AddToCartView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        cart = get_or_create_cart(request)
        serializer = AddToCartSerializer(data=request.data, context={'request': request, 'cart': cart})
        if not serializer.is_valid():
            return error(
                message="Failed to add item to cart.",
                errors=serializer.errors,
                status_code=400
            )

        cart_item = serializer.save(cart=cart)
        item_serializer = CartItemSerializer(cart_item, context={'request': request})

        return success(
            data=item_serializer.data,
            message="Item added to cart successfully.",
            status_code=201
        )


class CartItemDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, item_id):
        cart = get_or_create_cart(request)
        try:
            cart_item = CartItem.objects.get(id=item_id, cart=cart)
        except CartItem.DoesNotExist:
            return error(message="Cart item not found.", errors=None, status_code=404)

        quantity = request.data.get('quantity')
        if quantity is not None:
            try:
                quantity = int(quantity)
                if quantity <= 0:
                    cart_item.delete()
                    return success(data=None, message="Cart item removed.", status_code=200)
                cart_item.quantity = quantity
                cart_item.save()
            except ValueError:
                return error(message="Invalid quantity value.", errors=None, status_code=400)

        serializer = CartItemSerializer(cart_item, context={'request': request})
        return success(data=serializer.data, message="Cart item updated successfully.", status_code=200)

    def delete(self, request, item_id):
        cart = get_or_create_cart(request)
        try:
            cart_item = CartItem.objects.get(id=item_id, cart=cart)
            cart_item.delete()
            return success(data=None, message="Cart item removed successfully.", status_code=200)
        except CartItem.DoesNotExist:
            return error(message="Cart item not found.", errors=None, status_code=404)


class CheckoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        cart = get_or_create_cart(request)
        if not cart.items.exists():
            return error(message="Your cart is empty.", errors=None, status_code=400)

        serializer = CheckoutSerializer(data=request.data, context={'request': request, 'cart': cart})
        if not serializer.is_valid():
            return error(message="Checkout failed due to invalid data.", errors=serializer.errors, status_code=400)

        # The order, its items and any transfer proof are saved together (or not at all)
        with db_transaction.atomic():
            order = serializer.save()
        order_serializer = OrderSerializer(order, context={'request': request})

        return success(
            data=order_serializer.data,
            message="Order created successfully.",
            status_code=201
        )


def orders_with_details():
    return Order.objects.prefetch_related('items__product', 'status_history', 'transactions')


class OrderListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        orders = orders_with_details().filter(user=request.user)
        status_filter = request.query_params.get('status')
        if status_filter:
            orders = orders.filter(status__in=[s.strip() for s in status_filter.split(',') if s.strip()])

        serializer = OrderSerializer(orders, many=True, context={'request': request})
        return success(data=serializer.data, message="Orders retrieved successfully.", status_code=200)


class OrderDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, order_id):
        # Only the customer's own orders. Anyone else gets the same 404 as a missing order.
        try:
            order = get_order_by_reference(order_id, orders_with_details().filter(user=request.user))
        except Order.DoesNotExist:
            return error(message="Order not found.", errors=None, status_code=404)

        serializer = OrderSerializer(order, context={'request': request})
        return success(data=serializer.data, message="Order details retrieved successfully.", status_code=200)


class TrackOrderThrottle(AnonRateThrottle):
    """Per-IP limit so order numbers can't be guessed by brute force."""
    scope = 'track_order'
    rate = '20/min'


class TrackOrderView(APIView):
    """Public: anyone with the order number sees its current status and timeline (no personal data)."""
    permission_classes = [AllowAny]
    authentication_classes = []  # a stale/expired token must not turn this public lookup into a 401
    throttle_classes = [TrackOrderThrottle]

    def get(self, request, order_number):
        try:
            order = get_order_by_reference(order_number, Order.objects.prefetch_related('items__product', 'status_history'))
        except Order.DoesNotExist:
            return error(
                message="No order found with this order number. Please check it and try again.",
                errors=None,
                status_code=404,
            )
        return success(data=TrackOrderSerializer(order).data, message="Order status retrieved successfully.", status_code=200)


class ShippingRateListView(APIView):
    """
    GET /api/shipping-rates/ -> the active delivery charge per region (public; used by checkout).
    Admins (is_staff) also see inactive regions.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        rates = ShippingRate.objects.all()
        if not (request.user and request.user.is_staff):
            rates = rates.filter(is_active=True)
        return success(data=ShippingRateSerializer(rates, many=True).data, message="Shipping rates retrieved successfully.")


class ShippingRateDetailView(APIView):
    """
    PUT/PATCH /api/shipping-rates/<region>/ -> admin sets a region's price and/or is_active,
    e.g. {"price": "75.00"}. Creates the rate if the region (Cairo / Giza) has none yet.
    """
    permission_classes = [IsAdminUser]

    def patch(self, request, region):
        from apps.user.delivery_areas import REGIONS

        if region not in REGIONS:
            return error(message=f"Unknown region. Use one of: {', '.join(REGIONS)}.", status_code=404)
        rate = ShippingRate.objects.filter(region=region).first()
        serializer = ShippingRateSerializer(rate, data=request.data, partial=rate is not None)
        if not serializer.is_valid():
            return error(message="Please check the shipping rate.", errors=serializer.errors)
        rate = serializer.save(region=region)
        return success(data=ShippingRateSerializer(rate).data, message=f"Shipping rate for {region} saved.")

    put = patch
