def extract_shapes(mesh_json):
    shapes = []

    if isinstance(mesh_json, dict):
        mesh_json = mesh_json.get("children", [])
    if not isinstance(mesh_json, list):
        return shapes

    for layer in mesh_json:
        if not isinstance(layer, dict) or layer.get("hidden"):
            continue

        if "placedLayer" not in layer:
            continue

        left = layer.get("left", 0)
        top = layer.get("top", 0)
        right = layer.get("right", left)
        bottom = layer.get("bottom", top)

        width = right - left
        height = bottom - top

        placed = layer.get("placedLayer") or {}
        so_width = int(round(float(placed.get("width") or width)))
        so_height = int(round(float(placed.get("height") or height)))

        shape_type = "square" if width == height else "rectangle"

        shapes.append({
            "id": layer.get("id"),
            "name": layer.get("name"),
            "shape": shape_type,
            "x": left,
            "y": top,
            "width": width,
            "height": height,
            "smart_object_width": so_width,
            "smart_object_height": so_height,
        })

    return shapes
