import math

import numpy as np
import pytest
from pydantic import ValidationError

from ps3eye.common.screens import (
    ScreenLayout, adjust, fit_rectangle, screen_size_cm, solve_layout,
)

W24, H24 = screen_size_cm(24, (16, 9))


def layout(points, screens, **extra):
    return ScreenLayout.model_validate({
        "points": [{"id": k, "position_cm": v} for k, v in points.items()],
        "screens": screens,
        **extra,
    })


def frontal_corners(center=(0.0, 0.0, 100.0), w=W24, h=H24):
    """A screen facing the cameras (viewer at the origin looks along +Z)."""
    cx, cy, cz = center
    return {"tl": (cx - w / 2, cy + h / 2, cz), "tr": (cx + w / 2, cy + h / 2, cz),
            "bl": (cx - w / 2, cy - h / 2, cz), "br": (cx + w / 2, cy - h / 2, cz)}


def test_screen_size():
    w, h = screen_size_cm(24, (16, 9))
    assert math.hypot(w, h) == pytest.approx(24 * 2.54)
    assert w / h == pytest.approx(16 / 9)


def test_fit_three_corners_frontal():
    c = frontal_corners()
    pose, residual = fit_rectangle({k: np.array(c[k]) for k in ("tl", "tr", "bl")}, W24, H24)
    assert residual == pytest.approx(0.0, abs=1e-9)
    assert pose.center == pytest.approx([0, 0, 100])
    assert pose.right == pytest.approx([1, 0, 0])
    assert pose.up == pytest.approx([0, 1, 0])
    assert pose.into == pytest.approx([0, 0, 1])  # away from the viewer at the origin
    assert pose.corner("br") == pytest.approx(c["br"])


def test_fit_keeps_known_size_with_noisy_corners():
    c = frontal_corners()
    noisy = {"tl": np.array(c["tl"]) + [-1, 1, 0], "tr": np.array(c["tr"]) + [1, 1, 0],
             "bl": np.array(c["bl"]) + [-1, -1, 0], "br": np.array(c["br"]) + [1, -1, 0]}  # 2 cm too big
    pose, residual = fit_rectangle(noisy, W24, H24)
    assert pose.width == W24 and pose.center == pytest.approx([0, 0, 100])
    assert residual == pytest.approx(math.sqrt(2))


def _rot(axis, deg):
    """Rotation matrix about a unit axis (Rodrigues)."""
    a = np.asarray(axis, dtype=float) / np.linalg.norm(axis)
    K = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    t = math.radians(deg)
    return np.eye(3) + math.sin(t) * K + (1 - math.cos(t)) * K @ K


def posed_corners(R, center=(0.0, 0.0, 100.0), w=W24, h=H24):
    """Corners of a screen with frame R (columns right, up, into) at center."""
    c = np.asarray(center, dtype=float)
    signs = {"tl": (-1, 1), "tr": (1, 1), "bl": (-1, -1), "br": (1, -1)}
    return {n: tuple(c + R[:, 0] * sx * w / 2 + R[:, 1] * sy * h / 2) for n, (sx, sy) in signs.items()}


def solve_two(corners, pair, extra_screens=(), extra_points=None):
    points = {n: corners[n] for n in pair} | (extra_points or {})
    screens = [*extra_screens, {"id": "s", "name": "S", "corners": {n: n for n in pair}}]
    return solve_layout(layout(points, screens)).screens[-1]


@pytest.mark.parametrize("pair", [("tl", "br"), ("tr", "bl"), ("tl", "tr"), ("bl", "br")])
def test_two_corners_upright_screen(pair):
    # turned 30 degrees about the vertical: every pair of opposite corners or a top/bottom edge places it
    R = _rot([0, 1, 0], 30)
    s = solve_two(posed_corners(R), pair)
    assert s.error is None and s.method == "upright" and s.level_from == ""
    assert s.pose.center == pytest.approx([0, 0, 100], abs=1e-6)
    assert s.pose.right == pytest.approx(R[:, 0], abs=1e-9)
    assert s.pose.up == pytest.approx([0, 1, 0], abs=1e-9)
    assert s.pose.into == pytest.approx(R[:, 2], abs=1e-9)
    assert s.residual_cm == pytest.approx(0, abs=1e-6)


def test_height_noise_does_not_tilt_a_diagonal_screen():
    c = dict(frontal_corners())
    c["tl"] = (c["tl"][0], c["tl"][1] + 1.0, c["tl"][2])  # 1 cm measurement error in height
    s = solve_two(c, ("tl", "br"))
    assert s.pose.up == pytest.approx([0, 1, 0]) and s.pose.into == pytest.approx([0, 0, 1])
    assert s.pose.center == pytest.approx([0, 0.5, 100]) and s.residual_cm == pytest.approx(0.5)


def test_side_edge_and_wrong_corners_are_reported():
    c = frontal_corners()
    assert "door" in solve_two(c, ("tl", "bl")).error
    assert "door" in solve_two(c, ("tr", "br")).error
    swapped = {"tl": c["bl"], "br": c["tr"]}  # top measured below bottom
    assert "not above" in solve_two(swapped, ("tl", "br")).error


def test_two_corners_are_level_with_the_fitted_screens():
    # the origin camera is rolled by 4 degrees: tracking Y is not vertical, but a screen
    # measured from 3 corners shows the true up - the screen beside it stands like that one
    roll = _rot([0, 0, 1], 4)
    main = posed_corners(roll, center=roll @ np.array([0.0, 0.0, 100.0]))
    side_r = roll @ _rot([0, 1, 0], 30)
    side = posed_corners(side_r, center=roll @ np.array([60.0, 0.0, 90.0]))
    fitted = {"id": "m", "name": "Main", "corners": {"tl": "m_tl", "tr": "m_tr", "bl": "m_bl"}}
    s = solve_two(side, ("tl", "br"), [fitted], {f"m_{n}": main[n] for n in ("tl", "tr", "bl")})
    assert s.error is None and s.level_from == "Main"
    assert s.pose.up == pytest.approx(side_r[:, 1], abs=1e-9)
    assert s.pose.right == pytest.approx(side_r[:, 0], abs=1e-9)
    # without the fitted screen it stands vertical in the tracking axes: off by the camera's roll only
    alone = solve_two(side, ("tl", "br"))
    assert alone.level_from == "" and alone.pose.up == pytest.approx([0, 1, 0])
    assert math.degrees(math.acos(alone.pose.up @ side_r[:, 1])) == pytest.approx(4)


FRONT = {"id": "front", "corners": {"tl": "tl", "tr": "tr", "bl": "bl", "br": "br"}}


@pytest.mark.parametrize("angle, center, into", [
    (180.0, [W24, 0, 100], [0, 0, 1]),                    # flat continuation
    (90.0, [W24 / 2, 0, 100 - W24 / 2], [1, 0, 0]),        # inside corner: faces left, towards the viewer
    (270.0, [W24 / 2, 0, 100 + W24 / 2], [-1, 0, 0]),      # outside corner (box): faces outwards
])
def test_attach_left_edge_to_right_edge(angle, center, into):
    screens = [FRONT, {"id": "side", "attach": {"screen": "front", "edge": "left", "to_edge": "right",
                                                "angle_deg": angle}}]
    side = solve_layout(layout(frontal_corners(), screens)).screens[1]
    assert side.error is None and side.method == "attach" and not side.warnings
    assert side.pose.center == pytest.approx(center, abs=1e-6)
    assert side.pose.into == pytest.approx(into, abs=1e-9)
    assert side.pose.up == pytest.approx([0, 1, 0], abs=1e-9)
    # its left edge lies on the right edge of the front screen
    assert side.pose.corner("tl") == pytest.approx(frontal_corners()["tr"], abs=1e-6)


def test_attach_other_edges_and_sizes():
    screens = [FRONT,
               {"id": "top", "diagonal_in": 27, "attach": {"screen": "front", "edge": "bottom", "to_edge": "top"}},
               {"id": "flip", "attach": {"screen": "front", "edge": "right", "to_edge": "right", "angle_deg": 90}}]
    front, top, flip = solve_layout(layout(frontal_corners(), screens)).screens
    w27, h27 = screen_size_cm(27, (16, 9))
    assert top.pose.center == pytest.approx([0, H24 / 2 + h27 / 2, 100], abs=1e-6)  # edge middles on each other
    assert top.pose.into == pytest.approx([0, 0, 1], abs=1e-9)
    assert any("upside down" in w for w in flip.warnings)  # right on right only works upside down


def test_attached_screen_follows_the_fine_adjustment_of_its_screen():
    screens = [dict(FRONT), {"id": "side", "attach": {"screen": "front", "edge": "left", "to_edge": "right"}}]
    before = solve_layout(layout(frontal_corners(), screens)).screens[1].pose.center
    screens[0]["offset_cm"] = (0.0, 5.0, 0.0)
    screens[1]["offset_cm"] = (1.0, 0.0, 0.0)  # its own adjustment: along its own right axis
    after = solve_layout(layout(frontal_corners(), screens)).screens[1].pose.center
    assert after == pytest.approx(before + np.array([1.0, 5.0, 0.0]))


def test_attach_circle_is_reported():
    screens = [{"id": "a", "attach": {"screen": "b"}}, {"id": "b", "attach": {"screen": "a"}}]
    solved = solve_layout(layout({}, screens))
    assert all(s.pose is None and "circle" in s.error for s in solved.screens)


def test_user_corner_setup():
    """The real setup: Asus measured with 3 corners (it runs away from the cameras),
    the Samsung faces the cameras, its left edge sits on the Asus' right edge (outside corner)."""
    points = {"top": (70.8, -65.7, 293.9), "bottom": (69.0, -96.8, 291.3), "asus": (89.4, -72.3, 347.2)}
    screens = [
        {"id": "asus", "name": "Asus", "corners": {"tl": "asus", "tr": "top", "br": "bottom"}},
        {"id": "samsung", "name": "Samsung", "display": 1,
         "attach": {"screen": "asus", "edge": "left", "to_edge": "right", "angle_deg": 270}},
    ]
    solved = solve_layout(layout(points, screens))
    asus, samsung = solved.screens
    assert asus.error is None and samsung.error is None and not samsung.warnings
    assert asus.residual_cm < 3
    assert asus.pose.into[0] > 0.8          # Asus faces to the left (-X)
    to_cameras = -samsung.pose.center / np.linalg.norm(samsung.pose.center)
    assert -samsung.pose.into @ to_cameras > 0.9  # Samsung faces the cameras
    assert samsung.pose.corner("tr")[0] > samsung.pose.corner("tl")[0] + 40  # extends to the right
    assert abs(asus.pose.into @ samsung.pose.into) < 1e-9  # 90 degrees between the screens


def test_adjust_offset_and_rotation():
    c = frontal_corners()
    pose, _ = fit_rectangle({k: np.array(v) for k, v in c.items()}, W24, H24)
    moved = adjust(pose, (2.0, -1.0, 3.0), (0.0, 0.0, 0.0))
    assert moved.center == pytest.approx([2, -1, 97])  # +3 towards the viewer = -Z
    turned = adjust(pose, (0.0, 0.0, 0.0), (90.0, 0.0, 0.0))
    assert turned.up == pytest.approx([0, 1, 0])
    assert abs(turned.into[0]) == pytest.approx(1.0)


def test_validation():
    with pytest.raises(ValidationError, match="unknown point"):
        layout({}, [{"id": "s", "corners": {"tl": "nope"}}])
    with pytest.raises(ValidationError, match="unique"):
        layout({"a": (0, 0, 0)}, [{"id": "s"}, {"id": "s"}])
    with pytest.raises(ValidationError, match="another existing screen"):
        layout({}, [{"id": "s", "attach": {"screen": "s"}}])
    with pytest.raises(ValidationError, match="no measured corners"):
        layout({"a": (0, 0, 0)}, [{"id": "o"}, {"id": "s", "corners": {"tl": "a"}, "attach": {"screen": "o"}}])


def test_missing_corners():
    c = frontal_corners()
    solved = solve_layout(layout(c, [
        {"id": "s", "corners": {"tl": "tl", "tr": "tr", "bl": "bl"}},
        {"id": "empty"},
    ]))
    assert solved.screens[1].pose is None and "at least two" in solved.screens[1].error
