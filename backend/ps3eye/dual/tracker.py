"""Tracking logic of the two-camera variant, without cameras/windows/network.

Detect markers in both images (near their last position, the whole image if they
are not found there) -> triangulate -> reject outliers -> One-Euro
filter -> eye position (2 markers, otherwise "looks at the target") ->
position to send. One instance keeps the state (filters, last pose) across
frames; new settings take effect from the next frame on.

Both markers are filtered with the same parameters (filtering only marker A
would give a wrong head direction while moving because of the filter lag), and
a marker's filter restarts after a detection gap.

Plausibility checks before a position is used:
- pair check: both blobs must be able to show the same point (reprojection
  error, in front of both cameras). If the largest blobs do not fit, the
  combinations of the next largest ones are tried (a distractor of the marker
  colour in one camera); if none fits, the marker counts as not detected.
- marker B must lie at its measured distance from marker A, otherwise it is
  ignored for that frame.
- outliers: a jump larger than the head can move since the last accepted pose.
While marker B is briefly lost the last two-marker head rotation is held.
"""

import math
import struct
from dataclasses import asdict, dataclass

import numpy as np

from ..common.smoothing import OneEuroFilter
from .adaptive_hsv import AdaptiveHsvDetector
from .color_detect import blobs_in_mask, detect_marker, detect_near, find_blobs, search_half_px
from .eye_position import estimate_eye_position, head_rotation_two_markers, look_at_rotation
from .geometry import adapt_calibration
from .settings import DualSettings
from .triangulate import PairCheck, Triangulator

Vec3 = tuple[float, float, float]
Blob = tuple[float, float, float]  # (x, y, area) in pixels

PAIR_CANDIDATES = 3  # blobs per camera tried when the largest pair does not fit
HOLD_ROTATION_S = 0.5  # how long the last two-marker rotation is used while marker B is lost
REFERENCE_WIDTH_PX = 640  # max_pair_error_px is given for this image width
MAX_INTERPOLATION_GAP_S = 0.05  # interpolate a blob only between frames this close (>= 20 fps)


@dataclass
class TrackResult:
    blob_a: Blob | None = None       # marker A in camera A
    blob_b: Blob | None = None       # marker A in camera B
    blob2_a: Blob | None = None      # marker B (rotation) in camera A
    blob2_b: Blob | None = None
    marker: Vec3 | None = None       # triangulated marker A (raw, accepted)
    marker_filtered: Vec3 | None = None
    marker2: Vec3 | None = None      # triangulated marker B (raw)
    marker2_filtered: Vec3 | None = None
    eye: Vec3 | None = None          # estimated eye position
    eye_method: str | None = None    # "two_markers" | "held" (last rotation, B briefly lost) | "target"
    eye_px: dict | None = None       # eye position projected back {"a": (x, y), "b": (x, y)}
    yaw_deg: float | None = None
    head_forward: Vec3 | None = None  # head gaze direction (world, unit vector) - for the 3D view
    head_up: Vec3 | None = None
    send: Vec3 | None = None         # what goes out via UDP (eye, otherwise the filtered marker)
    rejected: bool = False           # rejected as an outlier
    jump_cm: float | None = None
    mismatch: bool = False           # marker A seen in both cameras, but no blob pair fits together
    pair_error_px: float | None = None   # reprojection error of marker A's pair
    pair_error2_px: float | None = None  # same for marker B
    marker_distance_cm: float | None = None  # measured distance marker A - marker B
    marker2_ignored: bool = False    # marker B found, but at the wrong distance from A (or no pair fits)
    adaptive_hsv: dict | None = None  # test mode: state of the colour range per marker and camera

    @property
    def detected(self) -> bool:
        """Marker A found in both cameras as a pair that fits together."""
        return self.blob_a is not None and self.blob_b is not None and not self.mismatch

    def to_dict(self) -> dict:
        return asdict(self)


def _reset(filters) -> None:
    for f in filters:
        f.reset()


def make_packet(send: Vec3, capture_epoch: float) -> bytes:
    """Packet format expected by the Unity receiver: 6 doubles little endian, X/Y/Z in
    cm, capture timestamp, 2x unused."""
    return struct.pack("<6d", *send, capture_epoch, 0.0, 0.0)


class DualTracker:
    def __init__(self, calib: dict, settings: DualSettings, sizes: dict[str, tuple[int, int]]):
        """sizes: actual image size per camera {"a": (w, h), "b": (w, h)} - the
        calibration is scaled to it (see geometry.adapt_calibration)."""
        self.calib, self.warnings = adapt_calibration(calib, sizes)
        self.settings = settings
        self.triangulator = Triangulator(self.calib, origin_mode=settings.origin_mode)
        # 3 filters (X/Y/Z) per marker, same parameters for both markers
        self.filters = [OneEuroFilter(settings.filter_min_cutoff, settings.filter_beta) for _ in range(3)]
        self.filters_b = [OneEuroFilter(settings.filter_min_cutoff, settings.filter_beta) for _ in range(3)]
        self.last_pose: Vec3 | None = None  # last ACCEPTED raw pose (outlier check)
        self.consecutive_rejects = 0
        self.adaptive = AdaptiveHsvDetector()
        self._last_blob: dict[str, Blob | None] = {}  # per marker and camera, from the previous frame
        self._depth_cm: dict[str, float] = {}
        self._prev_pair: dict[str, tuple] = {}  # per marker: (blob_a, t_a, blob_b, t_b) of the last valid pair
        self._full_masks: dict = {}  # marker mask per key from this frame's whole-image search
        widths = [w for w, _h in sizes.values()] or [REFERENCE_WIDTH_PX]
        self._px_scale = max(widths) / REFERENCE_WIDTH_PX  # pair error limit at the running resolution
        self._since_accept_s = 0.0  # time since the last accepted pose (frames rejected meanwhile)
        self._held_rotation: np.ndarray | None = None  # last two-marker head rotation
        self._held_age_s = 0.0

    def update_settings(self, settings: DualSettings) -> None:
        """Live change: apply filter parameters and origin immediately without
        losing the filter state."""
        if settings.origin_mode != self.settings.origin_mode:
            self.triangulator = Triangulator(self.calib, origin_mode=settings.origin_mode)
            self.last_pose = None  # different coordinates - do not check against the old pose
            self._held_rotation = None
        for f in self.filters + self.filters_b:
            f.min_cutoff = settings.filter_min_cutoff
            f.beta = settings.filter_beta
        if settings.adaptive_hsv_test != self.settings.adaptive_hsv_test:
            self.adaptive = AdaptiveHsvDetector()
        self._last_blob.clear()  # other colours/zones: the last position may not count anymore
        self.settings = settings

    def _search_half(self, key, area, dt_s) -> int | None:
        """Half size of the search square from the marker's distance to this camera; None = distance unknown."""
        depth = self._depth_cm.get(key)
        if depth is None or depth <= 0.0:
            return None
        K = self.triangulator.K_a if key.endswith("cam_a") else self.triangulator.K_b
        return search_half_px(float(K[0, 0]), depth, self.settings.max_jump_cm_per_s, dt_s, area)

    def _detect(self, key, frame, lower, upper, min_area, max_area, zones, dt_s):
        last = self._last_blob.get(key)
        half = self._search_half(key, last[2], dt_s) if last is not None else None
        if self.settings.adaptive_hsv_test:
            blob = self.adaptive.detect(key, frame, lower, upper, min_area, max_area, zones.rects, zones.size, half)
        else:
            blob = None
            if half is not None:
                blob = detect_near(frame, lower, upper, min_area, max_area, last[:2], half, zones.rects, zones.size)
            if blob is None:
                blob, mask = detect_marker(frame, lower, upper, min_area, max_area, zones.rects, zones.size)
                self._full_masks[key] = mask  # the pair check may need the other blobs
        result = _blob(blob)
        self._last_blob[key] = result
        return result

    def _forget(self, marker) -> None:
        """Next frame: search the whole image for this marker, its distance is unknown."""
        for cam in ("cam_a", "cam_b"):
            self._last_blob.pop(f"{marker}_{cam}", None)
            self._depth_cm.pop(f"{marker}_{cam}", None)

    def _pair_candidates(self, key, frame, lower, upper, min_area, max_area, zones) -> list:
        """The largest blobs of this marker in this image; from the mask of this
        frame's whole-image search if there was one, no second pass over the image."""
        mask = self._full_masks.get(key)
        if mask is not None:
            return blobs_in_mask(mask, min_area, max_area, PAIR_CANDIDATES)
        return find_blobs(frame, lower, upper, min_area, max_area, zones.rects, zones.size, PAIR_CANDIDATES)

    def _checked_pair(self, marker, frame_a, frame_b, blob_a, blob_b, lower, upper, min_area, max_area):
        """Checks that both blobs show the same point (see PairCheck). If not, the
        combinations of the largest blobs of both images are tried and the best
        fitting one is used. Returns (blob_a, blob_b, check, valid); check is None
        if the marker is missing in a camera."""
        if blob_a is None or blob_b is None:
            self._forget(marker)
            return blob_a, blob_b, None, False
        s = self.settings
        limit = s.max_pair_error_px * self._px_scale
        check = self.triangulator.triangulate_checked(blob_a, blob_b)
        # the adaptive test mode keeps its own marker positions, it gets no other candidates
        if not check.valid(limit) and not s.adaptive_hsv_test:
            cands_a = self._pair_candidates(f"{marker}_cam_a", frame_a, lower, upper, min_area, max_area,
                                            s.exclude_zones_a)
            cands_b = self._pair_candidates(f"{marker}_cam_b", frame_b, lower, upper, min_area, max_area,
                                            s.exclude_zones_b)
            best = None
            for ca in cands_a:
                for cb in cands_b:
                    c = self.triangulator.triangulate_checked(ca, cb)
                    if c.valid(limit) and (best is None or c.error_px < best[2].error_px):
                        best = (ca, cb, c)
            if best is not None:
                blob_a, blob_b, check = _blob(best[0]), _blob(best[1]), best[2]
                self._last_blob[f"{marker}_cam_a"], self._last_blob[f"{marker}_cam_b"] = blob_a, blob_b
        if not check.valid(limit):
            self._forget(marker)
            return blob_a, blob_b, check, False
        self._depth_cm[f"{marker}_cam_a"], self._depth_cm[f"{marker}_cam_b"] = check.depth_a_cm, check.depth_b_cm
        return blob_a, blob_b, check, True

    def _aligned(self, marker, blob_a, blob_b, check, valid, times) -> PairCheck | None:
        """The cameras run unsynchronised: the frames of a pair are up to half a frame
        apart (see CameraLease.read_all). The newer camera's blob is interpolated
        between its previous and its current frame to the older frame's capture time
        and the pair triangulated again - only between consecutive frames of a valid
        pair, and only if the result passes the pair check."""
        prev = self._prev_pair.pop(marker, None)
        if times is None or not valid:
            return check
        t_a, t_b = times
        self._prev_pair[marker] = (blob_a, t_a, blob_b, t_b)
        if prev is None or t_a == t_b:
            return check
        if t_b > t_a:
            (p_blob, p_t), cur, t_new, t_old = prev[2:], blob_b, t_b, t_a
        else:
            (p_blob, p_t), cur, t_new, t_old = prev[:2], blob_a, t_a, t_b
        if not p_t < t_old < t_new or t_new - p_t > MAX_INTERPOLATION_GAP_S:
            return check
        w = (t_old - p_t) / (t_new - p_t)
        interpolated = (p_blob[0] + (cur[0] - p_blob[0]) * w, p_blob[1] + (cur[1] - p_blob[1]) * w)
        pair = (blob_a, interpolated) if t_b > t_a else (interpolated, blob_b)
        aligned = self.triangulator.triangulate_checked(*pair)
        return aligned if aligned.valid(self.settings.max_pair_error_px * self._px_scale) else check

    def _marker_b(self, r: TrackResult, frame_a, frame_b, pose_a: Vec3 | None, dt_s, times) -> None:
        """Detects, checks and filters marker B; fills the marker2/blob2 fields of r."""
        s = self.settings
        blob2_a = self._detect("marker_b_cam_a", frame_a, s.hsv_lower_b, s.hsv_upper_b, s.min_blob_area_b,
                               s.max_blob_area_b, s.exclude_zones_a, dt_s)
        blob2_b = self._detect("marker_b_cam_b", frame_b, s.hsv_lower_b, s.hsv_upper_b, s.min_blob_area_b,
                               s.max_blob_area_b, s.exclude_zones_b, dt_s)
        r.blob2_a, r.blob2_b, check, valid = self._checked_pair(
            "marker_b", frame_a, frame_b, blob2_a, blob2_b, s.hsv_lower_b, s.hsv_upper_b, s.min_blob_area_b,
            s.max_blob_area_b)
        check = self._aligned("marker_b", r.blob2_a, r.blob2_b, check, valid, times)
        if check is None:
            return
        r.pair_error2_px = _finite(check.error_px)
        pose_b = check.point if valid else None
        r.marker2_ignored = not valid
        if pose_b is not None and pose_a is not None:
            # marker B is fixed on the head: at another distance from A it is a different blob
            r.marker_distance_cm = math.dist(pose_a, pose_b)
            expected = math.hypot(*s.marker_b_local_offset_cm)
            tolerance = s.marker_b_distance_tolerance_cm
            if tolerance > 0.0 and abs(r.marker_distance_cm - expected) > tolerance:
                r.marker2_ignored = True
                pose_b = None
                self._forget("marker_b")
        if pose_b is not None:
            r.marker2 = pose_b
            r.marker2_filtered = tuple(f.update(v, dt_s) for f, v in zip(self.filters_b, pose_b))

    def process(self, frame_a, frame_b, dt_s: float, times: tuple[float, float] | None = None) -> TrackResult:
        """Evaluate one frame pair. dt_s: time since the previous frame (for the
        filters and the outlier limit). times: capture times of both frames (s, same
        clock) - with them both cameras' views are aligned to the same moment."""
        s = self.settings
        r = TrackResult()
        self._full_masks.clear()
        blob_a = self._detect("marker_a_cam_a", frame_a, s.hsv_lower, s.hsv_upper, s.min_blob_area, s.max_blob_area,
                              s.exclude_zones_a, dt_s)
        blob_b = self._detect("marker_a_cam_b", frame_b, s.hsv_lower, s.hsv_upper, s.min_blob_area, s.max_blob_area,
                              s.exclude_zones_b, dt_s)
        r.blob_a, r.blob_b, check, valid = self._checked_pair(
            "marker_a", frame_a, frame_b, blob_a, blob_b, s.hsv_lower, s.hsv_upper, s.min_blob_area, s.max_blob_area)
        check = self._aligned("marker_a", r.blob_a, r.blob_b, check, valid, times)
        pose = check.point if valid else None
        if check is not None:
            r.pair_error_px = _finite(check.error_px)
            r.mismatch = not valid
        if s.use_two_markers:
            self._marker_b(r, frame_a, frame_b, pose, dt_s, times)
        if s.adaptive_hsv_test:
            r.adaptive_hsv = self.adaptive.status()
        if r.marker2 is None:
            _reset(self.filters_b)
        self._held_age_s += dt_s

        if pose is None:
            # marker gone in at least one camera (or no fitting pair): when it reappears
            # do not check against a stale position (the receiver keeps the last packet)
            # and do not filter from the old position
            self.last_pose = None
            self.consecutive_rejects = 0
            self._since_accept_s = 0.0
            _reset(self.filters)
            return r

        # Outlier: jumped further than the head can move since the last accepted pose
        # -> reject, unless rejections pile up (then it is probably a real fast movement)
        if self.last_pose is not None:
            r.jump_cm = math.dist(pose, self.last_pose)
            elapsed = self._since_accept_s + dt_s
            max_allowed = s.max_jump_cm_per_s * max(elapsed, 1e-3)
            if r.jump_cm > max_allowed and self.consecutive_rejects < s.max_consecutive_rejects:
                self.consecutive_rejects += 1
                self._since_accept_s = elapsed
                r.rejected = True
                # maybe near a wrong spot: the next frame looks at the whole image again
                self._last_blob.pop("marker_a_cam_a", None)
                self._last_blob.pop("marker_a_cam_b", None)
                return r
            self.consecutive_rejects = 0
        self._since_accept_s = 0.0

        self.last_pose = pose
        r.marker = pose
        r.marker_filtered = tuple(f.update(v, dt_s) for f, v in zip(self.filters, pose))
        r.send = r.marker_filtered

        if s.estimate_eye_position:
            self._eye(r)
        return r

    def _eye(self, r: TrackResult) -> None:
        """Eye position: the real head rotation from 2 markers, the last one for a
        moment while marker B is lost, otherwise "looks at the target"."""
        s = self.settings
        rot = None
        if r.marker2_filtered is not None:
            rot = head_rotation_two_markers(r.marker_filtered, r.marker2_filtered, s.marker_b_local_offset_cm)
            if rot is not None:
                r.eye_method = "two_markers"
                self._held_rotation, self._held_age_s = rot, 0.0
        if rot is None and s.use_two_markers and self._held_rotation is not None \
                and self._held_age_s <= HOLD_ROTATION_S:
            rot = self._held_rotation
            r.eye_method = "held"
        if rot is not None:
            eye = np.asarray(r.marker_filtered) + rot @ np.asarray(s.marker_to_eye_offset_cm, dtype=np.float64)
            r.eye = tuple(float(v) for v in eye)
            r.yaw_deg = float(math.degrees(math.atan2(rot[0, 2], rot[2, 2])))
        else:
            target = s.target_point_cm if s.target_point_cm is not None else (0.0, 0.0, 0.0)
            r.eye = estimate_eye_position(r.marker_filtered, target, s.marker_to_eye_offset_cm)
            if r.eye is not None:
                r.eye_method = "target"
                rot = look_at_rotation(r.marker_filtered, target)
        if r.eye is not None and rot is not None:
            r.head_forward = tuple(float(v) for v in rot[:, 2])
            r.head_up = tuple(float(v) for v in rot[:, 1])
        if r.eye is not None:
            r.send = r.eye
            pa, pb = self.triangulator.project_to_cameras(r.eye)
            r.eye_px = {"a": pa, "b": pb}


def _blob(blob) -> Blob | None:
    """numpy scalars (area is int32) -> Python numbers so the result is JSON serialisable."""
    return None if blob is None else (float(blob[0]), float(blob[1]), float(blob[2]))


def _finite(v: float) -> float | None:
    """For the telemetry: JSON has no inf/nan."""
    return float(v) if math.isfinite(v) else None
