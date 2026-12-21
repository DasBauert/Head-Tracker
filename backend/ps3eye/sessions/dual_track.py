"""Tracking session of the two-camera variant."""

import json
import socket
import time

from .. import paths
from ..dual.tracker import DualTracker, TrackResult, make_packet
from .base import Session, SessionError
from .position_log import PositionLog

LOG_HEADER = [
    "capture_epoch", "capture_interval_ms", "found_a", "found_b",
    "ax", "ay", "bx", "by", "rejected", "jump_cm",
    "marker_x_cm", "marker_y_cm", "marker_z_cm",
    "sent_x_cm", "sent_y_cm", "sent_z_cm",
    "pair_error_px", "mismatch", "eye_method",
]


def _round(v, nd=2):
    """Round numbers for the telemetry (smaller messages), rest unchanged."""
    if isinstance(v, (tuple, list)):
        return [_round(x, nd) for x in v]
    if isinstance(v, dict):
        return {k: _round(x, nd) for k, x in v.items()}
    if isinstance(v, float):
        return round(v, nd)
    return v


class DualTrackSession(Session):
    kind = "track"
    label = "Tracking"
    variants = ("dual",)

    def __init__(self, ctx, variant, params=None):
        super().__init__(ctx, variant, params)
        self.tracker: DualTracker | None = None
        self.result = TrackResult()
        self.sock: socket.socket | None = None
        self.log: PositionLog | None = None
        # statistics of the last telemetry window
        self._n = self._detected = self._rejected = self._sent = 0
        self._process_ms = 0.0
        self.packets_sent = 0

    def on_open(self):
        calib_path = paths.calibration_file("dual")
        if calib_path is None or not calib_path.exists():
            raise SessionError("Dual camera variant is not calibrated yet - run the calibration first.")
        if self.settings.needs_target_point():
            raise SessionError("One marker needs a target point - set it on the marker colours page.")
        with open(calib_path, encoding="utf-8") as f:
            calib = json.load(f)
        sizes = {role: mode.size for role, mode in self.lease.modes.items()}
        self.tracker = DualTracker(calib, self.settings, sizes)
        self.warnings = list(self.tracker.warnings)

        if self.sock is None:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        if self.settings.log_positions and self.log is None:
            self.log = PositionLog("dual", LOG_HEADER)

    def on_settings(self, old, new):
        if self.tracker is not None:
            self.tracker.update_settings(new)

    def on_frames(self, frames, dt_s):
        capture_epoch = time.time()
        t0 = time.perf_counter()
        r = self.tracker.process(frames["a"][0], frames["b"][0], dt_s, (frames["a"][1], frames["b"][1]))
        self._process_ms += (time.perf_counter() - t0) * 1000.0
        self.result = r

        self._n += 1
        self._detected += r.detected
        self._rejected += r.rejected
        if r.send is not None:
            s = self.settings
            try:
                self.sock.sendto(make_packet(r.send, capture_epoch), (s.udp_ip, s.udp_port))
                self._sent += 1
                self.packets_sent += 1
            except OSError as exc:  # e.g. invalid IP - tracking continues, the UI shows the error
                self.warnings = [w for w in self.warnings if not w.startswith("UDP")] + [f"UDP: {exc}"]

        if self.log is not None:
            send = r.send or (None, None, None)
            self.log.write([
                f"{capture_epoch:.6f}", f"{dt_s * 1000.0:.3f}",
                r.blob_a is not None, r.blob_b is not None,
                *(r.blob_a[:2] if r.blob_a else (None, None)),
                *(r.blob_b[:2] if r.blob_b else (None, None)),
                r.rejected, r.jump_cm,
                *(r.marker_filtered or (None, None, None)),
                *send,
                None if r.pair_error_px is None else f"{r.pair_error_px:.2f}", r.mismatch, r.eye_method,
            ])

    def on_close(self):
        if self.sock is not None:
            self.sock.close()
            self.sock = None
        if self.log is not None:
            self.log.close()
            self.log = None

    def telemetry(self):
        r = self.result
        n = max(self._n, 1)
        data = {
            "result": _round(r.to_dict()),
            # values since the last telemetry (~1/30 s)
            "stats": {
                "frames": self._n,
                "detection_rate": self._detected / n,
                "rejected": self._rejected,
                "packets": self._sent,
                "process_ms": self._process_ms / n,
            },
            "udp": {"ip": self.settings.udp_ip, "port": self.settings.udp_port, "sent": self.packets_sent},
            "warnings": self.warnings,
        }
        self._n = self._detected = self._rejected = self._sent = 0
        self._process_ms = 0.0
        return data

    def extra_status(self):
        return {"packets_sent": self.packets_sent}
