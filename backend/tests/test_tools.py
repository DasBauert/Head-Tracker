from pathlib import Path
import json
import os
import socket
import struct
import time

import pytest
from fastapi.testclient import TestClient

from ps3eye import paths
from ps3eye.api.app import create_app
from ps3eye.api.state import AppState
from ps3eye.common.log_analysis import LogError, analyze
from ps3eye.common.udp_monitor import UdpMonitor
from ps3eye.sessions.dual_track import LOG_HEADER as DUAL_HEADER
from ps3eye.sessions.single_track import LOG_HEADER as SINGLE_HEADER


def write_log(path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [";".join(header)] + [";".join(str(v) for v in r) for r in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def single_row(i, interval=8.3, n=3, rejected=False):
    values = {"capture_epoch": 1000 + i * 0.0083, "capture_interval_ms": interval, "n_points": n,
              "areas": "|".join(["20"] * n), "rejected": rejected}
    return [values.get(col, "") for col in SINGLE_HEADER]


def test_single_log(tmp_path):
    rows = [single_row(i) for i in range(100)]
    rows[10] = single_row(10, interval=40.0)           # frame gap
    rows[20] = single_row(20, n=2)                     # tracking gap 20-22
    rows[21] = single_row(21, n=0)
    rows[22] = single_row(22, n=1)
    rows[50] = single_row(50, n=5)                     # stray light
    rows[60] = single_row(60, rejected=True)
    rows[99] = single_row(99, n=0)                     # gap until the end
    path = tmp_path / "log.csv"
    write_log(path, SINGLE_HEADER, rows)
    r = analyze(path)
    assert r["variant"] == "single" and r["frames"] == 100
    assert r["median_interval_ms"] == pytest.approx(8.3)
    assert [g["row"] for g in r["frame_gaps"]] == [10]
    assert [(g["start"], g["end"]) for g in r["tracking_gaps"]] == [(20, 22), (99, 99)]
    assert r["longest_tracking_gap"] == 3
    assert r["rejected"] == 1
    assert [e["row"] for e in r["extra_blobs"]] == [50]
    assert r["detection_rate"] == pytest.approx(0.96)
    assert len(r["timeline"]) == 100


def test_dual_log(tmp_path):
    rows = [[1000 + i / 60, 16.7, True, i != 5, *[""] * 4, False, "", *[""] * 6] for i in range(10)]
    path = tmp_path / "log.csv"
    write_log(path, DUAL_HEADER, rows)
    r = analyze(path)
    assert r["variant"] == "dual" and r["missing_a"] == 0 and r["missing_b"] == 1
    assert r["tracking_gaps"][0]["start"] == 5 and r["frame_gaps_total"] == 0


def test_bad_log(tmp_path):
    path = tmp_path / "x.csv"
    path.write_text("a;b\n1;2\n")
    with pytest.raises(LogError):
        analyze(path)
    write_log(path, SINGLE_HEADER, [])
    assert analyze(path)["empty"]


def test_timeline_is_condensed(tmp_path):
    rows = [single_row(i) for i in range(5000)]
    rows[1234] = single_row(1234, interval=99.0)
    path = tmp_path / "log.csv"
    write_log(path, SINGLE_HEADER, rows)
    timeline = analyze(path)["timeline"]
    assert len(timeline) <= 1500 and max(p["interval_ms"] for p in timeline) == 99.0


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_udp_monitor_decodes_packets():
    events = []
    mon = UdpMonitor(events.append)
    port = free_port()
    mon.start("127.0.0.1", port)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as tx:
            tx.sendto(struct.pack("<6d", 1.0, 2.0, 80.0, time.time(), 0, 0), ("127.0.0.1", port))
            tx.sendto(b"garbage", ("127.0.0.1", port))
        end = time.monotonic() + 3
        while mon.status()["count"] < 2 and time.monotonic() < end:
            time.sleep(0.02)
        st = mon.status()
        assert st["running"] and st["count"] == 2 and st["invalid"] == 1
        assert (st["last"]["x"], st["last"]["z"]) == (1.0, 80.0) and st["last"]["latency_ms"] < 1000
        assert st["rate_hz"] == 2
        # second monitor on the same port -> understandable error
        with pytest.raises(OSError, match="already using"):
            UdpMonitor(lambda e: None).start("127.0.0.1", port)
    finally:
        mon.stop()
    assert not mon.status()["running"] and events[-1]["type"] == "udp"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("PS3EYE_DATA_DIR", str(tmp_path))
    state = AppState.create(fake=True)
    with TestClient(create_app(state)) as c:
        yield c


def test_tools_api(client):
    assert client.get("/api/single/log-analysis").status_code == 404
    assert client.get("/api/single/logs").json() == []
    # the old single log file is still found ...
    legacy = paths.variant_dir("single") / paths.LEGACY_LOG_NAME
    write_log(legacy, SINGLE_HEADER, [single_row(i) for i in range(3)])
    assert client.get("/api/single/log-analysis").json()["frames"] == 3
    # ... but a newer per-run log is the default
    newer = paths.new_log_file("single")
    write_log(newer, SINGLE_HEADER, [single_row(i) for i in range(5)])
    os.utime(legacy, (time.time() - 60, time.time() - 60))
    logs = client.get("/api/single/logs").json()
    assert [entry["name"] for entry in logs] == [newer.name, legacy.name] and logs[0]["size_bytes"] > 0
    assert client.get("/api/single/log-analysis").json()["frames"] == 5
    assert client.get("/api/single/log-analysis", params={"path": str(legacy)}).json()["frames"] == 3
    write_log(paths.new_log_file("dual"), ["x"], [[1]])
    assert client.get("/api/dual/log-analysis").status_code == 422

    port = free_port()
    assert client.post("/api/udp-monitor", json={"port": port}).json()["running"]
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as blocker:
        with pytest.raises(OSError):
            blocker.bind(("127.0.0.1", port))
    assert client.post("/api/udp-monitor", json={"port": port}).json()["port"] == port  # restart ok
    assert not client.delete("/api/udp-monitor").json()["running"]


@pytest.mark.parametrize("demo_id", sorted(__import__("ps3eye.demo", fromlist=["DEMOS"]).DEMOS))
def test_demos_render(demo_id):
    from ps3eye.demo import demo_frames

    frames = demo_frames(demo_id, seconds=13, fps=2)  # covers every loop once
    assert all(f.shape[2] == 3 and f.dtype.name == "uint8" for f in frames)


def test_every_demo_has_help_text():
    from ps3eye.demo import DEMOS

    locale = Path(__file__).parents[2] / "desktop/src/renderer/src/i18n/locales/en.json"
    texts = json.loads(locale.read_text(encoding="utf-8"))["help"]
    assert [d for d in DEMOS if not texts.get(d, {}).get("steps")] == []


@pytest.mark.parametrize("demo_id", [
    *(f"dual-calibration-{step}" for step in ("intrinsic_a", "intrinsic_b", "stereo", "world", "review")),
    *(f"single-calibration-{step}" for step in ("station1", "station2", "result")),
])
def test_every_calibration_step_has_its_own_demo(demo_id):
    from ps3eye.demo import DEMOS

    assert demo_id in DEMOS


@pytest.mark.parametrize("demo_id", ["dual-calibration-world", "dual-calibration-stereo"])
def test_long_calibration_demos_render_a_whole_loop(demo_id):
    from ps3eye.demo import demo_frames

    assert len(demo_frames(demo_id, seconds=30, fps=2)) == 60


def test_world_demo_clicks_work_in_the_real_calibration():
    """The demo must not teach edges the world step would reject."""
    from ps3eye.demo import SIZE, WORLD_CLICKS, WorldDemo
    from ps3eye.dual.calibration import axis_from_edge_clicks, base_triangulator
    from ps3eye.hardware import default_fake_calibration

    demo = WorldDemo()
    assert len(demo.clicks) == len(WORLD_CLICKS)
    for _axis, _role, px, _text in demo.clicks:
        assert 0 <= px[0] < SIZE[0] and 0 <= px[1] < SIZE[1]
    tri = base_triangulator(default_fake_calibration())
    for name, expected in (("Y", (0, -1, 0)), ("Z", (0, 0, 1))):
        px = {r: [c[2].tolist() for c in demo.clicks if c[0] == name and c[1] == r] for r in "ab"}
        result = axis_from_edge_clicks(tri, px["a"], px["b"])
        assert result.error is None and result.warnings == []
        assert result.direction == pytest.approx(expected, abs=1e-6)
    assert demo.report["height_difference_cm"] == pytest.approx(0.0, abs=1e-6)


@pytest.mark.parametrize("facing", ["a", "b", "both"])
def test_capture_demo_reaches_the_needed_captures(facing):
    from ps3eye.demo import CaptureDemo

    demo = CaptureDemo(facing)
    assert len(demo.captures) == demo.needed


def test_demo_api(client):
    assert "single-rig" in client.get("/api/demo").json()
    assert client.get("/api/demo/nope").status_code == 404
