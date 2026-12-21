import math
import socket
import struct
import time

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from ps3eye.api.app import create_app
from ps3eye.api.state import AppState
from ps3eye.common.camera import FakeSingleScene
from ps3eye.common.settings_base import CameraConfig, CameraRef
from ps3eye.single import calibration_store
from ps3eye.single.rig_pose import R_FRONT, RigPoseSolver, focal_from_distance
from ps3eye.single.settings import RigGeometry, SingleSettings
from ps3eye.single.tracker import SingleTracker

LARGE = (640, 480)
K = [[600.0, 0.0, 320.0], [0.0, 600.0, 240.0], [0.0, 0.0, 1.0]]  # fake camera: f = 600 px at 640 width
CALIB = {"K": K, "dist": [0.0] * 5}
CLASSIC = ((-13.5, 0.0, 0.0), (13.5, 0.0, 0.0), (0.0, 15.0, 0.0))
FREE = ((-8.0, 0.0, 2.0), (10.0, 4.0, -3.0), (0.0, 12.0, 6.0))


def project(leds, R, t):
    pts, _ = cv2.projectPoints(np.array(leds, float), cv2.Rodrigues(R)[0], np.array(t, float), np.array(K), None)
    return pts.reshape(-1, 2)


def turned(yaw_deg, pitch_deg=0.0):
    """Rig frontal, then turned by yaw - yaw as in RigPose.angles_deg (+ = gaze to the right in the image)."""
    return cv2.Rodrigues(np.radians([pitch_deg, -yaw_deg, 0.0]))[0] @ R_FRONT


@pytest.mark.parametrize("leds", [CLASSIC, FREE])
def test_solver_finds_pose_with_unknown_led_order(leds):
    rng = np.random.default_rng(0)
    for yaw in (-20, 0, 15):
        img = project(leds, turned(yaw), [5, -3, 90])[rng.permutation(3)]
        pose = RigPoseSolver(K, None, leds).search(img)
        assert pose.t == pytest.approx([5, -3, 90], abs=0.5)
        assert pose.angles_deg()[0] == pytest.approx(yaw, abs=1.0)
        # assignment: the image point of LED i lies at the projected position of LED i
        expected = project(leds, turned(yaw), [5, -3, 90])
        assert np.allclose(img[list(pose.order)], expected, atol=1e-6)


def test_solver_tracks_and_rejects_collinear_rig():
    solver = RigPoseSolver(K, None, FREE)
    for yaw in range(0, 41, 2):  # slow rotation: tracking instead of a new search
        pose = solver.solve(project(FREE, turned(yaw), [0, 0, 80]))
        assert pose.angles_deg()[0] == pytest.approx(yaw, abs=1.0)
    with pytest.raises(ValueError):
        RigGeometry(leds=((0, 0, 0), (10, 0, 0), (20, 0.1, 0)))


def test_focal_from_known_distance():
    img = project(CLASSIC, turned(5), [0, 0, 75])
    assert focal_from_distance(img, CLASSIC, LARGE, 75.0) == pytest.approx(600.0, rel=0.01)


def test_legacy_settings_are_migrated():
    s = SingleSettings.model_validate({"ear_to_ear_cm": 20, "top_led_height_cm": 10, "use_rotation_correction": True})
    assert s.rig.leds == ((-10.0, 0.0, 0.0), (10.0, 0.0, 0.0), (0.0, 10.0, 0.0))


def test_tracker_on_fake_scene_sends_tracked_point():
    eyes = (0.0, -6.0, 4.0)
    s = SingleSettings(rig=RigGeometry(leds=FREE, tracked_point=eyes), filter_min_cutoff=50, filter_beta=1)
    scene = FakeSingleScene(FREE)
    tracker = SingleTracker(CALIB, s)
    errors = []
    for t in np.arange(0, 4, 1 / 30):
        R, origin = scene.pose(t)
        r = tracker.process(scene.render("0", LARGE, t, CameraConfig(exposure=100, gain=40)), 1 / 30)
        assert r.detected and not r.rejected
        truth = R @ np.array(eyes) + origin
        errors.append(np.abs(np.subtract(r.pose, (truth[0], -truth[1], truth[2]))))
    errors = np.array(errors)
    assert errors.mean() < 1.0 and errors.max() < 4.0


def test_zero_is_on_the_camera_axis_and_lost_leds():
    tracker = SingleTracker(CALIB, SingleSettings(rig=RigGeometry(leds=FREE)))
    scene = FakeSingleScene(FREE)
    scene.hold((0.0, 0.0, 90.0))
    r = tracker.process(scene.render("0", LARGE, 0.0, CameraConfig(exposure=100, gain=40)), 1 / 30)
    assert r.pose == pytest.approx((0.0, 0.0, 90.0), abs=0.5)
    r = tracker.process(np.zeros((480, 640, 3), np.uint8), 1 / 30)
    assert not r.detected and r.send is None and tracker.last_pose is None


def test_calibration_store():
    cam = CameraRef(backend="pseyepy", id="0", name="PS3 Eye @ USB 1-3", path="usb:1-3")
    assert calibration_store.calibration_for(cam, LARGE) == (None, [])
    calibration_store.apply_intrinsics(cam, LARGE, K, [0] * 5, None, "rig_distance")
    entry, hints = calibration_store.calibration_for(cam, (320, 240))  # scaled
    assert entry["K"][0][0] == pytest.approx(300.0) and len(hints) == 1
    other = CameraRef(backend="pseyepy", id="1", path="usb:1-4")
    assert calibration_store.calibration_for(other, LARGE) == (None, [])  # belongs to another camera
    assert calibration_store.calibration_for(cam, LARGE)[1] == []


def test_single_calibration_keeps_the_screens():
    from ps3eye.common import screens_store
    from ps3eye.common.screens import ScreenLayout

    cam = CameraRef(backend="pseyepy", id="0", path="usb:1-3")
    screens_store.save("single", ScreenLayout.model_validate(
        {"points": [{"id": "p", "position_cm": (1, 2, 3)}], "unity": {"project_path": "D:/U"}}))
    calibration_store.apply_intrinsics(cam, LARGE, K, [0] * 5, None, "rig_distance")
    after = screens_store.load("single")  # a recalibrated camera: usually the same focal length
    assert after.points[0].position_cm == (1, 2, 3) and after.unity.project_path == "D:/U"


# --- via the API ---

def wait_for(predicate, timeout=15.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = predicate()
        if v:
            return v
        time.sleep(0.05)
    raise AssertionError("condition not met in time")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("PS3EYE_DATA_DIR", str(tmp_path))
    state = AppState.create(fake=True)
    with TestClient(create_app(state)) as c:
        yield c
    state.sessions.shutdown()


def act(client, name, **payload):
    return client.post("/api/session/action", json={"action": name, "payload": payload})


def single_camera(client):
    return client.app.state.ps3eye.stores["single"].current.camera.device


def test_single_calibration_flow(client):
    client.post("/api/session", json={"variant": "single", "kind": "single_calib"})
    session = lambda: client.app.state.ps3eye.sessions.current  # noqa: E731
    wait_for(lambda: session().state == "running")
    assert act(client, "measure", target="station1").status_code == 422  # distance missing
    assert act(client, "measure", target="center", distance_cm=60).status_code == 422  # no such step any more
    assert act(client, "apply").status_code == 422
    for target, cm in (("station1", 60.0), ("station2", 110.0)):
        act(client, "measure", target=target, distance_cm=cm)
        wait_for(lambda: session().measuring is None and target in session().measured, timeout=20)
    res = session().result()
    # fake mode puts the rig exactly on the stations -> focal length of the fake camera
    assert res["focal_px"] == pytest.approx(600.0, rel=0.02) and not res["warning"]
    assert act(client, "apply").status_code == 200
    entry, hints = calibration_store.calibration_for(single_camera(client), LARGE)
    assert entry["K"][0][0] == pytest.approx(600.0, rel=0.02) and hints == []


def test_single_tracking_sends_udp(client):
    calibration_store.apply_intrinsics(single_camera(client), LARGE, K, [0] * 5, None, "rig_distance")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as rx:
        rx.bind(("127.0.0.1", 0))
        rx.settimeout(5.0)
        client.patch("/api/single/settings", json={"udp_port": rx.getsockname()[1]})
        client.post("/api/session", json={"variant": "single", "kind": "track"})
        x, y, z, epoch, _a, _b = struct.unpack("<6d", rx.recvfrom(1024)[0])
    assert 60 < z < 120 and abs(epoch - time.time()) < 5


def test_track_cli_runs_single(capsys):
    from ps3eye.__main__ import main

    calibration_store.apply_intrinsics(SingleSettings().camera.device, LARGE, K, [0] * 5, None, "rig_distance")
    assert main(["track", "single", "--setup", "Test", "--fake", "--seconds", "2.5"]) == 0
    out = capsys.readouterr().out
    assert "tracking single, setup 'Test'" in out and "fps]" in out and "sent" in out


def test_single_tracking_without_calibration(client):
    client.post("/api/session", json={"variant": "single", "kind": "track"})
    status = wait_for(lambda: (s := client.get("/api/session").json())["state"] == "error" and s)
    assert "not calibrated" in status["error"]


def test_single_benchmark(client):
    calibration_store.apply_intrinsics(single_camera(client), LARGE, K, [0] * 5, None, "rig_distance")
    client.post("/api/session", json={"variant": "single", "kind": "benchmark", "params": {"seconds": 0.3}})
    status = wait_for(lambda: (s := client.get("/api/session").json())["state"] == "stopped" and s)
    assert [r["id"] for r in status["results"]] == ["camera", "camera_detection", "full_tracking_single"]


def test_rig_geometry_change_reaches_fake_scene(client):
    client.patch("/api/single/settings", json={"rig": {"leds": [list(p) for p in FREE], "tracked_point": [0, 0, 0]}})
    scene = client.app.state.ps3eye.cameras.fake_single_scene
    assert np.allclose(scene.obj_points, FREE) and not math.isnan(scene.obj_points.sum())
