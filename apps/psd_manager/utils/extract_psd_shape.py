def extract_shapes(mesh_json):
    shapes = []

    for layer in mesh_json:
        if layer.get("hidden"):
            continue

        if "placedLayer" not in layer:
            continue

        left = layer["left"]
        top = layer["top"]
        right = layer["right"]
        bottom = layer["bottom"]

        width = right - left
        height = bottom - top

        shape_type = "square" if width == height else "rectangle"

        shapes.append({
            "id": layer.get("id"),
            "name": layer.get("name"),
            "shape": shape_type,
            "x": left,
            "y": top,
            "width": width,
            "height": height
        })

    return shapes