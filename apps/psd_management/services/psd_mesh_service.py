from psd_tools import PSDImage
import json
import os

try:
    from psd_tools.constants import Tag
except Exception:
    Tag = None

# Utility functions to convert psd-tools data structures into plain JSON-serializable formats,
def to_plain(value):
    if isinstance(value, bytes):
        try:
            return value.decode("utf-8", errors="ignore")
        except Exception:
            return str(value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (list, tuple)):
        return [to_plain(v) for v in value]
    if isinstance(value, dict):
        return {str(k): to_plain(v) for k, v in value.items()}

    # Many psd-tools scalar wrappers expose .value and optionally .unit.
    if hasattr(value, "value"):
        try:
            raw_value = getattr(value, "value")
            raw_unit = getattr(value, "unit", None)
            if raw_unit is not None:
                unit_name = sanitize_key(raw_unit)
                unit_name = UNIT_MAP.get(unit_name, unit_name)
                return {
                    "value": to_plain(raw_value),
                    "units": unit_name,
                }
            return to_plain(raw_value)
        except Exception:
            pass

    # Enum-like wrappers (common in PSD descriptors).
    if hasattr(value, "enum"):
        try:
            return sanitize_key(getattr(value, "enum"))
        except Exception:
            pass

    # psd-tools descriptor-like objects often expose .items().
    if hasattr(value, "items"):
        try:
            return {sanitize_key(k): to_plain(v) for k, v in value.items()}
        except Exception:
            pass

    # Generic iterable fallback for list-like descriptor containers.
    if hasattr(value, "__iter__"):
        try:
            return [to_plain(v) for v in value]
        except Exception:
            pass

    # Named tuple / dataclass style conversion.
    if hasattr(value, "_asdict"):
        try:
            return {str(k): to_plain(v) for k, v in value._asdict().items()}
        except Exception:
            pass

    # Generic object fallback.
    if hasattr(value, "__dict__"):
        try:
            return {
                str(k): to_plain(v)
                for k, v in value.__dict__.items()
                if not str(k).startswith("_")
            }
        except Exception:
            pass

    return str(value)

# Some PSD keys are byte strings or have inconsistent naming; this function normalizes them to clean strings.
def sanitize_key(key):
    if isinstance(key, bytes):
        try:
            key = key.decode("utf-8", errors="ignore")
        except Exception:
            key = str(key)
    else:
        key = str(key)

    # Converts strings like "b'warpStyle'" to "warpStyle".
    if key.startswith("b'") and key.endswith("'"):
        key = key[2:-1]
    elif key.startswith('b"') and key.endswith('"'):
        key = key[2:-1]

    return key.strip()


UNIT_MAP = {
    "#Pxl": "Pixels",
    "#Rlt": "Percent",
    "#Ang": "Angle",
    "Density": "Density",
    "pixels": "Pixels",
    "pixel": "Pixels",
}


WARP_KEY_MAP = {
    "warpStyle": "style",
    "warpValue": "value",
    "warpPerspective": "perspective",
    "warpPerspectiveOther": "perspectiveOther",
    "warpRotate": "rotate",
    "uOrder": "uOrder",
    "vOrder": "vOrder",
    "bounds": "bounds",
    "customEnvelopeWarp": "customEnvelopeWarp",
}


BOUND_KEY_MAP = {
    "Top": "top",
    "Top ": "top",
    "Left": "left",
    "Btom": "bottom",
    "Rght": "right",
    "bottom": "bottom",
    "right": "right",
    "left": "left",
    "top": "top",
}


WARP_STYLE_MAP = {
    "warpCustom": "custom",
    "warpNone": "none",
    "warpArc": "arc",
    "warpArcLower": "arc lower",
    "warpArcUpper": "arc upper",
    "warpArch": "arch",
    "warpBulge": "bulge",
    "warpSqueeze": "squeeze",
    "warpTwist": "twist",
    "warpFish": "fish",
    "warpRise": "rise",
    "warpFisheye": "fisheye",
    "warpInflate": "inflate",
    "warpWave": "wave",
    "warpShear": "shear",
}


WARP_ROTATE_MAP = {
    "Hrzn": "horizontal",
    "Vrtc": "vertical",
}

# Normalization functions for warp and mesh data, which can be complex nested structures with various naming conventions and formats.
def as_number_list(values):
    out = []
    if isinstance(values, dict) and "values" in values:
        values = values.get("values")
    if not isinstance(values, list):
        return out
    for v in values:
        if isinstance(v, dict) and "value" in v:
            v = v.get("value")
        try:
            out.append(float(v))
        except Exception:
            continue
    return out

# Normalizes warp bounds which can be in various formats (dict with value/unit, plain number, etc.) into a consistent dict format.
def normalize_bound(value):
    if isinstance(value, dict):
        val = value.get("value") if "value" in value else value
        units = value.get("units", "Pixels")
        return {
            "value": float(val) if isinstance(val, (int, float)) else to_plain(val),
            "units": UNIT_MAP.get(sanitize_key(units), sanitize_key(units)),
        }
    if isinstance(value, (int, float)):
        return {"value": float(value), "units": "Pixels"}
    return {"value": to_plain(value), "units": "Pixels"}

# Normalizes mesh points which can be in various formats (list of dicts, dict with Hrzn/Vrtc keys, etc.) into a consistent list of dicts with type and values.
def normalize_mesh_points(raw_mesh):
    if isinstance(raw_mesh, list):
        normalized = []
        for item in raw_mesh:
            if isinstance(item, dict) and "type" in item and "values" in item:
                normalized.append({
                    "type": "horizontal" if str(item.get("type")).lower().startswith("h") else "vertical",
                    "values": as_number_list(item.get("values")),
                })
        return normalized

    if not isinstance(raw_mesh, dict):
        return None

    horizontal = None
    vertical = None
    for k, v in raw_mesh.items():
        key = sanitize_key(k)
        if key in ("Hrzn", "horizontal"):
            horizontal = as_number_list(v)
        elif key in ("Vrtc", "vertical"):
            vertical = as_number_list(v)

    output = []
    if horizontal:
        output.append({"type": "horizontal", "values": horizontal})
    if vertical:
        output.append({"type": "vertical", "values": vertical})
    return output if output else None

# Normalizes the warp data structure, which can be a complex nested dict with various naming conventions, into a consistent format with known keys and sensible defaults.
def normalize_warp(raw_warp):
    if not isinstance(raw_warp, dict):
        return raw_warp

    cleaned = {sanitize_key(k): v for k, v in raw_warp.items()}
    out = {}

    for k, v in cleaned.items():
        dst = WARP_KEY_MAP.get(k)
        if dst and dst not in ("bounds", "customEnvelopeWarp"):
            if isinstance(v, dict) and "value" in v and len(v.keys()) <= 2:
                val = v.get("value")
            else:
                val = to_plain(v)
            
            # Apply enum string mappings
            if dst == "style":
                val = WARP_STYLE_MAP.get(sanitize_key(val), val)
            elif dst == "rotate":
                val = WARP_ROTATE_MAP.get(sanitize_key(val), val)
            
            out[dst] = val

    bounds = cleaned.get("bounds")
    if isinstance(bounds, dict):
        nb = {}
        for bk, bv in bounds.items():
            mapped = BOUND_KEY_MAP.get(sanitize_key(bk), sanitize_key(bk).lower())
            nb[mapped] = normalize_bound(to_plain(bv))
        out["bounds"] = nb

    custom = cleaned.get("customEnvelopeWarp")
    if isinstance(custom, dict):
        mesh = None
        for ck, cv in custom.items():
            if sanitize_key(ck) == "meshPoints":
                mesh = normalize_mesh_points(to_plain(cv))
                break
        if mesh:
            out["customEnvelopeWarp"] = {"meshPoints": mesh}

    # sensible defaults for known warp fields
    if "style" not in out:
        out["style"] = "custom" if "customEnvelopeWarp" in out else "none"
    if "value" not in out:
        out["value"] = 0
    if "perspective" not in out:
        out["perspective"] = 0
    if "perspectiveOther" not in out:
        out["perspectiveOther"] = 0
    if "rotate" not in out:
        out["rotate"] = "horizontal"

    return out

# Flatten a 3x3 affine transform matrix into a list of 8 values (excluding the last row which is always [0, 0, 1]) for easier JSON serialization and compatibility with common PSD transform representations.
def flatten_transform(transform):
    if transform is None:
        return None
    plain = to_plain(transform)
    if isinstance(plain, list):
        flat = []
        for item in plain:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                flat.extend([float(item[0]), float(item[1])])
            else:
                flat.append(float(item))
        if len(flat) == 8:
            return flat
    return None

# Safe attribute access with default fallback, to handle cases where certain PSD layer attributes may not be present or accessible without throwing exceptions.
def get_attr(obj, name, default=None):
    try:
        return getattr(obj, name)
    except Exception:
        return default

# Normalizes opacity values which can be in various formats (0..1, 0..255, None) into a consistent float value between 0 and 1.
def normalize_opacity(raw_opacity):
    if raw_opacity is None:
        return 1.0
    try:
        val = float(raw_opacity)
    except Exception:
        return 1.0
    # Some APIs expose opacity in 0..1, others in 0..255.
    return val / 255.0 if val > 1.0 else val

# Safe integer conversion with default fallback, to handle cases where numeric attributes may be in unexpected formats or missing.
def safe_int(value, default=0):
    try:
        return int(value)
    except Exception:
        return int(default)

# Recursive search through nested dicts and lists to find the first occurrence of any of the specified keys, which is useful for extracting data from complex PSD descriptor structures where the relevant data may be nested under various levels and naming conventions.
def first_recursive_key(data, keys):
    normalized_keys = {sanitize_key(k) for k in keys}
    if isinstance(data, dict):
        for key, value in data.items():
            if sanitize_key(key) in normalized_keys:
                return value
            found = first_recursive_key(value, normalized_keys)
            if found is not None:
                return found
    elif isinstance(data, list):
        for value in data:
            found = first_recursive_key(value, normalized_keys)
            if found is not None:
                return found
    return None

# Extracts placed layer data from a PSD layer, handling various possible attribute names and structures that may contain the relevant information about the placed/smart object, including its transform, warp, resolution, and other properties. This function is designed to be robust against different versions of psd-tools and variations in PSD file structures.
def extract_placed_layer_data(layer):
    candidates = []
    for attr in ("placed_layer", "placedLayer", "smart_object", "_placed_layer"):
        try:
            obj = getattr(layer, attr, None)
        except Exception:
            obj = None
        if obj is not None:
            candidates.append(obj)

    # Try to use layer-level transform as well (sometimes present directly on layer).
    try:
        layer_transform = getattr(layer, "transform", None)
    except Exception:
        layer_transform = None

    result = {}
    placed_found = False

    for placed in candidates:
        placed_found = True

        for src_attr, dst_key in (
            ("id", "id"),
            ("placed", "placed"),
            ("type", "type"),
            ("width", "width"),
            ("height", "height"),
            ("resolution", "resolution"),
            ("crop", "crop"),
            ("comp", "comp"),
            ("compInfo", "compInfo"),
            ("warp", "warp"),
        ):
            try:
                val = getattr(placed, src_attr, None)
            except Exception:
                val = None
            if val is not None:
                result[dst_key] = to_plain(val)

        placed_transform = None
        try:
            placed_transform = getattr(placed, "transform", None)
        except Exception:
            placed_transform = None

        flat = flatten_transform(placed_transform)
        if flat:
            result["transform"] = flat

    # Fallback transform order: placed -> layer -> bounds
    if "transform" not in result:
        flat = flatten_transform(layer_transform)
        if flat:
            result["transform"] = flat

    if "transform" not in result:
        result["transform"] = [
            float(layer.left), float(layer.top),
            float(layer.right), float(layer.top),
            float(layer.right), float(layer.bottom),
            float(layer.left), float(layer.bottom),
        ]

    if "warp" in result:
        result["warp"] = normalize_warp(to_plain(result.get("warp")))

    # Keep compatibility with known working schema.
    if "resolution" in result and isinstance(result["resolution"], (int, float)):
        result["resolution"] = {
            "value": float(result["resolution"]),
            "units": "Density",
        }

    if not placed_found:
        # Fallback: try tagged block smart-object data descriptors.
        tb = None
        try:
            tb = getattr(layer, "tagged_blocks", None)
        except Exception:
            tb = None

        raw_candidates = []
        if tb is not None and Tag is not None:
            for tag_name in (
                "SMART_OBJECT_LAYER_DATA1",
                "SMART_OBJECT_LAYER_DATA2",
                "PLACED_LAYER1",
                "PLACED_LAYER2",
            ):
                tag = getattr(Tag, tag_name, None)
                if tag is None:
                    continue
                try:
                    block_data = tb.get_data(tag)
                except Exception:
                    block_data = None
                if block_data is not None:
                    raw_candidates.append(to_plain(block_data))

        if raw_candidates:
            tagged = raw_candidates[0]
            if isinstance(tagged, dict):
                # Best effort mapping of potential transform keys.
                tr = first_recursive_key(tagged, {"transform", "Trnf", "nonAffineTransform"})
                if tr is not None:
                    flat = flatten_transform(tr)
                    if flat:
                        result["transform"] = flat
                warp_value = first_recursive_key(tagged, {"warp", "warpData", "warp_data"})
                if warp_value is not None:
                    result["warp"] = normalize_warp(to_plain(warp_value))
                # Keep raw descriptor for debugging and future key-mapping.
                result["rawTaggedBlock"] = tagged
            else:
                result["rawTaggedBlock"] = tagged

            if "transform" not in result:
                result["transform"] = [
                    float(layer.left), float(layer.top),
                    float(layer.right), float(layer.top),
                    float(layer.right), float(layer.bottom),
                    float(layer.left), float(layer.bottom),
                ]

            return result

        return None

    return result

# Recursive search through nested dicts and lists to find the first occurrence of any of the specified keys, which is useful for extracting data from complex PSD descriptor structures where the relevant data may be nested under various levels and naming conventions.
def scan_layers(container, output):
    for layer in container:

        left = safe_int(get_attr(layer, "left", 0), 0)
        top = safe_int(get_attr(layer, "top", 0), 0)
        right = safe_int(get_attr(layer, "right", left), left)
        bottom = safe_int(get_attr(layer, "bottom", top), top)

        blend_mode = get_attr(layer, "blend_mode", "normal")
        if blend_mode is None:
            blend_mode = "normal"
        blend_mode = str(blend_mode).lower().replace("_", " ")
        if "." in blend_mode:
            blend_mode = blend_mode.split(".")[-1]

        protected = to_plain(get_attr(layer, "protected", None))
        if not isinstance(protected, dict):
            protected = {
                "transparency": bool(get_attr(layer, "transparency_protected", False)),
                "composite": False,
                "position": False,
            }
        protected = {sanitize_key(k): to_plain(v) for k, v in protected.items()}
        transparency_protected = bool(
            protected.get("transparency", get_attr(layer, "transparency_protected", False))
        )

        layer_id = get_attr(layer, "layer_id", None)
        if layer_id is None:
            layer_id = get_attr(layer, "id", None)

        ref_pt = to_plain(get_attr(layer, "reference_point", None))
        if isinstance(ref_pt, dict) and "x" in ref_pt and "y" in ref_pt:
            reference_point = {"x": ref_pt["x"], "y": ref_pt["y"]}
        else:
            reference_point = {
                "x": float(left),
                "y": float(top),
            }

        data = {
            "top": top,
            "left": left,
            "bottom": bottom,
            "right": right,
            "blendMode": blend_mode,
            "opacity": normalize_opacity(get_attr(layer, "opacity", 1.0)),
            "clipping": bool(get_attr(layer, "clipping", False)),
            "transparencyProtected": transparency_protected,
            "hidden": not bool(get_attr(layer, "visible", True)),
            "name": str(get_attr(layer, "name", "")),
            "id": layer_id,
            "blendClippendElements": bool(get_attr(layer, "blend_clipped_elements", True)),
            "blendInteriorElements": bool(get_attr(layer, "blend_interior_elements", False)),
            "knockout": bool(get_attr(layer, "knockout", False)),
            "protected": protected,
            "layerColor": str(get_attr(layer, "layer_color", "none")),
            "timestamp": to_plain(get_attr(layer, "timestamp", None)),
            "referencePoint": reference_point,
            "canvas": {},
        }

        # Optional compatibility field used by some PSD exports.
        name_source = get_attr(layer, "name_source", None)
        if name_source is not None:
            data["nameSource"] = str(name_source)

        placed_data = extract_placed_layer_data(layer)
        if placed_data:
            data["placedLayer"] = placed_data

        output.append(data)

        # recursive group scan
        if layer.is_group():
            scan_layers(layer, output)

# Main function to extract mesh data from a PSD file and save it as JSON. It loads the PSD, scans through its layers recursively, extracts relevant data including placed layer information, and saves the structured output to a JSON file.
def extract_psd_to_json(psd_path, save_path="auto_mesh.json"):
    psd = PSDImage.open(psd_path)

    result = []

    scan_layers(psd, result)

    with open(save_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)

    print("Saved:", save_path)


if __name__ == "__main__":
    default_psd = "mockup.psd"
    if os.path.exists(default_psd):
        extract_psd_to_json(default_psd)
    else:
        print("Usage: call extract_psd_to_json(psd_path) from your app, or place a file named mockup.psd next to this script.")