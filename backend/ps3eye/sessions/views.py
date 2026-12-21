"""Image views for the streams: raw image or detection mask.

Masks are computed per stream from the raw image and the CURRENT settings - so
moving an HSV slider shows its effect immediately without the session having
to do anything.
"""

import cv2
import numpy as np

from ..dual.color_detect import detect_marker

VIEWS = ("raw", "mask_a", "mask_b", "masks", "mask")


def _zones(settings, role: str):
    return getattr(settings, f"exclude_zones_{role}", None)


def render_view(variant: str, role: str, frame: np.ndarray, view: str, settings) -> np.ndarray:
    if view == "raw":
        return frame
    if variant == "dual":
        zones = _zones(settings, role)
        rects, size = (zones.rects, zones.size) if zones else (None, None)
        if view == "masks":
            # both masks after the exclusion zones: marker A green, marker B red
            _a, mask_a = detect_marker(frame, settings.hsv_lower, settings.hsv_upper,
                                       settings.min_blob_area, settings.max_blob_area, rects, size)
            _b, mask_b = detect_marker(frame, settings.hsv_lower_b, settings.hsv_upper_b,
                                       settings.min_blob_area_b, settings.max_blob_area_b, rects, size)
            out = np.zeros_like(frame)
            out[mask_a > 0] = (0, 220, 0)
            out[mask_b > 0] = (0, 0, 230)
            return out
        if view == "mask_b":
            _blob, mask = detect_marker(frame, settings.hsv_lower_b, settings.hsv_upper_b,
                                        settings.min_blob_area_b, settings.max_blob_area_b, rects, size)
        else:
            _blob, mask = detect_marker(frame, settings.hsv_lower, settings.hsv_upper,
                                        settings.min_blob_area, settings.max_blob_area, rects, size)
        return mask
    # single: brightness threshold of the LED detection
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    _, mask = cv2.threshold(gray, settings.threshold, 255, cv2.THRESH_BINARY)
    return mask


def encode_jpeg(img: np.ndarray, quality: int = 80) -> bytes:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise RuntimeError("JPEG encoding failed")
    return buf.tobytes()
