"""
Baked views: a PSD mockup reduced to what a render actually needs.

Rendering straight from a PSD parses the file, decodes its layers and rebuilds
the Bezier mesh warp on every request, although none of that depends on the
customer's design. A baked view does that work once per PSD and stores:

  * the layers below the first design layer, already composited ("base"),
  * for each design smart object: its warp lookup table (WarpMap), layer
    mask, smart object size and blend mode,
  * every other layer as a ready (masked) RGBA patch.

A render is then: fit the design exactly as MockupEngine does, one remap per
design layer and the same blending. The output is identical to
MockupEngine(...).generate() (tests and check_baked_views verify this).

Baked views are cached under MEDIA_ROOT/baked_views/, named after a hash of
the PSD file, its mesh_json and this code, so a replaced PSD or a changed
engine never uses a stale view. PSDs that can't be baked fall back to
MockupEngine.
"""
import hashlib
import json
import logging
import os
import sys
import threading
import uuid
from collections import OrderedDict
from pathlib import Path

import numpy as np
from django.conf import settings
from PIL import Image

from . import mockup_engine as me
from . import psd_mesh_service

logger = logging.getLogger(__name__)

BAKED_DIR = "baked_views"
FORMAT_VERSION = 1
# Engine defaults that a baked view fixes at bake time.
SUPERSAMPLE = 2
SUBDIV = 16


class CannotBake(Exception):
    """The PSD uses something baked views don't reproduce; use MockupEngine."""


def _hash_files(*modules):
    digest = hashlib.sha256()
    for module in modules:
        digest.update(Path(module.__file__).read_bytes())
    return digest.hexdigest()


# A changed engine or baking code gives new file names: stale views are never used.
CODE_VERSION = _hash_files(me, psd_mesh_service, sys.modules[__name__])


# ==============================================================================
# Baking
# ==============================================================================
def _design_size(local_size):
    """The size fit_design() gives a design for a smart object of `local_size`."""
    return tuple(max(1, int(round(v))) for v in local_size)


def bake(psd_path, mesh_json=None):
    """
    Bake the PSD at `psd_path` into a BakedView. Raises whatever reading the
    PSD raises; the caller then renders with MockupEngine.
    """
    # A placeholder design: only the PSD side of the engine is used here.
    engine = me.MockupEngine(psd_path, mesh_json=mesh_json, user_image=Image.new("RGBA", (1, 1)))
    psd = engine.psd
    canvas_size = (engine.canvas_w, engine.canvas_h)
    fallback_lookup = engine._build_fallback_json_lookup()

    ops = []
    for layer in me.get_flat_layer_list(psd):
        if not getattr(layer, "visible", True):
            continue
        blend_mode = str(layer.blend_mode)
        opacity = layer.opacity / 255.0 if layer.opacity > 1 else float(layer.opacity)
        op = {"clipped": bool(getattr(layer, "clipping", False)), "blend": blend_mode}

        if me.is_design_smart_object(layer):
            so = me.extract_smart_object_data(
                psd, layer, fallback_layer_json=fallback_lookup.get(layer.name)
            )
            warp = me.build_warp_map(
                so["mesh"],
                so["trnf_quad"],
                so["local_size"],
                so["canvas_size"],
                _design_size(so["local_size"]),
                supersample=SUPERSAMPLE,
                subdiv=SUBDIV,
            )
            mask = None
            if warp is not None:
                full_mask = me.extract_layer_mask(layer, canvas_size)
                if full_mask is not None:
                    (x, y), (w, h) = warp.origin, warp.size
                    mask = np.ascontiguousarray(full_mask[y : y + h, x : x + w])
            op.update(
                kind="design",
                warp=warp,
                mask=mask,
                local_size=tuple(float(v) for v in so["local_size"]),
                white_is_transparent=(
                    me.normalize_blend_mode(blend_mode) in me.WHITE_TRANSPARENT_BLEND_MODES
                ),
                opacity=opacity,
            )
        else:
            patch, origin, opacity = engine._render_pixel_layer(layer, opacity)
            if patch is not None:
                patch = engine._apply_layer_mask(layer, patch, origin)
            op.update(kind="pixel", patch=patch, origin=origin, opacity=opacity)
        ops.append(op)

    return BakedView(canvas_size, ops)


class BakedView:
    def __init__(self, canvas_size, ops):
        self.canvas_size = tuple(int(v) for v in canvas_size)
        cw, ch = self.canvas_size

        # The layers below the first design never change: composite them once.
        # The clip base they leave behind is kept for the first layer above.
        self.base = np.zeros((ch, cw, 4), dtype=np.uint8)
        self.base_clip = None
        first_design = next((i for i, op in enumerate(ops) if op["kind"] == "design"), len(ops))
        state = _Compositor(self.base)
        for op in ops[:first_design]:
            state.add(op["patch"], op["origin"], op)
        self.ops = ops[first_design:]
        # Only a clipped first layer reads the clip base the base leaves behind.
        self.base_clip = state.clip_base if self.ops and self.ops[0]["clipped"] else None

    @property
    def nbytes(self):
        total = self.base.nbytes
        for op in self.ops:
            if op["kind"] == "pixel":
                if op["patch"] is not None:
                    total += op["patch"].width * op["patch"].height * 4
            else:
                if op["warp"] is not None:
                    total += op["warp"].map1.nbytes + op["warp"].map2.nbytes
                if op["mask"] is not None:
                    total += op["mask"].nbytes
        return total

    # Rendering -----------------------------------------------------------------
    def render(
        self,
        design: Image.Image,
        fit_mode="fill",
        scale=None,
        offset_x=None,
        offset_y=None,
        white_point=(235.0, 250.0),
        lift_paper=True,
        clip_to_ink=True,
    ) -> Image.Image:
        """Same output as MockupEngine(...).generate() with use_mask=True."""
        user = design.convert("RGBA")
        state = _Compositor(self.base.copy(), self.base_clip, clip_to_ink)
        prepared = {}

        for op in self.ops:
            if op["kind"] == "pixel":
                state.add(op["patch"], op["origin"], op)
                continue

            if op["warp"] is None:
                state.add(None, (0, 0), op)
                continue

            key = (op["local_size"], op["white_is_transparent"])
            if key not in prepared:
                fitted = me.fit_design(
                    user,
                    *op["local_size"],
                    mode=fit_mode,
                    scale=scale,
                    offset_x=offset_x,
                    offset_y=offset_y,
                )
                if op["white_is_transparent"]:
                    if lift_paper:
                        fitted = me.lift_paper_white(fitted)
                    if white_point:
                        fitted = me.normalize_white_point(fitted, *white_point)
                prepared[key] = fitted

            patch = op["warp"].apply(prepared[key])
            if op["mask"] is not None:
                arr = np.array(patch)
                arr[..., 3] = (
                    arr[..., 3].astype(np.float32) * (op["mask"].astype(np.float32) / 255.0)
                ).astype(np.uint8)
                patch = Image.fromarray(arr)
            state.add(patch, op["warp"].origin, op)

        return Image.fromarray(state.canvas).convert("RGB")

    # Storage -------------------------------------------------------------------
    # A plain .npz of arrays (loaded with allow_pickle=False): loading a view
    # can never run code.
    def save(self, path):
        """Write atomically: a half-written view is never loaded."""
        arrays = {
            "format": np.array(FORMAT_VERSION),
            "canvas_size": np.array(self.canvas_size),
            "base": self.base,
            "n_ops": np.array(len(self.ops)),
        }
        if self.base_clip is not None:
            alpha, origin = self.base_clip
            arrays["base_clip_origin"] = np.array(origin)
            if alpha is not None:
                arrays["base_clip_alpha"] = np.array(alpha)
        for i, op in enumerate(self.ops):
            p = f"op{i}_"
            arrays[p + "kind"] = np.array(op["kind"])
            arrays[p + "blend"] = np.array(op["blend"])
            arrays[p + "clipped"] = np.array(op["clipped"])
            arrays[p + "opacity"] = np.array(op["opacity"], np.float64)
            if op["kind"] == "pixel":
                arrays[p + "origin"] = np.array(op["origin"])
                if op["patch"] is not None:
                    arrays[p + "patch"] = np.array(op["patch"])
            else:
                arrays[p + "local_size"] = np.array(op["local_size"], np.float64)
                arrays[p + "white"] = np.array(op["white_is_transparent"])
                warp = op["warp"]
                if warp is not None:
                    arrays[p + "map1"], arrays[p + "map2"] = warp.map1, warp.map2
                    arrays[p + "origin"] = np.array(warp.origin)
                    arrays[p + "size"] = np.array(warp.size)
                if op["mask"] is not None:
                    arrays[p + "mask"] = op["mask"]

        os.makedirs(os.path.dirname(path), exist_ok=True)
        temp_path = os.path.join(os.path.dirname(path), f".{uuid.uuid4().hex}.tmp")
        try:
            with open(temp_path, "wb") as f:
                # Compressed: ~10x smaller (a hoodie view: 150 MB -> 11 MB), and
                # it is read once per worker process.
                np.savez_compressed(f, **arrays)
            os.replace(temp_path, path)
        except BaseException:
            if os.path.exists(temp_path):
                os.remove(temp_path)
            raise

    @classmethod
    def load(cls, path):
        with np.load(path, allow_pickle=False) as z:
            if int(z["format"]) != FORMAT_VERSION:
                raise CannotBake("old baked view format")
            view = cls.__new__(cls)
            view.canvas_size = tuple(int(v) for v in z["canvas_size"])
            view.base = z["base"]
            view.base_clip = None
            if "base_clip_origin" in z:
                alpha = Image.fromarray(z["base_clip_alpha"]) if "base_clip_alpha" in z else None
                view.base_clip = (alpha, tuple(int(v) for v in z["base_clip_origin"]))
            view.ops = []
            for i in range(int(z["n_ops"])):
                p = f"op{i}_"
                op = {
                    "kind": str(z[p + "kind"]),
                    "blend": str(z[p + "blend"]),
                    "clipped": bool(z[p + "clipped"]),
                    "opacity": float(z[p + "opacity"]),
                }
                if op["kind"] == "pixel":
                    op["origin"] = tuple(int(v) for v in z[p + "origin"])
                    op["patch"] = Image.fromarray(z[p + "patch"]) if p + "patch" in z else None
                else:
                    op["local_size"] = tuple(float(v) for v in z[p + "local_size"])
                    op["white_is_transparent"] = bool(z[p + "white"])
                    op["warp"] = (
                        me.WarpMap(z[p + "map1"], z[p + "map2"], z[p + "origin"], z[p + "size"])
                        if p + "map1" in z
                        else None
                    )
                    op["mask"] = z[p + "mask"] if p + "mask" in z else None
                view.ops.append(op)
        return view


class _Compositor:
    """The clipping / blending part of MockupEngine.generate(), one layer at a time."""

    def __init__(self, canvas, clip_base=None, clip_to_ink=True):
        self.canvas = canvas
        self.clip_base = clip_base
        self.clip_to_ink = clip_to_ink

    def add(self, patch, origin, op):
        is_design = op["kind"] == "design"
        white_is_transparent = is_design and op["white_is_transparent"]

        if op["clipped"] and self.clip_base is not None:
            if patch is not None:
                patch = me.MockupEngine._clip_to_base(patch.copy(), origin, self.clip_base)
        elif not op["clipped"]:
            if patch is None:
                alpha = None
            elif self.clip_to_ink and white_is_transparent:
                alpha = me.ink_coverage_alpha(patch)
            else:
                alpha = patch.getchannel("A")
            self.clip_base = (alpha, origin)

        if patch is not None:
            me.blend_patch(self.canvas, patch, origin, op["blend"], op["opacity"])


# ==============================================================================
# Cache on disk and in memory
# ==============================================================================
# Loaded views per worker process, least recently used dropped first. A mug
# view is ~12 MB in memory, a large hoodie view ~150 MB.
_memory = OrderedDict()
_memory_lock = threading.Lock()
MEMORY_LIMIT_BYTES = int(getattr(settings, "BAKED_VIEW_MEMORY_MB", 512)) * 1024 * 1024


def _key(psd_obj):
    stat = os.stat(psd_obj.psd_file.path)
    parts = [
        CODE_VERSION,
        psd_obj.id,
        psd_obj.psd_file.name,
        stat.st_size,
        stat.st_mtime_ns,
        psd_obj.mesh_json,
    ]
    serialized = json.dumps(parts, sort_keys=True, default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:40]


def _paths(psd_obj):
    directory = os.path.join(settings.MEDIA_ROOT, BAKED_DIR)
    stem = f"psd_{psd_obj.id}_{_key(psd_obj)}"
    return directory, os.path.join(directory, stem + ".npz"), os.path.join(directory, stem + ".nobake")


def _remove_stale(directory, psd_id, keep):
    prefix = f"psd_{psd_id}_"
    try:
        names = os.listdir(directory)
    except FileNotFoundError:
        return
    for name in names:
        path = os.path.join(directory, name)
        if name.startswith(prefix) and path not in keep:
            try:
                os.remove(path)
            except OSError:
                pass


def ensure_baked(psd_obj):
    """
    The BakedView for `psd_obj`, baking and saving it if needed; None when
    the PSD can't be baked (the caller then uses MockupEngine).
    """
    if not getattr(settings, "BAKED_VIEWS_ENABLED", True) or not psd_obj.psd_file:
        return None
    try:
        directory, path, nobake_path = _paths(psd_obj)
    except OSError:
        return None

    with _memory_lock:
        if path in _memory:
            _memory.move_to_end(path)
            return _memory[path]

    if os.path.exists(nobake_path):
        return None

    view = None
    if os.path.exists(path):
        try:
            view = BakedView.load(path)
        except Exception:
            logger.warning("Unreadable baked view %s; baking again", path, exc_info=True)

    if view is None:
        try:
            view = bake(psd_obj.psd_file.path, psd_obj.mesh_json)
            view.save(path)
        except Exception as exc:
            # Remember the failure so every request doesn't try again.
            logger.info("PSD %s not baked (%s); using MockupEngine", psd_obj.id, exc)
            os.makedirs(directory, exist_ok=True)
            Path(nobake_path).write_text(f"{type(exc).__name__}: {exc}\n", encoding="utf-8")
            _remove_stale(directory, psd_obj.id, keep={nobake_path})
            return None
        _remove_stale(directory, psd_obj.id, keep={path})

    with _memory_lock:
        _memory[path] = view
        _memory.move_to_end(path)
        total = sum(v.nbytes for v in _memory.values())
        while total > MEMORY_LIMIT_BYTES and len(_memory) > 1:
            total -= _memory.popitem(last=False)[1].nbytes
    return view


def clear_memory_cache():
    with _memory_lock:
        _memory.clear()
