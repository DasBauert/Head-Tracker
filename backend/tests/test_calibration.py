import json
import math

import cv2
import numpy as np
import pytest

from ps3eye import paths
from ps3eye.common.camera import FakeDualScene
from ps3eye.common.settings_base import CameraConfig
from ps3eye.dual import calibration_store
from ps3eye.dual.calibration import (
    axis_from_edge_clicks, base_triangulator, board_outline, build_world_frame, calibrate_intrinsic,
    calibrate_stereo, corner_shift, coverage, find_corners, camera_world_frame, is_symmetric_board,
    make_object_points, point_from_clicks, world_report,
)
from ps3eye.dual.triangulate import Triangulator

LARGE = (640, 480)
CFG = CameraConfig()


def capture(scene, roles, board, times):
    """Board corners from rendered fake images, only at times when all roles see it."""
    out = []
    for t in times:
        found = {}
        for role in roles:
            gray = cv2.cvtColor(scene.render(role, LARGE, t, CFG), cv2.COLOR_BGR2GRAY)
            found[role] = find_corners(gray, board, fast=False)
        if all(c is not None for c in found.values()):
            out.append(found)
    return out


def rot_angle_deg(R1, R2):
    R = np.array(R1) @ np.array(R2).T
    return math.degrees(math.acos(np.clip((np.trace(R) - 1) / 2, -1, 1)))


# --- intrinsics / stereo from rendered checkerboard images ---

def test_intrinsic_recovers_focal_length(synthetic_calib):
    scene = FakeDualScene(synthetic_calib)
    scene.show_board((7, 4), 5.0, "a")
    samples = capture(scene, "a", (7, 4), np.arange(0, 20, 1.0))
    assert len(samples) >= 15
    res = calibrate_intrinsic([s["a"] for s in samples], (7, 4), 5.0, LARGE)
    assert res.K[0][0] == pytest.approx(600, rel=0.03)
    assert res.K[1][1] == pytest.approx(600, rel=0.03)
    assert res.K[0][2] == pytest.approx(320, abs=15)
    assert res.rms < 1.0
    assert res.image_size == [640, 480]
    assert len(res.per_view) == len(samples) and max(res.per_view) < 2.0
    # the overall error is the root mean square of the per-capture errors
    assert math.sqrt(np.mean(np.square(res.per_view))) == pytest.approx(res.rms, rel=0.05)


def test_stereo_recovers_baseline_and_rotation(synthetic_calib):
    scene = FakeDualScene(synthetic_calib)
    scene.show_board((4, 3), 10.0, "both")
    samples = capture(scene, "ab", (4, 3), np.arange(0, 20, 1.0))
    assert len(samples) >= 12
    res = calibrate_stereo([s["a"] for s in samples], [s["b"] for s in samples], (4, 3), 10.0,
                           synthetic_calib, LARGE)
    assert res.baseline_cm == pytest.approx(150.0, rel=0.02)
    assert rot_angle_deg(res.R, synthetic_calib["R"]) < 1.0
    assert res.rms < 1.0
    assert len(res.per_view) == len(samples) and max(res.per_view) < 2.0


def projected_board_pairs(calib, board, square, n=16, seed=1):
    """Corners of a board in n poses ~2.5 m in front of A, facing both cameras, projected into A and B."""
    rng = np.random.default_rng(seed)
    objp = make_object_points(board, square)
    objp = objp - objp.mean(axis=0)
    K = np.array(calib["camA"]["K"])
    R_ab, T_ab = np.array(calib["R"]), np.array(calib["T"]).reshape(3, 1)
    pairs = []
    for _ in range(n):
        yaw, pitch, roll = rng.uniform(-20, 20, 3) + [20, 0, 0]  # 20 = between both cameras
        R_board = cv2.Rodrigues(np.radians([pitch, yaw, 0.0]))[0] @ cv2.Rodrigues(np.radians([0, 0, roll]))[0]
        center = np.array([[rng.uniform(20, 130)], [rng.uniform(-30, 30)], [rng.uniform(200, 300)]])
        pts_a = R_board @ objp.T + center
        pts_b = R_ab @ pts_a + T_ab
        a, _ = cv2.projectPoints(pts_a.T, np.zeros(3), np.zeros(3), K, None)
        b, _ = cv2.projectPoints(pts_b.T, np.zeros(3), np.zeros(3), K, None)
        pairs.append((a.astype(np.float32), b.astype(np.float32)))
    return pairs


def test_stereo_with_symmetric_board_numbered_from_either_end(synthetic_calib):
    """A 5x3 board looks the same turned by 180 degrees: findChessboardCorners may number it
    from opposite corners in the two cameras. The stereo calibration must still be right."""
    board = (5, 3)
    assert is_symmetric_board(board) and not is_symmetric_board((4, 3)) and not is_symmetric_board((7, 4))
    pairs = projected_board_pairs(synthetic_calib, board, 10.0)
    points_a = [a[::-1].copy() if i % 4 == 0 else a for i, (a, _b) in enumerate(pairs)]
    points_b = [b[::-1].copy() if i % 3 == 0 else b for i, (_a, b) in enumerate(pairs)]
    flips = sum((i % 4 == 0) != (i % 3 == 0) for i in range(len(pairs)))

    res = calibrate_stereo(points_a, points_b, board, 10.0, synthetic_calib, LARGE)
    assert res.reordered in (flips, len(pairs) - flips)  # relative to A's numbering either way
    assert res.baseline_cm == pytest.approx(150.0, rel=0.01)
    assert rot_angle_deg(res.R, synthetic_calib["R"]) < 0.5
    assert res.rms < 0.1

    # the same captures without the alignment give nonsense (what users saw)
    K, d = np.array(synthetic_calib["camA"]["K"]), np.zeros(5)
    objp = make_object_points(board, 10.0)
    out = cv2.stereoCalibrate([objp] * len(pairs), points_a, points_b, K, d, K, d, LARGE,
                              flags=cv2.CALIB_FIX_INTRINSIC)
    assert out[0] > 5.0


def render_board(board, square_cm, K, R, t, px_per_square=40):
    """Exact perspective rendering of a checkerboard (inner corner 0 at the board origin)."""
    cols, rows = board
    img = np.full(((rows + 3) * px_per_square, (cols + 3) * px_per_square), 255, np.uint8)
    for r in range(rows + 1):
        for c in range(cols + 1):
            if (r + c) % 2 == 0:
                img[(r + 1) * px_per_square:(r + 2) * px_per_square, (c + 1) * px_per_square:(c + 2) * px_per_square] = 0
    # board image pixel centre u -> cm: the first inner corner lies on the pixel border 2*px - 0.5
    s = square_cm / px_per_square
    to_cm = np.array([[s, 0, (0.5 - 2 * px_per_square) * s], [0, s, (0.5 - 2 * px_per_square) * s], [0, 0, 1]])
    H = K @ np.column_stack([R[:, 0], R[:, 1], t]) @ to_cm
    return cv2.GaussianBlur(cv2.warpPerspective(img, H, LARGE, borderValue=170), (3, 3), 0)


@pytest.mark.parametrize("turn_deg", [0, 60])
def test_corners_exact_on_a_small_distant_board(turn_deg):
    """A 10 cm board 3 m away (squares ~18 px, obliquely seen ~9 px): a fixed 23 px refinement
    window reached into the neighbouring corners and was off by ~2 px."""
    board, square = (5, 3), 10.0
    K = np.array([[540.0, 0, 320], [0, 540, 240], [0, 0, 1]])
    R = cv2.Rodrigues(np.radians([10, turn_deg, 5]))[0]
    t = np.array([0, 0, 300.0]) - R @ np.array([2 * square, square, 0])
    corners = find_corners(render_board(board, square, K, R, t), board, fast=False)
    assert corners is not None
    expected, _ = cv2.projectPoints(make_object_points(board, square), cv2.Rodrigues(R)[0], t, K, None)
    err = np.linalg.norm(corners.reshape(-1, 2) - expected.reshape(-1, 2), axis=1)
    if np.mean(err) > 10:  # numbered from the other end (symmetric board)
        err = np.linalg.norm(corners.reshape(-1, 2)[::-1] - expected.reshape(-1, 2), axis=1)
    assert err.max() < 0.5 and err.mean() < 0.3


def test_corner_shift():
    corners = np.array([[[x * 10.0, y * 10.0]] for y in range(4) for x in range(7)], np.float32)
    assert corner_shift(corners, corners) == 0.0
    assert corner_shift(corners, corners + np.float32([3.0, 4.0])) == pytest.approx(5.0)
    assert corner_shift(corners, corners[:20]) == math.inf  # another board
    assert corner_shift(corners, corners[::-1]) == 0.0  # numbered from the other end: same pose


def test_coverage_and_outline():
    corners = np.array([[[x * 10.0, y * 10.0]] for y in range(4) for x in range(7)], np.float32)
    outline = board_outline(corners, (7, 4))
    assert outline == [[0, 0], [60, 0], [60, 30], [0, 30]]
    assert coverage([outline], (640, 480)) == pytest.approx(1 / 12)
    full = [[[0, 0], [639, 0], [639, 479], [0, 479]], [[320, 240], [330, 240], [330, 250], [320, 250]]]
    assert coverage(full, (640, 480)) == pytest.approx(5 / 12)


# --- world origin ---

def project_both(tri, raw_points):
    """Raw points (camera-A system) -> pixels in A and B."""
    out_a, out_b = [], []
    for p in raw_points:
        p = np.asarray(p, dtype=np.float64).reshape(3, 1)
        pb = tri.R @ p + tri.T
        a, _ = cv2.projectPoints(p.reshape(1, 1, 3), np.zeros(3), np.zeros(3), tri.K_a, tri.dist_a)
        b, _ = cv2.projectPoints(pb.reshape(1, 1, 3), np.zeros(3), np.zeros(3), tri.K_b, tri.dist_b)
        out_a.append(tuple(a.reshape(2)))
        out_b.append(tuple(b.reshape(2)))
    return out_a, out_b


def edge_clicks(tri, start, end):
    """Clicks like a user: in A exactly start -> end, in B two OTHER places on the same edge."""
    start, end = np.asarray(start, float), np.asarray(end, float)
    pts_a, _ = project_both(tri, [start, end])
    _, pts_b = project_both(tri, [start + 0.2 * (end - start), start + 0.7 * (end - start)])
    return pts_a, pts_b


def test_horizontal_edge_degenerate_with_cameras_at_same_height(synthetic_calib):
    """Physics, not a bug: cameras at the same height -> a horizontal edge can hardly be determined."""
    tri = base_triangulator(synthetic_calib)
    res = axis_from_edge_clicks(tri, *edge_clicks(tri, [-50, 40, 250], [60, 35, 270]))
    assert res.direction is None and "plane through both cameras" in res.error


def test_axis_from_edge_clicks_exact(raised_calib):
    tri = base_triangulator(raised_calib)
    start, end = np.array([-50.0, 40.0, 250.0]), np.array([60.0, 35.0, 270.0])
    res = axis_from_edge_clicks(tri, *edge_clicks(tri, start, end))
    assert res.error is None
    truth = (end - start) / np.linalg.norm(end - start)
    assert np.degrees(np.arccos(np.dot(res.direction, truth))) < 0.1
    assert res.length_cm == pytest.approx(np.linalg.norm(end - start), rel=1e-3)


def test_axis_errors(raised_calib):
    tri = base_triangulator(raised_calib)
    short = axis_from_edge_clicks(tri, *edge_clicks(tri, [0, 0, 100], [0, -15, 100]))
    assert short.direction is None and "too short" in short.error
    pts_a, pts_b = edge_clicks(tri, [-50, 0, 250], [60, 0, 250])
    same = axis_from_edge_clicks(tri, [pts_a[0], pts_a[0]], pts_b)
    assert "too close" in same.error


def test_camera_axes_give_identity():
    for pair in ("XY", "XZ", "YZ"):
        frame = build_world_frame(pair, {}, {"mode": "camera"})
        assert np.allclose(frame.R, np.eye(3)), pair
        assert frame.t == [0.0, 0.0, 0.0]


def test_clicked_world_frame_reproduces_room_coordinates(raised_calib):
    """A 'room' with a known coordinate system: origin O, X horizontal, Y up.
    Click edges along X and Y, click the origin -> afterwards the triangulator
    delivers exactly the room coordinates."""
    tri = base_triangulator(raised_calib)
    yaw = math.radians(20)
    x_room = np.array([math.cos(yaw), 0.0, math.sin(yaw)])  # raw system: X right, Y DOWN, Z forward
    up_room = np.array([0.0, -1.0, 0.0])
    origin = np.array([10.0, 30.0, 260.0])

    axis_x = axis_from_edge_clicks(tri, *edge_clicks(tri, origin, origin + 120 * x_room))
    axis_y = axis_from_edge_clicks(tri, *edge_clicks(tri, origin, origin + 100 * up_room))
    pa, pb = project_both(tri, [origin])
    raw, err = point_from_clicks(tri, pa[0], pb[0])
    assert err is None and axis_x.error is None and axis_y.error is None

    frame = build_world_frame("XY", {"X": axis_x.direction, "Y": axis_y.direction},
                              {"mode": "point", "raw": raw})
    assert frame.axis_angle_deg == pytest.approx(90.0, abs=0.5)
    world_tri = Triangulator({**raised_calib, "world": {"R": frame.R, "t": frame.t}})
    # project convention: Z = up x X in the raw system - with the camera's
    # standard axes that gives "forward" (see test_camera_axes_give_identity)
    z_room = np.cross(up_room, x_room)
    for coords in [(0, 0, 0), (50, 0, 0), (0, 40, 0), (30, 20, 0), (0, 0, 25)]:
        p = origin + coords[0] * x_room + coords[1] * up_room + coords[2] * z_room
        a, b = project_both(tri, [p])
        assert world_tri.triangulate(a[0], b[0]) == pytest.approx(coords, abs=0.5)


def test_manual_origin_and_report(synthetic_calib):
    frame = build_world_frame("XY", {}, {"mode": "manual", "xyz": [0, 150, 300]})
    world = {"R": frame.R, "t": frame.t}
    report = world_report(synthetic_calib, world)
    # camera A lies at (0, -150, -300) seen from the new origin
    assert report["camera_a"] == pytest.approx([0, -150, -300])


def test_camera_frames_put_the_origin_into_the_camera(synthetic_calib):
    for role, other in (("a", "b"), ("b", "a")):
        frame = camera_world_frame(synthetic_calib, role)
        report = world_report(synthetic_calib, {"R": frame.R, "t": frame.t})
        assert report["origin"] == f"cam_{role}"
        assert report[f"camera_{role}"] == pytest.approx([0, 0, 0], abs=1e-9)
        assert report[f"{role}_to_origin"]["angles_deg"] == pytest.approx([0, 0, 0], abs=1e-6)
        assert np.linalg.norm(report[f"camera_{other}"]) == pytest.approx(np.linalg.norm(synthetic_calib["T"]))


def test_camera_b_frame_measures_in_camera_b_coordinates(synthetic_calib):
    frame = camera_world_frame(synthetic_calib, "b")
    tri = Triangulator({**synthetic_calib, "world": {"R": frame.R, "t": frame.t}})
    raw = np.array([[20.0], [-10.0], [260.0]])
    in_b = np.array(synthetic_calib["R"]) @ raw + np.array(synthetic_calib["T"]).reshape(3, 1)
    assert tri.raw_to_world(raw) == pytest.approx((in_b[0, 0], -in_b[1, 0], in_b[2, 0]))


def _turned(yaw_deg=0.0, pitch_deg=0.0, roll_deg=0.0):
    """Stereo calibration with B 100 cm right, 20 up, 30 forward of A and the given orientation (raw Y down)."""
    yaw, pitch, roll = np.radians([yaw_deg, pitch_deg, roll_deg])
    r_yaw = np.array([[np.cos(yaw), 0, np.sin(yaw)], [0, 1, 0], [-np.sin(yaw), 0, np.cos(yaw)]])
    r_pitch = np.array([[1, 0, 0], [0, np.cos(pitch), -np.sin(pitch)], [0, np.sin(pitch), np.cos(pitch)]])
    r_roll = np.array([[np.cos(roll), np.sin(roll), 0], [-np.sin(roll), np.cos(roll), 0], [0, 0, 1]])
    return r_yaw @ r_pitch @ r_roll


@pytest.mark.parametrize("angles", [(30, 0, 0), (0, 15, 0), (0, 0, 10), (-40, 12, 5)])
def test_pair_shows_every_coordinate_and_angle_on_its_own(synthetic_calib, angles):
    b_to_a = _turned(*angles)  # columns: axes of B in raw A coordinates
    center = np.array([100.0, -20.0, 30.0])
    calib = {**synthetic_calib, "R": b_to_a.T.tolist(), "T": (-b_to_a.T @ center).tolist()}
    pair = world_report(calib, None)["pair"]
    assert pair["offset_cm"] == pytest.approx([100, 20, 30])
    assert pair["angles_deg"] == pytest.approx(list(angles), abs=1e-6)


def test_pair_does_not_depend_on_the_origin_but_the_offsets_to_it_do(synthetic_calib):
    frame = build_world_frame("XY", {}, {"mode": "manual", "xyz": [0, 150, 300]})
    moved = world_report(synthetic_calib, {"R": frame.R, "t": frame.t})
    plain = world_report(synthetic_calib, None)
    assert moved["origin"] == "other" and plain["origin"] == "cam_a"
    assert moved["pair"]["offset_cm"] == pytest.approx(plain["pair"]["offset_cm"])
    assert moved["pair"]["angles_deg"] == pytest.approx(plain["pair"]["angles_deg"])
    assert moved["a_to_origin"]["offset_cm"] == pytest.approx([0, -150, -300])
    assert moved["b_to_origin"]["offset_cm"] == pytest.approx(moved["camera_b"])
    # the same place as camera A but other axes is not "camera A"
    tilted = build_world_frame("XY", {"X": [1.0, 0.0, 0.2]}, {"mode": "camera"})
    assert world_report(synthetic_calib, {"R": tilted.R, "t": tilted.t})["origin"] == "other"


def test_point_from_clicks(synthetic_calib):
    tri = base_triangulator(synthetic_calib)
    p = np.array([20.0, -10.0, 260.0])
    pa, pb = project_both(tri, [p])
    raw, err = point_from_clicks(tri, pa[0], pb[0])
    assert err is None and raw == pytest.approx(p.tolist(), abs=1e-6)
    # left in A, right in B: two different places whose rays only intersect
    # BEHIND the cameras -> rejected instead of returning nonsense
    raw, err = point_from_clicks(tri, (40, 240), (600, 240))
    assert raw is None and "not the same physical point" in err


# --- saving with backup ---

def test_store_steps_and_backup(tmp_path, monkeypatch, synthetic_calib):
    monkeypatch.setenv("PS3EYE_DATA_DIR", str(tmp_path))
    with pytest.raises(ValueError):
        calibration_store.apply_stereo([[1, 0, 0]] * 3, [0, 0, 0], "cam_a")
    calibration_store.apply_intrinsic("a", synthetic_calib["camA"]["K"], [0] * 5, [640, 480])
    calibration_store.apply_intrinsic("b", synthetic_calib["camB"]["K"], [0] * 5, [320, 240])
    calib = calibration_store.load()
    assert calib["image_size"] == [640, 480] and calib["cam_res"] == "LARGE"
    assert calib["camB"]["image_size"] == [320, 240]
    calibration_store.apply_stereo(synthetic_calib["R"], synthetic_calib["T"], "cam_a")
    calibration_store.apply_world({"R": np.eye(3).tolist(), "t": [1, 2, 3]}, "cam_a")
    assert calibration_store.status(calibration_store.load()) == {
        "intrinsic_a": True, "intrinsic_b": True, "stereo": True, "world": True, "stereo_other_cameras": False,
    }
    calibration_store.apply_world(None, "cam_a")
    assert "world" not in calibration_store.load()
    restored = calibration_store.restore_backup()  # state before the removal
    assert restored["world"]["t"] == [1, 2, 3]
    assert json.loads(paths.calibration_file("dual").read_text())["world"]["t"] == [1, 2, 3]


def test_screen_points_keep_their_place_when_the_coordinate_system_changes(tmp_path, monkeypatch, synthetic_calib):
    """Screen points are output coordinates: a new pair calibration, a new world origin or
    its removal convert them so that they keep their place relative to camera A; the
    screens and the Unity link stay. New intrinsics leave them as they are."""
    from ps3eye.common import screens_store
    from ps3eye.common.screens import ScreenLayout
    from ps3eye.dual.triangulate import Triangulator

    monkeypatch.setenv("PS3EYE_DATA_DIR", str(tmp_path))
    calibration_store.apply_intrinsic("a", synthetic_calib["camA"]["K"], [0] * 5, [640, 480])
    calibration_store.apply_intrinsic("b", synthetic_calib["camB"]["K"], [0] * 5, [640, 480])
    calibration_store.apply_stereo(synthetic_calib["R"], synthetic_calib["T"], "midpoint")
    screens_store.save("dual", ScreenLayout.model_validate({
        "points": [{"id": "p", "position_cm": (10, 20, 150)}],
        "screens": [{"id": "s", "corners": {"tl": "p"}}],
        "unity": {"project_path": "D:/U"},
    }))

    def raw_a():  # the point in camera A's own frame - what must not change
        calib = calibration_store.load()
        p = screens_store.load("dual").points[0].position_cm
        return Triangulator(calib, "midpoint").world_to_raw(p).flatten()

    before = raw_a()
    calibration_store.apply_intrinsic("a", synthetic_calib["camA"]["K"], [0] * 5, [640, 480])
    assert screens_store.load("dual").points[0].position_cm == (10, 20, 150)
    calibration_store.apply_world({"R": np.eye(3).tolist(), "t": [1, 2, 3]}, "midpoint")
    assert raw_a() == pytest.approx(before, abs=0.01)
    assert screens_store.load("dual").points[0].position_cm != (10, 20, 150)
    calibration_store.apply_world(None, "midpoint")
    assert raw_a() == pytest.approx(before, abs=0.01)
    # camera B moved: with the origin between the cameras the numbers change, the place to A does not
    T = (np.array(synthetic_calib["T"], float) * 1.5).tolist()
    calibration_store.apply_stereo(synthetic_calib["R"], T, "midpoint")
    assert raw_a() == pytest.approx(before, abs=0.01)
    layout = screens_store.load("dual")
    assert len(layout.screens) == 1 and layout.unity.project_path == "D:/U"
