"""Measure the head geometry.

Flow: the person looks straight at camera A. As soon as the markers in use are
detected in both cameras, `count` captures are taken automatically once per
second - per capture the marker B offset and a still image of both cameras.
Then one clicks the centre between the eyes in every still image pair (action
"eye_click"); the two clicks are triangulated, the offset marker A -> eye is
rotated into head coordinates and averaged over all captures. "apply" writes
the averages into the settings.
"""

import json
import threading
import time
import uuid

import numpy as np

from .. import paths
from ..dual.color_detect import detect_marker
from ..dual.geometry import adapt_calibration
from ..dual.head_geometry import look_at_camera_rotation, to_head_local
from ..dual.triangulate import Triangulator
from .base import Session, SessionError
from .views import encode_jpeg

CAPTURE_INTERVAL_S = 1.0


def _r(v, nd=1):
    return None if v is None else [round(float(x), nd) for x in v]


class HeadGeometrySession(Session):
    kind = "head_geometry"
    label = "Head & Markers"
    variants = ("dual",)

    def __init__(self, ctx, variant, params=None):
        super().__init__(ctx, variant, params)
        self.count = int(self.params.get("count", 3))
        self._lock = threading.Lock()
        self.captures: list[dict] = []
        self.blobs: dict = {}
        self.message: str | None = None
        self._last_capture = 0.0
        self.tri: Triangulator | None = None

    def on_open(self):
        calib_path = paths.calibration_file("dual")
        if calib_path is None or not calib_path.exists():
            raise SessionError("Dual camera variant is not calibrated yet - run the calibration first.")
        with open(calib_path, encoding="utf-8") as f:
            calib = json.load(f)
        calib, self.warnings = adapt_calibration(calib, {r: m.size for r, m in self.lease.modes.items()})
        self.tri = Triangulator(calib, origin_mode=self.settings.origin_mode)

    def _detect(self, frame, role):
        s = self.settings
        zones = getattr(s, f"exclude_zones_{role}")
        a, _ = detect_marker(frame, s.hsv_lower, s.hsv_upper, s.min_blob_area, s.max_blob_area, zones.rects, zones.size)
        if not s.use_two_markers:
            return a, None
        b, _ = detect_marker(frame, s.hsv_lower_b, s.hsv_upper_b, s.min_blob_area_b, s.max_blob_area_b,
                             zones.rects, zones.size)
        return a, b

    def on_frames(self, frames, dt_s):
        with self._lock:
            if len(self.captures) >= self.count:
                return  # capture phase over - now it is time to click
        found = {role: self._detect(frames[role][0], role) for role in ("a", "b")}
        self.blobs = {role: {"a": _r(a), "b": _r(b)} for role, (a, b) in found.items()}
        (a_a, b_a), (a_b, b_b) = found["a"], found["b"]
        two = self.settings.use_two_markers
        if a_a is None or a_b is None or (two and (b_a is None or b_b is None)):
            self.message = "both markers must be visible in both cameras" if two \
                else "the marker must be visible in both cameras"
            return
        now = time.perf_counter()
        if now - self._last_capture < CAPTURE_INTERVAL_S:
            return
        marker_a = np.array(self.tri.triangulate(a_a[:2], a_b[:2]))
        marker_b = np.array(self.tri.triangulate(b_a[:2], b_b[:2])) if two else None
        r_head = look_at_camera_rotation(marker_a, self.tri.cam_a_pos_cm)
        if r_head is None:
            self.message = "camera A is exactly above/below marker A - cannot determine the head direction"
            return
        self.message = None
        self._last_capture = now
        with self._lock:
            self.captures.append({
                # unique across measurements and sessions: part of the still image's URL, so the
                # browser never shows a cached image of an earlier measurement ("measure again")
                "id": uuid.uuid4().hex[:12],
                "marker_a": marker_a,
                "r_head": r_head,
                "offset_b": to_head_local(r_head, marker_b - marker_a) if two else None,
                "jpeg": {role: encode_jpeg(frames[role][0], 90) for role in ("a", "b")},
                "eye_px": {},
                "eye_offset": None,
                "skipped": False,
            })

    # --- actions -----------------------------------------------------------------------

    def action(self, name, payload):
        with self._lock:
            if name == "restart":
                self.captures.clear()
                self._last_capture = 0.0
                return {}
            if name in ("eye_click", "skip"):
                i = int(payload.get("capture", -1))
                if not 0 <= i < len(self.captures):
                    raise SessionError("no such capture")
                cap = self.captures[i]
                if name == "skip":
                    cap["skipped"] = True
                    return {}
                role = payload.get("role")
                if role not in ("a", "b"):
                    raise SessionError("role must be a or b")
                cap["eye_px"][role] = (float(payload["x"]), float(payload["y"]))
                cap["skipped"] = False
                cap["eye_offset"] = None
                if len(cap["eye_px"]) == 2:
                    eye = np.array(self.tri.triangulate(cap["eye_px"]["a"], cap["eye_px"]["b"]))
                    depths = self.tri.camera_depths(cap["eye_px"]["a"], cap["eye_px"]["b"])
                    if min(depths) <= 0:
                        cap["eye_px"] = {}
                        raise SessionError("these clicks do not give a point in front of both cameras - "
                                           "click the same spot (between the eyes) in both images")
                    cap["eye_offset"] = to_head_local(cap["r_head"], eye - cap["marker_a"])
                return {"eye_offset": _r(cap["eye_offset"])}
            if name == "apply":
                result = self._averages()
                changes = {}
                if payload.get("marker_b", True) and result["marker_b_offset"] is not None:
                    changes["marker_b_local_offset_cm"] = result["marker_b_offset"]
                if payload.get("eye", True) and result["eye_offset"] is not None:
                    changes["marker_to_eye_offset_cm"] = result["eye_offset"]
            else:
                raise SessionError(f"unknown action {name!r}")
        if not changes:
            raise SessionError("nothing to apply yet")
        self.store.update(changes)
        return {"applied": list(changes)}

    def _averages(self) -> dict:
        offsets_b = [c["offset_b"] for c in self.captures if c["offset_b"] is not None]
        eyes = [c["eye_offset"] for c in self.captures if c["eye_offset"] is not None]
        mean = lambda xs: _r(np.mean(xs, axis=0)) if xs else None  # noqa: E731
        spread = lambda xs: round(float(np.max(np.std(xs, axis=0))), 2) if len(xs) > 1 else None  # noqa: E731
        return {
            "marker_b_offset": mean(offsets_b),
            "marker_b_spread_cm": spread(offsets_b),
            "eye_offset": mean(eyes),
            "eye_spread_cm": spread(eyes),
        }

    def snapshot(self, key: str) -> bytes:
        """Still image of a capture for clicking the eyes: key = "<index>_<role>"."""
        index, _, role = key.partition("_")
        with self._lock:
            try:
                return self.captures[int(index)]["jpeg"][role]
            except (ValueError, IndexError, KeyError):
                raise SessionError("no such snapshot") from None

    def telemetry(self):
        with self._lock:
            captures = [
                {
                    "id": c["id"],
                    "offset_b": _r(c["offset_b"]),
                    "eye_px": {k: list(v) for k, v in c["eye_px"].items()},
                    "eye_offset": _r(c["eye_offset"]),
                    "skipped": c["skipped"],
                }
                for c in self.captures
            ]
            averages = self._averages()
        s = self.settings
        return {
            "count": self.count,
            "captures": captures,
            "phase": "capturing" if len(captures) < self.count else "clicking",
            "blobs": self.blobs,
            "message": self.message,
            **averages,
            "current": {
                "marker_b_offset": list(s.marker_b_local_offset_cm),
                "eye_offset": list(s.marker_to_eye_offset_cm),
            },
        }
