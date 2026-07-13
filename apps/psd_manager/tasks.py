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


def _get_public_preview_exclusions(psd_obj, default_names):
    exclude_names = list(default_names or [])

    mesh_json = psd_obj.mesh_json
    if isinstance(mesh_json, dict):
        mesh_json = mesh_json.get("children", [])

    if isinstance(mesh_json, list):
        for layer in mesh_json:
            if not isinstance(layer, dict):
                continue
            
            name = layer.get("name")
            if not name:
                continue

            name_lower = str(name).lower()
            
            # Avoid excluding background
            if "background" in name_lower:
                continue

            is_placed = "placedLayer" in layer
            is_overlay = any(kw in name_lower for kw in ["layer", "shadow", "highlight", "overlay"])

            # Overlay excluder
            if is_placed or is_overlay:
                exclude_names.append(str(name))

    # Keep order stable while removing duplicates.
    seen = set()
    deduped = []
    for name in exclude_names:
        normalized = str(name).strip().lower()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        deduped.append(name)

    return deduped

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
        # Exclude the PSD's design/placed layers so the public image shows only the object itself.
        exclude_names = getattr(
            settings,
            "PSD_PUBLIC_PREVIEW_EXCLUDE_LAYER_NAMES",
            ["Rectangle 1", "front_surface"],
        )
        public_preview = composite_psd(
            psd,
            exclude_layer_names= _get_public_preview_exclusions(psd_obj, list(exclude_names)),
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

# test for commit 


# test for commit 