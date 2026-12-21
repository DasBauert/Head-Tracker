import json
import time

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from ps3eye import paths
from ps3eye.api.app import create_app
from ps3eye.api.state import AppState
from ps3eye.dual import dataset
from ps3eye.dual.dataset import LABEL_HEADER, SaveGate, migrate_labels_header, remove_marker


# --- save logic ---

def test_save_gate_discards_series_edges():
    gate = SaveGate(interval_s=0.0, edge=2)
    saved = []
    for i in range(6):  # series 0..5
        saved += gate.push(i, i)
    # the first 2 (0,1) never, then confirmed with a delay of 2: 2, 3 saved, 4, 5 still open
    assert saved == [2, 3] and gate.pending == 2
    assert gate.push(None, 7) == [] and gate.pending == 0  # series breaks off -> 4, 5 discarded


def test_save_gate_interval():
    gate = SaveGate(interval_s=0.2, edge=0)
    assert gate.push("a", 0.0) == ["a"]  # edge=0: saved without delay
    assert gate.push("b", 0.1) == []  # too early
    assert gate.push("c", 0.25) == ["c"]


def test_remove_marker_removes_green():
    img = np.full((240, 320, 3), 90, np.uint8)
    cv2.circle(img, (160, 120), 10, (0, 255, 0), -1)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, np.array([51, 94, 31]), np.array([116, 255, 255]))
    K = np.array([[600.0, 0, 160], [0, 600.0, 120], [0, 0, 1]])
    out = remove_marker(img, mask, (160, 120, 314), 200.0, K, 51, 116, 10.0)
    out_hsv = cv2.cvtColor(out, cv2.COLOR_BGR2HSV)
    assert cv2.inRange(out_hsv, np.array([51, 94, 31]), np.array([116, 255, 255])).sum() == 0
    assert abs(int(out[120, 160].mean()) - 90) < 15  # surrounding colour instead of green


def test_migrate_header(tmp_path):
    p = tmp_path / "labels.csv"
    p.write_text(",".join(LABEL_HEADER[:9]) + "\ncamA,x.png,1,2,3,4,5,6,7\n")
    migrate_labels_header(p)
    lines = p.read_text().splitlines()
    assert lines[0] == ",".join(LABEL_HEADER) and lines[1].endswith(",,,")


# --- collecting + reviewing via the API ---

def wait_for(predicate, timeout=15.0):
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


def test_preview_saves_nothing(client):
    client.post("/api/session", json={"variant": "dual", "kind": "collect_dataset", "params": {"preview": True}})
    session = lambda: client.app.state.ps3eye.sessions.current  # noqa: E731
    wait_for(lambda: session().last.get("eye_px"))
    time.sleep(1.5)
    assert session().saved == 0 and not dataset.labels_file().exists()


def test_collect_and_inspect(client):
    client.post("/api/session", json={"variant": "dual", "kind": "collect_dataset"})
    session = lambda: client.app.state.ps3eye.sessions.current  # noqa: E731
    wait_for(lambda: session().saved >= 4)  # after 5 discarded edge examples + buffer of 5
    client.delete("/api/session")

    st = client.get("/api/dual/dataset/stats").json()
    assert st["total"] >= 4 and st["per_cam"]["camA"] == st["per_cam"]["camB"]
    items = client.get("/api/dual/dataset/items", params={"limit": 200}).json()
    first = items["items"][0]
    assert set(LABEL_HEADER) <= set(first) and first["yaw_deg"] != ""
    for kind in ("images", "raw"):
        r = client.get(f"/api/dual/dataset/image/{kind}/{first['cam']}/{first['filename']}")
        assert r.status_code == 200 and r.content[:4] == b"\x89PNG"
    # path escape is rejected
    assert client.get("/api/dual/dataset/image/raw/camA/..%5Csettings.json").status_code in (404, 422)
    # random order is stable per seed
    a = client.get("/api/dual/dataset/items", params={"limit": 200, "seed": 1}).json()["items"]
    b = client.get("/api/dual/dataset/items", params={"limit": 200, "seed": 1}).json()["items"]
    assert a == b
    # delete an example
    assert client.delete(f"/api/dual/dataset/items/{first['cam']}/{first['filename']}").status_code == 204
    assert client.get("/api/dual/dataset/stats").json()["total"] == st["total"] - 1
    assert not dataset.image_path("raw", first["cam"], first["filename"]).exists()
