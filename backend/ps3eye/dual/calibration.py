"""Calibration maths of the two-camera variant, without cameras/windows.

  - intrinsics per camera (calibrateCamera) from checkerboard captures
  - extrinsics A<->B (stereoCalibrate with fixed intrinsics)
  - world origin: axes from edge clicks (intersection of two planes, no point
    correspondence between the images needed), origin, R_w/t_w construction
"""

import math
from dataclasses import dataclass, field

import cv2
import numpy as np

from .triangulate import Triangulator

CORNER_CRITERIA = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.001)
STEREO_CRITERIA = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 100, 1e-6)
# cornerSubPix half window: 0.5 x distance to the nearest corner, within these bounds (px).
# Rendered oblique boards: best at 0.4-0.5, off by pixels from ~0.6 (fixed 11: up to 5 px).
SUBPIX_HALF_MAX = 11
SUBPIX_HALF_MIN = 2
SUBPIX_WINDOW_SHARE = 0.5

# --- checkerboard --------------------------------------------------------------------


def make_object_points(board_size, square_cm) -> np.ndarray:
    """3D corner points of the board (z=0). calibrateCamera strictly requires float32."""
    cols, rows = board_size
    objp = np.zeros((cols * rows, 3), np.float32)
    objp[:, :2] = np.mgrid[0:cols, 0:rows].T.reshape(-1, 2) * square_cm
    return objp


def subpix_half_window(corners: np.ndarray, board_size) -> int:
    """Half size of the cornerSubPix window: at most SUBPIX_HALF_MAX, but well below the
    distance to the next corner - a window reaching into the neighbouring corners pulls
    the result off by pixels (small or obliquely seen squares, e.g. a board metres away).
    The window is an axis-aligned square, so the distance is max(|dx|, |dy|), to every corner."""
    pts = corners.reshape(-1, 2).astype(np.float64)
    if len(pts) < 2:
        return SUBPIX_HALF_MAX
    gaps = np.abs(pts[:, None, :] - pts[None, :, :]).max(axis=2)
    np.fill_diagonal(gaps, np.inf)
    return int(np.clip(SUBPIX_WINDOW_SHARE * gaps.min(), SUBPIX_HALF_MIN, SUBPIX_HALF_MAX))


def find_corners(gray: np.ndarray, board_size, fast: bool = True) -> np.ndarray | None:
    """Inner corners with subpixel refinement, or None. fast=True aborts quickly
    without a board in the image (live detection), like FAST_CHECK in OpenCV."""
    flags = cv2.CALIB_CB_ADAPTIVE_THRESH + cv2.CALIB_CB_NORMALIZE_IMAGE
    if fast:
        flags += cv2.CALIB_CB_FAST_CHECK
    found, corners = cv2.findChessboardCorners(gray, tuple(board_size), flags=flags)
    if not found:
        return None
    half = subpix_half_window(corners, board_size)
    return cv2.cornerSubPix(gray, corners, (half, half), (-1, -1), CORNER_CRITERIA)


def board_outline(corners: np.ndarray, board_size) -> list[list[float]]:
    """The 4 outer inner corners (for showing positions already captured)."""
    cols, rows = board_size
    pts = corners.reshape(-1, 2)
    idx = [0, cols - 1, cols * rows - 1, cols * (rows - 1)]
    return [[float(pts[i, 0]), float(pts[i, 1])] for i in idx]


def is_symmetric_board(board_size) -> bool:
    """True if the board looks the same turned by 180 degrees (inner corner counts both odd
    or both even). findChessboardCorners then numbers the corners from whichever end the
    image suggests - the two cameras can start at opposite physical corners."""
    cols, rows = board_size
    return (cols + rows) % 2 == 0


def corner_shift(a: np.ndarray, b: np.ndarray) -> float:
    """Mean distance in pixels between the corresponding corners of two detections of
    the board (inf for different boards) - how far it moved or tilted in the image.
    A detection numbered from the other end (symmetric board) counts as the same pose."""
    a, b = a.reshape(-1, 2), b.reshape(-1, 2)
    if a.shape != b.shape:
        return math.inf
    return float(min(np.mean(np.linalg.norm(a - b, axis=1)), np.mean(np.linalg.norm(a[::-1] - b, axis=1))))


def coverage(outlines: list[list[list[float]]], size: tuple[int, int], grid=(4, 3)) -> float:
    """Share of the image cells (4x3 grid) a board has already been in - good
    intrinsics need captures right into the corners (distortion!)."""
    w, h = size
    hit = set()
    for outline in outlines:
        for x, y in outline:
            hit.add((min(int(x / w * grid[0]), grid[0] - 1), min(int(y / h * grid[1]), grid[1] - 1)))
    return len(hit) / (grid[0] * grid[1])


@dataclass
class IntrinsicResult:
    rms: float
    K: list
    dist: list
    image_size: list
    per_view: list[float]  # reprojection error per capture (px) - a bad capture stands out


def calibrate_intrinsic(image_points: list[np.ndarray], board_size, square_cm, image_size) -> IntrinsicResult:
    objp = make_object_points(board_size, square_cm)
    rms, K, dist, *_rest, per_view = cv2.calibrateCameraExtended(
        [objp] * len(image_points), image_points, tuple(image_size), None, None)
    return IntrinsicResult(float(rms), K.tolist(), np.asarray(dist).flatten().tolist(), list(image_size),
                           np.asarray(per_view).flatten().tolist())


@dataclass
class StereoResult:
    rms: float
    R: list
    T: list
    baseline_cm: float
    per_view: list[float]  # reprojection error per capture (px, the worse of both cameras)
    reordered: int = 0  # captures whose camera-B corners were numbered from the other end


# a relative pose "agrees" with another within this rotation / share of the baseline
AGREE_DEG = 5.0
AGREE_BASELINE = 0.1


def _board_pose(objp, corners, K, dist) -> tuple[np.ndarray, np.ndarray]:
    _ok, rvec, tvec = cv2.solvePnP(objp, corners, K, dist, flags=cv2.SOLVEPNP_IPPE)
    return cv2.Rodrigues(rvec)[0], tvec.reshape(3)


def _pose_distance(p, q) -> tuple[float, float]:
    """(rotation angle in degrees, translation difference as share of the baseline)."""
    (R1, t1), (R2, t2) = p, q
    angle = math.degrees(math.acos(np.clip((np.trace(R1 @ R2.T) - 1) / 2, -1, 1)))
    return angle, float(np.linalg.norm(t1 - t2) / max(np.linalg.norm(t2), 1e-9))


def align_corner_order(points_a, points_b, board_size, square_cm, K_a, d_a, K_b, d_b) -> tuple[list, int]:
    """For a symmetric board, number camera B's corners from the same physical corner
    as camera A's: per capture both orders of B give a relative pose B<-A; the order
    matching the pose most captures agree on is kept. Returns (points_b, reversed count)."""
    if not is_symmetric_board(board_size) or not points_a:
        return list(points_b), 0
    objp = make_object_points(board_size, square_cm)
    candidates = []  # per capture: [(R, t) with B as found, (R, t) with B reversed]
    for pa, pb in zip(points_a, points_b):
        Ra, ta = _board_pose(objp, pa, K_a, d_a)
        row = []
        for corners in (pb, pb[::-1]):
            Rb, tb = _board_pose(objp, np.ascontiguousarray(corners), K_b, d_b)
            R = Rb @ Ra.T
            row.append((R, tb - R @ ta))
        candidates.append(row)

    def agrees(p, q) -> bool:
        angle, shift = _pose_distance(p, q)
        return angle < AGREE_DEG and shift < AGREE_BASELINE

    def support(pose) -> int:
        return sum(any(agrees(c, pose) for c in row) for row in candidates)

    reference = max((c for row in candidates for c in row), key=support)

    def score(pose) -> float:
        angle, shift = _pose_distance(pose, reference)
        return angle + 100.0 * shift

    aligned, flipped = [], 0
    for pb, (as_found, reversed_) in zip(points_b, candidates):
        if score(reversed_) < score(as_found):
            aligned.append(np.ascontiguousarray(pb[::-1]))
            flipped += 1
        else:
            aligned.append(pb)
    return aligned, flipped


def calibrate_stereo(points_a, points_b, board_size, square_cm, calib: dict, image_size) -> StereoResult:
    """Relative pose of B to A with fixed intrinsics - also works with cameras
    at ~90 degrees to each other (no rectification, only correspondences)."""
    objp = make_object_points(board_size, square_cm)
    K_a = np.array(calib["camA"]["K"], dtype=np.float64)
    d_a = np.array(calib["camA"]["dist"], dtype=np.float64)
    K_b = np.array(calib["camB"]["K"], dtype=np.float64)
    d_b = np.array(calib["camB"]["dist"], dtype=np.float64)
    points_b, reordered = align_corner_order(points_a, points_b, board_size, square_cm, K_a, d_a, K_b, d_b)
    out = cv2.stereoCalibrateExtended(
        [objp] * len(points_a), points_a, points_b, K_a, d_a, K_b, d_b, tuple(image_size), None, None,
        flags=cv2.CALIB_FIX_INTRINSIC, criteria=STEREO_CRITERIA,
    )
    rms, R, T, per_view = out[0], out[5], np.asarray(out[6]).flatten(), np.asarray(out[-1])
    return StereoResult(float(rms), R.tolist(), T.tolist(), float(np.linalg.norm(T)),
                        per_view.reshape(len(points_a), -1).max(axis=1).tolist(), reordered)


def rms_quality(rms: float) -> str:
    """Rough rating of the reprojection error for the UI."""
    return "good" if rms < 0.5 else "ok" if rms < 1.0 else "poor"


# --- world origin -------------------------------------------------------------------

MIN_AXIS_LENGTH_CM = 20.0
WARN_AXIS_LENGTH_CM = 50.0
# degeneracy thresholds (determined from a random sweep)
MIN_CLICK_SPREAD_DEG = 2.0
WARN_CLICK_SPREAD_DEG = 5.0
MIN_PLANE_ANGLE_DEG = 10.0
WARN_PLANE_ANGLE_DEG = 25.0

# the click order IN CAMERA A determines the sign of the axis
AXIS_CLICK_HINTS = {
    "X": ("left", "right"),
    "Y": ("bottom", "top"),
    "Z": ("near camera A", "far from camera A"),
}

# camera A's own axes in raw coordinates (OpenCV: Y points DOWN -> "up" is -Y)
CAMERA_AXES = {
    "X": np.array([1.0, 0.0, 0.0]),
    "Y": np.array([0.0, -1.0, 0.0]),
    "Z": np.array([0.0, 0.0, 1.0]),
}
# (primary, secondary): primary stays exact, secondary is orthogonalised
AXIS_PAIRS = {"XY": ("Y", "X"), "XZ": ("X", "Z"), "YZ": ("Y", "Z")}


def base_triangulator(calib: dict) -> Triangulator:
    """Triangulator without world origin - clicks are needed in raw camera-A
    coordinates, the system R_w/t_w are built in."""
    return Triangulator({k: v for k, v in calib.items() if k != "world"}, origin_mode="cam_a")


def _ray(pt, K, dist) -> np.ndarray:
    undist = cv2.undistortPoints(np.array([[[float(pt[0]), float(pt[1])]]], dtype=np.float64), K, dist)
    v = np.array([undist[0, 0, 0], undist[0, 0, 1], 1.0])
    return v / np.linalg.norm(v)


@dataclass
class AxisResult:
    direction: list | None
    length_cm: float | None
    distance_cm: list | None  # distance of both edge points to camera A
    spread_a_deg: float
    spread_b_deg: float
    plane_angle_deg: float
    error: str | None = None
    warnings: list[str] = field(default_factory=list)


def axis_from_edge_clicks(tri: Triangulator, pts_a, pts_b) -> AxisResult:
    """Direction of a straight edge from 2 clicks per camera (in camera B
    anywhere on the same edge): per camera the 2 rays span a plane, the edge is
    the intersection of both planes. Sign/length from the intersections of the
    camera-A rays with camera B's plane."""
    r0 = _ray(pts_a[0], tri.K_a, tri.dist_a)
    r1 = _ray(pts_a[1], tri.K_a, tri.dist_a)
    s0 = _ray(pts_b[0], tri.K_b, tri.dist_b)
    s1 = _ray(pts_b[1], tri.K_b, tri.dist_b)
    na_raw, nb_raw = np.cross(r0, r1), np.cross(s0, s1)
    spread_a = float(np.degrees(np.arcsin(np.clip(np.linalg.norm(na_raw), 0.0, 1.0))))
    spread_b = float(np.degrees(np.arcsin(np.clip(np.linalg.norm(nb_raw), 0.0, 1.0))))

    def fail(text, plane=0.0):
        return AxisResult(None, None, None, spread_a, spread_b, plane, text)

    if spread_a < MIN_CLICK_SPREAD_DEG or spread_b < MIN_CLICK_SPREAD_DEG:
        which = "A" if spread_a < spread_b else "B"
        return fail(
            f"The two clicks in camera {which} are too close together ({min(spread_a, spread_b):.1f}°) - "
            "either the edge points almost straight at that camera, or the clicks were too close."
        )
    n_a = na_raw / np.linalg.norm(na_raw)
    nb_cam = nb_raw / np.linalg.norm(nb_raw)
    n_b = tri.R.T @ nb_cam  # B's plane in the A system: (R^T nb).X_a + nb.T = 0
    offset = float(nb_cam @ tri.T.flatten())
    plane = float(np.degrees(np.arccos(np.clip(abs(float(n_a @ n_b)), 0.0, 1.0))))
    if plane < MIN_PLANE_ANGLE_DEG:
        return fail(
            f"The edge lies almost in a plane through both cameras (plane angle {plane:.1f}°) - "
            "its direction cannot be determined. Use an edge running differently.",
            plane,
        )
    points = []
    for r in (r0, r1):
        denom = float(n_b @ r)
        if abs(denom) < 1e-9:
            return fail("A viewing ray runs parallel to the other camera's plane.", plane)
        points.append((-offset / denom) * r)
    p0, p1 = points
    if p0[2] <= 0.0 or p1[2] <= 0.0:
        return fail("The edge ends up behind a camera - probably a different edge was clicked in camera B.", plane)
    d = p1 - p0
    length = float(np.linalg.norm(d))
    if length < 1e-9:
        return fail("Both points coincide.", plane)
    if length < MIN_AXIS_LENGTH_CM:
        return fail(
            f"Edge too short ({length:.0f} cm, at least {MIN_AXIS_LENGTH_CM:.0f} cm) - pixel noise would dominate "
            "the direction. Click points further apart.",
            plane,
        )
    warnings = []
    if length < WARN_AXIS_LENGTH_CM:
        warnings.append(f"Edge only {length:.0f} cm long - a longer edge would be clearly more accurate.")
    if plane < WARN_PLANE_ANGLE_DEG:
        warnings.append(f"Plane angle only {plane:.1f}° - usable, an edge across both cameras would be better.")
    if min(spread_a, spread_b) < WARN_CLICK_SPREAD_DEG:
        warnings.append("The edge covers little of one image - a closer/larger edge would be more accurate.")
    return AxisResult(
        (d / length).tolist(), length, [float(np.linalg.norm(p0)), float(np.linalg.norm(p1))],
        spread_a, spread_b, plane, None, warnings,
    )


def point_from_clicks(tri: Triangulator, pt_a, pt_b) -> tuple[list | None, str | None]:
    """The same physical point in both images -> 3D (raw camera A). If it is not
    in front of both cameras, almost certainly not the same point was hit."""
    depth_a, depth_b = tri.camera_depths(pt_a, pt_b)
    if depth_a <= 0.0 or depth_b <= 0.0:
        return None, "These clicks do not give a point in front of both cameras - probably not the same physical point."
    return tri.triangulate_raw(pt_a, pt_b).flatten().tolist(), None


@dataclass
class WorldFrame:
    R: list
    t: list
    axis_angle_deg: float | None  # measured angle between both axes (only if both were clicked)
    camera_tilt_deg: float | None  # deviation of an adopted camera axis
    warnings: list[str]


def build_world_frame(pair: str, axes: dict, origin: dict) -> WorldFrame:
    """R_w/t_w from two axes and an origin.

    axes: {"X": [dx,dy,dz] | None (= camera-A axis), ...} for the two axes of
    the pair; directions in raw camera-A coordinates.
    origin: {"mode": "point", "raw": [x,y,z]} | {"mode": "manual", "xyz": [..]}
    (in the NEW axes, relative to camera A) | {"mode": "camera"}.
    """
    primary_name, secondary_name = AXIS_PAIRS[pair]
    vec = {}
    clicked = {}
    for name in (primary_name, secondary_name):
        given = axes.get(name)
        clicked[name] = given is not None
        v = np.array(given, dtype=np.float64) if given is not None else CAMERA_AXES[name]
        vec[name] = v / np.linalg.norm(v)
    primary = vec[primary_name]
    angle = float(np.degrees(np.arccos(np.clip(np.dot(primary, vec[secondary_name]), -1.0, 1.0))))
    off = abs(angle - 90.0)
    warnings = []
    axis_angle = camera_tilt = None
    if clicked[primary_name] and clicked[secondary_name]:
        axis_angle = angle
        if off > 15.0:
            warnings.append(
                f"Measured angle {primary_name}/{secondary_name} is {angle:.1f}° (ideal 90°) - at least one axis "
                "is measured wrongly. Better start over, otherwise all coordinates will be skewed."
            )
        elif off > 5.0:
            warnings.append(f"Measured angle {primary_name}/{secondary_name} is {angle:.1f}° - axes are slightly off.")
    elif clicked[primary_name] or clicked[secondary_name]:
        camera_tilt = off  # = how crooked camera A hangs, straightened via Gram-Schmidt

    secondary = vec[secondary_name] - np.dot(vec[secondary_name], primary) * primary
    norm = np.linalg.norm(secondary)
    if norm < 1e-6:
        raise ValueError(f"{primary_name} and {secondary_name} axis are (almost) parallel")
    secondary /= norm
    have = {primary_name: primary, secondary_name: secondary}
    # 3rd axis via cross product - order chosen so that with the camera's
    # standard axes exactly the third camera axis (and thus R_w = identity) results
    if "Z" not in have:
        x, y = have["X"], have["Y"]
        z = np.cross(y, x)
    elif "Y" not in have:
        x, z = have["X"], have["Z"]
        y = np.cross(x, z)
    else:
        y, z = have["Y"], have["Z"]
        x = np.cross(z, y)
    # Y column negated: triangulate.py flips Y once more at the end (OpenCV Y down -> Y up)
    R_w = np.column_stack([x, -y, z])

    mode = origin.get("mode", "camera")
    if mode == "point":
        t_w = np.array(origin["raw"], dtype=np.float64)
    elif mode == "manual":
        ox, oy, oz = (float(v) for v in origin["xyz"])
        t_w = x * ox + y * oy + z * oz
    else:
        t_w = np.zeros(3)
    return WorldFrame(R_w.tolist(), t_w.tolist(), axis_angle, camera_tilt, warnings)


def camera_world_frame(calib: dict, role: str) -> WorldFrame:
    """R_w/t_w that put the origin into a camera and adopt its axes. Camera B:
    X_a = R^T (X_b - T), so its axes are the columns of R^T and its centre is -R^T T."""
    if role == "a":
        return WorldFrame(np.eye(3).tolist(), [0.0, 0.0, 0.0], None, None, [])
    R = np.array(calib["R"], dtype=np.float64)
    T = np.array(calib["T"], dtype=np.float64).reshape(3)
    return WorldFrame(R.T.tolist(), (-R.T @ T).tolist(), None, None, [])


def _camera_offset(tri: Triangulator, role: str) -> dict:
    """Where a camera is and how it is turned in the output system of tri.
    Yaw: gaze towards +X, pitch: gaze upwards, roll: its right side upwards."""
    rot = np.eye(3) if role == "a" else tri.R.T
    position = tri.cam_a_pos_cm if role == "a" else tri.cam_b_pos_cm
    right, down, forward = (tri.R_w.T @ rot[:, i] for i in range(3))
    yaw = np.arctan2(forward[0], forward[2])
    pitch = np.arcsin(np.clip(-forward[1], -1.0, 1.0))  # raw Y points down
    roll = np.arctan2(-right[1], down[1])
    return {"offset_cm": list(position), "angles_deg": np.degrees([yaw, pitch, roll]).tolist()}


def _is_origin(offset: dict) -> bool:
    return bool(np.allclose(offset["offset_cm"], 0.0, atol=1e-3) and np.allclose(offset["angles_deg"], 0.0, atol=1e-3))


def world_report(calib: dict, world: dict | None, origin_mode: str = "cam_a") -> dict:
    """Camera positions in the (new) world system - to measure in the room; if
    especially the height difference does not match, an axis was clicked
    wrongly. Deliberately computed with a real triangulator (= as in operation).

    pair: camera B seen from camera A in A's own axes, independent of the world origin.
    origin: "cam_a"/"cam_b" if the system is exactly that camera's, otherwise "other"."""
    c = {k: v for k, v in calib.items() if k != "world"}
    if world is not None:
        c["world"] = world
    tri = Triangulator(c, origin_mode=origin_mode)
    a, b = tri.cam_a_pos_cm, tri.cam_b_pos_cm
    to_origin = {role: _camera_offset(tri, role) for role in "ab"}
    origin = next((f"cam_{role}" for role in "ab" if _is_origin(to_origin[role])), "other")
    return {
        "camera_a": list(a), "camera_b": list(b), "height_difference_cm": b[1] - a[1],
        "pair": _camera_offset(base_triangulator(calib), "b"),
        "origin": origin, "a_to_origin": to_origin["a"], "b_to_origin": to_origin["b"],
    }
