"""Calibration of the single-camera IR variant.

Flow (driven by actions from the UI):
  station1 - rig facing the camera at a known distance (lens -> rig origin),
             30 images of the three LEDs
  station2 - the same at a second distance
             -> focal length: the one at which the rig appears exactly that far
             away (median per station; warning if the stations differ by more
             than 8 %)
Apply saves the focal length in the active setup. If the setup already has
intrinsics for the camera (also copied from another setup), nothing has to be
measured. X = 0 / Y = 0 of the tracking is the rig's tracked point on the camera axis.
"""

import threading

import numpy as np

from ..single import calibration_store
from ..single.rig_pose import RigPoseSolver, focal_from_distance
from ..single.tracker import SingleTracker
from .base import Session, SessionError

SAMPLES = 30
MAX_DEVIATION_PCT = 8.0


def _intrinsic_matrix(f, size) -> list:
    w, h = size
    return [[f, 0.0, w / 2.0], [0.0, f, h / 2.0], [0.0, 0.0, 1.0]]


class SingleCalibrationSession(Session):
    kind = "single_calib"
    label = "Calibration"
    variants = ("single",)

    def __init__(self, ctx, variant, params=None):
        super().__init__(ctx, variant, params)
        self._lock = threading.Lock()
        self.measuring: str | None = None   # "station1" | "station2"
        self.samples: list = []
        self.distances: dict[str, float] = {}
        self.measured: dict[str, float] = {}
        self.points: list = []
        self.leds: list | None = None
        self.tracked_px: list | None = None
        self.known: dict | None = None
        self.size = None
        self.device = None
        # only for detect() (threshold/areas from the settings) - K does not matter
        self._detector = SingleTracker({"K": np.eye(3)}, self.settings)
        self._live: RigPoseSolver | None = None

    @property
    def _fake_scene(self):
        return getattr(self.ctx.cameras, "fake_single_scene", None) if self.ctx.fake else None

    def on_open(self):
        self.size = self.lease.modes["0"].size
        self.device = self.lease.specs[0].device
        self.known = calibration_store.intrinsics_for(self.device, self.size)
        self._live = None

    def on_settings(self, old, new):
        self._detector.update_settings(new)
        self._live = None

    def on_close(self):
        if self._fake_scene is not None:
            self._fake_scene.hold(None)

    def _K(self):
        """Currently best intrinsics: freshly measured focal length, otherwise the setup's."""
        res = self.result()
        if res is not None:
            return res["K"], None
        if self.known is not None:
            return self.known["K"], self.known["dist"]
        return None, None

    def _live_pose(self, pts):
        K, dist = self._K()
        if K is None:
            K = _intrinsic_matrix(float(self.size[0]), self.size)  # rough, only for the display
        if self._live is None or not np.allclose(self._live.K, K):
            self._live = RigPoseSolver(K, dist, self.settings.rig.leds, self.settings.pose_refine_iterations)
        return self._live.solve(pts)

    def on_frames(self, frames, dt_s):
        pts = self._detector.detect(frames["0"][0])
        self.points = pts
        if len(pts) < 3:
            self.leds = self.tracked_px = None
            if self._live is not None:
                self._live.reset()
            return
        pts = pts[:3]
        pose = self._live_pose(pts)
        if pose is not None:
            self.leds = [list(pts[i][:2]) for i in pose.order]
            p = pose.point(self.settings.rig.tracked_point)
            K = self._live.K
            self.tracked_px = [K[0, 0] * p[0] / p[2] + K[0, 2], K[1, 1] * p[1] / p[2] + K[1, 2]]
        done = None
        with self._lock:
            if self.measuring is None:
                return
            self.samples.append([list(p[:2]) for p in pts])
            if len(self.samples) >= SAMPLES:
                done = (self.measuring, self.samples)
                self.measuring, self.samples = None, []
        if done is not None:
            self._finish(*done)

    def _finish(self, target, samples):
        """Evaluate a measurement (outside the lock - P3P per image takes a while)."""
        rig = self.settings.rig
        focals = [f for img in samples
                  if (f := focal_from_distance(img, rig.leds, self.size, self.distances[target])) is not None]
        value = float(np.median(focals)) if focals else None
        with self._lock:
            if value is None:
                self.warnings = [f"{target}: no plausible rig pose - check the rig geometry and that all three LEDs "
                                 "are visible"]
            else:
                self.measured[target] = value
                self.warnings = []
        if self._fake_scene is not None:
            self._fake_scene.hold(None)

    def result(self) -> dict | None:
        m, d = self.measured, self.distances
        if "station1" not in m or "station2" not in m:
            return None
        f1, f2 = m["station1"], m["station2"]
        f = (f1 + f2) / 2.0
        deviation = abs(f1 - f2) / f * 100.0
        return {
            "f1": f1, "f2": f2, "focal_px": f, "deviation_pct": deviation,
            "warning": deviation > MAX_DEVIATION_PCT,
            "K": _intrinsic_matrix(f, self.size),
            "distances": [d.get("station1"), d.get("station2")],
        }

    def action(self, name, payload):
        if name == "measure":
            target = payload.get("target")
            if target not in ("station1", "station2"):
                raise SessionError("target must be station1 or station2")
            with self._lock:
                cm = float(payload.get("distance_cm", 0))
                if cm <= 0:
                    raise SessionError("enter the distance of this station in cm")
                self.distances[target] = cm
                self.measuring = target
                self.samples = []
                self.measured.pop(target, None)
            scene = self._fake_scene
            if scene is not None:  # fake: put the rig exactly where the user is supposed to put it
                scene.hold((0.0, 0.0, self.distances[target]))
            return {}
        if name == "cancel":
            with self._lock:
                self.measuring = None
                self.samples = []
            if self._fake_scene is not None:
                self._fake_scene.hold(None)
            return {}
        if name == "reset":
            with self._lock:
                self.measuring = None
                self.samples = []
                self.measured.clear()
                self.distances.clear()
            return {}
        if name == "apply":
            return self._apply()
        raise SessionError(f"unknown action {name!r}")

    def _apply(self) -> dict:
        res = self.result()
        if res is None:
            raise SessionError("measure both stations first")
        calibration_store.apply_intrinsics(self.device, self.size, res["K"], [0.0] * 5, None, "rig_distance")
        self.known = calibration_store.intrinsics_for(self.device, self.size)
        return {"camera": self.device.name or self.device.id}

    def telemetry(self):
        with self._lock:
            progress = len(self.samples) / SAMPLES if self.measuring else None
            res = self.result()
            known = self.known
            return {
                "points": [[round(v, 1) for v in p] for p in self.points],
                "leds": self.leds and [[round(v, 1) for v in p] for p in self.leds],
                "tracked_px": self.tracked_px and [round(float(v), 1) for v in self.tracked_px],
                "measuring": self.measuring,
                "progress": progress,
                "distances": self.distances,
                "measured": self.measured,
                "result": res and {k: (round(v, 2) if isinstance(v, float) else v)
                                   for k, v in res.items() if k != "K"},
                "known": known and {
                    "focal_px": round(known["K"][0][0], 1), "method": known.get("method"),
                    "created": known.get("created"), "scaled": bool(known.get("scaled_from")),
                    "from_setup": known.get("from_setup"),
                },
                "camera": self.device.name if self.device else None,
                "size": list(self.size) if self.size else None,
                "samples_needed": SAMPLES,
            }
