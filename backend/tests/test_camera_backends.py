import pytest

from ps3eye.common import camera_backends, dshow_controls
from ps3eye.common.camera import CameraControls, CameraSpec, CaptureMode, Control, PseyeSource
from ps3eye.common.camera_backends import (
    CameraInfo, OpenCVBackend, OpenCVSource, PseyeBackend, camera_modes, is_pseye_mirror, list_cameras, open_source,
)
from ps3eye.common.camera_manager import fake_camera_manager
from ps3eye.common.settings_base import CameraConfig, CameraRef


def test_same_device():
    a = CameraRef(backend="opencv", id="0", path="\\\\?\\usb#vid_1&pid_2")
    moved = CameraRef(backend="opencv", id="3", path="\\\\?\\usb#vid_1&pid_2")
    other = CameraRef(backend="opencv", id="0", path="\\\\?\\usb#vid_9&pid_9")
    assert a.same_device(moved)          # same path, the index has shifted
    assert not a.same_device(other)      # another device at the same index
    assert not CameraRef(backend="pseyepy", id="0").same_device(CameraRef(backend="opencv", id="0"))
    assert CameraRef(backend="pseyepy", id="0").same_device(CameraRef(backend="pseyepy", id="0", name="x"))


def test_camera_info_to_ref():
    ref = CameraInfo("opencv", "2", "USB Webcam", "dev-path").to_ref()
    assert ref == CameraRef(backend="opencv", id="2", name="USB Webcam", path="dev-path")


@pytest.fixture
def opencv(monkeypatch):
    backend = OpenCVBackend()
    monkeypatch.setattr(backend, "enumerate", lambda: [
        CameraInfo("opencv", "0", "Virtual Cam", "path-virtual"),
        CameraInfo("opencv", "1", "USB Webcam", "path-usb"),
    ])
    return backend


def test_opencv_resolves_index_by_path(opencv):
    assert opencv._resolve_index(CameraRef(backend="opencv", id="0", path="path-usb")) == 1
    assert opencv._resolve_index(CameraRef(backend="opencv", id="0", path="path-gone")) == 0
    assert opencv._resolve_index(CameraRef(backend="opencv", id="4")) == 4


def test_opencv_modes_are_probed_once_per_device(opencv, monkeypatch):
    probed = []

    def probe(index):
        probed.append(index)
        return [CaptureMode(640, 480, (30,)), CaptureMode(1920, 1080, (30,))], CameraControls(gain=Control(0, 8, 1, 0))

    monkeypatch.setattr(opencv, "_probe", probe)
    usb = CameraRef(backend="opencv", id="1", path="path-usb")
    assert [m.size for m in opencv.modes(usb)] == [(640, 480), (1920, 1080)]
    opencv.modes(usb)
    assert opencv.controls(usb).gain
    assert probed == [1]


@pytest.mark.parametrize("sizes, expected", [
    ([(320, 240), (640, 480), (1920, 1080)], (640, 480)),   # 640x480 preferred
    ([(320, 240), (1280, 720), (1920, 1080)], (1280, 720)),  # otherwise the smallest from 640 width
    ([(160, 120), (320, 240)], (320, 240)),                  # otherwise the largest
])
def test_opencv_auto_mode(sizes, expected):
    modes = [CaptureMode(w, h, (30,)) for w, h in sizes]
    assert OpenCVBackend().auto_mode(modes).size == expected


def test_pseye_auto_is_large_at_75():
    backend = PseyeBackend()
    mode = backend.resolve(CameraConfig())
    assert (mode.width, mode.height, mode.fps) == (640, 480, 75)


def test_pseye_rejects_unsupported_resolution():
    spec = CameraSpec("a", CameraConfig(resolution=(1280, 720)))
    with pytest.raises(ValueError, match="320x240 and 640x480"):
        PseyeBackend().open(spec)


def test_list_cameras_survives_broken_backend(monkeypatch):
    class Broken(PseyeBackend):
        def enumerate(self):
            raise OSError("driver crashed")

    class Fine(OpenCVBackend):
        def enumerate(self):
            return [CameraInfo("opencv", "0", "Webcam")]

    monkeypatch.setattr(camera_backends, "BACKENDS", {"pseyepy": Broken(), "opencv": Fine()})
    assert list_cameras() == [CameraInfo("opencv", "0", "Webcam")]


def test_unknown_backend():
    spec = CameraSpec("a", CameraConfig(device=CameraRef(backend="basler", id="0")))
    with pytest.raises(ValueError, match="basler"):
        open_source(spec)
    with pytest.raises(ValueError, match="basler"):
        camera_modes(spec.device)


def test_fake_manager_lists_cameras_as_pseye():
    manager = fake_camera_manager(lambda spec: None, count=3)
    cams = manager.list_cameras()
    assert [(c.backend, c.id) for c in cams] == [("pseyepy", "0"), ("pseyepy", "1"), ("pseyepy", "2")]


def test_real_enumeration_does_not_crash():
    """Runs against the real drivers of this machine - the result may be empty."""
    for cam in list_cameras():
        assert cam.backend in camera_backends.BACKENDS
        assert cam.id.isdigit()


@pytest.mark.parametrize("value, expected", [(None, -5), (-3, -3), (50, 0), (-20, -8)])
def test_control_resolve(value, expected):
    assert Control(-8, 0, 1, -5).resolve(value) == expected


@pytest.mark.parametrize("caps, auto, manual", [(1, True, False), (2, False, True), (3, True, True)])
def test_control_from_driver_range(caps, auto, manual):
    control = dshow_controls.to_control(-8, 0, 1, -5, caps)
    assert (control.min, control.max, control.step, control.default) == (-8, 0, 1, -5)
    assert (control.can_auto, control.can_manual) == (auto, manual)


def test_control_without_any_mode_is_unavailable():
    assert dshow_controls.to_control(0, 8, 1, 0, 0) is None


def test_missing_device_has_no_controls():
    assert dshow_controls.read_controls(9999) == CameraControls()


HP_CONTROLS = CameraControls(
    exposure=Control(-8, 0, 1, -5, can_auto=True),
    gain=Control(0, 8, 1, 0),
    white_balance=Control(2800, 6500, 1, 4000, can_auto=True),
)


@pytest.fixture
def source(monkeypatch):
    """OpenCVSource without a device, recording what reaches the driver."""
    calls = []

    def set_control(index, name, value, auto):
        calls.append((name, value, auto))

    monkeypatch.setattr(dshow_controls, "set_control", set_control)
    src = OpenCVSource.__new__(OpenCVSource)
    src.control_errors, src._index, src._controls, src._sent = {}, 0, HP_CONTROLS, {}
    return src, calls


def test_opencv_apply_uses_camera_units(source):
    src, calls = source
    src.apply(CameraConfig(exposure=-3, gain=8, auto_white_balance=True))
    assert calls == [("exposure", -3, False), ("gain", 8, False), ("white_balance", 4000, True)]


def test_opencv_apply_defaults_clamps_and_ignores_auto_it_cannot_do(source):
    src, calls = source
    src.apply(CameraConfig(auto_exposure=True, auto_gain=True))
    assert calls[:2] == [("exposure", -5, True), ("gain", 0, False)]
    calls.clear()
    src.apply(CameraConfig(exposure=50, gain=63))
    assert calls[:2] == [("exposure", 0, False), ("gain", 8, False)]


def test_opencv_apply_sends_only_changes(source):
    src, calls = source
    src.apply(CameraConfig(gain=2))
    calls.clear()
    src.apply(CameraConfig(gain=3))
    assert calls == [("gain", 3, False)]


def test_opencv_apply_reports_refused_values(source, monkeypatch):
    src, _calls = source
    monkeypatch.setattr(dshow_controls, "set_control", lambda *a: "rejected" if a[1] == "gain" else None)
    src.apply(CameraConfig(gain=2))
    assert src.control_errors == {"gain": "rejected"}
    monkeypatch.setattr(dshow_controls, "set_control", lambda *a: None)
    src.apply(CameraConfig(gain=2))  # not marked as sent: tried again
    assert src.control_errors == {}


def test_pseye_apply_uses_defaults_and_range():
    class Cam:
        pass

    source = PseyeSource.__new__(PseyeSource)
    source._cam = Cam()
    source.apply(CameraConfig())
    assert (source._cam.exposure, source._cam.gain) == (50, 20)
    source.apply(CameraConfig(exposure=999, gain=-5))
    assert (source._cam.exposure, source._cam.gain) == (255, 0)


@pytest.mark.parametrize("name, path, mirror", [
    ("PS3 Eye (Windows virtuelle Kamera)", "\\\\?\\swd#vcamdevapi#0086#{65e8}", True),
    ("PS3 Eye #1 (Windows Virtual Camera)", "\\\\?\\SWD#VCAMDEVAPI#0579#{65e8}", True),
    ("Other App (Windows Virtual Camera)", "\\\\?\\swd#vcamdevapi#1234#{65e8}", False),
    ("HP Wide Vision 5MP Camera", "\\\\?\\usb#vid_30c9&pid_00ab", False),
    ("OBS Virtual Camera", None, False),
])
def test_pseye_mirror_detection(name, path, mirror):
    assert is_pseye_mirror(name, path) is mirror


def test_pseye_controls():
    from ps3eye.common.settings_base import CameraRef

    c = PseyeBackend().controls(CameraRef())
    assert c.exposure.can_auto and c.gain.can_auto and c.white_balance.can_auto


def test_pseye_apply_sets_white_balance():
    class Cam:
        pass

    source = PseyeSource.__new__(PseyeSource)
    source._cam = Cam()
    source.apply(CameraConfig(auto_white_balance=True))
    assert source._cam.auto_whitebalance is True
    source.apply(CameraConfig())
    assert source._cam.auto_whitebalance is False


def test_lease_reports_refused_controls():
    manager = fake_camera_manager(lambda spec: None)
    lease = manager.acquire("t", [CameraSpec("a", CameraConfig(device=CameraRef(id="0", name="Cam")))])
    assert lease.control_warnings == []
    lease.sources["a"].control_errors["gain"] = "rejected"
    assert lease.control_warnings == ["Cam: gain: rejected"]
    lease.release()
