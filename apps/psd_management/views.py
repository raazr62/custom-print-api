import os
from django.conf import settings
import uuid
from .models import Product, ProductPSD
from rest_framework.views import APIView
from apps.utils.helpers import success, error
from rest_framework.permissions import IsAuthenticated, AllowAny
from .utils.extract_psd_shape import extract_shapes
from .serializers import ProductSerializer
from .services.mockup_engine import MockupEngine
from apps.product_management.serializers import ProductCategorySerializer
from apps.product_management.models import ProductCategory

# All Products 
class ProductsView(APIView):
    permission_classes = [AllowAny]
    
    def get(self, request):
        category = request.query_params.get("category")

        if category:
            try:
                category_obj = ProductCategory.objects.get(
                    product_category=category
                )
            except ProductCategory.DoesNotExist:
                return error(
                    message="Product category not found.",
                    errors=None,
                    status_code=404
                )

            serializer = ProductCategorySerializer(
                category_obj,
                context={"request": request}
            )

            return success(
                data=serializer.data,
                message="Products retrieved successfully.",
                status_code=200
            )

        else:
            categories = ProductCategory.objects.all()

            serializer = ProductCategorySerializer(
                categories,
                many=True,
                context={"request": request}
            )

            return success(
                data=serializer.data,
                message="Products retrieved successfully.",
                status_code=200
            )

# All PSDs & Filter with type (mockup, preview)
class PSDsView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, product_id):
        try:
            product = Product.objects.get(id=product_id)
        except Product.DoesNotExist:
            return error(
                message="Product not found.",
                errors=None,
                status_code=404
            )

        psd_type = request.query_params.get("psd_type")

        psds = ProductPSD.objects.filter(product_id=product_id)

        if psd_type:
            psds = psds.filter(psd_type=psd_type)

        psds = psds.order_by("order", "id")

        items = []

        for psd in psds:
            preview_url = None
            try:
                if getattr(psd, "public_preview_image", None):
                    preview_url = psd.public_preview_image.url
                elif psd.preview_image:
                    preview_url = psd.preview_image.url
            except Exception:
                preview_url = None

            if preview_url and preview_url.startswith("/"):
                preview_url = request.build_absolute_uri(preview_url)

            shapes = []
            if psd.mesh_json:
                shapes = extract_shapes(psd.mesh_json)

            items.append({
                "id": psd.id,
                "psd_name": psd.psd_name,
                "psd_type": psd.psd_type,
                "order": psd.order,
                "preview_image": preview_url,
                "has_mesh_json": bool(psd.mesh_json),
                "shapes": shapes,
            })

        return success(
            data={
                "product_id": product.id,
                "psds": items
            },
            message="Product PSD shapes retrieved successfully.",
            status_code=200,
        )

# PSD Preview
class PreviewPSDView(APIView):
    permission_classes = [AllowAny]

    def post(self, request, product_id):
        try:
            product = Product.objects.get(id=product_id)
        except Product.DoesNotExist:
            return error(
                message="Product not found.",
                errors=None,
                status_code=404,
            )

        # Get uploaded images
        front_image = request.FILES.get("front_image")
        back_image = request.FILES.get("back_image")

        if not front_image and not back_image:
            return error(
                message="At least one image (front_image or back_image) is required.",
                errors=None,
                status_code=400,
            )

        psds = ProductPSD.objects.filter(
            product_id=product.id
        ).order_by("order", "id")

        if not psds.exists():
            return success(
                data={
                    "product_id": product.id,
                    "mockups": [],
                },
                message="No preview PSDs found for this product.",
                status_code=200,
            )

        # Map PSD name -> uploaded image
        image_mapping = {
            "front": front_image,
            "back": back_image,
        }

        # Optional placement / fitting parameters (matching psd-processing-tinker)
        fit_mode = request.data.get("fit_mode", "fill")
        raw_use_mask = request.data.get("use_mask", True)
        use_mask = str(raw_use_mask).lower() not in ("false", "0", "no")
        default_scale = request.data.get("scale")
        default_offset_x = request.data.get("offset_x")
        default_offset_y = request.data.get("offset_y")

        output_dir = os.path.join(settings.MEDIA_ROOT, "generated")
        os.makedirs(output_dir, exist_ok=True)

        results = []

        for psd_obj in psds:

            if not psd_obj.psd_file:
                return error(
                    message=f"PSD file is missing for PSD id {psd_obj.id}.",
                    errors=None,
                    status_code=400,
                )

            side_key = (psd_obj.psd_name or "front").lower()

            # Select image based on PSD name (fallback to whichever image was uploaded if single-sided)
            user_image = image_mapping.get(side_key)
            if not user_image and len(psds) == 1:
                user_image = front_image or back_image

            # Skip if user didn't upload the required image
            if not user_image:
                continue

            # Reset file pointer in case the same uploaded file is used across multiple PSDs
            if hasattr(user_image, "seek"):
                user_image.seek(0)

            scale = request.data.get(f"{side_key}_scale", default_scale)
            offset_x = request.data.get(f"{side_key}_offset_x", default_offset_x)
            offset_y = request.data.get(f"{side_key}_offset_y", default_offset_y)

            engine = MockupEngine(
                psd_path=psd_obj.psd_file.path,
                mesh_json=psd_obj.mesh_json,
                user_image=user_image,
                fit_mode=fit_mode,
                use_mask=use_mask,
                scale=scale,
                offset_x=offset_x,
                offset_y=offset_y,
            )

            final_image = engine.generate()

            filename = f"preview_mockup_{psd_obj.id}_{uuid.uuid4().hex}.png"
            output_path = os.path.join(output_dir, filename)
            final_image.save(output_path)

            image_url = request.build_absolute_uri(
                f"{settings.MEDIA_URL}generated/{filename}"
            )

            results.append(
                {
                    "psd_id": psd_obj.id,
                    "psd_type": psd_obj.psd_type,
                    "psd_name": psd_obj.psd_name,
                    "order": psd_obj.order,
                    "image": image_url,
                }
            )

        return success(
            data={
                "product_id": product.id,
                "mockups": results,
            },
            message="Preview mockups generated successfully.",
            status_code=200,
        )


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
                if getattr(psd, "public_preview_image", None):
                    preview_url = psd.public_preview_image.url
                elif psd.preview_image:
                    preview_url = psd.preview_image.url
            except Exception:
                preview_url = None

            if preview_url and preview_url.startswith("/"):
                preview_url = request.build_absolute_uri(preview_url)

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

# Generate Mockup from PSD
class GenerateMockupView(APIView):
    permission_classes = [AllowAny]

    def post(self, request, psd_id):

        try:
            psd_obj = ProductPSD.objects.get(id=psd_id)
        except ProductPSD.DoesNotExist:
            return error(message="PSD not found.", errors=None, status_code=404)

        try:
            if not psd_obj.psd_file:
                return error(message="PSD file is missing.", errors=None, status_code=400)

            image = request.FILES.get("image")

            if not image:
                return error(message="Image required", errors=None, status_code=400)

            fit_mode = request.data.get("fit_mode", "fill")
            raw_use_mask = request.data.get("use_mask", True)
            use_mask = str(raw_use_mask).lower() not in ("false", "0", "no")
            scale = request.data.get("scale")
            offset_x = request.data.get("offset_x")
            offset_y = request.data.get("offset_y")

            engine = MockupEngine(
                psd_path=psd_obj.psd_file.path,
                mesh_json=psd_obj.mesh_json,
                user_image=image,
                fit_mode=fit_mode,
                use_mask=use_mask,
                scale=scale,
                offset_x=offset_x,
                offset_y=offset_y,
            )

            final_image = engine.generate()

            output_dir = os.path.join(settings.MEDIA_ROOT, "generated")
            os.makedirs(output_dir, exist_ok=True)

            filename = f"mockup_{psd_id}.png"
            output_path = os.path.join(output_dir, filename)
            final_image.save(output_path)

            image_url = request.build_absolute_uri(f"{settings.MEDIA_URL}generated/{filename}")
            return success(data={"image": image_url}, message="Mockup generated successfully.", status_code=200)

        except Exception as e:
            return error(message=str(e), errors=None, status_code=500)
