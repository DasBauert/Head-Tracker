import json
import math
import subprocess
from pathlib import Path
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from ps3eye import setups
from ps3eye.api.app import create_app
from ps3eye.api.state import AppState
from ps3eye.common import screens_store
from ps3eye.common.screens import ScreenLayout, screen_size_cm, solve_layout
from ps3eye.unity import export as unity_export
from ps3eye.unity.build import UnityBuilder, command, log_errors
from ps3eye.unity.project import UnityProjectError, check_project, editor_version, find_editor, is_open

W, H = screen_size_cm(24, (16, 9))
LAYOUT = {
    "points": [
        {"id": "tl", "name": "top left", "position_cm": [-W / 2, H / 2, 100]},
        {"id": "tr", "position_cm": [W / 2, H / 2, 100]},
        {"id": "bl", "position_cm": [-W / 2, -H / 2, 100]},
        {"id": "br", "position_cm": [W / 2, -H / 2, 100]},
    ],
    "screens": [
        {"id": "main", "name": "Main", "corners": {"tl": "tl", "tr": "tr", "bl": "bl"}},
        {"id": "side", "name": "Side", "display": 1,
         "attach": {"screen": "main", "edge": "left", "to_edge": "right", "angle_deg": 150}},
        {"id": "broken", "name": "Broken", "display": 2},
    ],
}


@pytest.fixture
def unity_project(tmp_path):
    p = tmp_path / "MyGame"
    (p / "Assets").mkdir(parents=True)
    (p / "ProjectSettings").mkdir()
    (p / "ProjectSettings" / "ProjectVersion.txt").write_text(
        "m_EditorVersion: 2022.3.62f3\nm_EditorVersionWithRevision: 2022.3.62f3 (96770f904ca7)\n", encoding="utf-8")
    (p / "Assets" / "Scenes").mkdir()
    (p / "Assets" / "Scenes" / "Dino.unity").write_text("%YAML 1.1\n", encoding="utf-8")
    return p


def layout_for(project) -> ScreenLayout:
    return ScreenLayout.model_validate({**LAYOUT, "unity": {"project_path": str(project),
                                                             "scene_path": "Assets/Scenes/Dino.unity"}})


def test_project_checks(unity_project, tmp_path):
    assert check_project(str(unity_project)) == unity_project
    assert editor_version(unity_project) == "2022.3.62f3"
    with pytest.raises(UnityProjectError, match="not a Unity project"):
        check_project(str(tmp_path))
    with pytest.raises(UnityProjectError, match="choose"):
        check_project("  ")
    assert not is_open(unity_project)


def test_find_editor(tmp_path):
    from ps3eye.unity import project as proj
    target = proj._executable(tmp_path / "2022.3.62f3")
    target.parent.mkdir(parents=True)
    target.write_text("")
    assert find_editor("2022.3.62f3", roots=[tmp_path]) == target
    assert find_editor("6000.0.1f1", roots=[tmp_path]) is None
    assert find_editor("x", override=str(target)) == target
    assert find_editor("x", override=str(tmp_path / "missing.exe")) is None


def test_export_writes_scripts_and_layout(unity_project):
    files = unity_export.export(layout_for(unity_project), variant="dual", setup="Room", udp_port=4243)
    folder = unity_project / "Assets" / "HeadTracking"
    assert "Assets/HeadTracking/Editor/HeadTrackingSceneBuilder.cs" in files
    assert "Assets/HeadTracking/Runtime/Layout/HeadTrackingScreens.cs" in files
    assert (folder / "Runtime" / "Projection" / "HeadTrackingProjection.cs").exists()
    assert (folder / "Runtime" / "Tracking" / "HeadTrackingReceiver.cs").exists()
    data = json.loads((folder / "HeadTrackingLayout.json").read_text(encoding="utf-8"))
    assert data["udpPort"] == 4243 and data["setup"] == "Room" and data["scenePath"] == "Assets/Scenes/Dino.unity"
    assert [s["name"] for s in data["screens"]] == ["Main", "Side"]  # unplaceable screens are left out
    main = data["screens"][0]
    assert main["center"] == {"x": 0.0, "y": 0.0, "z": 0.0}  # the main screen is the rig's origin
    assert main["right"] == {"x": 1.0, "y": 0.0, "z": 0.0}
    assert data["origin"]["position"] == {"x": 0.0, "y": 0.0, "z": -100.0}  # camera A 1 m in front of it
    assert data["screens"][1]["display"] == 1
    assert set(data) == {"version", "variant", "setup", "generated", "udpPort", "scenePath", "screens", "origin"}
    assert not (folder / ".build-request").exists()

    unity_export.export(layout_for(unity_project), variant="dual", setup="Room", udp_port=4243,
                        request_build=True)
    assert (folder / ".build-request").exists()


def _v(d):
    return np.array([d["x"], d["y"], d["z"]])


def test_layout_is_relative_to_the_main_screen():
    """Main screen (lowest display) turned and away from the origin: in the rig it sits at 0,0,0
    with the rig's axes, and a tracking point mapped through the tracking origin (as the
    projection does) keeps its place relative to every screen."""
    a = math.radians(35)
    right, up = np.array([math.cos(a), 0.0, -math.sin(a)]), np.array([0.0, 1.0, 0.0])
    center = np.array([40.0, -20.0, 120.0])
    corners = {n: center + right * sx * W / 2 + up * sy * H / 2
               for n, (sx, sy) in {"tl": (-1, 1), "tr": (1, 1), "bl": (-1, -1)}.items()}
    layout = ScreenLayout.model_validate({
        "points": [{"id": n, "position_cm": tuple(p)} for n, p in corners.items()],
        "screens": [{"id": "side", "name": "Side", "display": 1,
                     "attach": {"screen": "main", "edge": "left", "to_edge": "right", "angle_deg": 120}},
                    {"id": "main", "name": "Main", "display": 0, "corners": {n: n for n in corners}}],
    })
    solved = solve_layout(layout)
    data = unity_export.unity_layout(layout, solved, variant="dual", setup="Room", udp_port=4242)
    rig = {s["name"]: s for s in data["screens"]}
    assert _v(rig["Main"]["center"]) == pytest.approx([0, 0, 0], abs=1e-3)
    assert _v(rig["Main"]["right"]) == pytest.approx([1, 0, 0], abs=1e-3)
    assert _v(rig["Main"]["up"]) == pytest.approx([0, 1, 0], abs=1e-3)

    o = data["origin"]
    fwd, o_up = _v(o["forward"]), _v(o["up"])
    to_rig = np.column_stack([np.cross(o_up, fwd), o_up, fwd])  # Unity's LookRotation(forward, up)
    side = next(s for s in solved.screens if s.name == "Side").pose
    head = np.array([5.0, 10.0, 30.0])  # a tracked head position (cm)
    head_rig = _v(o["position"]) + to_rig @ head
    r, u = _v(rig["Side"]["right"]), _v(rig["Side"]["up"])
    local_rig = [(head_rig - _v(rig["Side"]["center"])) @ ax for ax in (r, u, np.cross(r, u))]
    local_tracking = [(head - side.center) @ ax for ax in (side.right, side.up, side.into)]
    assert local_rig == pytest.approx(local_tracking, abs=1e-2)  # same place relative to the screen


def test_export_needs_a_placed_screen(unity_project):
    layout = ScreenLayout.model_validate({"unity": {"project_path": str(unity_project)}})
    with pytest.raises(ValueError, match="at least one screen"):
        unity_export.export(layout, variant="dual", setup="", udp_port=4242)


def test_templates_are_packaged():
    names = {p.name for p in unity_export.template_files()}
    assert {"HeadTrackingLayout.cs", "HeadTrackingScreens.cs", "HeadTrackingSceneBuilder.cs",
            "HeadTrackingProjection.cs", "HeadTrackingReceiver.cs", "OneEuroFilter.cs"} <= names


def test_projection_keeps_the_clip_planes_in_step_with_its_matrix():
    # URP linearises depth (depth of field, soft particles) with the camera's clip planes,
    # not with a custom projection matrix: both must describe the same frustum
    text = (Path(unity_export.__file__).parent / "template" / "Runtime" / "Projection"
            / "HeadTrackingProjection.cs").read_text(encoding="utf-8")
    body = text[text.index("void UpdateCameraForMonitor"):]
    assert body.index("cam.nearClipPlane = near;") < body.index("cam.projectionMatrix =")
    assert body.index("cam.farClipPlane = far;") < body.index("cam.projectionMatrix =")


def test_builder_success_and_failure(tmp_path):
    calls = []

    def runner(cmd, **_kw):
        calls.append(cmd)
        log = cmd[cmd.index("-logFile") + 1]
        ok = "ok" in cmd[cmd.index("-projectPath") + 1]
        text = "[HeadTracking] Scene saved: Assets/HeadTracking/HeadTracking.unity\n" if ok else \
            "Assets/HeadTracking/Runtime/X.cs(3,1): error CS0246: missing type\n"
        Path(log).write_text(text, encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0 if ok else 1)

    builder = UnityBuilder(runner=runner)
    for project, expected in ((tmp_path / "ok", "succeeded"), (tmp_path / "bad", "failed")):
        builder.start(tmp_path / "Unity.exe", project)
        for _ in range(100):
            if builder.status.state != "running":
                break
            time.sleep(0.02)
        assert builder.status.state == expected
    assert builder.status.errors and "error CS0246" in builder.status.errors[0]
    assert "-executeMethod" in calls[0]


def test_command_and_log_errors(tmp_path):
    cmd = command(tmp_path / "Unity.exe", tmp_path / "p", tmp_path / "log.txt")
    assert cmd[1:3] == ["-batchmode", "-quit"]
    assert log_errors("a\nNullReferenceException: x\nb\nNullReferenceException: x\n") == ["NullReferenceException: x"]


# --- API ------------------------------------------------------------------------------


@pytest.fixture
def client():
    with TestClient(create_app(AppState.create(fake=True))) as c:
        yield c


def test_api_roundtrip_and_validation(client):
    empty = client.get("/api/single/screens").json()
    assert empty["screens"] == [] and "viewer" not in empty
    r = client.put("/api/dual/screens", json=LAYOUT)
    assert r.status_code == 200
    body = r.json()
    main, side, broken = body["screens"]
    assert main["ok"] and main["method"] == "fit" and main["center"] == pytest.approx([0, 0, 100], abs=1e-6)
    assert side["ok"] and side["method"] == "attach"
    assert not broken["ok"] and "at least two" in broken["error"]
    assert screens_store.load("dual").screens[1].attach.angle_deg == 150
    assert client.get("/api/dual/screens").json()["layout"]["points"][0]["name"] == "top left"

    bad = {**LAYOUT, "screens": [{"id": "x", "corners": {"tl": "nope"}}]}
    assert client.put("/api/dual/screens", json=bad).status_code == 422
    not_a_scene = {**LAYOUT, "unity": {"scene_path": "Scenes/Dino.txt"}}
    assert client.put("/api/dual/screens", json=not_a_scene).status_code == 422
    preview = client.post("/api/dual/screens/solve", json={**LAYOUT, "screens": LAYOUT["screens"][:1]})
    assert len(preview.json()["screens"]) == 1
    assert len(client.get("/api/dual/screens").json()["screens"]) == 3  # solve saves nothing


def test_api_unity_export(client, unity_project, monkeypatch):
    status = client.get("/api/dual/unity").json()
    assert not status["project_ok"] and status["error"] is None  # nothing linked yet
    client.put("/api/dual/screens", json={**LAYOUT, "unity": {"project_path": str(unity_project)}})
    status = client.get("/api/dual/unity").json()
    assert status["project_ok"] and status["version"] == "2022.3.62f3" and not status["exported"]
    assert status["scenes"] == ["Assets/Scenes/Dino.unity"] and not status["scene_exists"]

    r = client.post("/api/dual/unity/export", json={})
    assert r.status_code == 200 and r.json()["status"]["exported"] and not r.json()["build_started"]

    # set up the scene: first choose one of the project's scenes
    r = client.post("/api/dual/unity/export", json={"setup_scene": True})
    assert r.status_code == 422 and "choose a scene" in r.json()["detail"]
    client.put("/api/dual/screens", json={**LAYOUT, "unity": {"project_path": str(unity_project),
                                                              "scene_path": "Assets/Scenes/Dino.unity"}})
    assert client.get("/api/dual/unity").json()["scene_exists"]

    # the project is closed, but there is no Unity to run
    monkeypatch.setattr("ps3eye.unity.project.find_editor", lambda *a, **k: None)
    r = client.post("/api/dual/unity/export", json={"setup_scene": True})
    assert r.status_code == 409 and "not found" in r.json()["detail"]

    # the project is open in Unity: only the request file, Unity does the rest
    monkeypatch.setattr("ps3eye.unity.project.is_open", lambda _p: True)
    r = client.post("/api/dual/unity/export", json={"setup_scene": True})
    assert r.status_code == 200 and r.json()["project_open"] and not r.json()["build_started"]
    assert (unity_project / "Assets" / "HeadTracking" / ".build-request").exists()


def test_api_unity_bad_project(client, tmp_path):
    client.put("/api/single/screens", json={**LAYOUT, "unity": {"project_path": str(tmp_path)}})
    assert "not a Unity project" in client.get("/api/single/unity").json()["error"]
    assert client.post("/api/single/unity/export", json={}).status_code == 422


def test_screens_section_import():
    from ps3eye.dual.settings import DualSettings

    screens_store.save("dual", ScreenLayout.model_validate(LAYOUT))
    source = setups.active_id("dual")
    target = setups.create("dual", "Other")
    setups.set_active("dual", target)
    assert "screens" in setups.available_sections("dual", source)
    _settings, calib = setups.import_sections("dual", source, ["screens"], DualSettings)
    assert len(calib["screens"]["screens"]) == 3
