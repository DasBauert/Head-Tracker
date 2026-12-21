import json
import threading
import time

import numpy as np
import pytest

from ps3eye.__main__ import main as cli_main
from ps3eye.common.camera import (
    PSEYE_AUTO, PSEYE_MODES, CameraSpec, CaptureMode, FakeDualScene, FakeSingleScene, FakeSource, FrameSource,
    ResolvedMode,
    resolve_mode,
)
from ps3eye.common.camera_manager import CameraManager, CamerasBusy, fake_camera_manager
from ps3eye.common.settings_base import CameraConfig, CameraRef
from ps3eye.dual.color_detect import detect_marker
from ps3eye.dual.settings import DualSettings
from ps3eye.dual.triangulate import Triangulator
from ps3eye.hardware import camera_configs, camera_specs
from ps3eye.single.led_detect import detect_leds
from ps3eye.single.rig_pose import solve_once
from ps3eye.single.settings import SingleSettings

CAM_0 = CameraConfig(device=CameraRef(backend="pseyepy", id="0"), fps=100)
CAM_1 = CameraConfig(device=CameraRef(backend="pseyepy", id="1"), fps=100)
DUAL_SPECS = [CameraSpec("a", CAM_1), CameraSpec("b", CAM_0)]
LARGE = (640, 480)


@pytest.fixture
def dual_manager(synthetic_calib):
    scene = FakeDualScene(synthetic_calib)
    return fake_camera_manager(lambda spec: scene)


# --- mode resolution ("Auto" vs. fixed) ---

def test_resolve_auto_uses_recommended_mode():
    mode = resolve_mode(CameraConfig(), PSEYE_MODES, PSEYE_AUTO)
    assert mode == ResolvedMode(640, 480, 75)


def test_resolve_auto_fps_follows_chosen_resolution():
    mode = resolve_mode(CameraConfig(resolution=(320, 240)), PSEYE_MODES, PSEYE_AUTO)
    assert mode == ResolvedMode(320, 240, 187)


def test_resolve_explicit_values_win():
    mode = resolve_mode(CameraConfig(resolution=(320, 240), fps=60), PSEYE_MODES, PSEYE_AUTO)
    assert mode == ResolvedMode(320, 240, 60)


def test_resolve_unknown_fps_falls_back():
    modes = [CaptureMode(1280, 720)]  # the camera reports no frame rates
    assert resolve_mode(CameraConfig(), modes, modes[0]).fps == 30


# --- Manager ---

def test_lease_is_exclusive(dual_manager):
    lease = dual_manager.acquire("tracker", DUAL_SPECS)
    assert dual_manager.owner == "tracker"
    with pytest.raises(CamerasBusy) as exc:
        dual_manager.acquire("hsv", DUAL_SPECS)
    assert exc.value.owner == "tracker"
    lease.release()
    lease.release()  # idempotent
    assert dual_manager.owner is None
    with dual_manager.acquire("hsv", DUAL_SPECS):
        assert dual_manager.owner == "hsv"
    assert dual_manager.owner is None


def test_failed_open_closes_already_opened():
    closed = []

    class Src(FakeSource):
        def close(self):
            closed.append(self.spec.role)

    def factory(spec):
        if spec.role == "a":
            raise OSError("camera A unplugged")
        return Src(spec, ResolvedMode(640, 480, 30), None, 0.0)

    manager = CameraManager(factory, lambda: [], lambda device: ([], PSEYE_AUTO))
    with pytest.raises(OSError):
        manager.acquire("tracker", DUAL_SPECS)
    assert closed == ["b"]
    assert manager.owner is None


def test_cameras_open_and_close_in_ascending_index_order():
    """pseyepy hangs or crashes on the next open if index 1 is closed before index 0."""
    log = []

    class Src(FakeSource):
        def close(self):
            log.append(("close", self.spec.device.id))

    def factory(spec):
        log.append(("open", spec.device.id))
        return Src(spec, ResolvedMode(640, 480, 30), None, 0.0)

    manager = CameraManager(factory, lambda: [], lambda device: ([], PSEYE_AUTO))
    lease = manager.acquire("tracker", DUAL_SPECS)  # role a = index 1, role b = index 0
    assert set(lease.sources) == {"a", "b"}
    lease.release()
    assert log == [("open", "0"), ("open", "1"), ("close", "0"), ("close", "1")]


def test_read_all_returns_synchronous_frames(dual_manager):
    with dual_manager.acquire("t", DUAL_SPECS) as lease:
        start = time.perf_counter()
        for _ in range(10):
            frames = lease.read_all()
        elapsed = time.perf_counter() - start
    assert set(frames) == {"a", "b"}
    assert frames["a"][0].shape == (480, 640, 3)
    assert abs(frames["a"][1] - frames["b"][1]) < 0.01
    assert 0.05 < elapsed < 0.5  # ~100 fps


def test_cameras_with_different_modes(dual_manager):
    """A and B may have different resolutions - each camera its own mode."""
    specs = [
        CameraSpec("a", CameraConfig(device=CAM_1.device)),                                  # Auto
        CameraSpec("b", CameraConfig(device=CAM_0.device, resolution=(320, 240), fps=100)),  # fixed
    ]
    with dual_manager.acquire("t", specs) as lease:
        assert lease.modes == {"a": ResolvedMode(640, 480, 75), "b": ResolvedMode(320, 240, 100)}
        frames = lease.read_all()
    assert frames["a"][0].shape == (480, 640, 3)
    assert frames["b"][0].shape == (240, 320, 3)


def test_live_apply_per_role(dual_manager):
    with dual_manager.acquire("t", DUAL_SPECS) as lease:
        before = lease.read_all()["b"][0].mean()
        lease.apply({"b": CAM_0.model_copy(update={"exposure": 250, "gain": 63})})
        lease.read_all()  # a frame read before apply may still come
        after = lease.read_all()
    assert after["b"][0].mean() > before
    assert lease.sources["a"].config.exposure == CAM_1.exposure  # A unchanged


class TimedSource(FrameSource):
    """Frames at fixed times (phase + k x period after start), stamped with exactly
    those times - like two free-running cameras with different frame phases."""

    def __init__(self, spec, start, period, phase, fail_after=None, log=None):
        super().__init__(spec, ResolvedMode(640, 480, round(1 / period)))
        self.start, self.period, self.phase, self.fail_after, self.log = start, period, phase, fail_after, log
        self.k = 0
        self.reading = False

    def read(self):
        self.reading = True
        try:
            self.k += 1
            if self.fail_after is not None and self.k > self.fail_after:
                raise RuntimeError("camera unplugged")
            t = self.start + self.phase + self.k * self.period
            time.sleep(max(0.0, t - time.perf_counter()))
            return np.zeros((4, 4, 3), np.uint8), t
        finally:
            self.reading = False

    def apply(self, config):
        pass

    def close(self):
        if self.log is not None:
            self.log.append(("close", self.spec.role, self.reading))


def timed_manager(make):
    return CameraManager(make, lambda: [], lambda device: ([], PSEYE_AUTO))


def test_read_all_pairs_the_frames_closest_in_time():
    """B runs 15 ms behind A at 20 ms per frame: one frame each would pair frames
    15 ms apart; B's frame and A's NEXT frame are only 5 ms apart."""
    period, start = 0.02, time.perf_counter()
    manager = timed_manager(lambda spec: TimedSource(spec, start, period, 0.0 if spec.role == "a" else 0.015))
    with manager.acquire("t", DUAL_SPECS) as lease:
        offsets = []
        for _ in range(15):
            frames = lease.read_all()
            offsets.append(abs(frames["a"][1] - frames["b"][1]))
        times_a = [lease.read_all()["a"][1] for _ in range(5)]
    assert max(offsets[1:]) == pytest.approx(0.005, abs=1e-6)
    assert np.diff(times_a) == pytest.approx([period] * 4, abs=1e-6)  # every frame once, none skipped


def test_read_all_raises_a_camera_error_and_release_stops_reading_first():
    log = []
    start = time.perf_counter()
    manager = timed_manager(lambda spec: TimedSource(spec, start, 0.01, 0.0, log=log,
                                                     fail_after=3 if spec.role == "b" else None))
    lease = manager.acquire("t", DUAL_SPECS)
    with pytest.raises(RuntimeError, match="unplugged"):
        for _ in range(10):
            lease.read_all()
    lease.release()
    assert sorted(log) == [("close", "a", False), ("close", "b", False)]  # no read was running at close
    assert not [t for t in threading.enumerate() if t.name.startswith("camera-")]


def test_fake_manager_modes(dual_manager):
    modes, auto = dual_manager.camera_modes(CAM_0.device)
    assert auto.size == LARGE
    assert {m.size for m in modes} == {(320, 240), LARGE}


# --- fake scenes can be evaluated like real cameras ---

@pytest.mark.parametrize("t", [0.0, 1.3, 2.9, 5.5])
def test_fake_dual_scene_triangulates(synthetic_calib, t):
    scene = FakeDualScene(synthetic_calib)
    s = DualSettings()
    tri = Triangulator(synthetic_calib, origin_mode="cam_a")
    marker_a, marker_b, _yaw = scene.markers_world(t)

    blobs_a, blobs_b = {}, {}
    for role in ("a", "b"):
        frame = scene.render(role, LARGE, t, CAM_0)
        zones = [(580, 260, 640, 365)] if role == "a" else []  # Stoerfleck in A ausblenden
        blobs_a[role], _ = detect_marker(frame, s.hsv_lower, s.hsv_upper, 20, 20000, zones, LARGE)
        blobs_b[role], _ = detect_marker(frame, s.hsv_lower_b, s.hsv_upper_b, 20, 20000, zones, LARGE)

    pos_a = tri.triangulate(blobs_a["a"][:2], blobs_a["b"][:2])
    assert pos_a == pytest.approx(tuple(marker_a), abs=1.5)
    pos_b = tri.triangulate(blobs_b["a"][:2], blobs_b["b"][:2])
    assert pos_b == pytest.approx(tuple(marker_b), abs=1.5)


def test_fake_dual_distractor_without_zone(synthetic_calib):
    """Without an exclusion zone the distractor in A is larger than the marker."""
    scene = FakeDualScene(synthetic_calib)
    s = DualSettings()
    frame = scene.render("a", LARGE, 0.0, CAM_0)
    blob, _ = detect_marker(frame, s.hsv_lower, s.hsv_upper, 20, 20000)
    assert blob[0] > 580


def test_zones_drawn_at_large_still_hit_at_small(synthetic_calib):
    scene = FakeDualScene(synthetic_calib)
    s = DualSettings()
    frame = scene.render("a", (320, 240), 0.0, CAM_0)
    blob, _ = detect_marker(frame, s.hsv_lower, s.hsv_upper, 5, 20000, [(580, 260, 640, 365)], LARGE)
    assert blob[0] < 290  # the distractor (at 320 width from x~294) is masked out


def test_fake_dual_scene_small_resolution(synthetic_calib):
    scene = FakeDualScene(synthetic_calib)
    s = DualSettings()
    small = scene.render("b", (320, 240), 0.0, CAM_0)
    large = scene.render("b", LARGE, 0.0, CAM_0)
    assert small.shape == (240, 320, 3)
    small_blob, _ = detect_marker(small, s.hsv_lower, s.hsv_upper, 5, 20000)
    large_blob, _ = detect_marker(large, s.hsv_lower, s.hsv_upper, 5, 20000)
    assert small_blob[0] * 2 == pytest.approx(large_blob[0], abs=1.5)


def test_fake_single_scene_solves():
    s = SingleSettings()
    scene = FakeSingleScene(s.rig.leds)
    scene.hold((0.0, 0.0, 90.0))
    frame = scene.render("0", LARGE, 0.0, s.camera)
    pts = detect_leds(frame[:, :, 0], s.threshold + 100, s.min_blob_area, s.max_blob_area)
    assert len(pts) == 3
    K = [[600.0, 0.0, 320.0], [0.0, 600.0, 240.0], [0.0, 0.0, 1.0]]
    pose = solve_once(K, None, s.rig.leds, pts)
    assert pose.t == pytest.approx([0.0, 0.0, 90.0], abs=1.0)


# --- settings -> cameras ---

def test_camera_specs_from_settings():
    dual = DualSettings(camera_a=CAM_1, camera_b=CAM_0)
    assert [(s.role, s.config) for s in camera_specs("dual", dual)] == [("a", CAM_1), ("b", CAM_0)]
    assert camera_configs("dual", dual) == {"a": CAM_1, "b": CAM_0}
    webcam = CameraConfig(device=CameraRef(backend="opencv", id="2", name="USB Webcam"))
    single = camera_specs("single", SingleSettings(camera=webcam))
    assert [(s.role, s.device) for s in single] == [("0", webcam.device)]


@pytest.mark.parametrize("variant", ["single", "dual"])
def test_cli_camera_check_fake(tmp_path, monkeypatch, capsys, variant):
    monkeypatch.setenv("PS3EYE_DATA_DIR", str(tmp_path))
    assert cli_main(["camera-check", variant, "--fake", "--seconds", "0.3"]) == 0
    out = capsys.readouterr().out
    assert "opened at 640x480@75fps" in out
    assert "(480, 640, 3)" in out


def test_fake_cameras_start_with_a_setup_that_has_only_intrinsics(tmp_path, monkeypatch, synthetic_calib):
    from ps3eye import paths, setups
    from ps3eye.hardware import make_camera_manager

    monkeypatch.setenv("PS3EYE_DATA_DIR", str(tmp_path))
    setups.set_active("dual", setups.create("dual", "Lens only"))
    paths.calibration_file("dual").write_text(json.dumps({"camA": synthetic_calib["camA"]}))
    assert make_camera_manager(fake=True).fake_scene is not None

