"""Suggest HSV thresholds from a clicked image point."""

import cv2
import numpy as np

SAMPLE_RADIUS = 4
# tolerance around the measured value
HUE_MARGIN = 8
SAT_MARGIN = 70
VAL_MARGIN = 70


def _median_hue(hues: np.ndarray) -> int:
    """Median on the circle of 180 hues: red lies at both ends of the scale, a plain
    median of 178 and 2 would give a green-blue."""
    angles = hues.astype(np.float64) * (2.0 * np.pi / 180.0)
    centre = np.arctan2(np.sin(angles).mean(), np.cos(angles).mean()) * 180.0 / (2.0 * np.pi)
    offsets = (hues - centre + 90.0) % 180.0 - 90.0
    return int(round(centre + np.median(offsets))) % 180


def sample_hsv(frame_bgr: np.ndarray, x: int, y: int, radius: int = SAMPLE_RADIUS) -> tuple[int, int, int]:
    """Median HSV in a square (2*radius+1) around (x, y) - more robust than a
    single, possibly noisy pixel."""
    h, w = frame_bgr.shape[:2]
    x0, x1 = max(x - radius, 0), min(x + radius + 1, w)
    y0, y1 = max(y - radius, 0), min(y + radius + 1, h)
    if x0 >= x1 or y0 >= y1:
        raise ValueError(f"point ({x}, {y}) is outside the {w}x{h} image")
    patch = cv2.cvtColor(frame_bgr[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
    _hv, sv, vv = np.median(patch.reshape(-1, 3), axis=0)
    return _median_hue(patch[..., 0]), int(round(sv)), int(round(vv))


def suggest_range(hsv: tuple[int, int, int]) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    """(lower, upper) threshold around a measured HSV value, S and V clamped to valid
    limits. The hue wraps around: near red, lower hue > upper hue."""
    h, s, v = hsv
    lower = ((h - HUE_MARGIN) % 180, max(s - SAT_MARGIN, 0), max(v - VAL_MARGIN, 0))
    upper = ((h + HUE_MARGIN) % 180, min(s + SAT_MARGIN, 255), min(v + VAL_MARGIN, 255))
    return lower, upper
