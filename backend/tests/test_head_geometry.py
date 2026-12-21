import json
import math
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from ps3eye import paths
from ps3eye.api.app import create_app
from ps3eye.api.state import AppState
from ps3eye.dual.head_geometry import look_at_camera_rotation, to_head_local
from ps3eye.sessions import head_geometry as head_module


def test_look_at_camera_gives_head_axes():
    # head at z=200 looks at the camera at the origin: forward = -Z, up = +Y, right = cross(up, forward)
    r = look_at_camera_rotation((0.0, 0.0, 200.0), (0.0, 0.0, 0.0))
    assert r[:, 2] == pytest.approx([0, 0, -1])  # forward
    assert r[:, 1] == pytest.approx([0, 1, 0])  # up
    assert r[:, 0] == pytest.approx([-1, 0, 0])  # right (from the person's point of view)
    assert look_at_camera_rotation((0, 0, 0), (0, 100, 0)) is None  # camera exactly above


def test_offsets_round_trip():
    """A known head offset, rotated into the world and back, is preserved."""
    yaw = math.radians(25)
    head = np.array([50.0, 160.0, 220.0])
    cam = head + 220 * np.array([math.sin(yaw), 0.0, -math.cos(yaw)])
    r = look_at_camera_rotation(head, cam)
    local = np.array([-0.5, -5.0, 8.0])
    assert to_head_local(r, r @ local) == pytest.approx(local.tolist())


def wait_for(predicate, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = predicate()
        if v:
            return v
        time.sleep(0.05)
    raise AssertionError("condition not met in time")


@pytest.fixture
def client(tmp_path, monkeypatch, synthetic_calib):
    monkeypatch.setenv("PS3EYE_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(head_module, "CAPTURE_INTERVAL_S", 0.1)
    paths.calibration_file("dual").parent.mkdir(parents=True, exist_ok=True)
    paths.calibration_file("dual").write_text(json.dumps(synthetic_calib))
    state = AppState.create(fake=True)
    state.stores["dual"].update({
        "exclude_zones_a": {"size": (640, 480), "rects": [(580, 260, 640, 365)]},
        "marker_b_local_offset_cm": (0.0, -6.0, 4.0),
    })
    with TestClient(create_app(state)) as c:
        yield c
    state.sessions.shutdown()


def act(client, name, **payload):
    return client.post("/api/session/action", json={"action": name, "payload": payload})


def test_head_geometry_flow(client):
    client.post("/api/session", json={"variant": "dual", "kind": "head_geometry", "params": {"count": 3}})
    session = lambda: client.app.state.ps3eye.sessions.current  # noqa: E731
    wait_for(lambda: len(session().captures) == 3)
    assert act(client, "apply", marker_b=False).status_code == 422  # no eye clicked yet

    # still images for clicking
    r = client.get("/api/session/snapshot/0_a")
    assert r.headers["content-type"] == "image/jpeg" and r.content[:2] == b"\xff\xd8"
    assert client.get("/api/session/snapshot/7_a").status_code == 404

    # eye: click a point 20 cm "in front of" marker A (projection into both images)
    tri = session().tri
    for i, cap in enumerate(session().captures):
        eye_world = cap["marker_a"] + cap["r_head"] @ np.array([0.0, -10.0, 20.0])
        pa, pb = tri.project_to_cameras(tuple(eye_world))
        act(client, "eye_click", capture=i, role="a", x=pa[0], y=pa[1])
        res = act(client, "eye_click", capture=i, role="b", x=pb[0], y=pb[1]).json()
        assert res["eye_offset"] == pytest.approx([0.0, -10.0, 20.0], abs=0.2)

    tel = session().telemetry()
    assert tel["phase"] == "clicking" and tel["eye_offset"] == pytest.approx([0.0, -10.0, 20.0], abs=0.2)
    assert tel["marker_b_offset"] is not None

    assert act(client, "apply").json() == {"applied": ["marker_b_local_offset_cm", "marker_to_eye_offset_cm"]}
    settings = client.get("/api/dual/settings").json()
    assert settings["marker_to_eye_offset_cm"] == pytest.approx([0.0, -10.0, 20.0], abs=0.2)

    old_ids = {c["id"] for c in session().captures}
    act(client, "restart")
    assert session().captures == [] or len(session().captures) < 3
    # measure again: new captures get new ids -> new still image URLs, no cached old images
    wait_for(lambda: len(session().captures) >= 1)
    assert not old_ids & {c["id"] for c in session().captures}


def test_head_geometry_bad_clicks(client):
    client.post("/api/session", json={"variant": "dual", "kind": "head_geometry"})
    session = lambda: client.app.state.ps3eye.sessions.current  # noqa: E731
    wait_for(lambda: len(session().captures) >= 1)
    assert act(client, "eye_click", capture=99, role="a", x=1, y=1).status_code == 422
    act(client, "eye_click", capture=0, role="a", x=40, y=240)
    r = act(client, "eye_click", capture=0, role="b", x=600, y=240)  # the rays intersect behind the cameras
    assert r.status_code == 422 and "front of both cameras" in r.json()["detail"]
    assert act(client, "skip", capture=0).status_code == 200


def test_head_geometry_one_marker(client):
    assert client.patch("/api/dual/settings", json={"use_two_markers": False}).status_code == 200
    client.post("/api/session", json={"variant": "dual", "kind": "head_geometry", "params": {"count": 2}})
    session = lambda: client.app.state.ps3eye.sessions.current  # noqa: E731
    wait_for(lambda: len(session().captures) == 2)
    tel = session().telemetry()
    assert tel["marker_b_offset"] is None and all(c["offset_b"] is None for c in tel["captures"])
    assert act(client, "apply").status_code == 422  # nothing measured yet

    tri = session().tri
    for i, cap in enumerate(session().captures):
        pa, pb = tri.project_to_cameras(tuple(cap["marker_a"] + cap["r_head"] @ np.array([0.0, -10.0, 20.0])))
        act(client, "eye_click", capture=i, role="a", x=pa[0], y=pa[1])
        act(client, "eye_click", capture=i, role="b", x=pb[0], y=pb[1])
    assert act(client, "apply").json() == {"applied": ["marker_to_eye_offset_cm"]}
