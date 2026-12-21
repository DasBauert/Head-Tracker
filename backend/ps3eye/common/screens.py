"""Screens: the physical monitors as rectangles in the tracking coordinate
system - the basis of the Unity scene (head-coupled perspective).

Coordinates are the variant's output system in cm: X right, Y up, Z forward
(away from the cameras). These are exactly Unity's axes; the Unity scene uses
1 unit = 1 m, i.e. Unity position = tracking cm / 100.

Every screen has its own frame: right, up and `into` = right x up (into the
screen, away from the viewer). The off-axis projection in Unity uses the same
convention (camera looks along `into`).

A screen has its known size (diagonal in inches + aspect ratio) and is placed
either
  - from measured points (tracking cm) assigned to its corners (top-left/
    top-right/bottom-left/bottom-right as the viewer sees it): 3 or 4 corners ->
    the rectangle is fitted to them (Kabsch); 2 opposite corners or the top/
    bottom edge -> the screen is assumed upright: it stands like the screens
    measured from 3+ corners (same up), else vertical in the tracking axes; or
  - attached to another screen: one of its edges on an edge of the other one
    (edge middles on each other) at an angle - no measured points needed.
Afterwards a fine adjustment in the screen's own frame (offset right/up/towards
the viewer, yaw/pitch/roll about its axes) is applied - for bezel gaps and small
offsets. Screens attached to it follow it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator

Corner = Literal["tl", "tr", "bl", "br"]
Edge = Literal["left", "right", "top", "bottom"]
CORNERS: tuple[Corner, ...] = ("tl", "tr", "bl", "br")
# corner -> (x sign, y sign) in the screen frame
CORNER_SIGNS: dict[str, tuple[int, int]] = {"tl": (-1, 1), "tr": (1, 1), "bl": (-1, -1), "br": (1, -1)}
# edges given by two corners: name, (from, to) along the edge's axis
EDGES: dict[frozenset, str] = {
    frozenset(("tl", "bl")): "left", frozenset(("tr", "br")): "right",
    frozenset(("tl", "tr")): "top", frozenset(("bl", "br")): "bottom",
}
INCH_CM = 2.54
Id = Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MeasuredPoint(_Model):
    id: str = Id
    name: str = ""
    position_cm: tuple[float, float, float]


class Attach(_Model):
    """The screen sits with its `edge` on `to_edge` of another screen."""
    screen: str = Id
    edge: Edge = "left"
    to_edge: Edge = "right"
    # angle between both screens on the viewer's side: 180 = flat continuation,
    # < 180 = turned towards the viewer (inside corner), > 180 = outside corner (box)
    angle_deg: float = Field(180.0, ge=10.0, le=350.0)


class ScreenSpec(_Model):
    id: str = Id
    name: str = "Screen"
    diagonal_in: float = Field(24.0, gt=1.0, le=500.0)
    aspect: tuple[float, float] = (16.0, 9.0)
    corners: dict[Corner, str] = {}  # corner -> point id
    attach: Attach | None = None  # instead of corners
    display: int = Field(0, ge=0, le=7)  # Unity display index
    # fine adjustment in the screen frame: right, up, towards the viewer (cm)
    offset_cm: tuple[float, float, float] = (0.0, 0.0, 0.0)
    # yaw (about up), pitch (about right), roll (about the screen normal), degrees
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0)

    @model_validator(mode="after")
    def _check(self):
        if min(self.aspect) <= 0:
            raise ValueError("aspect ratio must be positive")
        return self


class UnityLink(_Model):
    project_path: str = ""
    # existing scene of the project the rig is set up in, e.g. "Assets/Scenes/Main.unity"
    scene_path: str = Field("", pattern=r"^$|^Assets/.+\.unity$")
    editor_path: str = ""  # Unity.exe; empty = found via the project's version


class ScreenLayout(_Model):
    points: list[MeasuredPoint] = []
    screens: list[ScreenSpec] = []
    unity: UnityLink = UnityLink()

    @model_validator(mode="after")
    def _check(self):
        point_ids = [p.id for p in self.points]
        if len(set(point_ids)) != len(point_ids):
            raise ValueError("point ids must be unique")
        screen_ids = [s.id for s in self.screens]
        if len(set(screen_ids)) != len(screen_ids):
            raise ValueError("screen ids must be unique")
        known = set(point_ids)
        for s in self.screens:
            missing = [p for p in s.corners.values() if p not in known]
            if missing:
                raise ValueError(f"screen {s.name!r}: unknown point(s) {', '.join(missing)}")
            if len(set(s.corners.values())) != len(s.corners):
                raise ValueError(f"screen {s.name!r}: one point is used for two corners")
            if s.attach is not None:
                if s.attach.screen == s.id or s.attach.screen not in screen_ids:
                    raise ValueError(f"screen {s.name!r}: it can only be attached to another existing screen")
                if s.corners:
                    raise ValueError(f"screen {s.name!r}: an attached screen has no measured corners")
        return self


# --- solved geometry ----------------------------------------------------------------


@dataclass
class ScreenPose:
    center: np.ndarray
    right: np.ndarray
    up: np.ndarray
    into: np.ndarray  # = right x up, away from the viewer
    width: float
    height: float

    def corner(self, name: str) -> np.ndarray:
        sx, sy = CORNER_SIGNS[name]
        return self.center + self.right * (sx * self.width / 2) + self.up * (sy * self.height / 2)

    def corners(self) -> dict[str, list[float]]:
        return {c: self.corner(c).tolist() for c in CORNERS}


@dataclass
class SolvedScreen:
    id: str
    name: str
    display: int
    pose: ScreenPose | None
    method: str | None = None  # "fit" | "upright" | "attach"
    # upright: names of the screens it stands like ("" = the tracking axes)
    level_from: str | None = None
    residual_cm: float | None = None  # how well the measured corners fit the known size
    error: str | None = None
    warnings: list[str] = field(default_factory=list)


@dataclass
class SolvedLayout:
    screens: list[SolvedScreen]
    warnings: list[str] = field(default_factory=list)


def screen_size_cm(diagonal_in: float, aspect: tuple[float, float]) -> tuple[float, float]:
    """Width and height of the visible area from diagonal (inches) and aspect ratio."""
    ax, ay = aspect
    d = diagonal_in * INCH_CM
    k = d / math.hypot(ax, ay)
    return ax * k, ay * k


def _unit(v: np.ndarray) -> np.ndarray | None:
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-9 else None


def fit_rectangle(points: dict[str, np.ndarray], width: float, height: float) -> tuple[ScreenPose, float]:
    """Rigid fit (Kabsch) of the rectangle of known size to >= 3 labelled corners.
    Returns the pose and the RMS distance between fitted and measured corners."""
    names = list(points)
    model = np.array([[CORNER_SIGNS[n][0] * width / 2, CORNER_SIGNS[n][1] * height / 2, 0.0] for n in names])
    world = np.array([points[n] for n in names], dtype=np.float64)
    mc, wc = model.mean(axis=0), world.mean(axis=0)
    H = (model - mc).T @ (world - wc)
    U, _S, Vt = np.linalg.svd(H)
    d = np.sign(np.linalg.det(Vt.T @ U.T)) or 1.0
    R = Vt.T @ np.diag([1.0, 1.0, d]) @ U.T  # local -> world, proper rotation
    t = wc - R @ mc
    pose = ScreenPose(center=t, right=R[:, 0], up=R[:, 1], into=R[:, 2], width=width, height=height)
    residual = float(np.sqrt(np.mean(np.sum((model @ R.T + t - world) ** 2, axis=1))))
    return pose, residual


def place_upright(given: dict[str, np.ndarray], width: float, height: float,
                  level_up: np.ndarray) -> tuple[ScreenPose, float] | str:
    """Screen from 2 measured corners, assumed upright: it stands like level_up
    says (no roll, no tilt), only its turn about level_up and its position come
    from the corners.

    - 2 opposite corners: the level part of the diagonal gives the right axis,
      the middle of the diagonal the centre. (Deriving a tilt from the corners'
      height difference is useless: 1 cm of noise would tilt the screen ~15 deg.)
    - top or bottom edge: the measured edge gives the right axis, up is level_up
      without its part along the edge.
    - left or right edge: the screen could swing about it like a door -> error.
    Returns the pose and the RMS distance of both measured corners, or an error."""
    names = sorted(given)
    edge = EDGES.get(frozenset(names))
    if edge in ("left", "right"):
        return ("One side edge is not enough: the screen could swing around it like a door. "
                "Measure a third corner or attach the screen to another one.")
    if edge is not None:  # top or bottom: left corner -> right corner
        left, right_c = ("tl", "tr") if edge == "top" else ("bl", "br")
        right = _unit(given[right_c] - given[left])
        if right is None:
            return "Both corners are the same point."
        if abs(float(right @ level_up)) > 0.87:  # more than ~60 degrees off level
            return "The measured edge is far from level - check the corner assignment or measure a third corner."
        up = _unit(level_up - float(level_up @ right) * right)
        mid = (given[left] + given[right_c]) / 2
        center = mid - up * height / 2 if edge == "top" else mid + up * height / 2
    else:  # opposite corners a -> b: (b - a) = ax * right + ay * up
        a, b = names
        ax = (CORNER_SIGNS[b][0] - CORNER_SIGNS[a][0]) * width / 2
        ay = (CORNER_SIGNS[b][1] - CORNER_SIGNS[a][1]) * height / 2
        d = given[b] - given[a]
        if float(d @ level_up) * ay <= 0:
            return "The top corner is not above the bottom one - check the corner assignment."
        right = _unit(ax * (d - float(d @ level_up) * level_up))
        if right is None:
            return "Both corners are the same point."
        up = level_up
        center = (given[a] + given[b]) / 2
    pose = ScreenPose(center=center, right=right, up=up, into=np.cross(right, up), width=width, height=height)
    residual = float(np.sqrt(np.mean([np.sum((pose.corner(n) - p) ** 2) for n, p in given.items()])))
    return pose, residual


def edge_of(pose: ScreenPose, edge: str) -> tuple[np.ndarray, np.ndarray]:
    """Middle of an edge and its axis (left/right: bottom -> top, top/bottom: left -> right)."""
    half = {"left": -pose.right * pose.width / 2, "right": pose.right * pose.width / 2,
            "top": pose.up * pose.height / 2, "bottom": -pose.up * pose.height / 2}[edge]
    return pose.center + half, (pose.up if edge in ("left", "right") else pose.right)


def attach_to(other: ScreenPose, to_edge: str, edge: str, angle_deg: float,
              width: float, height: float) -> ScreenPose:
    """Screen of the given size whose `edge` lies on `to_edge` of `other` (edge
    middles on each other), turned about that edge so that the angle between both
    screens on the viewer's side is angle_deg.

    In the plane across the edge, b = from the edge into `other` and n = its normal
    towards the viewer; the new screen extends from the edge along
    cos(angle) b + sin(angle) n and faces sin(angle) b - cos(angle) n:
    180 -> same plane, 90 -> it stands towards the viewer, 270 -> it goes behind."""
    mid, _axis = edge_of(other, to_edge)
    b = _unit(other.center - mid)
    n = -other.into
    a = math.radians(angle_deg)
    extend = math.cos(a) * b + math.sin(a) * n
    into = -(math.sin(a) * b - math.cos(a) * n)
    if edge in ("left", "right"):
        right = extend if edge == "left" else -extend
        up = np.cross(into, right)
        center = mid + extend * width / 2
    else:
        up = extend if edge == "bottom" else -extend
        right = np.cross(up, into)
        center = mid + extend * height / 2
    return ScreenPose(center=center, right=right, up=up, into=into, width=width, height=height)


def _rotation(axis: np.ndarray, deg: float) -> np.ndarray:
    a = math.radians(deg)
    x, y, z = axis
    c, s, C = math.cos(a), math.sin(a), 1 - math.cos(a)
    return np.array([
        [c + x * x * C, x * y * C - z * s, x * z * C + y * s],
        [y * x * C + z * s, c + y * y * C, y * z * C - x * s],
        [z * x * C - y * s, z * y * C + x * s, c + z * z * C],
    ])


def adjust(pose: ScreenPose, offset_cm, rotation_deg) -> ScreenPose:
    """Fine adjustment in the screen frame: offset (right, up, towards the viewer)
    and rotation (yaw about up, pitch about right, roll about the normal) about the centre."""
    yaw, pitch, roll = rotation_deg
    R = _rotation(pose.up, yaw) @ _rotation(pose.right, pitch) @ _rotation(pose.into, roll)
    ox, oy, oz = offset_cm
    center = pose.center + pose.right * ox + pose.up * oy - pose.into * oz
    return ScreenPose(center=center, right=R @ pose.right, up=R @ pose.up, into=R @ pose.into,
                      width=pose.width, height=pose.height)


def _level_reference(solved: dict[str, SolvedScreen]) -> tuple[np.ndarray, str]:
    """Up direction of a screen from 2 corners: the mean up of the screens
    fitted to 3+ corners (measured, so a tilted origin camera does not matter), else
    the tracking Y axis. Returns it and the names of those screens ("" = tracking axes)."""
    fitted = [s for s in solved.values() if s.method == "fit" and s.pose is not None]
    up = _unit(np.sum([s.pose.up for s in fitted], axis=0)) if fitted else None
    if up is None:
        return np.array([0.0, 1.0, 0.0]), ""
    return up, ", ".join(s.name for s in fitted)


def _solve_one(spec: ScreenSpec, points: dict[str, np.ndarray], solved: dict[str, SolvedScreen]) -> SolvedScreen:
    out = SolvedScreen(id=spec.id, name=spec.name, display=spec.display, pose=None)
    width, height = screen_size_cm(spec.diagonal_in, spec.aspect)
    given = {c: points[p] for c, p in spec.corners.items()}
    if spec.attach is not None:
        other = solved.get(spec.attach.screen)
        if other is None or other.pose is None:
            out.error = "The screen it is attached to could not be placed."
            return out
        pose = attach_to(other.pose, spec.attach.to_edge, spec.attach.edge, spec.attach.angle_deg, width, height)
        out.method = "attach"
        if float(pose.up @ other.pose.up) < -0.5:
            out.warnings.append("This screen ends up upside down - attach its other edge (e.g. left instead of "
                                "right) to the other screen.")
    elif len(given) >= 3:
        pose, residual = fit_rectangle(given, width, height)
        out.method, out.residual_cm = "fit", residual
    elif len(given) == 2:
        level_up, out.level_from = _level_reference(solved)
        placed = place_upright(given, width, height, level_up)
        if isinstance(placed, str):
            out.error = placed
            return out
        pose, out.residual_cm = placed
        out.method = "upright"
    else:
        out.error = "Assign at least two measured points to corners of this screen, or attach it to another one."
        return out

    if out.residual_cm is not None and out.residual_cm > 3.0:
        out.warnings.append(
            f"The measured corners deviate by {out.residual_cm:.1f} cm from a {spec.diagonal_in:g}\" screen - "
            "check the size, the corner assignment or the measurements.")
    out.pose = adjust(pose, spec.offset_cm, spec.rotation_deg)
    return out


def solve_layout(layout: ScreenLayout) -> SolvedLayout:
    """Place all screens (attached ones after the screen they are attached to)."""
    points = {p.id: np.array(p.position_cm, dtype=np.float64) for p in layout.points}

    # screens from 2 corners stand like the fitted ones: place those first
    solved: dict[str, SolvedScreen] = {}
    pending = list(layout.screens)
    for upright_pass in (False, True):
        progress = True
        while progress:
            progress = False
            for spec in list(pending):
                upright = spec.attach is None and len(spec.corners) == 2
                if upright and not upright_pass:
                    continue
                if spec.attach is not None and spec.attach.screen not in solved:
                    continue
                solved[spec.id] = _solve_one(spec, points, solved)
                pending.remove(spec)
                progress = True
    for spec in pending:  # attached to each other in a circle
        solved[spec.id] = SolvedScreen(id=spec.id, name=spec.name, display=spec.display, pose=None,
                                       error="Screens attached to each other in a circle cannot be placed.")

    ordered = [solved[s.id] for s in layout.screens]
    out = SolvedLayout(screens=ordered)
    displays = [s.display for s in ordered]
    if len(set(displays)) != len(displays):
        out.warnings.append("Two screens use the same Unity display.")
    return out
