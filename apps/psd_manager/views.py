from django.shortcuts import render
from .models import Product, ProductPSD
from rest_framework.views import APIView
from apps.utils.helpers import success, error
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
from .utils.extract_psd_shape import extract_shapes
from .serializers import ProductSerializer


# All Products 
class ProductsView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        try:
            product = Product.objects.all()
            serializer = ProductSerializer(product, many=True)
            return success(data=serializer.data, message="Products retrieved successfully.", status_code=200)
        
        except Exception as e:
            return error(message=str(e), errors=None, status_code=500)


# Mockup Shape 
class MockupsView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, product_id):
        try:
            product = Product.objects.get(id=product_id)
        except Product.DoesNotExist:
            return error(message="Product not found.", errors=None, status_code=404)

        psds = ProductPSD.objects.filter(product_id=product_id).order_by('order', 'id')

        items = []
        for psd in psds:
            preview_url = None
            try:
                if psd.preview_image:
                    preview_url = psd.preview_image.url
            except Exception:
                preview_url = None

            shapes = []
            if psd.mesh_json:
                shapes = extract_shapes(psd.mesh_json)

            items.append(
                {
                    "id": psd.id,
                    "psd_name": psd.psd_name,
                    "psd_type": psd.psd_type,
                    "order": psd.order,
                    "preview_image": preview_url,
                    "has_mesh_json": bool(psd.mesh_json),
                    "shapes": shapes,
                }
            )

        return success(
            data={"product_id": product.id, "psds": items},
            message="Product PSD shapes retrieved successfully.",
            status_code=200,
        )