"""Tracking session of the single-camera IR variant."""

import socket
import time

from ..dual.tracker import make_packet
from ..single import calibration_store
from ..single.tracker import SingleResult, SingleTracker
from .base import Session, SessionError
from .position_log import PositionLog

LOG_HEADER = [
    "capture_epoch", "capture_interval_ms", "n_points", "areas",
    "led1_x", "led1_y", "led2_x", "led2_y", "led3_x", "led3_y",
    "yaw_deg", "error_px", "rejected", "jump_cm", "x_cm", "y_cm", "z_cm",
]


def _round(v, nd=2):
    if isinstance(v, (tuple, list)):
        return [_round(x, nd) for x in v]
    if isinstance(v, dict):
        return {k: _round(x, nd) for k, x in v.items()}
    if isinstance(v, float):
        return round(v, nd)
    return v


class SingleTrackSession(Session):
    kind = "track"
    label = "Tracking"
    variants = ("single",)

    def __init__(self, ctx, variant, params=None):
        super().__init__(ctx, variant, params)
        self.tracker: SingleTracker | None = None
        self.result = SingleResult()
        self.sock: socket.socket | None = None
        self.log: PositionLog | None = None
        self.packets_sent = 0
        self._n = self._detected = self._rejected = self._sent = 0
        self._process_ms = 0.0

    def on_open(self):
        size = self.lease.modes["0"].size
        device = self.lease.specs[0].device
        entry, hints = calibration_store.calibration_for(device, size)
        if entry is None:
            raise SessionError(f"{device.name or 'this camera'} is not calibrated for {size[0]}x{size[1]} yet "
                               "- run the calibration first.")
        self.warnings = hints
        self.tracker = SingleTracker(entry, self.settings)
        if self.sock is None:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        if self.settings.log_positions and self.log is None:
            self.log = PositionLog("single", LOG_HEADER)

    def on_settings(self, old, new):
        if self.tracker is not None:
            self.tracker.update_settings(new)

    def on_frames(self, frames, dt_s):
        epoch = time.time()
        t0 = time.perf_counter()
        r = self.tracker.process(frames["0"][0], dt_s)
        self._process_ms += (time.perf_counter() - t0) * 1000.0
        self.result = r
        self._n += 1
        self._detected += r.detected
        self._rejected += r.rejected
        if r.send is not None:
            s = self.settings
            try:
                self.sock.sendto(make_packet(r.send, epoch), (s.udp_ip, s.udp_port))
                self._sent += 1
                self.packets_sent += 1
            except OSError as exc:
                self.warnings = [w for w in self.warnings if not w.startswith("UDP")] + [f"UDP: {exc}"]
        if self.log is not None:
            self.log.write([
                f"{epoch:.6f}", f"{dt_s * 1000.0:.3f}", len(r.points), "|".join(f"{p[2]:.0f}" for p in r.points),
                *[v for led in (r.leds or [(None, None)] * 3) for v in led],
                r.yaw_deg, r.error_px, r.rejected, r.jump_cm, *(r.send or (None, None, None)),
            ])

    def on_close(self):
        if self.sock is not None:
            self.sock.close()
            self.sock = None
        if self.log is not None:
            self.log.close()
            self.log = None

    def telemetry(self):
        n = max(self._n, 1)
        data = {
            "result": _round(self.result.to_dict()),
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
