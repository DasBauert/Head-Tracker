import json

import pytest
from fastapi.testclient import TestClient

from ps3eye import paths
from ps3eye.api.app import create_app
from ps3eye.api.state import AppState
from ps3eye.common.camera import CameraSpec
from ps3eye.common.settings_base import CameraConfig, CameraRef


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("PS3EYE_DATA_DIR", str(tmp_path))
    return AppState.create(fake=True)


@pytest.fixture
def client(state):
    return TestClient(create_app(state))


def test_health(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["fake_cameras"] is True
    assert body["camera_owner"] is None


def test_cors_allows_vite_dev_server(client):
    r = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"
    r = client.get("/api/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers


# --- cameras ---

def test_list_cameras(client):
    body = client.get("/api/cameras").json()
    assert [c["id"] for c in body["cameras"]] == ["0", "1"]
    assert body["cameras"][0]["backend"] == "pseyepy"
    assert body["cameras"][0]["in_use"] is False
    assert body["backends"][0]["available"] is True


def test_list_cameras_marks_used_device(client, state):
    spec = CameraSpec("a", CameraConfig(device=CameraRef(backend="pseyepy", id="1")))
    with state.cameras.acquire("tracker", [spec]):
        body = client.get("/api/cameras").json()
        assert client.get("/api/health").json()["camera_owner"] == "tracker"
    assert [c["in_use"] for c in body["cameras"]] == [False, True]


def test_camera_modes(client):
    body = client.get("/api/cameras/modes", params={"backend": "pseyepy", "id": "0"}).json()
    assert body["auto"] == {"width": 640, "height": 480, "fps": [15, 30, 40, 50, 60, 75]}
    assert [(m["width"], m["height"]) for m in body["modes"]] == [(320, 240), (640, 480)]
    controls = body["controls"]
    assert controls["exposure"] == {"min": 0, "max": 255, "step": 1, "default": 50, "can_auto": True, "can_manual": True}
    assert controls["gain"]["max"] == 63
    assert controls["white_balance"]["can_auto"] and not controls["white_balance"]["can_manual"]


def test_camera_modes_errors(client, state, monkeypatch):
    def broken(device):
        raise RuntimeError("device unplugged")

    monkeypatch.setattr(state.cameras, "camera_modes", broken)
    r = client.get("/api/cameras/modes", params={"backend": "opencv", "id": "3"})
    assert r.status_code == 502
    assert "unplugged" in r.json()["detail"]


# --- Settings ---

@pytest.mark.parametrize("variant", ["single", "dual"])
def test_settings_roundtrip(client, variant):
    current = client.get(f"/api/{variant}/settings").json()
    current["udp_port"] = 5555
    r = client.put(f"/api/{variant}/settings", json=current)
    assert r.status_code == 200
    assert r.json()["udp_port"] == 5555
    assert json.loads(paths.settings_file(variant).read_text())["udp_port"] == 5555


def test_settings_patch_camera_mode(client):
    cam = client.get("/api/dual/settings").json()["camera_b"]
    cam.update(resolution=[320, 240], fps=None, exposure=99)
    body = client.patch("/api/dual/settings", json={"camera_b": cam}).json()
    assert body["camera_b"]["resolution"] == [320, 240]
    assert body["camera_b"]["exposure"] == 99
    assert body["camera_a"]["resolution"] is None  # A stays on Auto


def test_settings_validation_errors_point_to_field(client):
    r = client.patch("/api/dual/settings", json={"hsv_lower": [200, 0, 0], "udp_port": 0})
    assert r.status_code == 422
    locs = [tuple(e["loc"]) for e in r.json()["detail"]]
    assert ("udp_port",) in locs
    # nothing saved
    assert not paths.settings_file("dual").exists()


def test_settings_same_camera_twice_rejected(client):
    cam_a = client.get("/api/dual/settings").json()["camera_a"]
    r = client.patch("/api/dual/settings", json={"camera_b": cam_a})
    assert r.status_code == 422
    assert "different devices" in r.json()["detail"][0]["msg"]


def test_settings_reset(client):
    client.patch("/api/single/settings", json={"threshold": 99})
    assert client.post("/api/single/settings/reset").json()["threshold"] == 30


def test_settings_schema(client):
    schema = client.get("/api/dual/settings/schema").json()
    cam = schema["properties"]["camera_a"]
    assert cam["widget"] == "camera" and cam["apply"] == "mixed"
    sub = schema["$defs"]["CameraConfig"]["properties"]
    assert sub["resolution"]["apply"] == "restart" and sub["exposure"]["apply"] == "live"
    assert schema["properties"]["exclude_zones_a"]["widget"] == "zones"


def test_unknown_variant(client):
    assert client.get("/api/triple/settings").status_code == 404


# --- calibration ---

def test_calibration_missing_then_present(client, real_calib):
    assert client.get("/api/dual/calibration").status_code == 404
    paths.calibration_file("dual").parent.mkdir(parents=True, exist_ok=True)
    paths.calibration_file("dual").write_text(json.dumps(real_calib))
    assert client.get("/api/dual/calibration").json()["R"] == real_calib["R"]


def test_openapi_lists_routes(client):
    schema = client.get("/openapi.json").json()
    routes = schema["paths"]
    for route in ("/api/health", "/api/cameras", "/api/cameras/modes", "/api/dual/settings",
                  "/api/single/settings", "/api/dual/settings/schema", "/api/{variant}/calibration"):
        assert route in routes
    # settings models are typed in the schema (source of the TypeScript types)
    for model in ("DualSettings", "SingleSettings", "CameraConfig", "CameraRef", "ZoneSet"):
        assert model in schema["components"]["schemas"]


def test_openapi_cli(tmp_path, monkeypatch):
    from ps3eye.__main__ import main

    monkeypatch.setenv("PS3EYE_DATA_DIR", str(tmp_path))
    out = tmp_path / "openapi.json"
    assert main(["openapi", "--out", str(out)]) == 0
    assert "DualSettings" in json.loads(out.read_text())["components"]["schemas"]


# --- events ---

def test_events_hello_and_settings_change(client):
    with client.websocket_connect("/ws/events") as ws:
        assert ws.receive_json() == {"type": "hello"}
        client.patch("/api/single/settings", json={"threshold": 42})
        assert ws.receive_json() == {"type": "settings", "variant": "single"}


def test_events_without_clients_is_noop(state):
    state.events.publish({"type": "settings", "variant": "dual"})  # no server, no error
    state.stores["dual"].update({"udp_port": 4243})
