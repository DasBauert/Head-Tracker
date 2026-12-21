"""Camera preview: reads frames (for image streams and the FPS display) and
reports for dual whether the markers are found with the current thresholds -
feedback for the setup pages (marker colours, exclusion zones)."""

import time

from ..dual.color_detect import detect_marker
from .base import Session

DETECTION_INTERVAL_S = 0.1  # detection only ~10x/s - the preview should stay light


def _blob(blob):
    return None if blob is None else [round(float(v), 1) for v in blob]


class PreviewSession(Session):
    kind = "preview"
    label = "Camera preview"

    def __init__(self, ctx, variant, params=None):
        super().__init__(ctx, variant, params)
        self._detections: dict | None = None
        self._last_detection = 0.0

    def _detect(self) -> dict:
        s = self.settings
        out = {}
        for role, frame in self.frames.latest().items():
            zones = getattr(s, f"exclude_zones_{role}")
            a, _ = detect_marker(frame, s.hsv_lower, s.hsv_upper, s.min_blob_area, s.max_blob_area,
                                 zones.rects, zones.size)
            b, _ = detect_marker(frame, s.hsv_lower_b, s.hsv_upper_b, s.min_blob_area_b, s.max_blob_area_b,
                                 zones.rects, zones.size)
            out[role] = {"a": _blob(a), "b": _blob(b)}
        return out

    def telemetry(self):
        if self.variant != "dual":
            return None
        now = time.perf_counter()
        if now - self._last_detection >= DETECTION_INTERVAL_S:
            self._last_detection = now
            self._detections = self._detect()
        return {"detections": self._detections}
