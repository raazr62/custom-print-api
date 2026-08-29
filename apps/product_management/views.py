from django.db.models import Sum
from django.db.models.functions import Coalesce
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny
from apps.utils.helpers import success, error
from apps.psd_management.models import Product
from .serializers import TopSellingProductSerializer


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
