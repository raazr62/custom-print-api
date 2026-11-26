"""
Records each smart object's own size (the print area) in mesh_json for PSDs that
were processed before the mesh extraction stored it. The editor canvas is sized
from it (see utils/extract_psd_shape.py). Only the missing width/height are added.
"""
import os

from django.db import migrations


def add_smart_object_sizes(apps, schema_editor):
    from psd_tools import PSDImage

    from apps.psd_management.services.psd_mesh_service import extract_placed_layer_data

    ProductPSD = apps.get_model("psd_management", "ProductPSD")
    for psd_obj in ProductPSD.objects.exclude(mesh_json=None).exclude(psd_file=""):
        mesh = psd_obj.mesh_json
        layers = mesh.get("children", []) if isinstance(mesh, dict) else mesh
        if not isinstance(layers, list):
            continue
        missing = [
            item for item in layers
            if isinstance(item, dict)
            and isinstance(item.get("placedLayer"), dict)
            and not (item["placedLayer"].get("width") and item["placedLayer"].get("height"))
        ]
        if not missing:
            continue

        try:
            path = psd_obj.psd_file.path
            if not os.path.exists(path):
                continue
            psd = PSDImage.open(path)
        except Exception:
            continue

        sizes = {}
        for layer in psd.descendants():
            if getattr(layer, "kind", None) != "smartobject":
                continue
            data = extract_placed_layer_data(layer)
            if data.get("width") and data.get("height"):
                sizes.setdefault(layer.name, (data["width"], data["height"]))

        changed = False
        for item in missing:
            size = sizes.get(item.get("name"))
            if size:
                item["placedLayer"]["width"], item["placedLayer"]["height"] = size
                changed = True
        if changed:
            ProductPSD.objects.filter(pk=psd_obj.pk).update(mesh_json=mesh)


class Migration(migrations.Migration):
    dependencies = [
        ("psd_management", "0009_product_is_top_selling"),
    ]

    operations = [
        migrations.RunPython(add_smart_object_sizes, migrations.RunPython.noop),
    ]
