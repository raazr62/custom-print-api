from rest_framework.views import APIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from apps.utils.helpers import success, error
from .models import Cart, CartItem, Order, OrderItem
from .serializers import (
    CartSerializer,
    AddToCartSerializer,
    CartItemSerializer,
    OrderSerializer,
    CheckoutSerializer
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
        serializer = AddToCartSerializer(data=request.data)
        if not serializer.is_valid():
            return error(
                message="Invalid cart data.",
                errors=serializer.errors,
                status_code=400
            )

        cart = get_or_create_cart(request)
        cart_item = serializer.save(cart=cart)
        item_serializer = CartItemSerializer(cart_item, context={'request': request})

        return success(
            data=item_serializer.data,
            message="Customized item added to cart successfully.",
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
                    return success(data=None, message="Item removed from cart.", status_code=200)
                cart_item.quantity = quantity
                cart_item.save()
            except ValueError:
                return error(message="Quantity must be an integer.", errors=None, status_code=400)

        serializer = CartItemSerializer(cart_item, context={'request': request})
        return success(data=serializer.data, message="Cart item updated successfully.", status_code=200)

    def delete(self, request, item_id):
        cart = get_or_create_cart(request)
        try:
            cart_item = CartItem.objects.get(id=item_id, cart=cart)
            cart_item.delete()
            return success(data=None, message="Item removed from cart.", status_code=200)
        except CartItem.DoesNotExist:
            return error(message="Cart item not found.", errors=None, status_code=404)


class CheckoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        cart = get_or_create_cart(request)
        if not cart.items.exists():
            return error(message="Your cart is empty.", errors=None, status_code=400)

        serializer = CheckoutSerializer(data=request.data)
        if not serializer.is_valid():
            return error(message="Invalid checkout data.", errors=serializer.errors, status_code=400)

        order = serializer.create_order(cart=cart, user=request.user)
        order_serializer = OrderSerializer(order, context={'request': request})

        return success(
            data=order_serializer.data,
            message="Order placed successfully.",
            status_code=201
        )


class OrderListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if request.user and request.user.is_authenticated:
            orders = Order.objects.filter(user=request.user)
        else:
            orders = Order.objects.all()

        serializer = OrderSerializer(orders, many=True, context={'request': request})
        return success(data=serializer.data, message="Orders retrieved successfully.", status_code=200)


class OrderDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, order_id):
        try:
            if str(order_id).startswith("ORD-"):
                order = Order.objects.get(order_number=order_id)
            else:
                order = Order.objects.get(id=order_id)
        except Order.DoesNotExist:
            return error(message="Order not found.", errors=None, status_code=404)

        serializer = OrderSerializer(order, context={'request': request})
        return success(data=serializer.data, message="Order details retrieved successfully.", status_code=200)
