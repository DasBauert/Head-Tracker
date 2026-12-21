"""Animated demos for the help (i button on every page).

Every demo is a short endless loop of the fake scenes with drawn hints (mouse
pointer, rectangle, counter, labels) showing what to do on the page.
Independent of cameras and running sessions - own scene instances, only
rendered.
"""

import math

import cv2
import numpy as np

from .common.camera import FakeDualScene, FakeSingleScene, head_path
from .common.screens import ScreenPose, attach_to, screen_size_cm
from .common.settings_base import CameraConfig
from .dual.calibration import axis_from_edge_clicks, base_triangulator, build_world_frame, world_report
from .dual.settings import DualSettings
from .hardware import default_fake_calibration

SIZE = (640, 480)
CONFIG = CameraConfig(exposure=90, gain=20)
FONT = cv2.FONT_HERSHEY_SIMPLEX
CYAN = (238, 211, 34)   # BGR, accent colour of the app
WHITE = (240, 240, 240)
LED_COLORS = [(94, 197, 34), (246, 130, 59), (68, 68, 239)]  # BGR as in the rig editor (green, blue, red)
AXIS_COLORS = {"X": (68, 68, 239), "Y": (94, 197, 34), "Z": (246, 130, 59)}  # BGR


def _label(img, text, y=None, scale=0.6):
    """Label at the bottom centre on a semi-transparent bar."""
    h, w = img.shape[:2]
    (tw, th), _ = cv2.getTextSize(text, FONT, scale, 1)
    if tw > w - 40:  # long texts get smaller instead of leaving the image
        scale *= (w - 40) / tw
        (tw, th), _ = cv2.getTextSize(text, FONT, scale, 1)
    y = y if y is not None else h - 18
    overlay = img.copy()
    cv2.rectangle(overlay, (w // 2 - tw // 2 - 12, y - th - 10), (w // 2 + tw // 2 + 12, y + 8), (0, 0, 0), -1)
    cv2.addWeighted(overlay, 0.6, img, 0.4, 0, img)
    cv2.putText(img, text, (w // 2 - tw // 2, y), FONT, scale, WHITE, 1, cv2.LINE_AA)


def _cursor(img, x, y, pressed=False):
    """Mouse pointer (arrow); a ring when clicking."""
    pts = np.array([[x, y], [x, y + 22], [x + 6, y + 16], [x + 11, y + 26], [x + 15, y + 24], [x + 10, y + 14],
                    [x + 18, y + 14]], np.int32)
    cv2.fillPoly(img, [pts], WHITE)
    cv2.polylines(img, [pts], True, (0, 0, 0), 1, cv2.LINE_AA)
    if pressed:
        cv2.circle(img, (int(x), int(y)), 14, CYAN, 2, cv2.LINE_AA)


def _lerp(a, b, k):
    k = min(max(k, 0.0), 1.0)
    k = k * k * (3 - 2 * k)  # ease in/out
    return a + (b - a) * k


def _side_by_side(a, b, labels=("Camera A", "Camera B")):
    h = a.shape[0] // 2
    small = [cv2.resize(x, (a.shape[1] // 2, h), interpolation=cv2.INTER_AREA) for x in (a, b)]
    pad = np.zeros((h // 2, a.shape[1], 3), np.uint8)
    img = np.vstack([pad, np.hstack(small), pad])
    for i, name in enumerate(labels):
        cv2.putText(img, name, (10 + i * a.shape[1] // 2, h // 2 + 22), FONT, 0.5, WHITE, 1, cv2.LINE_AA)
    return img


def _button(img, text, y, pressed=False):
    """Button of the page, centred, with the mouse pointer on it."""
    w = img.shape[1]
    (tw, th), _ = cv2.getTextSize(text, FONT, 0.55, 1)
    x0, x1 = w // 2 - tw // 2 - 14, w // 2 + tw // 2 + 14
    cv2.rectangle(img, (x0, y), (x1, y + th + 18), CYAN, -1 if pressed else 2, cv2.LINE_AA)
    cv2.putText(img, text, (w // 2 - tw // 2, y + th + 8), FONT, 0.55, (20, 20, 20) if pressed else WHITE, 1, cv2.LINE_AA)
    _cursor(img, x1 - 12, y + th + 8, pressed)


def _progress(img, done, total, x=16, y=16, width=200):
    """Capture counter with bar, like the progress in the side panel."""
    cv2.putText(img, f"Captures {done} / {total}", (x, y + 12), FONT, 0.5, WHITE, 1, cv2.LINE_AA)
    cv2.rectangle(img, (x, y + 20), (x + width, y + 28), (90, 90, 90), -1)
    cv2.rectangle(img, (x, y + 20), (x + int(width * min(done / total, 1.0)), y + 28), CYAN, -1)


def _segments(img, options, active, y=14):
    """The selector of a page: a row of options with the active one filled in."""
    width = 136
    x0 = (img.shape[1] - width * len(options)) // 2
    for i, option in enumerate(options):
        x = x0 + i * width
        on = option == active
        cv2.rectangle(img, (x, y), (x + width, y + 30), CYAN, -1 if on else 1, cv2.LINE_AA)
        (tw, _th), _ = cv2.getTextSize(option, FONT, 0.5, 1)
        cv2.putText(img, option, (x + (width - tw) // 2, y + 20), FONT, 0.5, (20, 20, 20) if on else WHITE, 1, cv2.LINE_AA)


def _project_raw(tri, role, points) -> np.ndarray:
    """Pixels of points given in raw camera-A coordinates (cm, Y points down)."""
    pts = np.asarray(points, np.float64).reshape(-1, 3)
    if role == "b":
        pts = (tri.R @ pts.T).T + tri.T.flatten()
    K, dist = (tri.K_a, tri.dist_a) if role == "a" else (tri.K_b, tri.dist_b)
    return cv2.projectPoints(pts.reshape(-1, 1, 3), np.zeros(3), np.zeros(3), K, dist)[0].reshape(-1, 2)


class DualDemo:
    """Shared base: fake stereo setup with markers and distractor."""

    def __init__(self):
        self.scene = FakeDualScene(default_fake_calibration())
        self.settings = DualSettings()

    def frame(self, role, t, config=CONFIG):
        return self.scene.render(role, SIZE, t, config)

    def project(self, role, point):
        pa, pb = self.scene.tri.project_to_cameras(tuple(point))
        return pa if role == "a" else pb


class CamerasDemo(DualDemo):
    """Turn the exposure down until the markers clearly stand out against a dark background."""

    def render(self, t):
        k = (t % 8) / 8
        exposure = int(_lerp(200, 40, k * 1.6))
        img = _side_by_side(self.frame("a", t, CameraConfig(exposure=exposure, gain=20)),
                            self.frame("b", t, CameraConfig(exposure=exposure, gain=20)))
        _label(img, f"Exposure {exposure}: lower until only the markers stand out")
        return img


class MarkerColorsDemo(DualDemo):
    """Click on the marker -> colour range, next to it the mask (zoomed around the marker)."""

    def render(self, t):
        from .dual.color_detect import detect_marker

        cyc = t % 6
        raw = self.frame("a", 1.0)  # the scene stands still so the click hits
        a, _b, _ = self.scene.markers_world(1.0)
        mx, my = self.project("a", a)
        s = self.settings
        _blob, mask = detect_marker(raw, s.hsv_lower, s.hsv_upper, s.min_blob_area, s.max_blob_area)
        mask_bgr = cv2.cvtColor(mask, cv2.COLOR_GRAY2BGR) if cyc > 3 else np.zeros_like(raw)
        # 160x120 crop around the marker, enlarged four times
        x0 = int(min(max(mx - 80, 0), SIZE[0] - 160))
        y0 = int(min(max(my - 60, 0), SIZE[1] - 120))

        def zoom(img):
            return cv2.resize(img[y0:y0 + 120, x0:x0 + 160], SIZE, interpolation=cv2.INTER_NEAREST)

        view = zoom(raw)
        tx, ty = (mx - x0) * 4, (my - y0) * 4
        _cursor(view, _lerp(60, tx, cyc / 2.2), _lerp(420, ty, cyc / 2.2), pressed=2.2 < cyc < 3.0)
        img = _side_by_side(view, zoom(mask_bgr), ("Camera A (zoomed)", "Mask"))
        _label(img, "Click the marker - its colour range is suggested" if cyc < 3
               else "The mask (right) should show only the marker")
        return img


class ZonesDemo(DualDemo):
    """Drag a rectangle over the distractor."""

    def render(self, t):
        cyc = t % 6
        img = self.frame("a", t)
        w, h = SIZE
        x0, y0, x1, y1 = int(w * 0.88), int(h * 0.5), w - 2, int(h * 0.8)
        k = min(max((cyc - 1) / 2, 0), 1)
        cx, cy = int(_lerp(x0, x1, k)), int(_lerp(y0, y1, k))
        if cyc > 1:
            cv2.rectangle(img, (x0, y0), (cx, cy), (180, 180, 180), 2, cv2.LINE_AA)
        if cyc > 3:
            overlay = img.copy()
            cv2.rectangle(overlay, (x0, y0), (x1, y1), (60, 60, 60), -1)
            cv2.addWeighted(overlay, 0.7, img, 0.3, 0, img)
        _cursor(img, cx if cyc > 1 else _lerp(300, x0, cyc), cy if cyc > 1 else _lerp(200, y0, cyc), 1 < cyc < 3)
        _label(img, "Drag a rectangle over anything that looks like a marker" if cyc < 3
               else "Excluded - it is ignored from now on")
        return img


class CaptureDemo(DualDemo):
    """Calibration steps 1-3: move the board, watch the captures add up, then Compute and Apply.
    Like the page, it captures only while every camera of the step sees the whole board."""

    INTERVAL = 0.6  # faster than the real page, to keep the loop short
    RESULT_SECONDS = 3.0

    def __init__(self, facing: str):
        super().__init__()
        s = self.settings
        self.roles = ("a", "b") if facing == "both" else (facing,)
        self.small = facing != "both"
        size = tuple(s.checkerboard_size) if self.small else tuple(s.extrinsic_checkerboard_size)
        square = s.checkerboard_square_cm if self.small else s.extrinsic_checkerboard_square_cm
        self.needed = s.calib_min_single_samples if self.small else s.calib_min_stereo_samples
        self.scene.show_board(size, square, facing)
        cols, rows = size
        self.grid = np.array([[c * square, r * square, 0.0] for r in range(rows) for c in range(cols)])
        self.outer = np.array([[-square, -square, 0.0], [cols * square, -square, 0.0],
                               [cols * square, rows * square, 0.0], [-square, rows * square, 0.0]])
        self.captures = []  # (time, {role: outline})
        tick = 0.0
        while len(self.captures) < self.needed:
            outlines = {r: self._board_px(r, tick, self.outer) for r in self.roles}
            if all(self._inside(o) for o in outlines.values()):
                self.captures.append((tick, outlines))
            tick += self.INTERVAL
        self.collect_seconds = self.captures[-1][0] + 1.0

    def _board_px(self, role, t, points):
        R, tvec = self.scene.board_pose(t)
        return _project_raw(self.scene.tri, role, (R @ points.T).T + tvec)

    @staticmethod
    def _inside(outline) -> bool:
        return bool(np.all(outline >= 0) and np.all(outline < np.array(SIZE)))

    def _camera_view(self, role, t, shown):
        img = self.frame(role, t)
        layer = img.copy()
        for _tick, outlines in shown:
            cv2.fillConvexPoly(layer, outlines[role].astype(np.int32), CYAN, cv2.LINE_AA)
        cv2.addWeighted(layer, 0.14, img, 0.86, 0, img)
        for _tick, outlines in shown:
            cv2.polylines(img, [outlines[role].astype(np.int32)], True, CYAN, 1, cv2.LINE_AA)
        outline = self._board_px(role, t, self.outer)
        if self._inside(outline):
            for i, (x, y) in enumerate(self._board_px(role, t, self.grid)):
                cv2.circle(img, (int(x), int(y)), 4, (68, 68, 239) if i == 0 else (94, 197, 34), -1, cv2.LINE_AA)
        return img

    def render(self, t):
        loop = self.collect_seconds + 2 * self.RESULT_SECONDS
        cyc = t % loop
        moving = min(cyc, self.collect_seconds)
        shown = [c for c in self.captures if c[0] <= moving]
        views = [self._camera_view(r, moving, shown) for r in self.roles]
        if len(views) == 2:
            img = _side_by_side(views[0], views[1])
        else:
            img = views[0]
            cv2.putText(img, f"Camera {self.roles[0].upper()}", (SIZE[0] - 110, 28), FONT, 0.55, WHITE, 1, cv2.LINE_AA)
        _progress(img, len(shown), self.needed)
        local = cyc - self.collect_seconds
        if local < 0:
            text = ("Move the small board: all corners, tilted every way" if self.small
                    else "Hold the large board where BOTH cameras see all of it")
        elif local < self.RESULT_SECONDS:
            text = "Enough captures: press Compute calibration"
            _button(img, "Compute calibration", SIZE[1] - 110, local > self.RESULT_SECONDS / 2)
        else:
            text = ("Below 0.5 px is good: press Apply" if self.small
                    else "Good error and A-B distance matches? Press Apply")
            cv2.putText(img, "Reprojection error 0.32 px - good", (16, 70), FONT, 0.55, (94, 197, 34), 1, cv2.LINE_AA)
            _button(img, "Apply", SIZE[1] - 110, local > self.RESULT_SECONDS * 1.5)
        _label(img, text)
        return img


class LensADemo(CaptureDemo):
    def __init__(self):
        super().__init__("a")


class LensBDemo(CaptureDemo):
    def __init__(self):
        super().__init__("b")


class CameraPairDemo(CaptureDemo):
    def __init__(self):
        super().__init__("both")


# a room corner in raw camera-A coordinates (cm, Y points down), B as in default_fake_calibration.
# The axes run along a vertical edge and a floor edge going away from the cameras: an edge
# parallel to the line A-B cannot be used (see axis_from_edge_clicks).
FLOOR_Y, CEILING_Y = 60.0, -100.0
CORNER_X, CORNER_Z, MARK_Z = -60.0, 260.0, 160.0
EDGE_Y = ((CORNER_X, FLOOR_Y, CORNER_Z), (CORNER_X, CEILING_Y, CORNER_Z))
EDGE_Z = ((CORNER_X, FLOOR_Y, MARK_Z), (CORNER_X, FLOOR_Y, CORNER_Z))
ORIGIN = EDGE_Z[0]


def _on_edge(edge, k):
    return tuple(a + (b - a) * k for a, b in zip(*edge))


# (axis or "origin", camera, clicked point, text). The clicks in camera B may lie anywhere on the same edge.
WORLD_CLICKS = (
    ("Y", "a", EDGE_Y[0], "Y axis, camera A: bottom of a vertical edge"),
    ("Y", "a", EDGE_Y[1], "Y axis, camera A: top of the edge (order = direction)"),
    ("Y", "b", _on_edge(EDGE_Y, 0.15), "Y axis, camera B: anywhere on the SAME edge"),
    ("Y", "b", _on_edge(EDGE_Y, 0.8), "Y axis, camera B: second point on the edge"),
    ("Z", "a", EDGE_Z[0], "Z axis, camera A: floor edge, the end near camera A"),
    ("Z", "a", EDGE_Z[1], "Z axis, camera A: the end far from camera A"),
    ("Z", "b", _on_edge(EDGE_Z, 0.2), "Z axis, camera B: anywhere on the SAME edge"),
    ("Z", "b", _on_edge(EDGE_Z, 0.85), "Z axis, camera B: second point on the edge"),
    ("origin", "a", ORIGIN, "Origin: click a distinct point in camera A"),
    ("origin", "b", ORIGIN, "Origin: click the SAME point in camera B"),
)


class RoomDemo(DualDemo):
    """A room corner instead of the markers, and the world frame from the clicks above -
    computed with the real functions, so the demo only shows what really works."""

    def __init__(self):
        super().__init__()
        self.calib = default_fake_calibration()
        tri = self.scene.tri
        self.clicks = [(axis, role, _project_raw(tri, role, point)[0], text)
                       for axis, role, point, text in WORLD_CLICKS]
        base = base_triangulator(self.calib)
        directions = {}
        for name in "YZ":
            px = {r: [c[2].tolist() for c in self.clicks if c[0] == name and c[1] == r] for r in "ab"}
            directions[name] = axis_from_edge_clicks(base, px["a"], px["b"]).direction
        frame = build_world_frame("YZ", directions, {"mode": "point", "raw": list(ORIGIN)})
        self.world = {"R": frame.R, "t": frame.t}
        self.report = world_report(self.calib, self.world)

    def room(self, role):
        img = np.full((SIZE[1], SIZE[0], 3), 28, np.uint8)
        x, floor, ceiling, far = CORNER_X, FLOOR_Y, CEILING_Y, CORNER_Z
        faces = (
            (((x, floor, 60), (x, ceiling, 60), (x, ceiling, far), (x, floor, far)), 62),  # left wall
            (((x, floor, far), (x, ceiling, far), (300, ceiling, far), (300, floor, far)), 44),  # back wall
            (((x, floor, 60), (x, floor, far), (300, floor, far), (200, floor, 120)), 88),  # floor
        )
        for corners, shade in faces:
            px = _project_raw(self.scene.tri, role, corners).astype(np.int32)
            cv2.fillPoly(img, [px], (shade, shade, shade), cv2.LINE_AA)
            cv2.polylines(img, [px], True, (130, 130, 130), 1, cv2.LINE_AA)
        mx, my = _project_raw(self.scene.tri, role, [ORIGIN])[0]
        cv2.drawMarker(img, (int(mx), int(my)), (0, 200, 255), cv2.MARKER_TILTED_CROSS, 16, 2, cv2.LINE_AA)
        return img


WORLD_MODES = ("Camera A", "Camera B", "Click point", "Enter")


class WorldDemo(RoomDemo):
    """The four choices; for "Click point" the edges and the origin in both cameras, one click after the other."""

    INTRO = 9.0
    CLICK = 1.8
    RESULT = 5.0

    def render(self, t):
        cyc = t % (self.INTRO + self.CLICK * len(self.clicks) + self.RESULT)
        imgs = {r: self.room(r) for r in "ab"}
        n = int((cyc - self.INTRO) // self.CLICK) if cyc >= self.INTRO else -1
        local = (cyc - self.INTRO) % self.CLICK if cyc >= self.INTRO else 0.0
        done = self.clicks[:n + (local > self.CLICK * 0.6)] if n >= 0 else []
        for axis in ("Y", "Z", "origin"):
            for role in "ab":
                pts = [c[2] for c in done if c[0] == axis and c[1] == role]
                color = AXIS_COLORS.get(axis, (0, 200, 255))
                if len(pts) == 2:
                    cv2.line(imgs[role], tuple(pts[0].astype(int).tolist()), tuple(pts[1].astype(int).tolist()),
                             color, 3, cv2.LINE_AA)
                for i, p in enumerate(pts):
                    cv2.circle(imgs[role], tuple(p.astype(int).tolist()), 9, color, 2, cv2.LINE_AA)
                    if axis != "origin":
                        cv2.putText(imgs[role], str(i + 1), (int(p[0]) + 12, int(p[1]) - 10), FONT, 0.8, color, 2,
                                    cv2.LINE_AA)
        mode = "Click point"
        apply_pressed = None
        if cyc < 3.0:
            mode, apply_pressed = "Camera A", cyc > 2.3
            text = "Default: origin and axes of camera A - just press Apply"
        elif cyc < 6.0:
            mode, apply_pressed = "Camera B", cyc > 5.3
            text = "Camera B: the same with camera B"
        elif cyc < self.INTRO:
            text = "Click point: pick two axes, e.g. Y & Z - the third is derived"
        elif n < len(self.clicks):
            _axis, role, target, text = self.clicks[n]
            previous = self.clicks[n - 1] if n else None
            start = previous[2] if previous and previous[1] == role else np.array([100.0, 420.0])
            k = local / (self.CLICK * 0.6)
            _cursor(imgs[role], _lerp(start[0], target[0], k), _lerp(start[1], target[1], k),
                    self.CLICK * 0.6 < local < self.CLICK * 0.85)
        else:
            apply_pressed = cyc > self.INTRO + self.CLICK * len(self.clicks) + self.RESULT * 0.7
            text = "Check the camera positions, then press Apply. Enter: type the origin instead"
        img = _side_by_side(imgs["a"], imgs["b"])
        _segments(img, WORLD_MODES, mode)
        if apply_pressed is not None:
            _button(img, "Apply", SIZE[1] - 110, apply_pressed)
        _label(img, text)
        return img


class ReviewDemo(RoomDemo):
    """Compare the result with the real room."""

    def render(self, t):
        cyc = t % 16
        imgs = {r: self.room(r) for r in "ab"}
        img = _side_by_side(imgs["a"], imgs["b"])
        if cyc < 6:
            self._rows(img, "Camera pair: B seen from A", self.report["pair"])
            text = "Measure X, Y and Z between the cameras: do they match?"
        elif cyc < 12:
            self._rows(img, "Camera A to origin", self.report["a_to_origin"])
            self._rows(img, "Camera B to origin", self.report["b_to_origin"], y=384)
            text = "Own origin: the same for each camera to the origin"
        else:
            text = "Does not match? Repeat that step or restore the previous version"
        _label(img, text)
        return img

    @staticmethod
    def _rows(img, title, offset, y=22):
        x, a = offset["offset_cm"], offset["angles_deg"]
        lines = (title, f"X {x[0]:.0f}   Y {x[1]:.0f}   Z {x[2]:.0f} cm",
                 f"Yaw {a[0]:.0f}   Pitch {a[1]:.0f}   Roll {a[2]:.0f} deg")
        for i, line in enumerate(lines):
            cv2.putText(img, line, (16, y + i * 24), FONT, 0.55, CYAN if i else WHITE, 1, cv2.LINE_AA)


class HeadGeometryDemo(DualDemo):
    """Click on the eye in both images."""

    def render(self, t):
        cyc = t % 8
        a, b, _ = self.scene.markers_world(2.0)
        eye = a + np.array([0.0, -8.0, 2.0])
        role = "a" if cyc < 4 else "b"
        imgs = {r: self.frame(r, 2.0) for r in "ab"}
        ex, ey = self.project(role, eye)
        local = cyc % 4
        x, y = _lerp(100, ex, local / 2), _lerp(420, ey, local / 2)
        _cursor(imgs[role], x, y, 2 < local < 2.8)
        for r in "ab":
            if r == "a" and cyc >= 2.5 or r == "b" and cyc >= 6.5:
                px, py = self.project(r, eye)
                cv2.drawMarker(imgs[r], (int(px), int(py)), (94, 197, 34), cv2.MARKER_CROSS, 18, 2)
        img = _side_by_side(imgs["a"], imgs["b"])
        _label(img, f"Click the point between your eyes in camera {role.upper()}")
        return img


class TrackingDemo(DualDemo):
    def render(self, t):
        imgs = {}
        a, b, _ = self.scene.markers_world(t)
        for r in "ab":
            img = self.frame(r, t)
            for pos, col in ((a, (68, 68, 239)), (b, (246, 130, 59))):
                px, py = self.project(r, pos)
                cv2.circle(img, (int(px), int(py)), 12, col, 2, cv2.LINE_AA)
            imgs[r] = img
        img = _side_by_side(imgs["a"], imgs["b"])
        _label(img, "Both cameras see the markers -> 3D position is sent via UDP")
        return img


class MeasureDemo(DualDemo):
    def render(self, t):
        cyc = t % 8
        point = self.scene.center + np.array([20.0, 10.0, 0.0])
        role = "a" if cyc < 4 else "b"
        imgs = {r: self.frame(r, 0.0) for r in "ab"}
        for r in "ab":
            px, py = self.project(r, point)
            cv2.drawMarker(imgs[r], (int(px), int(py)), (0, 200, 255), cv2.MARKER_TILTED_CROSS, 14, 2)
        px, py = self.project(role, point)
        local = cyc % 4
        _cursor(imgs[role], _lerp(100, px, local / 2), _lerp(420, py, local / 2), 2 < local < 2.8)
        img = _side_by_side(imgs["a"], imgs["b"])
        _label(img, f"Click the same point in camera {role.upper()}" if cyc < 7 else "-> its 3D position in cm")
        return img


class SingleDemo:
    def __init__(self, leds=((-13.5, 0.0, 0.0), (13.5, 0.0, 0.0), (0.0, 12.0, 8.0))):
        self.scene = FakeSingleScene(leds)
        self.leds = np.array(leds, float)

    def project(self, t, extra=None):
        R, origin = self.scene.pose(t)
        K = np.array([[600.0, 0, 320], [0, 600.0, 240], [0, 0, 1]])
        pts = self.leds if extra is None else np.vstack([self.leds, extra])
        p, _ = cv2.projectPoints(pts, cv2.Rodrigues(R)[0], origin, K, None)
        return p.reshape(-1, 2)

    def annotate(self, img, t, tracked=(0.0, 0.0, 0.0)):
        pts = self.project(t, np.array([tracked]))
        for i in range(3):
            x, y = pts[i]
            cv2.circle(img, (int(x), int(y)), 11, LED_COLORS[i], 2, cv2.LINE_AA)
            cv2.putText(img, str(i + 1), (int(x) + 12, int(y) - 10), FONT, 0.55, LED_COLORS[i], 2, cv2.LINE_AA)
        tx, ty = pts[3]
        cv2.drawMarker(img, (int(tx), int(ty)), CYAN, cv2.MARKER_CROSS, 18, 2)


class SingleCamerasDemo(SingleDemo):
    def render(self, t):
        k = (t % 8) / 8
        exposure = int(_lerp(255, 60, k * 1.6))
        img = self.scene.render("0", SIZE, t, CameraConfig(exposure=exposure, gain=60))
        _label(img, f"Exposure {exposure}: lower until only the three LEDs stay bright")
        return img


class RigDemo(SingleDemo):
    def render(self, t):
        img = self.scene.render("0", SIZE, t, CONFIG)
        self.annotate(img, t)
        _label(img, "Same numbers and colours as in the rig editor - the cross is the tracked point")
        return img


def _distance_sketch(img, distance_cm):
    """Side view, top right: camera on the left, rig on the right, measured distance in between."""
    x0, y0, x1, y1 = SIZE[0] - 230, 12, SIZE[0] - 12, 92
    overlay = img.copy()
    cv2.rectangle(overlay, (x0, y0), (x1, y1), (0, 0, 0), -1)
    cv2.addWeighted(overlay, 0.65, img, 0.35, 0, img)
    y = y0 + 30
    lens = x0 + 34
    rig = lens + int(min(distance_cm / 120.0, 1.0) * (x1 - lens - 14))
    cv2.rectangle(img, (x0 + 10, y - 10), (lens - 4, y + 10), WHITE, 1, cv2.LINE_AA)
    cv2.line(img, (lens - 4, y - 5), (lens, y - 9), WHITE, 1, cv2.LINE_AA)
    cv2.line(img, (lens - 4, y + 5), (lens, y + 9), WHITE, 1, cv2.LINE_AA)
    cv2.line(img, (rig, y - 14), (rig, y + 14), LED_COLORS[0], 3, cv2.LINE_AA)
    cv2.arrowedLine(img, (lens, y + 24), (rig, y + 24), CYAN, 1, cv2.LINE_AA, tipLength=0.08)
    cv2.arrowedLine(img, (rig, y + 24), (lens, y + 24), CYAN, 1, cv2.LINE_AA, tipLength=0.08)
    cv2.putText(img, f"{distance_cm:.0f} cm", ((lens + rig) // 2 - 22, y + 44), FONT, 0.45, CYAN, 1, cv2.LINE_AA)


class StationDemo(SingleDemo):
    """Rig facing the camera at a measured distance: enter the distance, Measure, hold still."""

    FROM_CM, DISTANCE_CM, MOVE_TEXT = 0.0, 0.0, ""

    def render(self, t):
        cyc = t % 9
        z = _lerp(self.FROM_CM, self.DISTANCE_CM, cyc / 2.5)
        self.scene.hold((0.0, 0.0, z))
        img = self.scene.render("0", SIZE, t, CONFIG)
        self.annotate(img, t)
        _distance_sketch(img, z)
        if cyc < 2.5:
            text = self.MOVE_TEXT
        elif cyc < 5:
            text = f"Measure lens to rig origin, enter {self.DISTANCE_CM:.0f} cm"
            _button(img, "Measure", SIZE[1] - 110, cyc > 4.3)
        else:
            text = "Hold still until all samples are collected"
            done = min((cyc - 5) / 3, 1.0)
            cv2.rectangle(img, (20, 20), (20 + int(200 * done), 30), CYAN, -1)
            cv2.rectangle(img, (20, 20), (220, 30), CYAN, 1)
            cv2.putText(img, f"Collecting {int(done * 30)} / 30", (20, 50), FONT, 0.5, WHITE, 1, cv2.LINE_AA)
        _label(img, text)
        return img


class Station1Demo(StationDemo):
    FROM_CM, DISTANCE_CM, MOVE_TEXT = 90.0, 60.0, "Hold the rig facing the camera"


class Station2Demo(StationDemo):
    FROM_CM, DISTANCE_CM, MOVE_TEXT = 60.0, 100.0, "Move it at least 30 cm further or closer"


class SingleResultDemo(SingleDemo):
    """Both stations should give about the same focal length, then Apply."""

    def render(self, t):
        cyc = t % 8
        img = np.full((SIZE[1], SIZE[0], 3), 18, np.uint8)
        cv2.rectangle(img, (150, 40), (490, 260), (0, 0, 0), -1)
        rows =(("Focal length station 1", "598 px", WHITE), ("Focal length station 2", "603 px", WHITE),
                ("Deviation (below 8 %)", "0.8 %", (94, 197, 34)), ("Focal length", "600 px", CYAN))
        for i, (name, value, color) in enumerate(rows):
            y = 80 + i * 38
            cv2.putText(img, name, (166, y), FONT, 0.45, (190, 190, 190), 1, cv2.LINE_AA)
            cv2.putText(img, value, (375, y), FONT, 0.5, color, 1, cv2.LINE_AA)
        if cyc < 4:
            text = "Do both stations give about the same focal length?"
        else:
            text = "Yes: press Apply. No: check the distances, measure again"
            _button(img, "Apply", SIZE[1] - 110, cyc > 6.5)
        _label(img, text)
        return img


class SingleTrackingDemo(SingleDemo):
    def render(self, t):
        img = self.scene.render("0", SIZE, t, CONFIG)
        self.annotate(img, t)
        R, origin = self.scene.pose(t)
        _label(img, f"X {origin[0]:+5.1f}  Y {-origin[1]:+5.1f}  Z {origin[2]:5.1f} cm -> sent via UDP")
        return img


class ScreensDemo:
    """Screens & Unity as a sketch of the room seen from behind the viewer: corners of a
    monitor are captured, the screen is fitted to them, a second one is attached at
    an angle, then the scene is set up in Unity. Same maths as the page (attach_to)."""

    POINTER = "marker A"
    POINTER_COLOR = (68, 68, 239)  # BGR red, as marker A in the camera images
    VIOLET = (250, 139, 167)        # BGR of the screens in the 3D view
    ORANGE = (22, 115, 249)         # measured points
    CORNERS = ("tl", "tr", "br")
    PERIOD = 16.0

    def __init__(self):
        w, h = screen_size_cm(24, (16, 9))
        self.main = ScreenPose(center=np.zeros(3), right=np.array([1.0, 0, 0]), up=np.array([0, 1.0, 0]),
                               into=np.array([0, 0, 1.0]), width=w, height=h)
        # view from behind and a little above/left of the viewer onto the screens
        eye, target = np.array([5.0, 30.0, -125.0]), np.array([32.0, -2.0, 12.0])
        f = (target - eye) / np.linalg.norm(target - eye)
        r = np.cross([0.0, 1.0, 0.0], f)
        r /= np.linalg.norm(r)
        self.view = (eye, r, np.cross(f, r), f)

    def px(self, p):
        eye, r, u, f = self.view
        d = np.asarray(p, float) - eye
        z = float(d @ f)
        return int(320 + 480 * float(d @ r) / z), int(240 - 480 * float(d @ u) / z)

    def screen(self, img, pose, color, label=None, fill=0.25):
        pts = np.array([self.px(pose.corner(c)) for c in ("tl", "tr", "br", "bl")], np.int32)
        overlay = img.copy()
        cv2.fillPoly(overlay, [pts], color)
        cv2.addWeighted(overlay, fill, img, 1 - fill, 0, img)
        cv2.polylines(img, [pts], True, color, 2, cv2.LINE_AA)
        if label:
            cx, cy = self.px(pose.center)
            cv2.putText(img, label, (cx - 6, cy + 8), FONT, 0.7, color, 2, cv2.LINE_AA)

    def pointer(self, img, p):
        x, y = self.px(p)
        cv2.circle(img, (x, y), 9, self.POINTER_COLOR, -1, cv2.LINE_AA)

    def render(self, t):
        t = t % self.PERIOD
        img = np.full((SIZE[1], SIZE[0], 3), (22, 16, 11), np.uint8)
        # the physical monitor: grey outline until it is placed
        placed = t >= 7.5
        self.screen(img, self.main, self.VIOLET if placed else (110, 110, 110), "1" if placed else None,
                    fill=0.25 if placed else 0.08)
        corners = [self.main.corner(c) for c in self.CORNERS]
        captured = min(int(t / 2.5), 3) if t < 7.5 else 3
        for i in range(captured):  # captured points
            x, y = self.px(corners[i])
            cv2.circle(img, (x, y), 6, self.ORANGE, -1, cv2.LINE_AA)
            cv2.putText(img, f"P{i + 1}", (x + 8, y - 8), FONT, 0.5, self.ORANGE, 1, cv2.LINE_AA)
        if t < 7.5:
            i, k = int(t / 2.5), t % 2.5
            start = corners[i - 1] if i else self.main.center - self.main.into * 40
            self.pointer(img, start + (corners[i] - start) * _lerp(0.0, 1.0, k / 1.2))
            _button(img, "Capture", 20, 1.5 < k < 2.0)
            _label(img, f"Hold {self.POINTER} still at corner {i + 1} of 3 and click Capture")
        elif t < 9.5:
            _label(img, "3 corners -> the screen of its size (diagonal, aspect) is fitted")
        else:
            angle = _lerp(180.0, 135.0, (t - 9.5) / 2.5)
            side = attach_to(self.main, "right", "left", angle, self.main.width, self.main.height)
            self.screen(img, side, self.VIOLET, "2")
            if t < 13.0:
                _label(img, f"Screen 2 attached: its left edge to the right edge of 1, angle {angle:.0f} deg")
            else:
                _button(img, "Set up scene", 20, t > 13.6)
                _label(img, "Set up scene -> the head-tracking rig is added to your Unity scene")
        return img


class SingleScreensDemo(ScreensDemo):
    POINTER = "the tracked point"
    POINTER_COLOR = CYAN

    def pointer(self, img, p):
        cv2.drawMarker(img, self.px(p), CYAN, cv2.MARKER_CROSS, 20, 2)


DEMOS = {
    "dual-cameras": CamerasDemo,
    "dual-marker-colors": MarkerColorsDemo,
    "dual-exclusion-zones": ZonesDemo,
    "dual-calibration-intrinsic_a": LensADemo,
    "dual-calibration-intrinsic_b": LensBDemo,
    "dual-calibration-stereo": CameraPairDemo,
    "dual-calibration-world": WorldDemo,
    "dual-calibration-review": ReviewDemo,
    "dual-head-geometry": HeadGeometryDemo,
    "dual-tracking": TrackingDemo,
    "dual-measure": MeasureDemo,
    "dual-screens": ScreensDemo,
    "single-cameras": SingleCamerasDemo,
    "single-rig": RigDemo,
    "single-calibration-station1": Station1Demo,
    "single-calibration-station2": Station2Demo,
    "single-calibration-result": SingleResultDemo,
    "single-tracking": SingleTrackingDemo,
    "single-screens": SingleScreensDemo,
}


def make_demo(demo_id: str):
    cls = DEMOS.get(demo_id)
    return cls() if cls else None


def demo_frames(demo_id: str, seconds: float, fps: float = 15.0) -> list[np.ndarray]:
    """For tests: some frames of a demo."""
    demo = make_demo(demo_id)
    return [demo.render(i / fps) for i in range(int(math.ceil(seconds * fps)))]


__all__ = ["DEMOS", "make_demo", "demo_frames", "head_path"]
