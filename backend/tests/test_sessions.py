import json
import socket
import struct
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from ps3eye import paths
from ps3eye.api.app import create_app
from ps3eye.api.state import AppState
from ps3eye.dual.triangulate import Triangulator


def wait_for(predicate, timeout=5.0, interval=0.05):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    raise AssertionError("condition not met in time")


@pytest.fixture
def udp_port():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def app_state(tmp_path, monkeypatch, synthetic_calib, udp_port):
    monkeypatch.setenv("PS3EYE_DATA_DIR", str(tmp_path))
    calib = paths.calibration_file("dual")
    calib.parent.mkdir(parents=True, exist_ok=True)
    calib.write_text(json.dumps(synthetic_calib))  # fake scene and tracker use the same calibration
    state = AppState.create(fake=True)
    state.stores["dual"].update({
        "udp_port": udp_port,
        "marker_b_local_offset_cm": (0.0, -6.0, 4.0),
        "exclude_zones_a": {"size": (640, 480), "rects": [(580, 260, 640, 365)]},
    })
    yield state
    state.sessions.shutdown()


@pytest.fixture
def client(app_state):
    with TestClient(create_app(app_state)) as c:
        yield c


def session_state(client):
    s = client.get("/api/session").json()
    return s and s["state"]


def test_no_session_initially(client):
    assert client.get("/api/session").json() is None


def test_preview_runs_and_reports_modes(client):
    r = client.post("/api/session", json={"variant": "dual", "kind": "preview"})
    assert r.status_code == 200
    wait_for(lambda: session_state(client) == "running")
    status = wait_for(lambda: (s := client.get("/api/session").json())["fps"].get("a", 0) > 10 and s)
    assert status["modes"]["a"] == {"width": 640, "height": 480, "fps": 75}
    assert client.get("/api/health").json()["camera_owner"] == "Camera preview"

    client.delete("/api/session")
    assert client.get("/api/session").json() is None
    assert client.get("/api/health").json()["camera_owner"] is None


def test_stream_delivers_jpeg(client):
    client.post("/api/session", json={"variant": "dual", "kind": "preview"})
    wait_for(lambda: session_state(client) == "running")
    for view in ("raw", "mask_a"):
        with client.stream("GET", "/api/stream/b", params={"view": view, "fps": 30}) as r:
            assert r.headers["content-type"].startswith("multipart/x-mixed-replace")
            data = b""
            for chunk in r.iter_bytes():
                data += chunk
                if b"\xff\xd9" in data:  # JPEG end
                    break
        assert b"Content-Type: image/jpeg" in data and b"\xff\xd8" in data


def test_stream_without_session(client):
    assert client.get("/api/stream/a").status_code == 409


def test_busy_and_replace(client):
    client.post("/api/session", json={"variant": "dual", "kind": "preview"})
    r = client.post("/api/session", json={"variant": "dual", "kind": "track"})
    assert r.status_code == 409
    assert r.json()["detail"]["current"]["kind"] == "preview"
    # starting the same session again is not a conflict
    assert client.post("/api/session", json={"variant": "dual", "kind": "preview"}).status_code == 200
    r = client.post("/api/session", json={"variant": "dual", "kind": "track", "replace": True})
    assert r.status_code == 200 and r.json()["kind"] == "track"


def test_unknown_session(client):
    assert client.post("/api/session", json={"variant": "single", "kind": "calibrate"}).status_code == 404


def test_track_sends_udp_and_telemetry(client, udp_port):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as rx:
        rx.bind(("127.0.0.1", udp_port))
        rx.settimeout(5.0)
        with client.websocket_connect("/ws/events") as ws:
            assert ws.receive_json()["type"] == "hello"
            client.post("/api/session", json={"variant": "dual", "kind": "track"})
            packet, _ = rx.recvfrom(1024)
            x, y, z, epoch, _u1, _u2 = struct.unpack("<6d", packet)
            assert abs(epoch - time.time()) < 5 and z != 0
            telemetry = None
            for _ in range(200):
                event = ws.receive_json()
                if event["type"] == "session" and event["session"]:
                    assert event["session"]["state"] != "error", event["session"]["error"]
                if event["type"] == "telemetry" and event["result"]["send"] is not None:
                    telemetry = event
                    break
    assert telemetry["kind"] == "track"
    assert telemetry["result"]["eye_method"] == "two_markers"
    assert telemetry["stats"]["detection_rate"] > 0.9
    assert telemetry["udp"]["port"] == udp_port


def test_track_without_calibration_reports_error(client):
    paths.calibration_file("dual").unlink()
    client.post("/api/session", json={"variant": "dual", "kind": "track"})
    status = wait_for(lambda: (s := client.get("/api/session").json()) and s["state"] == "error" and s)
    assert "not calibrated" in status["error"]
    # the cameras are free again
    assert client.get("/api/health").json()["camera_owner"] is None


def test_camera_mode_change_reopens_cameras(client):
    client.post("/api/session", json={"variant": "dual", "kind": "preview"})
    wait_for(lambda: session_state(client) == "running")
    cam_b = client.get("/api/dual/settings").json()["camera_b"]
    client.patch("/api/dual/settings", json={"camera_b": {**cam_b, "resolution": [320, 240], "fps": 60}})
    status = wait_for(
        lambda: (s := client.get("/api/session").json())["modes"].get("b", {}).get("width") == 320 and s
    )
    assert status["modes"]["b"] == {"width": 320, "height": 240, "fps": 60}
    assert status["modes"]["a"]["width"] == 640  # A untouched


def test_log_positions_writes_one_csv_per_run(client, app_state):
    app_state.stores["dual"].update({"log_positions": True})
    for _run in range(2):
        client.post("/api/session", json={"variant": "dual", "kind": "track"})
        wait_for(lambda: session_state(client) == "running")
        time.sleep(0.5)
        client.delete("/api/session")
    logs = paths.log_files("dual")
    assert len(logs) == 2  # the second run did not overwrite the first
    for log in logs:
        lines = log.read_text().splitlines()
        assert lines[0].startswith("capture_epoch;capture_interval_ms;found_a")
        assert len(lines) > 5


def test_position_log_flushes_and_prunes(monkeypatch):
    from ps3eye.sessions import position_log

    monkeypatch.setattr(position_log, "KEEP_RUNS", 3)
    logs = []
    for _ in range(4):
        log = position_log.PositionLog("single", ["a", "b"])
        logs.append(log)
        log.write([1, 2])
        log.close()
        time.sleep(0.02)
    names = [p.name for p in paths.log_files("single")]
    assert len(names) == 3 and logs[0].path.name not in names  # the oldest one is gone
    # rows reach the disk without close() after at most FLUSH_INTERVAL_S
    monkeypatch.setattr(position_log, "FLUSH_INTERVAL_S", 0.0)
    log = position_log.PositionLog("single", ["a", "b"])
    log.write([3, 4])
    assert log.path.read_text().splitlines() == ["a;b", "3;4"]
    log.close()


def test_geometry_endpoint(client):
    g = client.get("/api/dual/geometry").json()
    assert g["baseline_cm"] == pytest.approx(150.0)
    assert g["camera_b"]["position"][0] - g["camera_a"]["position"][0] == pytest.approx(150.0)


def test_headless_track_cli(tmp_path, monkeypatch, capsys, synthetic_calib):
    from ps3eye.__main__ import main

    monkeypatch.setenv("PS3EYE_DATA_DIR", str(tmp_path))
    paths.calibration_file("dual").parent.mkdir(parents=True, exist_ok=True)
    paths.calibration_file("dual").write_text(json.dumps(synthetic_calib))
    assert main(["track", "dual", "--fake", "--seconds", "2.5"]) == 0
    out = capsys.readouterr().out
    assert "fps]" in out and "sent" in out


def test_headless_track_cli_without_calibration(tmp_path, monkeypatch, capsys):
    from ps3eye.__main__ import main

    monkeypatch.setenv("PS3EYE_DATA_DIR", str(tmp_path))
    assert main(["track", "dual", "--fake", "--seconds", "3"]) == 1
    assert "not calibrated" in capsys.readouterr().err


@pytest.fixture
def two_dual_setups(synthetic_calib):
    """'Test' stays active and has no calibration, 'Lab' can track."""
    from ps3eye import setups

    lab = setups.create("dual", "Lab")
    (paths.setups_dir("dual") / lab / "calibration.json").write_text(json.dumps(synthetic_calib))
    return lab


def type_answers(monkeypatch, *answers):
    replies = iter(answers)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(replies))


def test_track_cli_runs_the_chosen_setup_and_keeps_the_active_one(two_dual_setups, capsys):
    from ps3eye import setups
    from ps3eye.__main__ import main

    active = setups.active_id("dual")
    assert main(["track", "dual", "--setup", "lab", "--fake", "--seconds", "2.5"]) == 0
    out = capsys.readouterr().out
    assert "setup 'Lab'" in out and "fps]" in out
    paths._selected_setups.clear()
    assert setups.active_id("dual") == active != two_dual_setups


def test_track_cli_menu_asks_again_after_a_wrong_answer(two_dual_setups, monkeypatch, capsys):
    from ps3eye.__main__ import main

    type_answers(monkeypatch, "99", "Lab")
    assert main(["track", "dual", "--fake", "--seconds", "1.5"]) == 0
    out = capsys.readouterr().out
    assert "Which setup" not in out  # shown by input()
    assert "1) dual   Lab" in out and "enter a number" in out and "setup 'Lab'" in out


def test_track_cli_menu_enter_takes_the_active_setup(two_dual_setups, monkeypatch, capsys):
    from ps3eye.__main__ import main

    type_answers(monkeypatch, "")
    assert main(["track", "dual", "--fake", "--seconds", "3"]) == 1  # 'Test' has no calibration
    captured = capsys.readouterr()
    assert "not calibrated" in captured.err and "(not calibrated, active in the app)" in captured.out


def test_track_cli_without_variant_offers_both(two_dual_setups, monkeypatch, capsys):
    from ps3eye.__main__ import main

    def stop(_prompt=""):
        raise EOFError

    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    monkeypatch.setattr("builtins.input", stop)
    assert main(["track", "--fake"]) == 1
    out = capsys.readouterr().out
    assert "single Test" in out and "dual   Lab" in out


def test_track_cli_unknown_setup_lists_the_setups(two_dual_setups, capsys):
    from ps3eye.__main__ import main

    assert main(["track", "dual", "--setup", "nope", "--fake"]) == 1
    err = capsys.readouterr().err
    assert "unknown setup 'nope'" in err and "Lab" in err


def test_track_cli_same_name_in_both_variants_needs_the_variant(capsys):
    from ps3eye.__main__ import main

    assert main(["track", "--setup", "Test", "--fake"]) == 1
    assert "both variants" in capsys.readouterr().err


def test_track_cli_without_terminal_or_variant_does_not_guess(monkeypatch, capsys):
    from ps3eye.__main__ import main

    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    assert main(["track", "--fake"]) == 1
    assert "--setup" in capsys.readouterr().err


def test_setups_cli_lists_both_variants(two_dual_setups, capsys):
    from ps3eye.__main__ import main

    assert main(["setups", "--fake"]) == 0
    out = capsys.readouterr().out
    assert "3 setup(s)" in out and "dual   Lab\n" in out and "single Test  (not calibrated, active in the app)" in out


def test_swap_cameras(client, app_state):
    client.put("/api/dual/screens", json={"points": [{"id": "p", "position_cm": [1, 2, 3]}]})
    point = lambda: client.get("/api/dual/screens").json()["layout"]["points"][0]["position_cm"]  # noqa: E731
    before = client.get("/api/dual/settings").json()
    calib_before = client.get("/api/dual/calibration").json()
    after = client.post("/api/dual/swap-cameras").json()
    assert after["camera_a"] == before["camera_b"] and after["camera_b"] == before["camera_a"]
    assert after["exclude_zones_a"] == before["exclude_zones_b"]
    assert after["exclude_zones_b"] == before["exclude_zones_a"]
    calib_after = client.get("/api/dual/calibration").json()
    assert calib_after["camA"] == calib_before["camB"]
    # the same physical point: in the swapped calibration its camera-A frame is the old camera B's
    old_tri = Triangulator(calib_before, before["origin_mode"])
    new_tri = Triangulator(calib_after, before["origin_mode"])
    R, T = np.array(calib_before["R"]), np.array(calib_before["T"]).reshape(3, 1)
    assert new_tri.world_to_raw(point()).flatten() == pytest.approx(
        (R @ old_tri.world_to_raw([1, 2, 3]) + T).flatten(), abs=0.01)
    # swapping twice = original
    client.post("/api/dual/swap-cameras")
    assert client.get("/api/dual/settings").json() == before
    assert point() == pytest.approx([1, 2, 3], abs=0.02)  # swapping twice = original
    assert client.get("/api/dual/calibration").json()["camA"] == calib_before["camA"]


def test_swap_while_tracking_reopens_session(client, app_state):
    """Swap during tracking: devices change -> the session reopens the cameras
    and loads the swapped calibration."""
    client.post("/api/session", json={"variant": "dual", "kind": "track"})
    wait_for(lambda: session_state(client) == "running")
    old_tracker = app_state.sessions.current.tracker
    client.post("/api/dual/swap-cameras")
    wait_for(lambda: app_state.sessions.current.tracker is not old_tracker)
    wait_for(lambda: session_state(client) == "running")
    swapped = json.loads(paths.calibration_file("dual").read_text())
    assert app_state.sessions.current.tracker.calib["R"] == swapped["R"]


def test_sample_hsv_endpoint(client):
    assert client.post("/api/dual/sample-hsv", json={"role": "a", "x": 10, "y": 10}).status_code == 409
    client.post("/api/session", json={"variant": "dual", "kind": "preview"})
    wait_for(lambda: session_state(client) == "running")
    wait_for(lambda: client.post("/api/dual/sample-hsv", json={"role": "a", "x": 10, "y": 10}).status_code == 200)
    # green distractor of fake camera A (right, centre)
    r = client.post("/api/dual/sample-hsv", json={"role": "a", "x": 615, "y": 310}).json()
    assert 50 <= r["hsv"][0] <= 70
    assert r["lower"][0] == r["hsv"][0] - 8 and r["upper"][0] == r["hsv"][0] + 8
    assert client.post("/api/dual/sample-hsv", json={"role": "a", "x": 5000, "y": 1}).status_code == 422
    assert client.post("/api/dual/sample-hsv", json={"role": "c", "x": 1, "y": 1}).status_code == 422


def test_preview_reports_detections_and_masks_view(client):
    with client.websocket_connect("/ws/events") as ws:
        ws.receive_json()
        client.post("/api/session", json={"variant": "dual", "kind": "preview"})
        detections = None
        for _ in range(300):
            event = ws.receive_json()
            if event["type"] == "telemetry" and event.get("detections"):
                detections = event["detections"]
                break
    assert detections["a"]["a"] is not None and detections["b"]["b"] is not None
    with client.stream("GET", "/api/stream/a", params={"view": "masks"}) as r:
        data = b""
        for chunk in r.iter_bytes():
            data += chunk
            if b"\xff\xd9" in data:
                break
    assert b"image/jpeg" in data


def test_replaced_session_does_not_report_stopped(client):
    """When replacing, the UI must never see "old session stopped" (= cameras
    free) - otherwise it e.g. starts a preview that replaces the new session."""
    client.post("/api/session", json={"variant": "dual", "kind": "preview"})
    wait_for(lambda: session_state(client) == "running")
    with client.websocket_connect("/ws/events") as ws:
        ws.receive_json()
        client.post("/api/session", json={"variant": "dual", "kind": "track", "replace": True})
        seen = []
        for _ in range(200):
            e = ws.receive_json()
            if e["type"] == "session":
                seen.append((e["session"]["kind"], e["session"]["state"]) if e["session"] else None)
                if seen[-1] == ("track", "running"):
                    break
    assert ("preview", "stopped") not in seen and None not in seen
    assert seen[-1] == ("track", "running")


def test_benchmark_runs_all_stages(client):
    client.post("/api/session", json={"variant": "dual", "kind": "benchmark", "params": {"seconds": 0.4}})
    status = wait_for(lambda: (s := client.get("/api/session").json())["state"] == "stopped" and s, timeout=15)
    results = {r["id"]: r for r in status["results"]}
    assert list(results) == ["camera_a", "camera_b", "both", "both_detection", "full_tracking"]
    for r in results.values():
        assert 40 < r["fps"] < 100  # fake cameras: 75 fps requested
        assert r["frame_ms_p95"] >= r["frame_ms"] * 0.5
    assert results["camera_a"]["work_ms"] is None
    assert results["both_detection"]["work_ms"] > 0 and results["full_tracking"]["work_ms"] > 0
    assert results["camera_a"]["pair_offset_ms"] is None
    assert 0 <= results["both"]["pair_offset_ms"] < 2  # fake cameras capture at the same moments
    assert client.get("/api/health").json()["camera_owner"] is None  # cameras free again
