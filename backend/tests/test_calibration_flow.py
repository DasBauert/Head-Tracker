"""Calibration wizard via the API, with fake cameras (rendered checkerboard)."""

import json
import time
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient

from ps3eye import paths
from ps3eye.api.app import create_app
from ps3eye.api.state import AppState
from ps3eye.common.camera import FakeDualScene
from ps3eye.sessions import calibrate as calibrate_module


def wait_for(predicate, timeout=10.0, interval=0.05):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    raise AssertionError("condition not met in time")


@pytest.fixture
def client(tmp_path, monkeypatch, synthetic_calib):
    monkeypatch.setenv("PS3EYE_DATA_DIR", str(tmp_path))
    # tests should not run for minutes: the fake board holds still for a shorter time
    monkeypatch.setattr(calibrate_module, "CAPTURE_INTERVAL_S", 0.15)
    monkeypatch.setattr(calibrate_module, "STILL_S", 0.05)
    monkeypatch.setattr(calibrate_module, "NEW_POSE_PX", 6.0)
    monkeypatch.setattr(FakeDualScene, "BOARD_MOVE_S", 0.06)
    monkeypatch.setattr(FakeDualScene, "BOARD_HOLD_S", 0.16)
    # The fake scene renders via this calibration (read when created) -
    # afterwards the file is removed, calibration starts "from scratch"
    paths.calibration_file("dual").parent.mkdir(parents=True, exist_ok=True)
    paths.calibration_file("dual").write_text(json.dumps(synthetic_calib))
    state = AppState.create(fake=True)
    paths.calibration_file("dual").unlink()
    state.stores["dual"].update({"calib_min_single_samples": 5, "calib_min_stereo_samples": 5})
    with TestClient(create_app(state)) as c:
        yield c
    state.sessions.shutdown()


def action(client, name, **payload):
    return client.post("/api/session/action", json={"action": name, "payload": payload})


def collect(client, step, n=6):
    r = client.post("/api/session", json={"variant": "dual", "kind": "calibrate", "params": {"step": step},
                                          "replace": True})
    assert r.status_code == 200, r.text
    wait_for(lambda: client.get("/api/session").json()["state"] == "running")
    # too few captures first -> understandable error
    early = action(client, "compute")
    assert early.status_code == 422 and "captures needed" in early.json()["detail"]
    assert action(client, "apply").status_code == 422  # nothing to apply without a result
    with client.websocket_connect("/ws/events") as ws:
        ws.receive_json()
        while True:
            e = ws.receive_json()
            if e["type"] == "telemetry" and e.get("samples", 0) >= n:
                return e


def test_changing_the_board_discards_captures_and_uses_the_new_board(client):
    tel = collect(client, "intrinsic_a", n=2)
    assert tel["board"] == {"size": [7, 4], "square_cm": 5.0}
    session = client.app.state.ps3eye.sessions.current
    assert client.patch("/api/dual/settings", json={"checkerboard_size": [6, 5]}).status_code == 200
    with client.websocket_connect("/ws/events") as ws:
        ws.receive_json()
        while True:
            e = ws.receive_json()
            if e["type"] == "telemetry" and e["board"]["size"] == [6, 5] and e["samples"] >= 5:
                break
    assert all(sample["a"].size == 2 * 6 * 5 for sample in list(session.samples))
    res = action(client, "compute").json()
    assert res["rms"] < 2 and res["samples"] >= 5


def test_changing_only_the_square_size_discards_captures_too(client):
    collect(client, "intrinsic_a", n=2)
    session = client.app.state.ps3eye.sessions.current
    session.action("set_auto", {"enabled": False})
    assert client.patch("/api/dual/settings", json={"checkerboard_square_cm": 3.0}).status_code == 200
    assert session.samples == [] and session.result is None


def test_the_other_board_does_not_touch_the_captures(client):
    collect(client, "intrinsic_a", n=2)
    session = client.app.state.ps3eye.sessions.current
    session.action("set_auto", {"enabled": False})
    before = len(session.samples)
    assert client.patch("/api/dual/settings", json={"extrinsic_checkerboard_size": [5, 3]}).status_code == 200
    assert len(session.samples) >= before > 0


def test_a_search_for_the_old_board_does_not_become_a_capture(client):
    collect(client, "intrinsic_a", n=1)
    session = client.app.state.ps3eye.sessions.current
    session.action("set_auto", {"enabled": False})
    before = len(session.samples)
    session.action("capture", {})
    old_corners = session.samples[0]
    session._maybe_capture(old_corners, (2, 2))  # searched with another size than the current board
    assert len(session.samples) == before
    action(client, "clear")


def test_full_calibration_wizard(client):
    st = client.get("/api/dual/calibration/status").json()
    assert not any(st[k] for k in ("intrinsic_a", "intrinsic_b", "stereo", "world"))

    # 1+2: intrinsics per camera
    for step in ("intrinsic_a", "intrinsic_b"):
        tel = collect(client, step)
        role = step[-1]
        assert tel["roles"] == [role] and tel["board"]["size"] == [7, 4]
        assert len(tel["outlines"][role]) >= 6 and 0 < tel["coverage"][role] <= 1
        res = action(client, "compute").json()
        assert res["rms"] < 2 and res["image_size"] == [640, 480] and res["quality"] in ("good", "ok", "poor")
        time.sleep(0.5)  # automatic capture is paused - the result stays
        assert client.app.state.ps3eye.sessions.current.result is not None
        assert action(client, "apply").json() == {"applied": step}
    st = client.get("/api/dual/calibration/status").json()
    assert st["intrinsic_a"] and st["intrinsic_b"] and not st["stereo"]

    # 3: stereo with the large board, both cameras
    tel = collect(client, "stereo")
    assert tel["roles"] == ["a", "b"] and tel["board"]["size"] == [4, 3]
    res = action(client, "compute").json()
    assert res["baseline_cm"] > 0
    action(client, "apply")
    st = client.get("/api/dual/calibration/status").json()
    assert st["stereo"] and st["report"] is not None and st["has_backup"]

    # 4: world origin (here: camera-A axes, origin 1 m in front of camera A)
    client.post("/api/session", json={"variant": "dual", "kind": "preview", "replace": True})
    preview = client.post("/api/dual/world/preview", json={
        "pair": "XY", "axes": {}, "origin": {"mode": "manual", "xyz": [0, 0, 100]},
    }).json()
    assert np.allclose(preview["R"], np.eye(3))
    assert preview["report"]["camera_a"] == pytest.approx([0, 0, -100])
    st = client.post("/api/dual/world/apply", json={"world": {"R": preview["R"], "t": preview["t"]}}).json()
    assert st["world"] is True and st["report"]["origin"] == "other"
    # camera B as origin, nothing else needed
    preview = client.post("/api/dual/world/preview", json={"camera": "b"}).json()
    assert preview["report"]["origin"] == "cam_b" and preview["report"]["camera_b"] == pytest.approx([0, 0, 0], abs=1e-9)
    st = client.post("/api/dual/world/apply", json={"world": {"R": preview["R"], "t": preview["t"]}}).json()
    assert st["report"]["origin"] == "cam_b"
    # afterwards tracking works with the fresh calibration
    client.post("/api/session", json={"variant": "dual", "kind": "track", "replace": True})
    wait_for(lambda: client.get("/api/session").json()["state"] == "running")


def test_world_endpoints_need_stereo(client):
    r = client.post("/api/dual/world/preview", json={"pair": "XY", "axes": {}, "origin": {"mode": "camera"}})
    assert r.status_code == 409


def test_unknown_step_rejected(client):
    r = client.post("/api/session", json={"variant": "dual", "kind": "calibrate", "params": {"step": "nope"}})
    assert r.status_code == 422


def test_restore_backup(client, synthetic_calib):
    from ps3eye.dual import calibration_store

    calibration_store.apply_intrinsic("a", synthetic_calib["camA"]["K"], [0] * 5, [640, 480])
    calibration_store.apply_intrinsic("b", synthetic_calib["camB"]["K"], [0] * 5, [640, 480])
    assert client.post("/api/dual/calibration/restore").json()["intrinsic_b"] is False
    assert client.post("/api/dual/calibration/restore").status_code == 409  # backup used up


def test_measure_point(client, synthetic_calib):
    from ps3eye.dual.triangulate import Triangulator

    paths.calibration_file("dual").write_text(json.dumps(synthetic_calib))
    client.app.state.ps3eye.stores["dual"].update({"origin_mode": "midpoint"})
    tri = Triangulator(synthetic_calib, origin_mode="midpoint")
    pa, pb = tri.project_to_cameras((10.0, 20.0, 250.0))
    r = client.post("/api/dual/measure", json={"pt_a": pa, "pt_b": pb}).json()
    assert r["position"] == pytest.approx([10.0, 20.0, 250.0], abs=1e-3) and r["error"] is None
    bad = client.post("/api/dual/measure", json={"pt_a": [40, 240], "pt_b": [600, 240]}).json()
    assert bad["position"] is None and "behind a camera" in bad["error"]


def stopped_session(client, step="intrinsic_a"):
    """A calibration session without its frame loop - driven by hand."""
    client.post("/api/session", json={"variant": "dual", "kind": "calibrate", "params": {"step": step},
                                      "replace": True})
    wait_for(lambda: client.get("/api/session").json()["state"] == "running")
    session = client.app.state.ps3eye.sessions.current
    session.stop()
    session.action("clear", {})
    return session


def test_auto_capture_waits_for_a_still_board_in_a_new_pose(client, monkeypatch):
    monkeypatch.setattr(calibrate_module, "STILL_S", 0.4)
    monkeypatch.setattr(calibrate_module, "NEW_POSE_PX", 20.0)
    monkeypatch.setattr(calibrate_module, "CAPTURE_INTERVAL_S", 1.0)
    clock = [100.0]
    monkeypatch.setattr(calibrate_module, "time", SimpleNamespace(perf_counter=lambda: clock[0]))
    session = stopped_session(client)
    session.auto = True
    size = session.board[0]
    grid = np.mgrid[0:size[0], 0:size[1]].T.reshape(-1, 1, 2).astype(np.float32) * 30 + 100

    def seen(t, dx=0.0, jitter=0.0):
        clock[0] = 100.0 + t
        session._maybe_capture({"a": grid + np.float32(dx + jitter)}, size)
        return session.auto_state, len(session.samples)

    assert seen(0.0) == ("moving", 0)
    assert seen(0.2, jitter=0.5) == ("moving", 0)      # still, but not long enough
    assert seen(0.5, jitter=-0.5) == ("ready", 1)      # held still 0.5 s: captured
    assert seen(2.0, jitter=0.5) == ("same_pose", 1)   # still, but this pose is captured already
    assert seen(2.1, dx=50.0) == ("moving", 1)         # moved on
    assert seen(2.6, dx=50.0) == ("ready", 2)
    # setting off: a pose captured already counts as new
    session.settings = session.settings.model_copy(update={"calib_require_new_pose": False})
    assert seen(3.7, dx=50.0) == ("ready", 3)
    session.settings = session.settings.model_copy(update={"calib_require_new_pose": True})
    assert seen(4.8, dx=50.0) == ("same_pose", 3)
    session.action("undo", {})
    session._maybe_capture({"a": None}, size)
    assert session.auto_state is None
    session._capture_requested = True                  # "capture" does not wait
    assert seen(2.7, dx=120.0) == ("moving", 3)
    assert session.telemetry()["sample_ids"] == session.sample_ids == [1, 2, 4]  # ids are not reused


def test_remove_a_bad_capture_and_compute_again(client):
    collect(client, "intrinsic_a", n=6)
    session = client.app.state.ps3eye.sessions.current
    session.action("set_auto", {"enabled": False})
    with session._lock:  # spoil one capture: some corners off by 15 px
        bad = session.samples[2]["a"].copy()
        bad[:6] += 15.0
        session.samples[2] = {"a": bad}
        bad_id = session.sample_ids[2]
    res = action(client, "compute").json()
    assert [v["id"] for v in res["per_view"]] == session.sample_ids[:res["samples"]]
    assert max(res["per_view"], key=lambda v: v["error"])["id"] == bad_id
    again = action(client, "remove", ids=[bad_id]).json()
    assert again["samples"] == res["samples"] - 1 and again["rms"] < res["rms"] / 2
    assert bad_id not in session.sample_ids and bad_id not in [v["id"] for v in again["per_view"]]
    # below the minimum the captures are removed, without a new result
    assert action(client, "remove", ids=session.sample_ids[:3]).json() == {}
    assert session.result is None and len(session.samples) == again["samples"] - 3
