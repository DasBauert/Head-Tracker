import json

import numpy as np
import pytest
from fastapi.testclient import TestClient

from ps3eye import paths, setups
from ps3eye.api.app import create_app
from ps3eye.api.state import AppState
from ps3eye.common import camera_library
from ps3eye.common.pseye_usb import format_port, port_label
from ps3eye.common.settings_base import CameraRef
from ps3eye.common.settings_store import NoActiveSetup, SettingsStore
from ps3eye.dual import calibration_store
from ps3eye.dual.settings import DualSettings
from ps3eye.single import calibration_store as single_calibration

CAM_1 = CameraRef(backend="pseyepy", id="0", name="PS3 Eye @ USB 1-3", path="usb:1-3")
CAM_2 = CameraRef(backend="pseyepy", id="1", name="PS3 Eye @ USB 1-4", path="usb:1-4")
BY_INDEX = CameraRef(backend="pseyepy", id="0", name="PS3 Eye #0")
K = [[600.0, 0.0, 320.0], [0.0, 600.0, 240.0], [0.0, 0.0, 1.0]]


def test_usb_port_format():
    assert format_port(1, [3, 2]) == "usb:1-3.2"
    assert port_label("usb:1-3.2") == "USB 1-3.2"
    assert camera_library.camera_uid(CAM_1) == "pseyepy:usb:1-3" and camera_library.is_stable(CAM_1)
    assert camera_library.camera_uid(BY_INDEX) == "pseyepy:#0" and not camera_library.is_stable(BY_INDEX)


def test_setup_lifecycle():
    first = setups.active_id("dual")
    second = setups.create("dual", "Living room")
    assert [s["name"] for s in setups.list_setups("dual")] == ["Living room", "Test"]
    with pytest.raises(setups.SetupError):
        setups.create("dual", "living ROOM")  # name already taken
    setups.set_active("dual", second)
    assert paths.settings_file("dual").parent.name == second
    setups.rename("dual", second, "Desk")
    assert setups.name_of("dual", second) == "Desk"
    setups.delete("dual", second)
    assert setups.active_id("dual") is None and paths.settings_file("dual") is None
    assert [s["id"] for s in setups.list_setups("dual")] == [first]


def test_no_setup_means_defaults_but_no_saving():
    store = SettingsStore(None, DualSettings)
    assert store.current == DualSettings()
    with pytest.raises(NoActiveSetup):
        store.update({"udp_port": 5000})
    setups.set_active("dual", None)
    assert calibration_store.load() is None
    with pytest.raises(NoActiveSetup):
        calibration_store.apply_intrinsic("a", K, [0] * 5, [640, 480])


def test_flat_layout_becomes_default_setup(tmp_path, monkeypatch):
    data = tmp_path / "old"
    monkeypatch.setenv("PS3EYE_DATA_DIR", str(data))
    (data / "single").mkdir(parents=True)
    (data / "single" / "settings.json").write_text(json.dumps(
        {"camera": {"device": {"backend": "pseyepy", "id": "0", "name": "X", "path": "usb:1-3"}}}))
    (data / "single" / "calibration.json").write_text(json.dumps(
        {"pseyepy:usb:1-3": {"640x480": {"zero_offset": [1.0, 2.0]}}}))
    (data / "cameras.json").write_text(json.dumps({"cameras": {"pseyepy:usb:1-3": {"intrinsics": {"640x480": {
        "K": K, "dist": [0] * 5, "image_size": [640, 480], "method": "rig_distance"}}}}}))
    setup_id = setups.migrate_flat_layout("single")
    assert setups.name_of("single", setup_id) == "Default" and setups.active_id("single") == setup_id
    assert not (data / "single" / "settings.json").exists()
    calib = single_calibration.load()
    assert calib["intrinsics"]["K"] == K and "zero_offset" not in calib
    assert setups.migrate_flat_layout("single") is None  # only once


def test_intrinsics_found_in_other_setups():
    calibration_store.apply_intrinsic("a", K, [0.1, 0, 0, 0, 0], [640, 480], camera=CAM_1, rms=0.3)
    first = setups.active_id("dual")
    second = setups.create("dual", "Other")
    setups.set_active("dual", second)
    found = camera_library.find_intrinsics(CAM_1, (320, 240), exclude=("dual", second))
    assert found["setup_name"] == "Test" and np.isclose(found["K"][0][0], 300.0)
    assert found["scaled_from"] == [640, 480]
    assert camera_library.find_intrinsics(CAM_1, (640, 480), exclude=("dual", first)) is None
    # uniquely identified camera -> copied automatically, with source
    assert calibration_store.sync_intrinsics({"a": (CAM_1, (640, 480))}, second) == ["a"]
    assert calibration_store.load()["camA"]["from_setup"] == "Test"
    assert calibration_store.sync_intrinsics({"a": (CAM_1, (640, 480))}, second) == []  # already there
    # camera only known by index -> not automatic
    setups.set_active("dual", first)
    calibration_store.apply_intrinsic("b", K, [0] * 5, [640, 480], camera=BY_INDEX)
    setups.set_active("dual", second)
    assert calibration_store.sync_intrinsics({"b": (BY_INDEX, (640, 480))}, second) == []
    # single finds dual intrinsics of the same camera
    assert single_calibration.sync_intrinsics(CAM_1, (640, 480), setups.active_id("single"))
    assert single_calibration.intrinsics_for(CAM_1, (640, 480))["from_setup"] in ("Test", "Other")


def test_status_flags_other_cameras(synthetic_calib):
    calibration_store.apply_intrinsic("a", K, [0] * 5, [640, 480], camera=CAM_1)
    calibration_store.apply_intrinsic("b", K, [0] * 5, [640, 480], camera=CAM_2)
    calibration_store.apply_stereo(synthetic_calib["R"], synthetic_calib["T"], "cam_a")
    calib = calibration_store.load()
    mine = {"a": "pseyepy:usb:1-3", "b": "pseyepy:usb:1-4"}
    assert calibration_store.status(calib, mine)["stereo"]
    swapped = calibration_store.status(calib, {"a": mine["b"], "b": mine["a"]})
    assert not swapped["intrinsic_a"] and not swapped["stereo"] and swapped["stereo_other_cameras"]


@pytest.fixture
def client():
    state = AppState.create(fake=True)
    with TestClient(create_app(state)) as c:
        yield c
    state.sessions.shutdown()


def test_setup_api(client, synthetic_calib):
    body = client.get("/api/dual/setups").json()
    assert body["active"] and [s["name"] for s in body["setups"]] == ["Test"]
    assert "intrinsics_a" in body["sections"] and "marker-colors" in body["sections"]
    test_id = body["active"]

    client.patch("/api/dual/settings", json={"hsv_lower": [10, 20, 30], "udp_port": 5555})
    calibration_store.apply_intrinsic("a", K, [0] * 5, [640, 480], rms=0.2)
    calibration_store.apply_intrinsic("b", K, [0] * 5, [640, 480])
    calibration_store.apply_stereo(synthetic_calib["R"], synthetic_calib["T"], "cam_a")

    # new setup: default values, not calibrated
    body = client.post("/api/dual/setups", json={"name": "Second"}).json()
    new_id = body["active"]
    assert new_id != test_id
    assert client.get("/api/dual/settings").json()["udp_port"] == 4242
    assert not client.get("/api/dual/calibration/status").json()["stereo"]
    assert client.post("/api/dual/setups", json={"name": "second"}).status_code == 422

    # copy sections: marker colours + calibration, the rest stays
    src = next(s for s in body["setups"] if s["id"] == test_id)
    assert {"marker-colors", "intrinsics_a", "stereo"} <= set(src["sections"])
    sections = ["marker-colors", "intrinsics_a", "intrinsics_b", "stereo"]
    client.post("/api/dual/setups/import", json={"source": test_id, "sections": sections})
    settings = client.get("/api/dual/settings").json()
    assert settings["hsv_lower"] == [10, 20, 30] and settings["udp_port"] == 4242
    assert client.get("/api/dual/calibration/status").json()["stereo"]
    assert client.post("/api/dual/setups/import", json={"source": test_id, "sections": ["nope"]}).status_code == 422

    # switch back, rename, delete
    assert client.post(f"/api/dual/setups/{test_id}/activate").json()["active"] == test_id
    assert client.get("/api/dual/settings").json()["udp_port"] == 5555
    client.patch(f"/api/dual/setups/{new_id}", json={"name": "Renamed"})
    body = client.delete(f"/api/dual/setups/{test_id}").json()
    assert body["active"] is None and [s["name"] for s in body["setups"]] == ["Renamed"]
    assert client.patch("/api/dual/settings", json={"udp_port": 1234}).status_code == 409
    # the pages still load without an active setup
    status = client.get("/api/dual/calibration/status")
    assert status.status_code == 200 and not status.json()["has_backup"] and not status.json()["stereo"]
    assert client.post("/api/dual/calibration/restore").status_code == 409
