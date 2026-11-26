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

        # Area the design covers in the mockup photo (it includes the warp, e.g. a cap's curve)
        bbox_width = right - left
        bbox_height = bottom - top

        # The print area itself (the smart object's own size). The editor canvas must have
        # this shape: the mockup engine fills the print area with the design and cuts off
        # whatever sticks out, so a canvas of another shape loses part of the design.
        placed = layer.get("placedLayer") or {}
        so_width = int(round(float(placed.get("width") or bbox_width)))
        so_height = int(round(float(placed.get("height") or bbox_height)))
        width, height = so_width, so_height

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
            "bbox_width": bbox_width,
            "bbox_height": bbox_height,
        })

    return shapes
