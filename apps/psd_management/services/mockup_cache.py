"""
Renders mockups into media/generated/ and reuses a render when nothing that
affects it has changed.

The file name is a hash of everything the picture depends on, so two customers
can only share a file when their designs are byte-for-byte identical, and a
name can't be guessed without having the design.
"""
import hashlib
import json
import logging
import os
import uuid
from io import BytesIO
from pathlib import Path

from django.conf import settings
from PIL import Image

from . import baked_view, mockup_engine, psd_mesh_service
from .mockup_engine import MockupEngine

logger = logging.getLogger(__name__)

GENERATED_DIR = "generated"

# Saved mockups are for viewing (editor, preview, cart, orders); printing uses the
# customer's uploaded design. Full-size PNGs were up to 4 MB, slow to download and
# too slow for the frontend's image optimizer (it gives up after 7 s).
OUTPUT_MAX_SIDE = 2000
OUTPUT_JPEG_QUALITY = 90


def _hash_files(*modules):
    digest = hashlib.sha256()
    for module in modules:
        digest.update(Path(module.__file__).read_bytes())
    return digest.hexdigest()


# A changed engine gives new file names, so old renders are never served for it.
ENGINE_VERSION = _hash_files(mockup_engine, psd_mesh_service, baked_view)


class UploadedDesign:
    """A customer's uploaded design: read, hashed and decoded at most once per request."""

    def __init__(self, uploaded_file):
        uploaded_file.seek(0)
        self._content = uploaded_file.read()
        self.digest = hashlib.sha256(self._content).hexdigest()
        self._image = None

    @property
    def image(self):
        if self._image is None:
            self._image = Image.open(BytesIO(self._content)).convert("RGBA")
        return self._image


def _cache_key(psd_obj, design, options):
    stat = os.stat(psd_obj.psd_file.path)
    parts = [
        ENGINE_VERSION,
        psd_obj.id,
        psd_obj.psd_file.name,
        stat.st_size,
        stat.st_mtime_ns,
        psd_obj.mesh_json,
        design.digest,
        options,
        ("jpeg", OUTPUT_MAX_SIDE, OUTPUT_JPEG_QUALITY),
    ]
    serialized = json.dumps(parts, sort_keys=True, default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _render(psd_obj, image, options):
    """
    Render from the PSD's baked view when there is one (same picture, several
    times faster), otherwise straight from the PSD.
    """
    if options["use_mask"]:
        view = baked_view.ensure_baked(psd_obj)
        if view is not None:
            try:
                return view.render(
                    image,
                    fit_mode=options["fit_mode"],
                    scale=options["scale"],
                    offset_x=options["offset_x"],
                    offset_y=options["offset_y"],
                )
            except Exception:
                logger.exception("Baked view of PSD %s failed; rendering the PSD", psd_obj.id)

    return MockupEngine(
        psd_path=psd_obj.psd_file.path,
        mesh_json=psd_obj.mesh_json,
        user_image=image,
        **options,
    ).generate()


def render_mockup(
    psd_obj,
    design,
    *,
    fit_mode="fill",
    use_mask=True,
    scale=None,
    offset_x=None,
    offset_y=None,
):
    """
    Returns the media path ("generated/<name>.jpg") of `design` rendered on
    `psd_obj`, rendering it only when it isn't already there.
    """
    options = {
        "fit_mode": fit_mode,
        "use_mask": use_mask,
        "scale": scale,
        "offset_x": offset_x,
        "offset_y": offset_y,
    }
    key = _cache_key(psd_obj, design, options)
    filename = f"mockup_{psd_obj.id}_{key[:40]}.jpg"
    output_dir = os.path.join(settings.MEDIA_ROOT, GENERATED_DIR)
    output_path = os.path.join(output_dir, filename)

    if not os.path.exists(output_path):
        image = _render(psd_obj, design.image, options)

        # Write under a temporary name first: a half-written file is never
        # served, and two requests rendering the same design can't collide.
        os.makedirs(output_dir, exist_ok=True)
        temp_path = os.path.join(output_dir, f".{uuid.uuid4().hex}.tmp")
        try:
            if max(image.size) > OUTPUT_MAX_SIDE:
                image = image.copy()
                image.thumbnail((OUTPUT_MAX_SIDE, OUTPUT_MAX_SIDE), Image.Resampling.LANCZOS)
            # 4:4:4 keeps small text and thin lines in designs sharp
            image.convert("RGB").save(
                temp_path, format="JPEG", quality=OUTPUT_JPEG_QUALITY, subsampling=0, optimize=True
            )
            os.replace(temp_path, output_path)
        except BaseException:
            if os.path.exists(temp_path):
                os.remove(temp_path)
            raise

    return f"{GENERATED_DIR}/{filename}"
