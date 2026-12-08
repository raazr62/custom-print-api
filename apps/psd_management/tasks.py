from celery import shared_task
from .models import ProductPSD
from apps.psd_management.services.psd_mesh_service import extract_psd_to_json
import json
import uuid
import os
import tempfile
from io import BytesIO
from django.core.files.base import ContentFile
from django.conf import settings
from psd_tools import PSDImage
from .services.mockup_engine import get_flat_layer_list, is_design_smart_object
from .services.baked_view import ensure_baked
from .utils.public_psd_preview import composite_psd


def design_layer_ids(psd):
    """
    The layers that take the customer's design: the same smart objects the mockup
    engine fills (background / shadow / highlight copies are kept, they are part of
    the product photo). Layers clipped to them are hidden with them by psd-tools.

    Chosen by layer kind, not by name: generic names such as "Layer 1" are often the
    product photo itself, so a name rule can hide every layer and leave a blank image.
    """
    return {layer.layer_id for layer in get_flat_layer_list(psd) if is_design_smart_object(layer)}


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

        # Bake the render lookup tables now, so the first customer doesn't wait.
        # A PSD that can't be baked is rendered by MockupEngine as before.
        ensure_baked(psd_obj)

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

        # 2) Public preview (the product without the design area)
        public_preview = composite_psd(
            psd,
            exclude_layer_ids=design_layer_ids(psd),
            # extra layers to hide, by name (optional setting)
            exclude_layer_names=getattr(settings, "PSD_PUBLIC_PREVIEW_EXCLUDE_LAYER_NAMES", []),
        )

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