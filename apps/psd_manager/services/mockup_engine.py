import os
import cv2
import numpy as np
from PIL import Image, ImageChops
from psd_tools import PSDImage


class MockupEngine:

    def __init__(self, psd_path, mesh_json, user_image):

        self.psd = PSDImage.open(psd_path)

        self.mesh_json = mesh_json

        if isinstance(user_image, Image.Image):
            # Already a PIL Image — use directly
            img = user_image.convert("RGBA")
        elif isinstance(user_image, str):
            img = Image.open(user_image).convert("RGBA")
        else:
            # File-like object (e.g. Django InMemoryUploadedFile)
            img = Image.open(user_image).convert("RGBA")

        self.user_img = np.array(img)

        self.canvas_w = self.psd.width
        self.canvas_h = self.psd.height

        self.target_layer_indices = set()

        # Quality/performance knob for mesh warp. Higher = smoother but slower.
        # Your standalone script used 60; for API requests a smaller value is usually needed.
        self.mesh_subdiv = 35

    def bezier_calc(self, u, v, h_pts, v_pts):
        def B(i, t):
            return [(1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t**2 * (1 - t), t**3][i]

        x, y = 0.0, 0.0
        for i in range(4):
            for j in range(4):
                coeff = B(i, v) * B(j, u)
                x += float(h_pts[i * 4 + j]) * coeff
                y += float(v_pts[i * 4 + j]) * coeff
        return x, y

    # MAIN ENGINE
    def generate(self):

        final_image = Image.new(
            "RGBA",
            (self.canvas_w, self.canvas_h),
            (0, 0, 0, 0)
        )

        # support both formats: list or dict with children
        layers_data = self.mesh_json
        if isinstance(layers_data, dict):
            layers_data = layers_data.get("children", [])
        if not isinstance(layers_data, list):
            layers_data = []

        self.target_layer_indices = self.detect_target_layers(
            layers_data,
            self.canvas_w,
            self.canvas_h
        )

        total_layers = len(layers_data)
        idx = 0

        while idx < total_layers:

            layer_data = layers_data[idx]

            if layer_data.get("hidden", False):
                idx += 1
                continue

            blend_mode = layer_data.get(
                "blendMode",
                "normal"
            )

            base_img = self.render_layer(
                layer_data,
                idx
            )

            final_image = self.apply_blend_mode(
                final_image,
                base_img,
                blend_mode
            )

            # Photoshop clipping: subsequent layers with clipping=True are masked by the base layer alpha.
            next_idx = idx + 1
            while next_idx < total_layers and bool(layers_data[next_idx].get("clipping", False)):
                clipped_layer_data = layers_data[next_idx]
                if not clipped_layer_data.get("hidden", False):
                    clipped_img = self.render_layer(clipped_layer_data, next_idx)
                    base_alpha = base_img.getchannel("A")
                    r, g, b, a = clipped_img.split()
                    new_a = ImageChops.multiply(a, base_alpha)
                    masked_clipped_img = Image.merge("RGBA", (r, g, b, new_a))
                    c_blend = clipped_layer_data.get("blendMode", "normal")
                    final_image = self.apply_blend_mode(final_image, masked_clipped_img, c_blend)
                next_idx += 1

            idx = next_idx

        return final_image

    # TARGET DETECTION
    def detect_target_layers(self, layers_data, canvas_w, canvas_h):

        target_indices = set()

        for i, layer in enumerate(layers_data):

            if layer.get("hidden", False):
                continue

            if "placedLayer" in layer:
                name = str(layer.get("name", "")).lower()
                # Exclude background, default Layer, shadow/highlight overlays
                exclude_keywords = ["background", "layer", "shadow", "highlight"]
                if not any(kw in name for kw in exclude_keywords):
                    target_indices.add(i)

        return target_indices

    # RENDER LAYER
    def render_layer(self, layer_data, layer_idx):

        name = layer_data.get("name", "Unknown")

        opacity = float(layer_data.get("opacity", 1.0))

        if opacity > 1:
            opacity = opacity / 255.0

        psd_layer = self.get_psd_layer_object_by_name(name)

        should_replace = (
            layer_idx in self.target_layer_indices
        )

        # SMART OBJECT / WARP LAYER
        if "placedLayer" in layer_data and should_replace:

            warped_arr = self.run_warp_math(layer_data)

            layer_img = Image.fromarray(warped_arr)

            # If the PSD layer has meaningful alpha, use it as a mask (stencil) to keep content inside shape.
            psd_layer_img = self.get_psd_layer_by_name(name)
            if psd_layer_img and psd_layer_img.mode == "RGBA":
                left = layer_data.get("left", 0)
                top = layer_data.get("top", 0)
                right = layer_data.get("right", left)
                bottom = layer_data.get("bottom", top)
                w = max(1, right - left)
                h = max(1, bottom - top)

                alpha_mask = np.array(
                    psd_layer_img.getchannel("A").resize((w, h), Image.Resampling.LANCZOS)
                )
                non_zero_ratio = float(np.count_nonzero(alpha_mask)) / float(alpha_mask.size)
                if non_zero_ratio > 0.02:
                    # Normalize alpha mask to max 255 using the 90th percentile of active alpha to preserve solid design opacity
                    active_alphas = alpha_mask[alpha_mask > 0]
                    if len(active_alphas) > 0:
                        p90 = max(float(np.percentile(active_alphas, 90)), 30.0)
                        if p90 < 255:
                            alpha_mask = np.clip(alpha_mask.astype(np.float32) * (255.0 / p90), 0, 255).astype(np.uint8)

                    full_mask = Image.new("L", (self.canvas_w, self.canvas_h), 0)
                    full_mask.paste(Image.fromarray(alpha_mask), (left, top))
                    r, g, b, a = layer_img.split()
                    new_a = ImageChops.multiply(a, full_mask)
                    layer_img = Image.merge("RGBA", (r, g, b, new_a))

        else:

            psd_layer_img = self.get_psd_layer_by_name(name)

            left = layer_data.get("left", 0)
            top = layer_data.get("top", 0)

            right = layer_data.get("right", left)
            bottom = layer_data.get("bottom", top)

            w = max(1, right - left)
            h = max(1, bottom - top)

            # USER IMAGE INSERT
            if should_replace:

                layer_img = self.place_user_image_in_bounds(
                    left,
                    top,
                    right,
                    bottom
                )

                # If the PSD layer has meaningful alpha, use it as a mask (stencil) to keep content inside shape.
                if psd_layer_img and psd_layer_img.mode == "RGBA":
                    alpha_mask = np.array(
                        psd_layer_img.getchannel("A").resize((w, h), Image.Resampling.LANCZOS)
                    )
                    non_zero_ratio = float(np.count_nonzero(alpha_mask)) / float(alpha_mask.size)
                    if non_zero_ratio > 0.02:
                        # Normalize alpha mask to max 255 using the 90th percentile of active alpha to preserve solid design opacity
                        active_alphas = alpha_mask[alpha_mask > 0]
                        if len(active_alphas) > 0:
                            p90 = max(float(np.percentile(active_alphas, 90)), 30.0)
                            if p90 < 255:
                                alpha_mask = np.clip(alpha_mask.astype(np.float32) * (255.0 / p90), 0, 255).astype(np.uint8)

                        full_mask = Image.new("L", (self.canvas_w, self.canvas_h), 0)
                        full_mask.paste(Image.fromarray(alpha_mask), (left, top))
                        r, g, b, a = layer_img.split()
                        new_a = ImageChops.multiply(a, full_mask)
                        layer_img = Image.merge("RGBA", (r, g, b, new_a))

            else:

                layer_img = Image.new(
                    "RGBA",
                    (self.canvas_w, self.canvas_h),
                    (0, 0, 0, 0)
                )

                if psd_layer_img:

                    psd_layer_img = psd_layer_img.resize(
                        (w, h),
                        Image.Resampling.LANCZOS
                    )

                    layer_img.paste(
                        psd_layer_img,
                        (left, top),
                        psd_layer_img
                    )

            # Apply simple rectangular mask from JSON if present.
            if "mask" in layer_data and isinstance(layer_data.get("mask"), dict) and not layer_data["mask"].get(
                "disabled", False
            ):
                m = layer_data["mask"]
                mask_box = Image.new("L", (self.canvas_w, self.canvas_h), 0)
                l, t, r, b = int(m.get("left", 0)), int(m.get("top", 0)), int(m.get("right", 0)), int(m.get("bottom", 0))
                if r > l and b > t:
                    mask_box.paste(255, (l, t, r, b))
                    rr, gg, bb, aa = layer_img.split()
                    new_a = ImageChops.multiply(aa, mask_box)
                    layer_img = Image.merge("RGBA", (rr, gg, bb, new_a))

        # APPLY PSD LAYER MASK (e.g. for hair overlays or manual masking in the PSD)
        layer_img = self.apply_psd_layer_mask(layer_img, psd_layer)

        # APPLY OPACITY
        if opacity < 1.0:
            layer_img = self.apply_opacity(
                layer_img,
                opacity
            )

        return layer_img

    # GET PSD LAYER IMAGE
    def get_psd_layer_by_name(self, name):

        def search(container):

            for layer in container:

                if layer.name == name:

                    try:
                        img = layer.topil()

                        if img.mode != "RGBA":
                            img = img.convert("RGBA")

                        return img

                    except Exception:
                        return None

                if layer.is_group():

                    result = search(layer)

                    if result:
                        return result

            return None

        return search(self.psd)

    # GET PSD LAYER OBJECT
    def get_psd_layer_object_by_name(self, name):

        def search(container):

            for layer in container:

                if layer.name == name:
                    return layer

                if layer.is_group():

                    result = search(layer)

                    if result:
                        return result

            return None

        return search(self.psd)

    # APPLY PSD LAYER MASK
    def apply_psd_layer_mask(self, layer_img, psd_layer):
        if not psd_layer:
            return layer_img

        try:
            mask = getattr(psd_layer, "mask", None)
            if mask is None or getattr(mask, "disabled", False):
                return layer_img

            # Check if mask has topil method and bounding box is valid
            if hasattr(mask, "topil") and mask.width > 0 and mask.height > 0:
                mask_img = mask.topil()
                if mask_img:
                    bg_color = getattr(mask, "background_color", 255)
                    # Create canvas-sized mask filled with background color
                    canvas_mask = Image.new("L", (self.canvas_w, self.canvas_h), bg_color)
                    canvas_mask.paste(mask_img, (mask.left, mask.top))

                    # Apply to alpha channel
                    r, g, b, a = layer_img.split()
                    new_a = ImageChops.multiply(a, canvas_mask)
                    return Image.merge("RGBA", (r, g, b, new_a))
        except Exception as e:
            print(f"Error applying mask for layer {psd_layer.name}: {e}")

        return layer_img

    # PLACE IMAGE INTO RECT
    def place_user_image_in_bounds(
        self,
        left,
        top,
        right,
        bottom
    ):

        w = max(1, right - left)
        h = max(1, bottom - top)

        src_h, src_w = self.user_img.shape[:2]

        scale = min(w / src_w, h / src_h)

        resized_w = max(1, int(src_w * scale))
        resized_h = max(1, int(src_h * scale))

        src_pil = Image.fromarray(self.user_img)

        fitted = src_pil.resize(
            (resized_w, resized_h),
            Image.Resampling.LANCZOS
        )

        layer_img = Image.new(
            "RGBA",
            (self.canvas_w, self.canvas_h),
            (0, 0, 0, 0)
        )

        paste_x = left + (w - resized_w) // 2
        paste_y = top + (h - resized_h) // 2

        layer_img.paste(
            fitted,
            (paste_x, paste_y),
            fitted
        )

        return layer_img

    # WARP ENGINE
    def run_warp_math(self, layer_data):

        canvas_w, canvas_h = self.canvas_w, self.canvas_h
        img_h, img_w = self.user_img.shape[:2]

        placed_layer = layer_data.get("placedLayer", {})
        warp_data = placed_layer.get("warp", {}) or {}

        # Complex mesh warp (customEnvelopeWarp) if available.
        if warp_data.get("style") == "custom" and isinstance(warp_data.get("customEnvelopeWarp"), dict):
            mesh = warp_data["customEnvelopeWarp"].get("meshPoints")
            if isinstance(mesh, list):
                h_vals = None
                v_vals = None
                for m in mesh:
                    if not isinstance(m, dict):
                        continue
                    t = str(m.get("type", "")).lower()
                    if t == "horizontal":
                        h_vals = m.get("values")
                    elif t == "vertical":
                        v_vals = m.get("values")

                if isinstance(h_vals, list) and isinstance(v_vals, list) and len(h_vals) >= 16 and len(v_vals) >= 16:
                    h_pts = [float(v) for v in h_vals]
                    v_pts = [float(v) for v in v_vals]

                    subdiv = int(max(8, self.mesh_subdiv))
                    grid_u = np.linspace(0.0, 1.0, subdiv, dtype=np.float32)
                    grid_v = np.linspace(0.0, 1.0, subdiv, dtype=np.float32)
                    dst_pts = np.zeros((subdiv, subdiv, 2), dtype=np.float32)
                    for i, vv in enumerate(grid_v):
                        for j, uu in enumerate(grid_u):
                            x, y = self.bezier_calc(float(uu), float(vv), h_pts, v_pts)
                            dst_pts[i, j] = [x, y]

                    map_x = np.full((canvas_h, canvas_w), -1.0, dtype=np.float32)
                    map_y = np.full((canvas_h, canvas_w), -1.0, dtype=np.float32)

                    # Vectorized piecewise homography fill (much faster than per-pixel Python loops).
                    for i in range(subdiv - 1):
                        for j in range(subdiv - 1):
                            su0, su1 = j / (subdiv - 1), (j + 1) / (subdiv - 1)
                            sv0, sv1 = i / (subdiv - 1), (i + 1) / (subdiv - 1)

                            src_q = np.array(
                                [
                                    [su0 * img_w, sv0 * img_h],
                                    [su1 * img_w, sv0 * img_h],
                                    [su1 * img_w, sv1 * img_h],
                                    [su0 * img_w, sv1 * img_h],
                                ],
                                dtype=np.float32,
                            )

                            dst_q = np.array(
                                [
                                    dst_pts[i, j],
                                    dst_pts[i, j + 1],
                                    dst_pts[i + 1, j + 1],
                                    dst_pts[i + 1, j],
                                ],
                                dtype=np.float32,
                            )

                            H, _ = cv2.findHomography(dst_q, src_q)
                            if H is None:
                                continue

                            min_c = np.floor(np.min(dst_q, axis=0)).astype(int)
                            max_c = np.ceil(np.max(dst_q, axis=0)).astype(int)
                            min_x, min_y = max(0, int(min_c[0])), max(0, int(min_c[1]))
                            max_x, max_y = min(canvas_w, int(max_c[0])), min(canvas_h, int(max_c[1]))
                            if max_x <= min_x or max_y <= min_y:
                                continue

                            local_w = max_x - min_x
                            local_h = max_y - min_y

                            # local polygon mask
                            quad = (dst_q - np.array([min_x, min_y], dtype=np.float32)).astype(np.int32)
                            local_mask = np.zeros((local_h, local_w), dtype=np.uint8)
                            cv2.fillConvexPoly(local_mask, quad, 255)
                            if not np.any(local_mask):
                                continue

                            ys, xs = np.mgrid[min_y:max_y, min_x:max_x]
                            ones = np.ones_like(xs, dtype=np.float32)
                            pts = np.stack([xs.astype(np.float32), ys.astype(np.float32), ones], axis=-1)
                            v_src = pts @ H.T
                            denom = v_src[..., 2]
                            valid = denom != 0
                            v_src_x = np.where(valid, v_src[..., 0] / denom, -1.0)
                            v_src_y = np.where(valid, v_src[..., 1] / denom, -1.0)

                            in_src = (v_src_x >= 0) & (v_src_x < img_w) & (v_src_y >= 0) & (v_src_y < img_h)
                            inside = (local_mask > 0) & in_src
                            if not np.any(inside):
                                continue

                            region_x = map_x[min_y:max_y, min_x:max_x]
                            region_y = map_y[min_y:max_y, min_x:max_x]
                            region_x[inside] = v_src_x[inside].astype(np.float32)
                            region_y[inside] = v_src_y[inside].astype(np.float32)

                    warped = cv2.remap(
                        self.user_img,
                        map_x,
                        map_y,
                        interpolation=cv2.INTER_LANCZOS4,
                        borderMode=cv2.BORDER_CONSTANT,
                        borderValue=(0, 0, 0, 0),
                    )

                    # Soften alpha edges slightly to blend with the PSD
                    r, g, b, a = cv2.split(warped)
                    a = cv2.GaussianBlur(a, (3, 3), 0)
                    warped = cv2.merge([r, g, b, a])

                    return warped

        # Fallback to simple perspective transform.
        transform = placed_layer.get("transform", [])
        if len(transform) != 8:
            return np.zeros((canvas_h, canvas_w, 4), dtype=np.uint8)

        dst = np.array(
            [
                [transform[0], transform[1]],
                [transform[2], transform[3]],
                [transform[4], transform[5]],
                [transform[6], transform[7]],
            ],
            dtype=np.float32,
        )

        src = np.array([[0, 0], [img_w, 0], [img_w, img_h], [0, img_h]], dtype=np.float32)

        matrix = cv2.getPerspectiveTransform(src, dst)
        warped = cv2.warpPerspective(
            self.user_img,
            matrix,
            (canvas_w, canvas_h),
            flags=cv2.INTER_LANCZOS4,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=(0, 0, 0, 0),
        )
        return warped
    # BLEND MODES
    def apply_blend_mode(
        self,
        background,
        foreground,
        mode
    ):

        mode = str(mode or "normal").lower().strip()

        if mode == "normal" or mode not in ["multiply", "linear burn", "screen", "linear dodge"]:
            background.alpha_composite(foreground)
            return background

        back = np.array(background).astype(np.float32)
        front = np.array(foreground).astype(np.float32)
        alpha_f = front[:, :, 3:4] / 255.0
        rgb_b = back[:, :, :3]
        rgb_f = front[:, :, :3]

        # For light-blending modes (screen, linear dodge), raw pixel layers copied from the grey/white
        # background template can introduce a flat grey haze over the design.
        # We simulate Photoshop's "Blend If" or curves threshold to clear the midtone/shadow haze and keep only highlights.
        if mode in ["screen", "linear dodge"]:
            mean_brightness = np.mean(rgb_f)
            if mean_brightness > 50.0:
                threshold = mean_brightness
                denominator = max(1.0, 255.0 - threshold)
                rgb_f = np.where(rgb_f > threshold, (rgb_f - threshold) * 255.0 / denominator, 0.0)

        if mode == "multiply":
            blend_rgb = (rgb_f * rgb_b) / 255.0
        elif mode == "linear burn":
            blend_rgb = np.clip(rgb_f + rgb_b - 255.0, 0, 255)
        elif mode == "screen":
            blend_rgb = 255.0 - ((255.0 - rgb_f) * (255.0 - rgb_b)) / 255.0
        elif mode == "linear dodge":
            blend_rgb = np.clip(rgb_f + rgb_b, 0, 255)
        else:
            blend_rgb = rgb_f

        res_rgb = (alpha_f * blend_rgb) + ((1 - alpha_f) * rgb_b)
        alpha_b = back[:, :, 3:4] / 255.0
        res_alpha = (alpha_f + alpha_b * (1 - alpha_f)) * 255.0
        res_arr = np.concatenate([res_rgb, res_alpha], axis=2).astype(np.uint8)
        return Image.fromarray(res_arr)


    # APPLY OPACITY
    def apply_opacity(
        self,
        pil_img,
        opacity
    ):

        if opacity >= 1.0:
            return pil_img

        r, g, b, a = pil_img.split()

        lut = [int(i * opacity) for i in range(256)]

        a = a.point(lut)

        return Image.merge(
            "RGBA",
            (r, g, b, a)
        )