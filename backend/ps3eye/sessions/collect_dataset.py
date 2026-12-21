"""Collect the dataset.

params: {"preview": true} = only show (the streams show the image with the
marker removed), save nothing. Otherwise it saves - only frames in which BOTH
markers were detected in BOTH cameras (eye label from the two-marker head
rotation; the weaker "looks at the target" assumption deliberately does not
end up in the dataset).
"""

import json
import time

import numpy as np

from .. import paths
from ..dual.color_detect import detect_marker
from ..dual.dataset import CameraSample, DatasetWriter, SaveGate, remove_markers, stats
from ..dual.eye_position import estimate_eye_position_two_markers, estimate_head_yaw_deg
from ..dual.geometry import adapt_calibration
from ..dual.triangulate import Triangulator
from .base import Session, SessionError


def _r(v, nd=1):
    return None if v is None else [round(float(x), nd) for x in v]


class CollectDatasetSession(Session):
    kind = "collect_dataset"
    label = "Dataset collection"
    variants = ("dual",)

    def __init__(self, ctx, variant, params=None):
        super().__init__(ctx, variant, params)
        self.preview = bool(self.params.get("preview", False))
        self.tri: Triangulator | None = None
        self.writer: DatasetWriter | None = None
        self.gate = SaveGate()
        self.saved = 0
        self.last = {}  # display info of the last frame
        self._display: dict | None = None

    def on_open(self):
        calib_path = paths.calibration_file("dual")
        if calib_path is None or not calib_path.exists():
            raise SessionError("Dual camera variant is not calibrated yet - run the calibration first.")
        with open(calib_path, encoding="utf-8") as f:
            calib = json.load(f)
        calib, self.warnings = adapt_calibration(calib, {r: m.size for r, m in self.lease.modes.items()})
        self.tri = Triangulator(calib, origin_mode=self.settings.origin_mode)
        if not self.preview and self.writer is None:
            self.writer = DatasetWriter(int(time.time()), self.settings)

    def on_close(self):
        if self.writer is not None:
            self.writer.close()
            self.writer = None

    def _detect(self, frame, role):
        s = self.settings
        zones = getattr(s, f"exclude_zones_{role}")
        a, mask_a = detect_marker(frame, s.hsv_lower, s.hsv_upper, s.min_blob_area, s.max_blob_area,
                                  zones.rects, zones.size)
        b, mask_b = detect_marker(frame, s.hsv_lower_b, s.hsv_upper_b, s.min_blob_area_b, s.max_blob_area_b,
                                  zones.rects, zones.size)
        return a, mask_a, b, mask_b

    def on_frames(self, frames, dt_s):
        s = self.settings
        tri = self.tri
        det = {role: self._detect(frames[role][0], role) for role in ("a", "b")}
        (a_a, m_a, b_a, mb_a), (a_b, m_b, b_b, mb_b) = det["a"], det["b"]
        info = {"blobs": {role: {"a": _r(d[0]), "b": _r(d[2])} for role, d in det.items()}, "eye_px": None,
                "yaw_deg": None, "position": None}
        samples = None
        if a_a is not None and a_b is not None:
            depth = tri.camera_depths(a_a[:2], a_b[:2])
            marker = tri.triangulate(a_a[:2], a_b[:2])
            info["position"] = _r(marker)
            if s.use_two_markers and b_a is not None and b_b is not None:
                depth2 = tri.camera_depths(b_a[:2], b_b[:2])
                marker2 = tri.triangulate(b_a[:2], b_b[:2])
                eye = estimate_eye_position_two_markers(marker, marker2, s.marker_b_local_offset_cm,
                                                        s.marker_to_eye_offset_cm)
                yaw = estimate_head_yaw_deg(marker, marker2, s.marker_b_local_offset_cm)
                if eye is not None and yaw is not None:
                    eye_a, eye_b = tri.project_to_cameras(eye)
                    info.update(eye_px={"a": _r(eye_a), "b": _r(eye_b)}, yaw_deg=round(yaw, 1), position=_r(eye))
                    samples = {
                        "a": CameraSample(frames["a"][0], m_a, a_a, depth[0], mb_a, b_a, depth2[0], eye_a, tri.K_a),
                        "b": CameraSample(frames["b"][0], m_b, a_b, depth[1], mb_b, b_b, depth2[1], eye_b, tri.K_b),
                        "yaw": yaw,
                    }
        self.last = info

        if self.preview:
            # preview: show exactly what would be saved (markers removed)
            self._display = {role: remove_markers(samples[role], s) for role in ("a", "b")} if samples else None
            return
        for entry in self.gate.push(samples, time.perf_counter()):
            epoch = time.time()
            for role in ("a", "b"):
                self.writer.save(role, entry[role], entry["yaw"], epoch)
            self.saved += 2

    def display_frames(self, frames):
        if self.preview and self._display is not None:
            return self._display
        return super().display_frames(frames)

    def telemetry(self):
        return {
            "preview": self.preview,
            "saved": self.saved,
            "pending": self.gate.pending,
            "valid": self.last.get("eye_px") is not None,
            **self.last,
        }

    def extra_status(self):
        return {"results": [stats()]} if not self.preview else {}
