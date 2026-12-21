import time

import pytest
from fastapi.testclient import TestClient

from ps3eye.api.app import create_app
from ps3eye.api.state import AppState
from ps3eye.single import calibration_store as single_calibration
from ps3eye.dual import calibration_store

K = [[600.0, 0.0, 320.0], [0.0, 600.0, 240.0], [0.0, 0.0, 1.0]]


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("PS3EYE_DATA_DIR", str(tmp_path))
    st = AppState.create(fake=True)
    yield st
    st.sessions.shutdown()


@pytest.fixture
def client(state):
    with TestClient(create_app(state)) as c:
        yield c


def steps(body):
    return {s["id"]: s for s in body["steps"]}


def test_dual_progress(client, state, synthetic_calib):
    body = client.get("/api/dual/status").json()
    s = steps(body)
    assert s["cameras"]["done"] and not s["calibration"]["done"]
    assert body["next_step"] == "calibration" and not body["ready"] and body["blockers"] == ["calibration"]
    assert s["exclusion-zones"]["optional"] and s["marker-colors"]["confirmable"]

    settings = state.stores["dual"].current
    calibration_store.apply_intrinsic("a", K, [0] * 5, [640, 480], camera=settings.camera_a.device)
    calibration_store.apply_intrinsic("b", K, [0] * 5, [640, 480], camera=settings.camera_b.device)
    calibration_store.apply_stereo(synthetic_calib["R"], synthetic_calib["T"], "cam_a")
    body = client.get("/api/dual/status").json()
    assert body["ready"] and body["next_step"] == "marker-colors"
    assert {p["id"]: p["done"] for p in steps(body)["calibration"]["parts"]} == {
        "intrinsic_a": True, "intrinsic_b": True, "stereo": True, "world": False}

    # change colours -> done; confirm head geometry -> done
    client.patch("/api/dual/settings", json={"hsv_lower": [50, 90, 30]})
    assert client.post("/api/dual/setup/head-geometry/confirm").status_code == 200
    body = client.get("/api/dual/status").json()
    assert steps(body)["marker-colors"]["done"] and steps(body)["head-geometry"]["done"]
    assert body["next_step"] is None
    assert client.post("/api/dual/setup/calibration/confirm").status_code == 422


def test_one_marker_needs_target_point(client, state, synthetic_calib):
    settings = state.stores["dual"].current
    calibration_store.apply_intrinsic("a", K, [0] * 5, [640, 480], camera=settings.camera_a.device)
    calibration_store.apply_intrinsic("b", K, [0] * 5, [640, 480], camera=settings.camera_b.device)
    calibration_store.apply_stereo(synthetic_calib["R"], synthetic_calib["T"], "cam_a")
    client.patch("/api/dual/settings", json={"hsv_lower": [50, 90, 30]})
    assert client.get("/api/dual/status").json()["ready"]

    client.patch("/api/dual/settings", json={"use_two_markers": False})
    body = client.get("/api/dual/status").json()
    assert not body["ready"] and body["blockers"] == ["marker-colors"] and not steps(body)["marker-colors"]["done"]
    client.post("/api/session", json={"variant": "dual", "kind": "track", "replace": True})
    end = time.monotonic() + 10
    while client.get("/api/session").json()["state"] != "error" and time.monotonic() < end:
        time.sleep(0.05)
    session = client.get("/api/session").json()
    assert session["state"] == "error" and "target point" in session["error"]

    # raw marker position is sent: nothing to aim at
    client.patch("/api/dual/settings", json={"estimate_eye_position": False})
    assert client.get("/api/dual/status").json()["ready"]
    client.patch("/api/dual/settings", json={"estimate_eye_position": True, "target_point_cm": [0, 0, 0]})
    body = client.get("/api/dual/status").json()
    assert body["ready"] and steps(body)["marker-colors"]["done"]


def test_dual_camera_not_connected(client, state):
    cam = state.stores["dual"].current.camera_b
    gone = cam.model_copy(update={"device": cam.device.model_copy(update={"id": "7", "name": "PS3 Eye #7"})})
    assert client.patch("/api/dual/settings", json={"camera_b": gone.model_dump()}).status_code == 200
    s = steps(client.get("/api/dual/status").json())["cameras"]
    assert not s["done"] and {p["id"]: p["done"] for p in s["parts"]} == {"camera_a": True, "camera_b": False}


def test_single_progress(client, state):
    body = client.get("/api/single/status").json()
    assert body["next_step"] == "rig" and body["blockers"] == ["calibration"]
    single_calibration.apply_intrinsics(state.stores["single"].current.camera.device, (640, 480), K, [0] * 5, None,
                                        "rig_distance")
    client.patch("/api/single/settings", json={"rig": {"leds": [[-10, 0, 0], [10, 0, 0], [0, 12, 6]],
                                                       "tracked_point": [0, 0, 0]}})
    body = client.get("/api/single/status").json()
    assert body["ready"] and body["next_step"] is None
    assert {p["id"]: p["done"] for p in steps(body)["calibration"]["parts"]} == {"focal": True}
