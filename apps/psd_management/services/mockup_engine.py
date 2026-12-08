import cv2
import numpy as np
from PIL import Image, ImageChops
from psd_tools import PSDImage
from psd_tools.constants import Tag

from .psd_mesh_service import jsonable, resolve


# ==============================================================================
# 1. PHOTOSHOP BLEND MODES
# ==============================================================================
def _normal(base, blend):
    return blend


def _multiply(base, blend):
    return ((base.astype(np.uint16) * blend.astype(np.uint16)) // 255).astype(
        np.uint8
    )


def _linear_burn(base, blend):
    return np.clip(
        base.astype(np.int16) + blend.astype(np.int16) - 255, 0, 255
    ).astype(np.uint8)


def _screen(base, blend):
    return (
        255
        - (
            (255 - base.astype(np.uint16))
            * (255 - blend.astype(np.uint16))
            // 255
        )
    ).astype(np.uint8)


def _linear_dodge(base, blend):
    return np.clip(
        base.astype(np.int16) + blend.astype(np.int16), 0, 255
    ).astype(np.uint8)


def _overlay(base, blend):
    b = base.astype(np.float32) / 255.0
    f = blend.astype(np.float32) / 255.0
    res = np.where(b < 0.5, 2.0 * b * f, 1.0 - 2.0 * (1.0 - b) * (1.0 - f))
    return np.clip(res * 255.0, 0, 255).astype(np.uint8)


def _soft_light(base, blend):
    b = base.astype(np.float32) / 255.0
    f = blend.astype(np.float32) / 255.0
    res = np.where(
        f < 0.5,
        b - (1.0 - 2.0 * f) * b * (1.0 - b),
        b + (2.0 * f - 1.0) * (np.sqrt(b) - b),
    )
    return np.clip(res * 255.0, 0, 255).astype(np.uint8)


BLEND_FUNCS = {
    "normal": _normal,
    "multiply": _multiply,
    "linear burn": _linear_burn,
    "linearburn": _linear_burn,
    "screen": _screen,
    "linear dodge": _linear_dodge,
    "lineardodge": _linear_dodge,
    "overlay": _overlay,
    "soft light": _soft_light,
    "softlight": _soft_light,
}


def normalize_blend_mode(mode_str):
    return (
        str(mode_str or "normal")
        .lower()
        .replace("blendmode.", "")
        .replace("_", " ")
        .replace("-", " ")
        .strip()
    )


# Rows computed at a time: small enough for the temporaries to stay in CPU cache.
_STRIP_ROWS = 64


def blend_patch(
    canvas: np.ndarray,
    patch: Image.Image,
    origin: tuple,
    mode_str: str,
    opacity: float = 1.0,
) -> None:
    """
    Blend an RGBA `patch` onto the uint8 RGBA `canvas` in place, with its
    top-left corner at `origin`. The patch must lie inside the canvas.

    Only the patch's non-transparent area is computed: a fully transparent
    pixel never changes the canvas.
    """
    bbox = patch.getchannel("A").getbbox()
    if bbox is None:
        return
    fg_all = np.asarray(patch.crop(bbox))
    x0, y0 = origin[0] + bbox[0], origin[1] + bbox[1]
    bg_all = canvas[y0 : y0 + fg_all.shape[0], x0 : x0 + fg_all.shape[1]]

    blend_fn = BLEND_FUNCS.get(normalize_blend_mode(mode_str), _normal)

    for top in range(0, fg_all.shape[0], _STRIP_ROWS):
        fg = fg_all[top : top + _STRIP_ROWS]
        bg = bg_all[top : top + _STRIP_ROWS]

        blended_rgb = blend_fn(bg[..., :3], fg[..., :3])
        fg_alpha = (fg[..., 3:4].astype(np.float32) / 255.0) * float(opacity)
        bg_alpha = bg[..., 3:4].astype(np.float32) / 255.0

        out_rgb = (
            bg[..., :3].astype(np.float32) * (1.0 - fg_alpha)
            + blended_rgb.astype(np.float32) * fg_alpha
        )
        out_alpha = (fg_alpha + bg_alpha * (1.0 - fg_alpha)) * 255.0

        bg[..., :3] = np.clip(out_rgb, 0, 255).astype(np.uint8)
        bg[..., 3:4] = np.clip(out_alpha, 0, 255).astype(np.uint8)


# ==============================================================================
# 2. PSD PARSER & DESCRIPTOR EXTRACTION
# ==============================================================================
def get_flat_layer_list(container):
    """Recursively collect leaf layers in bottom-to-top execution order."""
    layers = []
    for layer in container:
        if hasattr(layer, "is_group") and layer.is_group():
            layers.extend(get_flat_layer_list(layer))
        else:
            layers.append(layer)
    return layers


# Smart objects with these words in their name are part of the mockup template
# (lighting copies such as "Background copy 4", shadows, highlights), not design slots.
NON_DESIGN_SMART_OBJECT_KEYWORDS = ("background", "shadow", "highlight")


def is_design_smart_object(layer):
    """
    True only for smart objects that receive the customer's design. Template helper
    layers are smart objects too, but must keep their original pixels: replacing
    them puts a faded second copy of the design on the product.
    """
    if getattr(layer, "kind", None) != "smartobject":
        return False
    name = str(getattr(layer, "name", "")).lower()
    return not any(keyword in name for keyword in NON_DESIGN_SMART_OBJECT_KEYWORDS)


def list_smart_object_layers(psd):
    return [
        l
        for l in get_flat_layer_list(psd)
        if getattr(l, "kind", None) == "smartobject"
    ]


def _slices_in_local_space(slices, size):
    """
    Quilt slice positions must be in the smart object's own coordinates (0..size).
    Some PSDs store them in canvas coordinates instead (e.g. 272..807 for a 535 px
    wide object); read as-is, the design is sampled outside its own pixels and
    nothing shows on the product. Those are rescaled to 0..size.
    """
    values = np.array(slices, dtype=np.float64)
    if len(values) > 1:
        low, high = float(values.min()), float(values.max())
        if high > size * 1.05 and (high - low) > 1e-3:
            values = (values - low) / (high - low) * size
    return values


def extract_smart_object_data(psd, target_layer, fallback_layer_json=None):
    """
    Extracts Smart Object transform quad, intrinsic local_size (Sz), and
    multi-slice bicubic Bezier mesh (quiltWarp / warp) directly from the PSD layer,
    with fallback to pre-extracted mesh_json if needed.
    """
    tagged_blocks = getattr(getattr(target_layer, "_record", None), "tagged_blocks", {}) or {}

    so_block = None
    for tag_key in (
        Tag.SMART_OBJECT_LAYER_DATA1,
        Tag.SMART_OBJECT_LAYER_DATA2,
        Tag.PLACED_LAYER2,
        Tag.PLACED_LAYER1,
    ):
        if tag_key in tagged_blocks:
            so_block = tagged_blocks[tag_key]
            break

    opacity_val = (
        target_layer.opacity / 255.0
        if target_layer.opacity > 1
        else float(target_layer.opacity)
    )

    if so_block is not None:
        resolved_top = resolve(jsonable(so_block.data))
        resolved = (
            resolved_top.get("data", resolved_top)
            if isinstance(resolved_top, dict)
            else {}
        )
        if "Trnf" in resolved:
            trnf = resolved["Trnf"]
            sz = (
                resolved.get("Sz  ")
                or resolved.get("Sz")
                or {"Wdth": psd.width, "Hght": psd.height}
            )
            quilt = resolved.get("quiltWarp")
            warp_desc = resolved.get("warp")

            warp_source = None
            if (
                quilt
                and isinstance(quilt, dict)
                and quilt.get("warpStyle") == "warpCustom"
            ):
                warp_source = quilt
            elif (
                warp_desc
                and isinstance(warp_desc, dict)
                and warp_desc.get("warpStyle") == "warpCustom"
            ):
                warp_source = warp_desc

            raw_trnf_quad = np.array(trnf, dtype=np.float32).reshape(4, 2)
            local_w = float(sz.get("Wdth", psd.width))
            local_h = float(sz.get("Hght", psd.height))

            result = {
                "canvas_size": (psd.width, psd.height),
                "trnf_quad": raw_trnf_quad,
                "local_size": (local_w, local_h),
                "blend_mode": str(target_layer.blend_mode),
                "opacity": opacity_val,
                "layer": target_layer,
                "mesh": None,
            }

            if warp_source:
                bounds = warp_source.get(
                    "bounds",
                    {"Left": 0, "Top ": 0, "Rght": local_w, "Btom": local_h},
                )
                env = warp_source.get("customEnvelopeWarp", {})
                mesh = env.get("meshPoints", {})

                if isinstance(mesh, dict):
                    hrzn = mesh.get("Hrzn")
                    vrtc = mesh.get("Vrtc")
                elif isinstance(mesh, list):
                    hrzn = next(
                        (
                            m["values"]
                            for m in mesh
                            if isinstance(m, dict)
                            and str(m.get("type", "")).lower().startswith("h")
                        ),
                        None,
                    )
                    vrtc = next(
                        (
                            m["values"]
                            for m in mesh
                            if isinstance(m, dict)
                            and str(m.get("type", "")).lower().startswith("v")
                        ),
                        None,
                    )
                else:
                    hrzn, vrtc = None, None

                q_slice_x = env.get(
                    "quiltSliceX",
                    [bounds.get("Left", 0), bounds.get("Rght", local_w)],
                )
                q_slice_y = env.get(
                    "quiltSliceY",
                    [bounds.get("Top ", 0), bounds.get("Btom", local_h)],
                )

                dst_x_arr = (
                    np.array(hrzn, dtype=np.float64) if hrzn is not None else None
                )
                dst_y_arr = (
                    np.array(vrtc, dtype=np.float64) if vrtc is not None else None
                )

                result["mesh"] = {
                    "rows": int(warp_source.get("deformNumRows", 4)),
                    "cols": int(warp_source.get("deformNumCols", 4)),
                    "u_order": int(warp_source.get("uOrder", 4)),
                    "v_order": int(warp_source.get("vOrder", 4)),
                    "bounds": (
                        bounds.get("Left", 0),
                        bounds.get("Top ", 0),
                        bounds.get("Rght", 0),
                        bounds.get("Btom", 0),
                    ),
                    "dst_x": dst_x_arr,
                    "dst_y": dst_y_arr,
                    "quilt_slice_x": _slices_in_local_space(q_slice_x, local_w),
                    "quilt_slice_y": _slices_in_local_space(q_slice_y, local_h),
                }

                # Correct trnf_quad placement using deform envelope bounds
                if dst_x_arr is not None and dst_y_arr is not None:
                    min_x, max_x = float(dst_x_arr.min()), float(dst_x_arr.max())
                    min_y, max_y = float(dst_y_arr.min()), float(dst_y_arr.max())
                    if max_x > min_x and max_y > min_y:
                        mesh_bounds_quad = np.float32(
                            [
                                [min_x, min_y],
                                [max_x, min_y],
                                [max_x, max_y],
                                [min_x, max_y],
                            ]
                        )
                        local_size_quad = np.float32(
                            [
                                [0, 0],
                                [local_w, 0],
                                [local_w, local_h],
                                [0, local_h],
                            ]
                        )
                        M_mesh_to_canvas = cv2.getPerspectiveTransform(
                            mesh_bounds_quad, raw_trnf_quad
                        )
                        result["trnf_quad"] = cv2.perspectiveTransform(
                            local_size_quad.reshape(-1, 1, 2), M_mesh_to_canvas
                        ).reshape(4, 2)

            return result

    # Fallback to pre-extracted mesh_json if raw tagged block was unavailable
    if fallback_layer_json and "placedLayer" in fallback_layer_json:
        placed = fallback_layer_json["placedLayer"]
        tr = placed.get("transform") or [
            target_layer.left,
            target_layer.top,
            target_layer.right,
            target_layer.top,
            target_layer.right,
            target_layer.bottom,
            target_layer.left,
            target_layer.bottom,
        ]
        raw_trnf_quad = np.array(tr, dtype=np.float32).reshape(4, 2)
        local_w = float(placed.get("width") or max(1, target_layer.width))
        local_h = float(placed.get("height") or max(1, target_layer.height))

        warp_info = placed.get("quiltWarp") or placed.get("warp") or {}
        mesh_dict = None
        if (
            isinstance(warp_info, dict)
            and warp_info.get("style") == "custom"
            and isinstance(warp_info.get("customEnvelopeWarp"), dict)
        ):
            env = warp_info["customEnvelopeWarp"]
            pts = env.get("meshPoints", [])
            hrzn = next(
                (
                    m["values"]
                    for m in pts
                    if isinstance(m, dict)
                    and str(m.get("type", "")).lower().startswith("h")
                ),
                None,
            )
            vrtc = next(
                (
                    m["values"]
                    for m in pts
                    if isinstance(m, dict)
                    and str(m.get("type", "")).lower().startswith("v")
                ),
                None,
            )
            if hrzn and vrtc:
                dst_x_arr = np.array(hrzn, dtype=np.float64)
                dst_y_arr = np.array(vrtc, dtype=np.float64)
                qsx = env.get("quiltSliceX") or [0.0, local_w]
                qsy = env.get("quiltSliceY") or [0.0, local_h]
                mesh_dict = {
                    "rows": int(warp_info.get("deformNumRows", 4)),
                    "cols": int(warp_info.get("deformNumCols", 4)),
                    "u_order": int(warp_info.get("uOrder", 4)),
                    "v_order": int(warp_info.get("vOrder", 4)),
                    "bounds": (0, 0, local_w, local_h),
                    "dst_x": dst_x_arr,
                    "dst_y": dst_y_arr,
                    "quilt_slice_x": _slices_in_local_space(qsx, local_w),
                    "quilt_slice_y": _slices_in_local_space(qsy, local_h),
                }
                min_x, max_x = float(dst_x_arr.min()), float(dst_x_arr.max())
                min_y, max_y = float(dst_y_arr.min()), float(dst_y_arr.max())
                if max_x > min_x and max_y > min_y:
                    mesh_bounds_quad = np.float32(
                        [
                            [min_x, min_y],
                            [max_x, min_y],
                            [max_x, max_y],
                            [min_x, max_y],
                        ]
                    )
                    local_size_quad = np.float32(
                        [
                            [0, 0],
                            [local_w, 0],
                            [local_w, local_h],
                            [0, local_h],
                        ]
                    )
                    M_mesh_to_canvas = cv2.getPerspectiveTransform(
                        mesh_bounds_quad, raw_trnf_quad
                    )
                    raw_trnf_quad = cv2.perspectiveTransform(
                        local_size_quad.reshape(-1, 1, 2), M_mesh_to_canvas
                    ).reshape(4, 2)

        return {
            "canvas_size": (psd.width, psd.height),
            "trnf_quad": raw_trnf_quad,
            "local_size": (local_w, local_h),
            "blend_mode": str(target_layer.blend_mode),
            "opacity": opacity_val,
            "layer": target_layer,
            "mesh": mesh_dict,
        }

    raise ValueError(
        f"No smart object descriptor block found on layer '{target_layer.name}'."
    )


def extract_layer_mask(layer, canvas_size):
    mask = getattr(layer, "mask", None)
    if mask is None:
        return None
    if hasattr(mask, "is_enabled") and not mask.is_enabled:
        return None
    if getattr(mask, "disabled", False):
        return None

    cw, ch = canvas_size
    bg_val = int(getattr(mask, "background_color", 0))
    canvas_mask = np.full((ch, cw), bg_val, dtype=np.uint8)

    try:
        mask_img = mask.topil()
    except Exception:
        mask_img = None

    if mask_img is None:
        return canvas_mask

    mx0, my0, mx1, my1 = mask.bbox
    mask_arr = np.array(mask_img.convert("L"))

    cx0, cy0 = max(mx0, 0), max(my0, 0)
    cx1, cy1 = min(mx1, cw), min(my1, ch)
    if cx1 <= cx0 or cy1 <= cy0:
        return canvas_mask

    sx0, sy0 = cx0 - mx0, cy0 - my0
    sx1, sy1 = sx0 + (cx1 - cx0), sy0 + (cy1 - cy0)
    canvas_mask[cy0:cy1, cx0:cx1] = mask_arr[sy0:sy1, sx0:sx1]
    return canvas_mask


# ==============================================================================
# 3. 2D DESIGN PLACEMENT & 3D MULTI-SLICE BEZIER WARP ENGINE
# ==============================================================================
def fit_design(
    design_img: Image.Image,
    target_w: float,
    target_h: float,
    mode="fill",
    scale=None,
    offset_x=None,
    offset_y=None,
) -> Image.Image:
    """
    Prepares the full-resolution 2D Smart Object canvas (target_w x target_h).
    Supports both preset modes ('fill', 'fit', 'stretch', 'center', 'none')
    and explicit interactive editor placement (scale, offset_x, offset_y).
    """
    design_img = design_img.convert("RGBA")
    dw, dh = design_img.size
    target_w_i, target_h_i = max(1, int(round(target_w))), max(1, int(round(target_h)))

    # Interactive custom placement (matching Tkinter MockupApp.get_composite_design)
    if scale is not None or offset_x is not None or offset_y is not None:
        full_canvas = Image.new("RGBA", (target_w_i, target_h_i), (0, 0, 0, 0))
        if scale is not None:
            s_val = float(scale)
            # Accept either percentage (e.g. 110) or ratio (e.g. 1.1)
            img_scale = s_val / 100.0 if s_val > 10.0 else s_val
        else:
            img_scale = 1.0

        scaled_w = max(1, int(round(dw * img_scale)))
        scaled_h = max(1, int(round(dh * img_scale)))
        scaled_user = design_img.resize((scaled_w, scaled_h), Image.Resampling.LANCZOS)

        px = (
            int(round(float(offset_x)))
            if offset_x is not None
            else (target_w_i - scaled_w) // 2
        )
        py = (
            int(round(float(offset_y)))
            if offset_y is not None
            else (target_h_i - scaled_h) // 2
        )
        full_canvas.paste(scaled_user, (px, py), scaled_user)
        return full_canvas

    mode = str(mode or "fill").lower().strip()

    if mode == "none":
        canvas = Image.new("RGBA", (target_w_i, target_h_i), (0, 0, 0, 0))
        crop_w, crop_h = min(dw, target_w_i), min(dh, target_h_i)
        cropped = design_img.crop((0, 0, crop_w, crop_h))
        canvas.paste(cropped, (0, 0), cropped)
        return canvas

    if mode == "stretch":
        return design_img.resize((target_w_i, target_h_i), Image.Resampling.LANCZOS)

    scale_w = target_w_i / float(dw)
    scale_h = target_h_i / float(dh)
    s = (
        max(scale_w, scale_h)
        if mode == "fill"
        else (min(scale_w, scale_h) if mode == "fit" else 1.0)
    )

    new_w, new_h = max(1, round(dw * s)), max(1, round(dh * s))
    resized = design_img.resize((new_w, new_h), Image.Resampling.LANCZOS)

    canvas = Image.new("RGBA", (target_w_i, target_h_i), (0, 0, 0, 0))
    if mode == "fill":
        left = (new_w - target_w_i) // 2
        top = (new_h - target_h_i) // 2
        resized = resized.crop((left, top, left + target_w_i, top + target_h_i))
        canvas.paste(resized, (0, 0))
    else:
        offset = ((target_w_i - new_w) // 2, (target_h_i - new_h) // 2)
        canvas.paste(resized, offset, resized)
    return canvas


def _premultiply(rgba: np.ndarray) -> np.ndarray:
    """uint8 straight RGBA -> float32 premultiplied RGBA (0..255)."""
    out = rgba.astype(np.float32)
    out[..., :3] *= out[..., 3:4] / 255.0
    return out


def _unpremultiply(rgba: np.ndarray) -> np.ndarray:
    """float32 premultiplied RGBA -> uint8 straight RGBA."""
    alpha = np.clip(rgba[..., 3:4], 0.0, 255.0)
    # Cubic interpolation can overshoot; premultiplied colour can't exceed alpha.
    rgb = np.clip(rgba[..., :3], 0.0, alpha)
    safe_alpha = np.where(alpha > 0.0, alpha, 1.0)
    rgb = np.where(alpha > 0.0, rgb * 255.0 / safe_alpha, 0.0)
    out = np.concatenate([rgb, alpha], axis=-1)
    return np.clip(np.round(out), 0, 255).astype(np.uint8)


def _unpremultiply_image(rgba: np.ndarray) -> Image.Image:
    out = np.empty(rgba.shape, dtype=np.uint8)
    for top in range(0, rgba.shape[0], _STRIP_ROWS):
        out[top : top + _STRIP_ROWS] = _unpremultiply(rgba[top : top + _STRIP_ROWS])
    return Image.fromarray(out)


# Blend modes in which pure white leaves the base unchanged ("prints no ink").
WHITE_TRANSPARENT_BLEND_MODES = {"multiply", "linear burn", "linearburn"}


def normalize_white_point(
    design_img: Image.Image, low: float = 235.0, high: float = 250.0
) -> Image.Image:
    """
    Push near-white pixels to pure white with a smooth ramp.

    In Multiply / Linear Burn only pure 255 disappears; JPEG or photographed
    "white" backgrounds (~240-254) would otherwise leave a faint grey box.
    A pixel is lifted according to its darkest channel, so saturated colours
    (yellow, light blue, ...) are left untouched and only near-neutral light
    pixels move. Pixels darker than `low` are unchanged; at `high` and above
    they become pure white.
    """
    if high <= low:
        return design_img
    arr = np.array(design_img.convert("RGBA"))
    darkest = cv2.min(cv2.min(arr[..., 0], arr[..., 1]), arr[..., 2])
    # Pure paper, usually most of the image: white in one go.
    paper = cv2.inRange(darkest, int(np.ceil(high)), 255)
    arr = cv2.bitwise_or(
        arr, cv2.merge([paper, paper, paper, np.zeros_like(paper)])
    )
    # The ramp. Darker pixels are unchanged.
    selected = (darkest > low) & (darkest < high)
    t = np.clip((darkest[selected].astype(np.float32) - low) / (high - low), 0.0, 1.0)
    t = (t * t * (3.0 - 2.0 * t))[:, None]  # smoothstep: no visible step at `low`
    px = arr[selected]
    rgb = px[:, :3].astype(np.float32)
    px[:, :3] = np.clip(np.round(rgb + (255.0 - rgb) * t), 0, 255).astype(np.uint8)
    arr[selected] = px
    return Image.fromarray(arr)


def ink_coverage_alpha(layer_rendered: Image.Image) -> Image.Image:
    """
    Clipping base for layers clipped to a Multiply / Linear Burn design.

    Mockup PSDs often clip a texture or shadow layer (e.g. a Multiply copy of
    the fabric) to the design smart object. Clipping normally follows the
    design's alpha, so an opaque white background — which prints "no ink" —
    still receives that texture and shows as a darker box. Here the clip
    follows ink instead: alpha * (255 - darkest channel) / 255, so white gets
    no texture and saturated or dark artwork keeps it.
    """
    arr = np.array(layer_rendered.convert("RGBA")).astype(np.float32)
    ink = (255.0 - arr[..., :3].min(axis=-1)) / 255.0
    return Image.fromarray(np.clip(np.round(arr[..., 3] * ink), 0, 255).astype(np.uint8), "L")


def lift_paper_white(
    design_img: Image.Image,
    min_level: float = 215.0,
    max_spread: float = 14.0,
    min_share: float = 0.15,
) -> Image.Image:
    """
    Make a design's "paper" background pure white (a Levels white-point pick).

    Photos and scans of artwork usually sit on an off-white background
    (~225-245, often slightly tinted) that normalize_white_point()'s fixed ramp
    only partly lifts, so Multiply leaves a faint grey box on the product.
    This finds the dominant light, near-neutral colour among the opaque pixels
    and rescales each channel so that colour maps to 255; the rest of the
    design is brightened by the same small factor (at most 255/min_level).

    Skipped when no such background exists: transparent PNGs, colourful or dark
    designs, or when light-neutral pixels are under `min_share` of the opaque area.
    """
    arr = np.array(design_img.convert("RGBA"))

    # The paper colour is a statistic, so a subsample of large designs is enough.
    step = max(1, max(arr.shape[:2]) // 512)
    sample = arr[::step, ::step].reshape(-1, 4)
    px = sample[sample[:, 3] > 250][:, :3].astype(np.float32)
    if len(px) < max(25, 100 // step**2):
        return design_img

    lo, hi = px.min(axis=1), px.max(axis=1)
    paper_like = (lo >= min_level) & (hi - lo <= max_spread)
    if paper_like.mean() < min_share:
        return design_img

    paper = np.median(px[paper_like], axis=0)
    if paper.min() >= 254.0:
        return design_img  # already white

    levels = np.arange(256, dtype=np.float32)
    lut = np.stack(
        [np.clip(np.round(levels * (255.0 / c)), 0, 255) for c in paper] + [levels],
        axis=-1,
    ).astype(np.uint8)
    return Image.fromarray(cv2.LUT(arr, lut.reshape(1, 256, 4)))


def _bernstein(i, t):
    return [(1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t**2 * (1 - t), t**3][i]


def _bezier_patch_eval(u_grid, v_grid, ctrl_x, ctrl_y):
    Bu = np.array([[_bernstein(j, u) for j in range(4)] for u in u_grid])
    Bv = np.array([[_bernstein(i, v) for i in range(4)] for v in v_grid])
    cx = np.array(ctrl_x, dtype=np.float64).reshape(4, 4)
    cy = np.array(ctrl_y, dtype=np.float64).reshape(4, 4)
    dst_x = np.einsum("ia,jb,ab->ij", Bv, Bu, cx)
    dst_y = np.einsum("ia,jb,ab->ij", Bv, Bu, cy)
    return dst_x, dst_y


def _fill_patch_map(
    map_x,
    map_y,
    ctrl_x,
    ctrl_y,
    src_x0,
    src_y0,
    src_x1,
    src_y1,
    canvas_w_s,
    canvas_h_s,
    img_w,
    img_h,
    subdiv=16,
):
    grid = np.linspace(0.0, 1.0, subdiv)
    dst_x, dst_y = _bezier_patch_eval(grid, grid, ctrl_x, ctrl_y)

    for i in range(subdiv - 1):
        for j in range(subdiv - 1):
            dst_q = np.array(
                [
                    [dst_x[i, j], dst_y[i, j]],
                    [dst_x[i, j + 1], dst_y[i, j + 1]],
                    [dst_x[i + 1, j + 1], dst_y[i + 1, j + 1]],
                    [dst_x[i + 1, j], dst_y[i + 1, j]],
                ],
                dtype=np.float32,
            )

            su0 = src_x0 + (j / (subdiv - 1)) * (src_x1 - src_x0)
            su1 = src_x0 + ((j + 1) / (subdiv - 1)) * (src_x1 - src_x0)
            sv0 = src_y0 + (i / (subdiv - 1)) * (src_y1 - src_y0)
            sv1 = src_y0 + ((i + 1) / (subdiv - 1)) * (src_y1 - src_y0)

            src_q = np.array(
                [[su0, sv0], [su1, sv0], [su1, sv1], [su0, sv1]],
                dtype=np.float32,
            )

            H, _ = cv2.findHomography(dst_q, src_q)
            if H is None:
                continue

            min_x = max(0, int(np.floor(dst_q[:, 0].min())))
            max_x = min(canvas_w_s - 1, int(np.ceil(dst_q[:, 0].max())))
            min_y = max(0, int(np.floor(dst_q[:, 1].min())))
            max_y = min(canvas_h_s - 1, int(np.ceil(dst_q[:, 1].max())))

            if min_x > max_x or min_y > max_y:
                continue

            local_w = max_x - min_x + 1
            local_h = max_y - min_y + 1

            # C++ rasterization of micro-quad interior + boundary (seam-free & fast)
            local_quad = np.round(
                dst_q - np.array([min_x, min_y], dtype=np.float32)
            ).astype(np.int32)
            local_mask = np.zeros((local_h, local_w), dtype=np.uint8)
            cv2.fillPoly(local_mask, [local_quad], 255)
            cv2.polylines(
                local_mask, [local_quad], isClosed=True, color=255, thickness=1
            )

            if not np.any(local_mask):
                continue

            xs = np.arange(min_x, max_x + 1, dtype=np.float64)[None, :]
            ys = np.arange(min_y, max_y + 1, dtype=np.float64)[:, None]
            w = H[2, 0] * xs + (H[2, 1] * ys + H[2, 2])
            valid_w = np.abs(w) > 1e-9
            safe_w = np.where(valid_w, w, 1.0)
            sx = (H[0, 0] * xs + (H[0, 1] * ys + H[0, 2])) / safe_w
            sy = (H[1, 0] * xs + (H[1, 1] * ys + H[1, 2])) / safe_w

            # Include the last row/column of the design (the old `< img_w - 1`
            # dropped it). Samples just outside the image are fine: the design
            # is premultiplied, so they fade to transparent instead of black.
            inside = (
                (local_mask > 0)
                & valid_w
                & (sx > -1)
                & (sx < img_w)
                & (sy > -1)
                & (sy < img_h)
            )
            cell = (slice(min_y, max_y + 1), slice(min_x, max_x + 1))
            np.copyto(map_x[cell], sx, where=inside, casting="same_kind")
            np.copyto(map_y[cell], sy, where=inside, casting="same_kind")


def _placement_bounds(mesh, M, design_size, canvas_size, pad=4):
    """
    Canvas rectangle (x0, y0, x1, y1) that can receive design pixels, or None
    when the design falls entirely outside the canvas.
    """
    cw, ch = canvas_size
    if mesh is None or mesh.get("dst_x") is None or mesh.get("dst_y") is None:
        # Sampling reaches one pixel outside the design (see the bounds test below).
        w, h = design_size
        src = np.float64([[-1, -1], [w, -1], [w, h], [-1, h]])
    else:
        # A Bezier patch always lies inside the hull of its control points.
        src = np.stack([mesh["dst_x"], mesh["dst_y"]], axis=1).astype(np.float64)

    pts = np.hstack([src, np.ones((len(src), 1))]) @ np.asarray(M, np.float64).T
    w = pts[:, 2]
    if not (np.isfinite(pts).all() and (np.all(w > 1e-6) or np.all(w < -1e-6))):
        return 0, 0, cw, ch  # degenerate perspective: no safe bound
    xy = pts[:, :2] / w[:, None]

    x0 = int(np.clip(np.floor(xy[:, 0].min()) - pad, 0, cw))
    y0 = int(np.clip(np.floor(xy[:, 1].min()) - pad, 0, ch))
    x1 = int(np.clip(np.ceil(xy[:, 0].max()) + pad, 0, cw))
    y1 = int(np.clip(np.ceil(xy[:, 1].max()) + pad, 0, ch))
    return (x0, y0, x1, y1) if x1 > x0 and y1 > y0 else None


def build_warp_map(
    mesh: dict,
    trnf_quad: np.ndarray,
    local_size: tuple,
    canvas_size: tuple,
    design_size: tuple,
    supersample: int = 2,
    subdiv: int = 16,
):
    """
    The lookup table of the multi-slice Bezier mesh warp: for every pixel of
    the (supersampled) canvas crop, the design pixel that lands there.

    Returns a WarpMap, or None when the design is off-canvas. It depends only
    on the PSD, never on the design's pixels, so it can be built once per PSD
    and reused (see baked_view.py).
    """
    full_w, full_h = int(round(canvas_size[0])), int(round(canvas_size[1]))
    lw, lh = local_size
    src_rect = np.array([[0, 0], [lw, 0], [lw, lh], [0, lh]], dtype=np.float32)
    dst_quad = trnf_quad.astype(np.float32)

    bounds = _placement_bounds(
        mesh,
        cv2.getPerspectiveTransform(src_rect, dst_quad),
        design_size,
        (full_w, full_h),
    )
    if bounds is None:
        return None

    # From here on everything is relative to the crop.
    off_x, off_y, right, bottom = bounds
    cw, ch = right - off_x, bottom - off_y
    cw_s, ch_s = cw * supersample, ch * supersample
    M = cv2.getPerspectiveTransform(
        src_rect, dst_quad - np.float32([off_x, off_y])
    )

    img_w, img_h = design_size

    map_x = np.full((ch_s, cw_s), -1.0, dtype=np.float32)
    map_y = np.full((ch_s, cw_s), -1.0, dtype=np.float32)

    if mesh is None or mesh.get("dst_x") is None or mesh.get("dst_y") is None:
        # Fallback to perspective placement via inverse homography mapping
        Ms = M.copy()
        Ms[0, :] *= supersample
        Ms[1, :] *= supersample
        Minv = np.linalg.inv(Ms)
        xs = np.arange(cw_s, dtype=np.float64)[None, :]
        for top in range(0, ch_s, _STRIP_ROWS):
            rows = slice(top, min(ch_s, top + _STRIP_ROWS))
            ys = np.arange(rows.start, rows.stop, dtype=np.float64)[:, None]
            w = Minv[2, 0] * xs + (Minv[2, 1] * ys + Minv[2, 2])
            valid_w = np.abs(w) > 1e-9
            safe_w = np.where(valid_w, w, 1.0)
            sx = (Minv[0, 0] * xs + (Minv[0, 1] * ys + Minv[0, 2])) / safe_w
            sy = (Minv[1, 0] * xs + (Minv[1, 1] * ys + Minv[1, 2])) / safe_w
            inside = valid_w & (sx > -1) & (sx < img_w) & (sy > -1) & (sy < img_h)
            np.copyto(map_x[rows], sx, where=inside, casting="same_kind")
            np.copyto(map_y[rows], sy, where=inside, casting="same_kind")
    else:
        rows, cols = mesh["rows"], mesh["cols"]
        qsx = mesh["quilt_slice_x"]
        qsy = mesh["quilt_slice_y"]
        n_xslices = max(1, len(qsx) - 1)
        n_yslices = max(1, len(qsy) - 1)

        pts_local = (
            np.stack([mesh["dst_x"], mesh["dst_y"]], axis=1)
            .astype(np.float32)
            .reshape(-1, 1, 2)
        )
        pts_canvas = (
            cv2.perspectiveTransform(pts_local, M).reshape(-1, 2) * supersample
        )
        mesh_cx = pts_canvas[:, 0]
        mesh_cy = pts_canvas[:, 1]

        for m in range(n_yslices):
            for k in range(n_xslices):
                row_idx = [3 * m + i for i in range(4)]
                col_idx = [3 * k + j for j in range(4)]

                if max(row_idx) >= rows or max(col_idx) >= cols:
                    continue

                ctrl_x = np.array(
                    [mesh_cx[r * cols + c] for r in row_idx for c in col_idx]
                )
                ctrl_y = np.array(
                    [mesh_cy[r * cols + c] for r in row_idx for c in col_idx]
                )

                src_x0, src_x1 = qsx[k], qsx[k + 1]
                src_y0, src_y1 = qsy[m], qsy[m + 1]

                _fill_patch_map(
                    map_x,
                    map_y,
                    ctrl_x,
                    ctrl_y,
                    src_x0,
                    src_y0,
                    src_x1,
                    src_y1,
                    cw_s,
                    ch_s,
                    img_w,
                    img_h,
                    subdiv=subdiv,
                )

    # Fixed-point maps (1/32 px, OpenCV's own remap precision): half the
    # memory of float maps and the same output.
    map1, map2 = cv2.convertMaps(map_x, map_y, cv2.CV_16SC2)
    return WarpMap(map1, map2, (off_x, off_y), (cw, ch))


class WarpMap:
    """A design-independent warp: fixed-point remap tables plus where the crop goes."""

    __slots__ = ("map1", "map2", "origin", "size")

    def __init__(self, map1, map2, origin, size):
        self.map1, self.map2 = map1, map2
        self.origin = (int(origin[0]), int(origin[1]))
        self.size = (int(size[0]), int(size[1]))  # canvas crop (w, h), not supersampled

    def apply(self, design_img: Image.Image) -> Image.Image:
        """The warped design as an RGBA patch of `size`, to be placed at `origin`."""
        # Work in premultiplied alpha. Resampling straight RGBA mixes the RGB of
        # transparent-black border pixels into the design edge, which showed up
        # as a dark 1-3 px outline around the print area.
        img_arr = _premultiply(np.array(design_img.convert("RGBA")))
        # INTER_CUBIC instead of LANCZOS4: less ringing at hard edges.
        warped_hi = cv2.remap(
            img_arr,
            self.map1,
            self.map2,
            interpolation=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=(0, 0, 0, 0),
        )
        # Supersampling + INTER_AREA already anti-aliases the edge. The old
        # GaussianBlur on alpha alone is gone: it widened the semi-transparent
        # band and exposed darkened RGB there.
        warped = cv2.resize(warped_hi, self.size, interpolation=cv2.INTER_AREA)
        return _unpremultiply_image(warped)


def warp_and_place(
    design_img: Image.Image,
    mesh: dict,
    trnf_quad: np.ndarray,
    local_size: tuple,
    canvas_size: tuple,
    supersample: int = 2,
    subdiv: int = 16,
):
    """
    Warps the design onto the PSD canvas using multi-slice Bezier mesh mapping.

    Returns (patch, (x, y)): only the part of the canvas the design can touch
    and where it goes. The patch is None when the design is off-canvas.
    """
    warp = build_warp_map(
        mesh,
        trnf_quad,
        local_size,
        canvas_size,
        design_img.size,
        supersample=supersample,
        subdiv=subdiv,
    )
    if warp is None:
        return None, (0, 0)
    return warp.apply(design_img), warp.origin


# ==============================================================================
# 4. MOCKUP ENGINE ORCHESTRATOR
# ==============================================================================
class MockupEngine:
    """
    Full multi-layer PSD Mockup Engine with multi-slice bicubic Bezier / Quilt warp
    support (matching psd-processing-tinker).
    """

    def __init__(
        self,
        psd_path,
        mesh_json=None,
        user_image=None,
        fit_mode="fill",
        use_mask=True,
        scale=None,
        offset_x=None,
        offset_y=None,
        supersample=2,
        subdiv=16,
        white_point=(235.0, 250.0),
        lift_paper=True,
        clip_to_ink=True,
    ):
        """
        white_point: (low, high) ramp used by normalize_white_point() on
        smart-object layers whose blend mode makes white transparent
        (Multiply / Linear Burn). Pass None to disable.
        lift_paper: before that ramp, map the design's off-white background
        to pure white via lift_paper_white() so no faint box remains.
        clip_to_ink: layers clipped to such a design (texture / shadow layers)
        follow its ink coverage instead of its alpha (see ink_coverage_alpha()).
        """
        self.psd = PSDImage.open(psd_path)
        self.white_point = white_point
        self.lift_paper = lift_paper
        self.clip_to_ink = clip_to_ink
        self.mesh_json = mesh_json
        self.fit_mode = fit_mode
        self.use_mask = use_mask
        self.scale = scale
        self.offset_x = offset_x
        self.offset_y = offset_y
        self.supersample = supersample
        self.subdiv = subdiv

        if isinstance(user_image, Image.Image):
            self.user_pil = user_image.convert("RGBA")
        elif isinstance(user_image, str):
            self.user_pil = Image.open(user_image).convert("RGBA")
        else:
            self.user_pil = Image.open(user_image).convert("RGBA")

        self._prepared_designs = {}
        self.canvas_w = self.psd.width
        self.canvas_h = self.psd.height

    def _build_fallback_json_lookup(self):
        layers_data = self.mesh_json
        if isinstance(layers_data, dict):
            layers_data = layers_data.get("children", [])
        if not isinstance(layers_data, list):
            return {}
        lookup = {}
        for item in layers_data:
            if isinstance(item, dict) and item.get("name"):
                lookup[item["name"]] = item
        return lookup

    def _prepare_design(self, local_size, white_is_transparent) -> Image.Image:
        """Fit the design to a smart object; layers of the same size share the result."""
        key = (tuple(local_size), white_is_transparent)
        if key not in self._prepared_designs:
            design = fit_design(
                self.user_pil,
                *local_size,
                mode=self.fit_mode,
                scale=self.scale,
                offset_x=self.offset_x,
                offset_y=self.offset_y,
            )
            if white_is_transparent:
                if self.lift_paper:
                    design = lift_paper_white(design)
                if self.white_point:
                    design = normalize_white_point(design, *self.white_point)
            self._prepared_designs[key] = design
        return self._prepared_designs[key]

    def _render_smart_object(self, layer, fallback_layer_json, white_is_transparent):
        so_data = extract_smart_object_data(
            self.psd, layer, fallback_layer_json=fallback_layer_json
        )
        return warp_and_place(
            self._prepare_design(so_data["local_size"], white_is_transparent),
            so_data["mesh"],
            so_data["trnf_quad"],
            so_data["local_size"],
            so_data["canvas_size"],
            supersample=self.supersample,
            subdiv=self.subdiv,
        )

    def _render_pixel_layer(self, layer, opacity):
        """Returns (patch, origin, effective opacity); patch is None if nothing is drawn."""
        left, top, right, bottom = layer.bbox or (0, 0, 0, 0)
        x0, y0 = max(left, 0), max(top, 0)
        x1, y1 = min(right, self.canvas_w), min(bottom, self.canvas_h)
        if x1 <= x0 or y1 <= y0:
            return None, (0, 0), opacity

        pixels, eff_opacity = None, opacity
        try:
            pixels = layer.topil()
        except Exception:
            pass
        if pixels is None:
            # composite() already includes the layer's own opacity.
            try:
                pixels, eff_opacity = layer.composite(), 1.0
            except Exception:
                pass
        if pixels is None:
            return None, (0, 0), opacity

        if pixels.mode != "RGBA":
            pixels = pixels.convert("RGBA")
        patch = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
        patch.paste(pixels, (left - x0, top - y0), pixels)
        return patch, (x0, y0), eff_opacity

    def _apply_layer_mask(self, layer, patch, origin):
        mask_arr = extract_layer_mask(layer, (self.canvas_w, self.canvas_h))
        if mask_arr is None:
            return patch
        x, y = origin
        mask = mask_arr[y : y + patch.height, x : x + patch.width]
        arr = np.array(patch)
        arr[..., 3] = (
            arr[..., 3].astype(np.float32) * (mask.astype(np.float32) / 255.0)
        ).astype(np.uint8)
        return Image.fromarray(arr)

    @staticmethod
    def _clip_to_base(patch, origin, clip_base):
        base_alpha, base_origin = clip_base
        if base_alpha is None:
            return None
        aligned = Image.new("L", patch.size, 0)
        aligned.paste(
            base_alpha, (base_origin[0] - origin[0], base_origin[1] - origin[1])
        )
        patch.putalpha(ImageChops.multiply(patch.getchannel("A"), aligned))
        return patch

    def generate(self) -> Image.Image:
        """
        Renders the full PSD layer tree in bottom-to-top z-order with Smart Object
        design replacements, layer raster masks, clipping masks, and Photoshop blend modes.

        Each layer is handled as a patch covering only the area it touches.
        """
        canvas = np.zeros((self.canvas_h, self.canvas_w, 4), dtype=np.uint8)
        fallback_lookup = self._build_fallback_json_lookup()

        # (alpha, origin) of the layer that clipped layers follow. The alpha is
        # None when that layer drew nothing, so layers clipped to it draw nothing.
        clip_base = None

        for layer in get_flat_layer_list(self.psd):
            if not getattr(layer, "visible", True):
                continue

            is_clipped = getattr(layer, "clipping", False)
            blend_mode = str(layer.blend_mode)
            opacity = (
                layer.opacity / 255.0
                if layer.opacity > 1
                else float(layer.opacity)
            )
            is_design = is_design_smart_object(layer) and self.user_pil is not None
            white_is_transparent = (
                is_design
                and normalize_blend_mode(blend_mode) in WHITE_TRANSPARENT_BLEND_MODES
            )

            if is_design:
                patch, origin = self._render_smart_object(
                    layer, fallback_lookup.get(layer.name), white_is_transparent
                )
            else:
                patch, origin, opacity = self._render_pixel_layer(layer, opacity)

            if patch is not None and self.use_mask:
                patch = self._apply_layer_mask(layer, patch, origin)

            if is_clipped and clip_base is not None:
                if patch is not None:
                    patch = self._clip_to_base(patch, origin, clip_base)
            elif not is_clipped:
                if patch is None:
                    alpha = None
                elif self.clip_to_ink and white_is_transparent:
                    alpha = ink_coverage_alpha(patch)
                else:
                    alpha = patch.getchannel("A")
                clip_base = (alpha, origin)

            if patch is not None:
                blend_patch(canvas, patch, origin, blend_mode, opacity)

        return Image.fromarray(canvas).convert("RGB")
