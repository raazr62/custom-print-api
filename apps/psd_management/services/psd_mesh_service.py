from psd_tools import PSDImage
import json
import os

try:
    from psd_tools.constants import Tag
except Exception:
    Tag = None

try:
    import attr as _attr_module
except ImportError:
    _attr_module = None


def jsonable(obj, depth=0, max_depth=20, _seen=None):
    """Recursively converts psd-tools internal structures into plain Python dicts/lists."""
    if _seen is None:
        _seen = set()
    if depth > max_depth:
        return "<max depth>"
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, bytes):
        try:
            return obj.decode("utf-8", errors="replace")
        except Exception:
            return repr(obj)
    obj_id = id(obj)
    if obj_id in _seen:
        return "<circular ref>"
    if isinstance(obj, dict):
        _seen.add(obj_id)
        return {
            (k.decode("utf-8", "replace") if isinstance(k, bytes) else str(k)): jsonable(
                v, depth + 1, max_depth, _seen
            )
            for k, v in obj.items()
        }
    if isinstance(obj, (list, tuple)):
        _seen.add(obj_id)
        return [jsonable(v, depth + 1, max_depth, _seen) for v in obj]
    if _attr_module is not None and _attr_module.has(type(obj)):
        _seen.add(obj_id)
        try:
            out = {"__type__": type(obj).__name__}
            for f in _attr_module.fields(type(obj)):
                try:
                    out[f.name] = jsonable(getattr(obj, f.name), depth + 1, max_depth, _seen)
                except Exception as e:
                    out[f.name] = f"<error: {e}>"
            return out
        except Exception:
            pass
    if hasattr(obj, "value") and not callable(getattr(obj, "value")):
        try:
            return jsonable(obj.value, depth + 1, max_depth, _seen)
        except Exception:
            pass
    if hasattr(obj, "__dict__") and vars(obj):
        _seen.add(obj_id)
        return jsonable(vars(obj), depth + 1, max_depth, _seen)
    slots = getattr(obj, "__slots__", None)
    if slots:
        _seen.add(obj_id)
        out = {"__type__": type(obj).__name__}
        for s in slots:
            try:
                out[s] = jsonable(getattr(obj, s), depth + 1, max_depth, _seen)
            except Exception:
                pass
        return out
    if hasattr(obj, "items"):
        try:
            return jsonable(dict(obj.items()), depth + 1, max_depth, _seen)
        except Exception:
            pass
    return str(obj)


def resolve(node):
    """Unwraps psd-tools typed descriptor nodes into clean Python primitives."""
    if isinstance(node, dict):
        t = node.get("__type__")
        if t in ("Double", "Integer", "UnitFloat"):
            return node["value"]
        if t == "Enumerated":
            return node["enum"]
        if t == "List":
            return [resolve(x) for x in node["_items"]]
        if t == "UnitFloats":
            return node["values"]
        if t in ("Descriptor", "DescriptorBlock", "DescriptorBlock2"):
            return {k: resolve(v) for k, v in node["_items"].items()}
        if t == "ObjectArray":
            inner = node["_items"]
            if len(inner) == 1:
                return resolve(next(iter(inner.values())))
            return {k: resolve(v) for k, v in inner.items()}
        if t and "_items" in node:
            return resolve(node["_items"])
        if t and "value" in node:
            return resolve(node["value"])
        return {k: resolve(v) for k, v in node.items() if k != "__type__"}
    if isinstance(node, list):
        return [resolve(x) for x in node]
    return node


# Utility functions to convert psd-tools data structures into plain JSON-serializable formats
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

    if hasattr(value, "enum"):
        try:
            return sanitize_key(getattr(value, "enum"))
        except Exception:
            pass

    if hasattr(value, "items"):
        try:
            return {sanitize_key(k): to_plain(v) for k, v in value.items()}
        except Exception:
            pass

    if hasattr(value, "__iter__"):
        try:
            return [to_plain(v) for v in value]
        except Exception:
            pass

    if hasattr(value, "_asdict"):
        try:
            return {str(k): to_plain(v) for k, v in value._asdict().items()}
        except Exception:
            pass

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


def sanitize_key(key):
    if isinstance(key, bytes):
        try:
            key = key.decode("utf-8", errors="ignore")
        except Exception:
            key = str(key)
    else:
        key = str(key)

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
    "deformNumRows": "deformNumRows",
    "deformNumCols": "deformNumCols",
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
    "warpCylinder": "cylinder",
}


WARP_ROTATE_MAP = {
    "Hrzn": "horizontal",
    "Vrtc": "vertical",
}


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
        env_out = {}
        for ck, cv in custom.items():
            s_ck = sanitize_key(ck)
            if s_ck == "meshPoints":
                mesh = normalize_mesh_points(to_plain(cv))
                if mesh:
                    env_out["meshPoints"] = mesh
            elif s_ck == "quiltSliceX":
                env_out["quiltSliceX"] = as_number_list(to_plain(cv))
            elif s_ck == "quiltSliceY":
                env_out["quiltSliceY"] = as_number_list(to_plain(cv))
        if env_out:
            out["customEnvelopeWarp"] = env_out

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
    if "deformNumRows" not in out:
        out["deformNumRows"] = 4
    if "deformNumCols" not in out:
        out["deformNumCols"] = 4
    if "uOrder" not in out:
        out["uOrder"] = 4
    if "vOrder" not in out:
        out["vOrder"] = 4

    return out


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


def get_attr(obj, name, default=None):
    try:
        return getattr(obj, name)
    except Exception:
        return default


def normalize_opacity(raw_opacity):
    if raw_opacity is None:
        return 1.0
    try:
        val = float(raw_opacity)
    except Exception:
        return 1.0
    return val / 255.0 if val > 1.0 else val


def safe_int(value, default=0):
    try:
        return int(value)
    except Exception:
        return int(default)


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


def extract_placed_layer_data(layer):
    """Extracts Smart Object transform, intrinsic size (Sz), and warp/quiltWarp mesh data."""
    result = {}
    placed_found = False

    # 1. Inspect raw tagged blocks first using psd-processing-tinker's exact resolver
    tagged_blocks = getattr(getattr(layer, "_record", None), "tagged_blocks", None) or getattr(
        layer, "tagged_blocks", None
    )
    so_block = None
    if tagged_blocks is not None and Tag is not None:
        for tag_key in (
            getattr(Tag, "SMART_OBJECT_LAYER_DATA1", None),
            getattr(Tag, "SMART_OBJECT_LAYER_DATA2", None),
            getattr(Tag, "PLACED_LAYER2", None),
            getattr(Tag, "PLACED_LAYER1", None),
        ):
            if tag_key is not None and tag_key in tagged_blocks:
                so_block = tagged_blocks[tag_key]
                break

    if so_block is not None:
        try:
            block_payload = getattr(so_block, "data", so_block)
            resolved_top = resolve(jsonable(block_payload))
            resolved = (
                resolved_top.get("data", resolved_top)
                if isinstance(resolved_top, dict)
                else {}
            )
            if isinstance(resolved, dict):
                placed_found = True
                trnf = resolved.get("Trnf")
                if trnf is not None:
                    flat = flatten_transform(trnf)
                    if flat:
                        result["transform"] = flat

                sz = resolved.get("Sz  ") or resolved.get("Sz")
                if isinstance(sz, dict):
                    w_val = sz.get("Wdth")
                    h_val = sz.get("Hght")
                    if w_val is not None and h_val is not None:
                        result["width"] = float(w_val)
                        result["height"] = float(h_val)

                quilt = resolved.get("quiltWarp")
                warp_desc = resolved.get("warp")

                # Prefer quiltWarp when it contains custom multi-slice / cylindrical warp
                active_warp = None
                if isinstance(quilt, dict) and (
                    quilt.get("warpStyle") == "warpCustom" or "customEnvelopeWarp" in quilt
                ):
                    active_warp = quilt
                elif isinstance(warp_desc, dict):
                    active_warp = warp_desc
                elif isinstance(quilt, dict):
                    active_warp = quilt

                if active_warp is not None:
                    result["warp"] = normalize_warp(active_warp)
                if isinstance(quilt, dict):
                    result["quiltWarp"] = normalize_warp(quilt)
        except Exception:
            pass

    # 2. Also check high-level psd-tools attributes if needed
    candidates = []
    for attr in ("placed_layer", "placedLayer", "smart_object", "_placed_layer"):
        try:
            obj = getattr(layer, attr, None)
        except Exception:
            obj = None
        if obj is not None:
            candidates.append(obj)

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
            if dst_key in result:
                continue
            try:
                val = getattr(placed, src_attr, None)
            except Exception:
                val = None
            if val is not None:
                result[dst_key] = to_plain(val)

        if "transform" not in result:
            try:
                placed_transform = getattr(placed, "transform", None)
            except Exception:
                placed_transform = None
            flat = flatten_transform(placed_transform)
            if flat:
                result["transform"] = flat

    if not placed_found:
        return None

    if "transform" not in result:
        try:
            layer_transform = getattr(layer, "transform", None)
        except Exception:
            layer_transform = None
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

    if "warp" in result and isinstance(result["warp"], dict):
        result["warp"] = normalize_warp(result["warp"])

    if "resolution" in result and isinstance(result["resolution"], (int, float)):
        result["resolution"] = {
            "value": float(result["resolution"]),
            "units": "Density",
        }

    return result


def scan_layers(container, output):
    for layer in container:
        if hasattr(layer, "is_group") and layer.is_group():
            scan_layers(layer, output)
            continue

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
            "kind": str(get_attr(layer, "kind", "")),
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

        name_source = get_attr(layer, "name_source", None)
        if name_source is not None:
            data["nameSource"] = str(name_source)

        placed_data = extract_placed_layer_data(layer)
        if placed_data:
            data["placedLayer"] = placed_data

        output.append(data)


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
