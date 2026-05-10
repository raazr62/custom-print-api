import re

from psd_tools import PSDImage

# Public PSD preview
def composite_psd(psd: PSDImage, *, exclude_layer_names: list[str] | None = None):
    def _norm(value: str) -> str:
        return re.sub(r"[\s_\-]+", "", (value or "").strip().lower())

    exclude_exact = {str(n).strip().lower() for n in (exclude_layer_names or []) if n}
    exclude_norm = {_norm(str(n)) for n in (exclude_layer_names or []) if n}

    def layer_filter(layer):
        try:
            is_visible_fn = getattr(layer, "is_visible", None)
            if callable(is_visible_fn):
                if not is_visible_fn():
                    return False
            else:
                if not bool(getattr(layer, "visible", True)):
                    return False
        except Exception:
            # If visibility can't be determined, keep the layer.
            pass

        try:
            name = (getattr(layer, "name", "") or "").strip().lower()
            if name and (name in exclude_exact or _norm(name) in exclude_norm):
                return False
        except Exception:
            pass

        return True

    return psd.composite(layer_filter=layer_filter)
