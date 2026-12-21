"""Benchmark: where does the time go?

Runs several stages one after another, each with exactly the cameras the stage
needs - e.g. camera A alone, B alone, both together: if "both" is clearly
slower than each alone, the cameras share the USB bandwidth (use another USB
controller). Then the same measurement with detection and with the full
tracking, to make the computation time visible.
"""

import json
import time

import numpy as np

from .. import paths
from ..dual.color_detect import detect_marker
from ..dual.tracker import DualTracker
from ..hardware import camera_specs
from ..single import calibration_store as single_calibration
from ..single.tracker import SingleTracker
from .base import Session, SessionError

DEFAULT_SECONDS = 3.0


def _dual_detect(settings, frames):
    for role, (img, _t) in frames.items():
        zones = getattr(settings, f"exclude_zones_{role}")
        detect_marker(img, settings.hsv_lower, settings.hsv_upper, settings.min_blob_area,
                      settings.max_blob_area, zones.rects, zones.size)
        if settings.use_two_markers:
            detect_marker(img, settings.hsv_lower_b, settings.hsv_upper_b, settings.min_blob_area_b,
                          settings.max_blob_area_b, zones.rects, zones.size)


class BenchmarkSession(Session):
    kind = "benchmark"
    label = "Benchmark"
    variants = ("dual", "single")

    def __init__(self, ctx, variant, params=None):
        super().__init__(ctx, variant, params)
        self.seconds = float(self.params.get("seconds", DEFAULT_SECONDS))
        self.results: list[dict] = []
        self.stage: str | None = None
        self.progress = 0.0
        self._stage_list: list[dict] | None = None

    def stages(self) -> list[dict]:
        """(id, roles, processing per frame set) - processing None = read only."""
        specs = {s.role: s for s in camera_specs(self.variant, self.settings)}
        if self.variant == "single":
            stages = [
                {"id": "camera", "roles": ["0"], "work": None},
                {"id": "camera_detection", "roles": ["0"], "work": "detect"},
            ]
            spec = specs["0"]
            size = tuple(spec.config.resolution) if spec.config.resolution else None
            if size is None:
                try:
                    size = self.ctx.cameras.camera_modes(spec.device)[1].size
                except Exception:
                    size = (640, 480)
            if single_calibration.calibration_for(spec.device, size)[0] is not None:
                stages.append({"id": "full_tracking_single", "roles": ["0"], "work": "track"})
            for st in stages:
                st["specs"] = [specs[r] for r in st["roles"]]
            return stages
        stages = [
            {"id": "camera_a", "roles": ["a"], "work": None},
            {"id": "camera_b", "roles": ["b"], "work": None},
            {"id": "both", "roles": ["a", "b"], "work": None},
            {"id": "both_detection", "roles": ["a", "b"], "work": "detect"},
        ]
        if (p := paths.calibration_file("dual")) is not None and p.exists():
            stages.append({"id": "full_tracking", "roles": ["a", "b"], "work": "track"})
        for st in stages:
            st["specs"] = [specs[r] for r in st["roles"]]
        return stages

    def _run(self):
        """Own flow instead of the base class's frame loop: per stage open the
        cameras, measure, close."""
        try:
            self._set_state("running")
            self._stage_list = self.stages()
            for stage in self._stage_list:
                if self._stop.is_set():
                    break
                self._run_stage(stage)
        except SessionError as exc:
            self._fail(str(exc))
        except Exception as exc:
            self._fail(f"{type(exc).__name__}: {exc}")
        finally:
            self.lease = None
            self.stage = None
            self.frames.close()
            self._publish()
            if self.state != "error":
                self._set_state("stopped")

    def _run_stage(self, stage):
        self.stage = stage["id"]
        self.progress = 0.0
        lease = self.ctx.cameras.acquire(self.label, stage["specs"])
        self.lease = lease
        try:
            tracker = None
            if stage["work"] == "track" and self.variant == "dual":
                with open(paths.calibration_file("dual"), encoding="utf-8") as f:
                    calib = json.load(f)
                tracker = DualTracker(calib, self.settings, {r: m.size for r, m in lease.modes.items()})
            elif self.variant == "single":
                entry, _hints = single_calibration.calibration_for(lease.specs[0].device, lease.modes["0"].size)
                if stage["work"] == "track" and entry is None:
                    raise SessionError("Single IR is not calibrated for this camera/resolution")
                tracker = SingleTracker(entry or {"K": np.eye(3)}, self.settings)
            lease.read_all()  # do not measure the first frame (start-up)
            intervals, work_ms, offsets = [], [], []
            start = last = time.perf_counter()
            next_publish = start
            while time.perf_counter() - start < self.seconds and not self._stop.is_set():
                frames = lease.read_all()
                now = time.perf_counter()
                intervals.append(now - last)
                last = now
                times = [t for _img, t in frames.values()]
                offsets.append(max(times) - min(times))  # how far apart the frames of a set were captured
                self.frames.publish({role: img for role, (img, _t) in frames.items()})
                if self.variant == "single":
                    if stage["work"] == "detect":
                        tracker.detect(frames["0"][0])
                    elif stage["work"] == "track":
                        tracker.process(frames["0"][0], intervals[-1])
                elif stage["work"] == "detect":
                    _dual_detect(self.settings, frames)
                elif stage["work"] == "track":
                    tracker.process(frames["a"][0], frames["b"][0], intervals[-1], (frames["a"][1], frames["b"][1]))
                if stage["work"]:
                    work_ms.append((time.perf_counter() - now) * 1000.0)
                self.progress = min(1.0, (now - start) / self.seconds)
                if now >= next_publish:
                    next_publish = now + 0.2
                    self._publish()
            elapsed = time.perf_counter() - start
            iv = np.array(intervals) * 1000.0 if intervals else np.array([0.0])
            self.results.append({
                "id": stage["id"],
                "roles": stage["roles"],
                "requested_fps": min(m.fps for m in lease.modes.values()),
                "fps": len(intervals) / elapsed if elapsed > 0 else 0.0,
                "frame_ms": float(np.mean(iv)),
                "frame_ms_p95": float(np.percentile(iv, 95)),
                "work_ms": float(np.mean(work_ms)) if work_ms else None,
                "pair_offset_ms": float(np.mean(offsets)) * 1000.0 if len(stage["roles"]) > 1 and offsets else None,
            })
        finally:
            lease.release()
            self.lease = None
        self._publish()

    def _publish(self):
        self.ctx.events.publish({"type": "telemetry", "kind": self.kind, "variant": self.variant,
                                 **self.telemetry()})

    def telemetry(self):
        return {
            "stage": self.stage,
            "progress": self.progress,
            "stages": [s["id"] for s in (self._stage_list or self.stages())],
            "seconds": self.seconds,
            "results": [{k: (round(v, 2) if isinstance(v, float) else v) for k, v in r.items()}
                        for r in self.results],
        }

    def extra_status(self):
        return {"results": self.results}
