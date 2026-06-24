from celery import shared_task
from .models import ProductPSD
from apps.psd_manager.services.psd_mesh_service import extract_psd_to_json
import json
import uuid
import os
import tempfile
from io import BytesIO
from django.core.files.base import ContentFile
from django.conf import settings
from psd_tools import PSDImage
from .utils.public_psd_preview import composite_psd

# Extract Mesh JSON from PSD file
@shared_task
def extract_psd_mesh_task(psd_id):
    try:
        psd_obj = ProductPSD.objects.get(id=psd_id)

        if not psd_obj.psd_file:
            return "No PSD file"

        temp_path = os.path.join(
            tempfile.gettempdir(),
            f"mesh_{uuid.uuid4().hex}.json",
        )

        # extract mesh
        extract_psd_to_json(psd_obj.psd_file.path, temp_path)

        # load json
        with open(temp_path, "r", encoding="utf-8") as f:
            mesh_data = json.load(f)

        # save to DB
        psd_obj.mesh_json = mesh_data
        psd_obj.save(update_fields=["mesh_json"])

        # cleanup
        if os.path.exists(temp_path):
            os.remove(temp_path)

        return "success"

    except Exception as e:
        return str(e)

# Generate PSD preview image
@shared_task
def generate_psd_preview_task(psd_id):
    try:
        psd_obj = ProductPSD.objects.get(id=psd_id)

        if not psd_obj.psd_file:
            return "No PSD file"

        psd = PSDImage.open(psd_obj.psd_file.path)

        # 1) Admin/internal preview (full composite).
        preview = psd.composite()
        if preview is None:
            return "No composite preview"
        buffer = BytesIO()
        preview.save(buffer, format="PNG")
        buffer.seek(0)

        if psd_obj.preview_image:
            psd_obj.preview_image.delete(save=False)
        filename = f"psd_preview_{psd_obj.id}_{uuid.uuid4().hex}.png"
        psd_obj.preview_image.save(filename, ContentFile(buffer.read()), save=False)

        # 2) Public preview (object only)
        # Instead of just hiding the design layer (which ruins shadows for white t-shirts and leaves dark backgrounds for black t-shirts),
        # we generate a "Shading Map" by running the MockupEngine with a solid WHITE image.
        # This provides a perfectly bright design area with shadows and highlights baked in,
        # which the frontend can accurately use with `mix-blend-mode: multiply` against the user's canvas.
        from apps.psd_manager.services.mockup_engine import MockupEngine
        from PIL import Image

        if psd_obj.mesh_json:
            white_img = Image.new("RGBA", (1500, 1500), (255, 255, 255, 255))
            engine = MockupEngine(
                psd_path=psd_obj.psd_file.path,
                mesh_json=psd_obj.mesh_json,
                user_image=white_img
            )
            public_preview = engine.generate()
        else:
            exclude_names = getattr(
                settings,
                "PSD_PUBLIC_PREVIEW_EXCLUDE_LAYER_NAMES",
                ["Rectangle 1", "front_surface"],
            )
            public_preview = composite_psd(psd, exclude_layer_names=list(exclude_names))

        if public_preview is not None:
            public_buffer = BytesIO()
            public_preview.save(public_buffer, format="PNG")
            public_buffer.seek(0)

            if psd_obj.public_preview_image:
                psd_obj.public_preview_image.delete(save=False)
            public_filename = f"psd_public_preview_{psd_obj.id}_{uuid.uuid4().hex}.png"
            psd_obj.public_preview_image.save(
                public_filename,
                ContentFile(public_buffer.read()),
                save=False,
            )

        psd_obj.save(update_fields=["preview_image", "public_preview_image"])

        return "success"
    except Exception as e:
        return str(e)