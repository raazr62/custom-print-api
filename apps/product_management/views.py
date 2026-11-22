from django.db.models import Sum
from django.db.models.functions import Coalesce
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from apps.utils.helpers import success, error
from apps.psd_management.models import Product
from apps.psd_management.serializers import ProductSerializer
from .models import Wishlist
from .serializers import TopSellingProductSerializer, WishlistAddSerializer


class TopSellingProductsView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        annotated_products = Product.objects.annotate(
            total_sales_count=Coalesce(Sum('orderitem__quantity'), 0)
        )

        # 1. Primary: Admin manually selected top selling products
        admin_top_products = list(
            annotated_products.filter(is_top_selling=True).order_by('order', '-total_sales_count', '-created_at')[:8]
        )

        selected_ids = {p.id for p in admin_top_products}

        # 2. Secondary: Fill remaining slots (up to 8 max) with genuine sales count
        remaining_slots = 8 - len(admin_top_products)
        genuine_top_products = []

        if remaining_slots > 0:
            genuine_top_products = list(
                annotated_products.exclude(id__in=selected_ids)
                .order_by('-total_sales_count', 'order', '-created_at')[:remaining_slots]
            )

        combined_products = (admin_top_products + genuine_top_products)[:8]

        serializer = TopSellingProductSerializer(combined_products, many=True, context={'request': request})
        return success(
            data={"products": serializer.data},
            message="Top selling products retrieved successfully.",
            status_code=200
        )


def _wishlist_payload(user, request):
    """The user's wishlist: product ids (for quick lookups) and full product cards (newest first)."""
    items = Wishlist.objects.filter(user=user).select_related('product__category')
    products = [item.product for item in items]
    cards = ProductSerializer(products, many=True, context={'request': request}).data
    for card, product in zip(cards, products):
        # category slug (e.g. "create_your_own") so the frontend can build the product link
        card["category"] = product.category.product_category if product.category else None
    return {
        "product_ids": [p.id for p in products],
        "products": cards,
    }


class WishlistView(APIView):
    """
    GET  /api/wishlist/  -> the logged-in user's wishlist
    POST /api/wishlist/  -> add a product: {"product_id": <id>} (adding twice is a no-op)
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return success(
            data=_wishlist_payload(request.user, request),
            message="Wishlist retrieved successfully.",
            status_code=200
        )

    def post(self, request):
        serializer = WishlistAddSerializer(data=request.data)
        if not serializer.is_valid():
            return error(message="Invalid data.", errors=serializer.errors, status_code=400)

        _, created = Wishlist.objects.get_or_create(
            user=request.user,
            product_id=serializer.validated_data['product_id'],
        )
        return success(
            data=_wishlist_payload(request.user, request),
            message="Product added to wishlist." if created else "Product is already in wishlist.",
            status_code=201 if created else 200
        )


class WishlistItemView(APIView):
    """DELETE /api/wishlist/<product_id>/ -> remove a product (removing a missing one is a no-op)"""
    permission_classes = [IsAuthenticated]

    def delete(self, request, product_id):
        Wishlist.objects.filter(user=request.user, product_id=product_id).delete()
        return success(
            data=_wishlist_payload(request.user, request),
            message="Product removed from wishlist.",
            status_code=200
        )
