from celery import shared_task
from .models import ProductPSD
from apps.psd_manager.services.psd_mesh_service import extract_psd_to_json
import json
import uuid
import os
import tempfile
from io import BytesIO
from django.core.files.base import ContentFile
from psd_tools import PSDImage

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
        psd_obj.save(update_fields=["preview_image"])

        return "success"
    except Exception as e:
        return str(e)