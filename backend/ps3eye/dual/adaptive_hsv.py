"""EXPERIMENTAL test mode: the colour range follows the marker at runtime.

The first search goes over the whole image with the configured HSV range. After
that, each frame first searches near the last position with a range built around
the colour the marker had in the previous frame, so slow lighting changes do not
lose it. If that fails, the configured range searches the whole image again.

A range that follows the image can drift onto something else, hence the limits:
the hue may not leave the configured hue range by more than HUE_MARGIN, a blob may
not suddenly grow by more than MAX_GROWTH, and the range is forgotten when the
marker stays lost for LOST_LIMIT frames.

To remove the mode: delete this file, tests/test_adaptive_hsv.py and
features/dual/tracking/AdaptiveHsvTest.tsx, then search for "adaptive" in dual/settings.py,
dual/tracker.py, TrackingPage.tsx, TrackOverlay.tsx, en.json and AGENTS.md and run gen:api.
"""

import math
from dataclasses import dataclass

import cv2
import numpy as np

from .color_detect import _CLOSE_KERNEL, _OPEN_KERNEL, apply_exclude_zones, hsv_in_range

HUE_WINDOW = 10  # the range around the marker's colour in the last frame: +-
SAT_WINDOW = 50
VAL_WINDOW = 60
MIN_SAT = 40  # below this the hue of a pixel is mostly noise
MIN_VAL = 15
HUE_MARGIN = 15  # how far the hue may leave the configured range
MAX_GROWTH = 4.0  # area compared to the last frame
MIN_REGION = 40  # half size of the search region in pixels
LOST_GROWTH = 8  # the region grows by this per lost frame
LOST_LIMIT = 30


@dataclass
class _Marker:
    configured: tuple
    position: tuple[float, float] | None = None
    area: float = 0.0
    lower: tuple[int, int, int] | None = None  # the hue may wrap: lower hue > upper hue
    upper: tuple[int, int, int] | None = None
    lost: int = 0
    mode: str = "full"


def _hue_distance(hue: float, lower: int, upper: int) -> float:
    """Distance of a hue to the range lower..upper on the circle of 180 hues."""
    if lower <= hue <= upper or (lower > upper and (hue >= lower or hue <= upper)):
        return 0.0
    return min(min(abs(hue - h), 180.0 - abs(hue - h)) for h in (lower, upper))


def _window(colour: tuple[float, float, float]) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    hue, sat, val = colour
    return ((int(round(hue - HUE_WINDOW)) % 180, max(int(sat - SAT_WINDOW), MIN_SAT), max(int(val - VAL_WINDOW), MIN_VAL)),
            (int(round(hue + HUE_WINDOW)) % 180, min(int(sat + SAT_WINDOW), 255), min(int(val + VAL_WINDOW), 255)))


def _colour(hsv, pixels) -> tuple[float, float, float]:
    """Typical colour of the pixels. The hue is circular: red lies at both ends of the scale."""
    angles = hsv[..., 0][pixels].astype(np.float32) * (2.0 * math.pi / 180.0)
    hue = math.atan2(float(np.sin(angles).mean()), float(np.cos(angles).mean())) * 180.0 / (2.0 * math.pi)
    return hue % 180.0, float(np.median(hsv[..., 1][pixels])), float(np.median(hsv[..., 2][pixels]))


def _find(frame, lower, upper, min_area, max_area, zones, zones_res, region=None):
    """Like detect_marker, optionally only in region (x0, y0, x1, y1), plus the
    colour of the blob. Returns ((x, y, area), colour) or (None, None)."""
    x0, y0, x1, y1 = region or (0, 0, frame.shape[1], frame.shape[0])
    hsv = cv2.cvtColor(frame[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
    raw = hsv_in_range(hsv, lower, upper)
    if zones:  # the zones are given for the whole image
        full = np.zeros(frame.shape[:2], np.uint8)
        full[y0:y1, x0:x1] = raw
        raw = apply_exclude_zones(full, zones, zones_res)[y0:y1, x0:x1]
    mask = cv2.morphologyEx(raw, cv2.MORPH_OPEN, _OPEN_KERNEL)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, _CLOSE_KERNEL)
    n, labels, stats, centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)
    best = None
    for i in range(1, n):
        area = stats[i, cv2.CC_STAT_AREA]
        if min_area <= area <= max_area and (best is None or area > stats[best, cv2.CC_STAT_AREA]):
            best = i
    if best is None:
        return None, None
    pixels = (labels == best) & (raw > 0)
    if not pixels.any():
        return None, None
    cx, cy = centroids[best]
    return (float(cx + x0), float(cy + y0), float(stats[best, cv2.CC_STAT_AREA])), _colour(hsv, pixels)


class AdaptiveHsvDetector:
    """State per marker in each camera, addressed by key."""

    def __init__(self):
        self._markers: dict[str, _Marker] = {}

    def _region(self, m: _Marker, shape, half: int | None) -> tuple[int, int, int, int]:
        if half is None:  # distance to the camera unknown
            half = int(max(MIN_REGION, 4.0 * math.sqrt(m.area / math.pi)))
        half += m.lost * LOST_GROWTH
        x, y = int(m.position[0]), int(m.position[1])
        return max(x - half, 0), max(y - half, 0), min(x + half + 1, shape[1]), min(y + half + 1, shape[0])

    def _follow(self, m: _Marker, blob, colour, mode: str) -> None:
        m.position, m.area, m.lost, m.mode = blob[:2], blob[2], 0, mode
        m.lower, m.upper = _window(colour)

    def detect(self, key, frame, lower, upper, min_area, max_area, zones=None, zones_res=None, half=None):
        """Returns (x, y, area) or None. half: half size of the search square, from the tracker."""
        configured = (tuple(lower), tuple(upper))
        m = self._markers.get(key)
        if m is None or m.configured != configured:  # new colour set by hand: start over
            m = self._markers[key] = _Marker(configured)

        if m.position is not None:
            blob, colour = _find(frame, m.lower, m.upper, min_area, max_area, zones, zones_res,
                                 self._region(m, frame.shape, half))
            if (blob is not None and blob[2] <= MAX_GROWTH * m.area
                    and _hue_distance(colour[0], lower[0], upper[0]) <= HUE_MARGIN):
                self._follow(m, blob, colour, "near")
                return blob

        blob, colour = _find(frame, lower, upper, min_area, max_area, zones, zones_res)
        if blob is not None:
            self._follow(m, blob, colour, "full")
            return blob

        m.lost += 1
        m.mode = "lost"
        if m.lost > LOST_LIMIT:
            m.position = m.lower = m.upper = None
            m.area = 0.0
        return None

    def status(self) -> dict:
        """For the display on the tracking page."""
        return {key: {"mode": m.mode, "lower": m.lower, "upper": m.upper} for key, m in self._markers.items()}
