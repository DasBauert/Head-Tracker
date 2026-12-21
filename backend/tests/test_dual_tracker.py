import math
import struct

import cv2
import numpy as np
import pytest

from ps3eye.common.camera import FakeDualScene
from ps3eye.common.settings_base import CameraConfig, ZoneSet
from ps3eye.dual import tracker as tracker_module
from ps3eye.dual.color_detect import SEARCH_BUFFER_PX, detect_near, find_blobs, search_half_px
from ps3eye.dual.eye_position import estimate_eye_position_two_markers, estimate_head_yaw_deg
from ps3eye.dual.geometry import adapt_calibration, camera_geometry
from ps3eye.dual.settings import DualSettings
from ps3eye.dual.tracker import DualTracker, make_packet
from ps3eye.dual.triangulate import PairCheck, Triangulator

LARGE = (640, 480)
SMALL = (320, 240)
CFG = CameraConfig()
# mask out the distractor of fake camera A (as the user would do with exclusion zones)
ZONES_A = ZoneSet(size=LARGE, rects=[(580, 260, 640, 365)])


def settings(**kw):
    base = dict(exclude_zones_a=ZONES_A, marker_b_local_offset_cm=(0.0, -6.0, 4.0), origin_mode="cam_a")
    return DualSettings(**{**base, **kw})


def render(scene, t, size=LARGE):
    return scene.render("a", size, t, CFG), scene.render("b", size, t, CFG)


@pytest.fixture
def scene(synthetic_calib):
    return FakeDualScene(synthetic_calib, marker_b_offset_cm=(0.0, -6.0, 4.0))


class SearchCount:
    """Counts the searches over the whole image by the tracker."""

    def __init__(self, monkeypatch):
        self.full = 0
        original = tracker_module.detect_marker

        def counting(*args, **kwargs):
            self.full += 1
            return original(*args, **kwargs)

        monkeypatch.setattr(tracker_module, "detect_marker", counting)


def test_searches_the_whole_image_only_at_the_start(scene, synthetic_calib, monkeypatch):
    count = SearchCount(monkeypatch)
    tracker = DualTracker(synthetic_calib, settings(), {"a": LARGE, "b": LARGE})
    tracker.process(*render(scene, 0.0), 1 / 60)
    assert count.full == 4  # 2 markers x 2 cameras
    for t in np.arange(1 / 60, 1.0, 1 / 60):
        assert tracker.process(*render(scene, t), 1 / 60).detected
    assert count.full == 4


def test_near_search_gives_the_same_result_as_the_whole_image(scene, synthetic_calib):
    near = DualTracker(synthetic_calib, settings(), {"a": LARGE, "b": LARGE})
    whole = DualTracker(synthetic_calib, settings(), {"a": LARGE, "b": LARGE})
    for t in np.arange(0.0, 4.0, 1 / 60):
        frames = render(scene, t)
        whole._last_blob.clear()
        a, b = near.process(*frames, 1 / 60), whole.process(*frames, 1 / 60)
        for attr in ("blob_a", "blob_b", "blob2_a", "blob2_b"):
            assert getattr(a, attr) == pytest.approx(getattr(b, attr), abs=0.01), attr


def test_whole_image_again_when_a_marker_is_not_near_its_last_position(scene, synthetic_calib, monkeypatch):
    count = SearchCount(monkeypatch)
    tracker = DualTracker(synthetic_calib, settings(), {"a": LARGE, "b": LARGE})
    tracker.process(*render(scene, 0.0), 1 / 60)
    blank = np.zeros((480, 640, 3), np.uint8)
    tracker.process(blank, blank, 1 / 60)  # nothing near, so the whole image is searched: 4 more
    assert count.full == 8
    r = tracker.process(*render(scene, 0.0), 1 / 60)  # no last position
    assert count.full == 12 and r.detected


def test_marker_jumping_far_away_is_found_in_the_same_frame(synthetic_calib):
    tracker = DualTracker(synthetic_calib, settings(use_two_markers=False, max_consecutive_rejects=0),
                          {"a": LARGE, "b": LARGE})
    def disk(x, y):
        img = np.zeros((480, 640, 3), np.uint8)
        cv2.circle(img, (x, y), 12, (0, 255, 0), -1)
        return img
    a, b = disk(320, 240), disk(330, 240)
    tracker.process(a, b, 1 / 60)
    r = tracker.process(disk(60, 60), disk(70, 60), 1 / 60)
    assert r.blob_a[:2] == pytest.approx((60, 60), abs=0.5) and r.blob_b[:2] == pytest.approx((70, 60), abs=0.5)


def test_outlier_makes_the_next_frame_search_everything(scene, synthetic_calib, monkeypatch):
    tracker = DualTracker(synthetic_calib, settings(), {"a": LARGE, "b": LARGE})
    frames = render(scene, 0.0)
    tracker.process(*frames, 1 / 60)
    tracker.last_pose = (9999.0, 0.0, 0.0)
    assert tracker.process(*frames, 1 / 60).rejected
    count = SearchCount(monkeypatch)
    tracker.process(*frames, 1 / 60)
    assert count.full == 2  # marker A in both cameras; marker B stays near


def test_changed_settings_search_everything(scene, synthetic_calib, monkeypatch):
    tracker = DualTracker(synthetic_calib, settings(), {"a": LARGE, "b": LARGE})
    frames = render(scene, 0.0)
    tracker.process(*frames, 1 / 60)
    tracker.update_settings(tracker.settings.model_copy(update={"min_blob_area": 25}))
    count = SearchCount(monkeypatch)
    tracker.process(*frames, 1 / 60)
    assert count.full == 4


def test_search_grows_when_closer_and_with_longer_frame_time():
    near = search_half_px(600.0, 50.0, 400.0, 1 / 60, 100)
    far = search_half_px(600.0, 300.0, 400.0, 1 / 60, 100)
    # 6.7 cm movement: at 3 m about 13 px, plus radius 5.6 and buffer 15
    assert far == pytest.approx(600 * (400 / 60) / (300 - 400 / 60) + (100 / math.pi) ** 0.5 + SEARCH_BUFFER_PX, abs=1)
    assert near > far
    assert search_half_px(600.0, 300.0, 400.0, 1 / 15, 100) > far
    assert search_half_px(600.0, 5.0, 400.0, 1 / 60, 100) >= 200  # right at the camera: stays usable


def test_detect_near_rejects_a_cut_off_blob_except_at_the_image_edge():
    img = np.zeros((480, 640, 3), np.uint8)
    cv2.circle(img, (300, 200), 20, (0, 255, 0), -1)
    lower, upper = (51, 94, 31), (116, 255, 255)
    assert detect_near(img, lower, upper, 20, 20000, (300, 200), 40)[:2] == pytest.approx((300, 200), abs=0.5)
    assert detect_near(img, lower, upper, 20, 20000, (340, 200), 30) is None  # square cuts through the blob
    assert detect_near(img, lower, upper, 20, 20000, (500, 400), 40) is None  # nothing there
    border = np.zeros((480, 640, 3), np.uint8)
    cv2.circle(border, (5, 475), 20, (0, 255, 0), -1)
    assert detect_near(border, lower, upper, 20, 20000, (5, 475), 40) is not None


def test_detect_near_respects_exclusion_zones():
    img = np.zeros((480, 640, 3), np.uint8)
    cv2.circle(img, (300, 200), 12, (0, 255, 0), -1)
    assert detect_near(img, (51, 94, 31), (116, 255, 255), 20, 20000, (300, 200), 40, [(280, 180, 320, 220)], LARGE) is None


def test_tracks_marker_and_yaw(scene, synthetic_calib):
    # light filter: the path should be followed precisely despite the filter lag
    tracker = DualTracker(synthetic_calib, settings(filter_min_cutoff=5.0, filter_beta=1.0),
                          {"a": LARGE, "b": LARGE})
    for t in np.arange(0.0, 2.0, 1 / 60):
        r = tracker.process(*render(scene, t), 1 / 60)
        truth_a, truth_b, yaw = scene.markers_world(t)
        assert r.detected and not r.rejected
        assert r.marker == pytest.approx(tuple(truth_a), abs=1.5)
        assert r.marker2 == pytest.approx(tuple(truth_b), abs=1.5)
        # 6 cm marker distance + pixel grid -> yaw only roughly accurate
        assert r.yaw_deg == pytest.approx(yaw, abs=8)
        assert r.eye_method == "two_markers"
        # rotation/eye position from BOTH filtered markers
        expected = estimate_eye_position_two_markers(
            r.marker_filtered, r.marker2_filtered, (0.0, -6.0, 4.0), tracker.settings.marker_to_eye_offset_cm
        )
        assert r.eye == pytest.approx(expected)
        assert r.yaw_deg == pytest.approx(
            estimate_head_yaw_deg(r.marker_filtered, r.marker2_filtered, (0.0, -6.0, 4.0))
        )
        assert r.send == r.eye
        assert set(r.eye_px) == {"a", "b"}


def test_both_markers_filtered_alike(scene, synthetic_calib):
    """Both markers run through identically parametrised filters - a pure
    translation of both markers is smoothed equally, the A->B vector (head
    direction) is preserved."""
    tracker = DualTracker(synthetic_calib, settings(), {"a": LARGE, "b": LARGE})
    tracker.process(*render(scene, 0.0), 0.3)
    r = tracker.process(*render(scene, 0.3), 0.3)  # dt matching the motion, no outlier
    lag_a = np.subtract(r.marker, r.marker_filtered)
    lag_b = np.subtract(r.marker2, r.marker2_filtered)
    assert np.linalg.norm(lag_a) > 0.1  # it really is filtered
    assert all(fa.min_cutoff == fb.min_cutoff and fa.beta == fb.beta
               for fa, fb in zip(tracker.filters, tracker.filters_b))
    assert np.linalg.norm(lag_b) == pytest.approx(np.linalg.norm(lag_a), rel=0.5)


def test_filters_restart_after_marker_loss(scene, synthetic_calib):
    tracker = DualTracker(synthetic_calib, settings(), {"a": LARGE, "b": LARGE})
    tracker.process(*render(scene, 0.0), 1 / 60)
    blank = np.zeros((480, 640, 3), np.uint8)
    tracker.process(blank, blank, 1 / 60)
    # after the gap: first value unfiltered, no dragging along from the old position
    r = tracker.process(*render(scene, 2.0), 1 / 60)
    assert r.marker_filtered == pytest.approx(r.marker)
    assert r.marker2_filtered == pytest.approx(r.marker2)


def test_send_is_filtered_marker_without_eye_estimation(scene, synthetic_calib):
    tracker = DualTracker(synthetic_calib, settings(estimate_eye_position=False), {"a": LARGE, "b": LARGE})
    r = tracker.process(*render(scene, 0.5), 1 / 60)
    assert r.eye is None
    assert r.send == r.marker_filtered


def test_target_fallback_without_marker_b(scene, synthetic_calib):
    tracker = DualTracker(synthetic_calib, settings(use_two_markers=False), {"a": LARGE, "b": LARGE})
    r = tracker.process(*render(scene, 0.5), 1 / 60)
    assert r.blob2_a is None and r.marker2 is None
    assert r.eye_method == "target"


def test_needs_target_point_only_with_one_marker_and_eye_estimation():
    assert DualSettings(use_two_markers=False).needs_target_point()
    assert not DualSettings().needs_target_point()
    assert not DualSettings(use_two_markers=False, estimate_eye_position=False).needs_target_point()
    assert not DualSettings(use_two_markers=False, target_point_cm=(0.0, 0.0, 0.0)).needs_target_point()


def test_outlier_rejection_then_accept(scene, synthetic_calib):
    s = settings(max_jump_cm_per_s=100.0, max_consecutive_rejects=2)
    tracker = DualTracker(synthetic_calib, s, {"a": LARGE, "b": LARGE})
    assert not tracker.process(*render(scene, 0.0), 1 / 60).rejected
    # jump to a distant point in time of the path with a tiny dt -> implausible
    far = render(scene, 2.0)
    first, second, third = (tracker.process(*far, 1 / 60) for _ in range(3))
    assert first.rejected and first.send is None and first.jump_cm > 10
    assert second.rejected
    assert not third.rejected and third.send is not None  # accepted after 2 rejections


def test_lost_marker_resets_reference(scene, synthetic_calib):
    tracker = DualTracker(synthetic_calib, settings(max_jump_cm_per_s=100.0), {"a": LARGE, "b": LARGE})
    tracker.process(*render(scene, 0.0), 1 / 60)
    blank = np.zeros((480, 640, 3), np.uint8)
    lost = tracker.process(blank, blank, 1 / 60)
    assert not lost.detected and tracker.last_pose is None
    # reappearing far away: no outlier, because there is no reference anymore
    assert not tracker.process(*render(scene, 2.0), 1 / 60).rejected


def test_live_settings_update(synthetic_calib):
    tracker = DualTracker(synthetic_calib, settings(), {"a": LARGE, "b": LARGE})
    tracker.update_settings(settings(filter_min_cutoff=2.0, filter_beta=0.5, origin_mode="midpoint"))
    assert all(f.min_cutoff == 2.0 and f.beta == 0.5 for f in tracker.filters)
    assert tracker.triangulator.cam_a_pos_cm == pytest.approx((-75.0, 0.0, 0.0))


def test_packet_format():
    packet = make_packet((1.5, -2.0, 300.25), 1700000000.123)
    assert len(packet) == 48
    assert struct.unpack("<6d", packet) == (1.5, -2.0, 300.25, 1700000000.123, 0.0, 0.0)


# --- adapting the calibration to the running resolution ---

def test_half_resolution_tracks_same_position(scene, synthetic_calib):
    zones = ZoneSet(size=LARGE, rects=ZONES_A.rects)  # drawn at 640x480, scaled along
    tracker = DualTracker(synthetic_calib, settings(exclude_zones_a=zones, min_blob_area=5),
                          {"a": SMALL, "b": SMALL})
    assert tracker.warnings == []
    r = tracker.process(*render(scene, 1.0, SMALL), 1 / 60)
    truth_a, _b, _yaw = scene.markers_world(1.0)
    assert r.marker == pytest.approx(tuple(truth_a), abs=3.0)  # half the resolution -> double the pixel inaccuracy


def test_adapt_calibration_scales_k(synthetic_calib):
    adapted, warnings = adapt_calibration(synthetic_calib, {"a": SMALL, "b": LARGE})
    assert warnings == []
    assert adapted["camA"]["K"][0][0] == pytest.approx(300.0)
    assert adapted["camA"]["K"][1][2] == pytest.approx(120.0)
    assert adapted["camB"]["K"] == synthetic_calib["camB"]["K"]
    assert synthetic_calib["camA"]["K"][0][0] == 600.0  # original unchanged


def test_adapt_calibration_warns_on_aspect_change(synthetic_calib):
    _adapted, warnings = adapt_calibration(synthetic_calib, {"a": (1280, 720)})
    assert len(warnings) == 1 and "recalibrate" in warnings[0]


# --- geometry for the 3D view ---

def test_camera_geometry_synthetic(synthetic_calib):
    g = camera_geometry(synthetic_calib, "cam_a")
    assert g["baseline_cm"] == pytest.approx(150.0)
    assert g["angle_deg"] == pytest.approx(40.0)
    assert g["camera_a"]["position"] == pytest.approx([0, 0, 0])
    assert g["camera_b"]["position"] == pytest.approx([150, 0, 0])
    assert g["camera_a"]["forward"] == pytest.approx([0, 0, 1])
    assert g["camera_a"]["up"] == pytest.approx([0, 1, 0])
    # B is turned towards A by 40 degrees (looking left/-X and forward)
    fb = g["camera_b"]["forward"]
    assert math.degrees(math.atan2(fb[0], fb[2])) == pytest.approx(-40.0)
    assert g["camera_a"]["hfov_deg"] == pytest.approx(math.degrees(2 * math.atan(320 / 600)))


def test_camera_geometry_real_matches_legacy_formulas(real_calib):
    g = camera_geometry(real_calib)
    R = np.array(real_calib["R"])
    T = np.array(real_calib["T"])
    assert g["baseline_cm"] == pytest.approx(np.linalg.norm(T))
    assert g["angle_deg"] == pytest.approx(np.degrees(np.arccos((np.trace(R) - 1) / 2)))
    assert g["has_world_origin"] is True
    assert np.linalg.norm(g["camera_a"]["forward"]) == pytest.approx(1.0)


# --- plausibility checks: blob pairs, marker B distance, held rotation, outlier limit ---

def test_pair_check_accepts_the_true_point_and_rejects_a_mismatch(synthetic_calib):
    tri = Triangulator(synthetic_calib, origin_mode="cam_a")
    pa, pb = tri.project_to_cameras((20.0, 10.0, 300.0))
    good = tri.triangulate_checked(pa, pb)
    assert good.valid(1.0) and good.error_px < 0.01
    assert good.point == pytest.approx((20.0, 10.0, 300.0), abs=0.01)
    assert good.depth_a_cm == pytest.approx(300.0, abs=0.01) and good.depth_b_cm > 0
    # 40 px lower in camera B: no longer on the epipolar line of the blob in A
    bad = tri.triangulate_checked(pa, (pb[0], pb[1] + 40.0))
    assert bad.error_px > 10 and not bad.valid(10.0)
    assert bad.valid(0.0)  # 0 = error limit off, depth still checked


def test_pair_behind_a_camera_or_not_finite_is_never_valid():
    assert not PairCheck((0.0, 0.0, -50.0), -50.0, 100.0, 0.1).valid(10.0)
    assert not PairCheck((0.0, 0.0, 50.0), 50.0, -10.0, 0.1).valid(0.0)
    assert not PairCheck(None, math.nan, math.nan, math.inf).valid(0.0)


def test_non_finite_triangulation_counts_as_mismatch(scene, synthetic_calib, monkeypatch):
    tracker = DualTracker(synthetic_calib, settings(use_two_markers=False), {"a": LARGE, "b": LARGE})
    tracker.process(*render(scene, 0.0), 1 / 60)
    monkeypatch.setattr(tracker.triangulator, "triangulate_raw", lambda pa, pb: np.full((3, 1), np.nan))
    r = tracker.process(*render(scene, 1 / 60), 1 / 60)
    assert r.mismatch and not r.detected and r.send is None and r.pair_error_px is None
    assert tracker.last_pose is None
    r.to_dict()  # telemetry stays serialisable


def test_distractor_without_exclusion_zones_is_bypassed(scene, synthetic_calib, monkeypatch):
    """Fake camera A has a large blob in marker A's colour; without zones it is the
    largest blob, but it does not fit camera B's view."""
    tracker = DualTracker(synthetic_calib, settings(exclude_zones_a=ZoneSet()), {"a": LARGE, "b": LARGE})
    extra_passes = []
    monkeypatch.setattr(tracker_module, "find_blobs", lambda *a, **k: extra_passes.append(1) or [])
    for t in np.arange(0.0, 1.0, 1 / 60):
        r = tracker.process(*render(scene, t), 1 / 60)
        truth_a, _b, _yaw = scene.markers_world(t)
        assert r.detected and r.marker == pytest.approx(tuple(truth_a), abs=1.5)
        assert r.pair_error_px < 2
    # the candidates came from the whole-image search that found the distractor: no second pass
    assert extra_passes == []


def test_without_pair_check_the_distractor_wins_and_marker_b_is_ignored(scene, synthetic_calib):
    tracker = DualTracker(synthetic_calib, settings(exclude_zones_a=ZoneSet(), max_pair_error_px=0.0),
                          {"a": LARGE, "b": LARGE})
    r = tracker.process(*render(scene, 0.5), 1 / 60)
    truth_a, _b, _yaw = scene.markers_world(0.5)
    assert math.dist(r.marker, truth_a) > 20
    # marker B is far from that wrong point: not used for the head rotation
    assert r.marker2_ignored and r.marker2 is None and r.marker_distance_cm > 20
    assert r.eye_method == "target"


def test_mismatched_pair_gives_no_position(synthetic_calib):
    """One blob per camera that cannot be the same point: no position, filters restart."""
    tracker = DualTracker(synthetic_calib, settings(use_two_markers=False), {"a": LARGE, "b": LARGE})
    tri = tracker.triangulator
    pa, pb = tri.project_to_cameras((0.0, 0.0, 300.0))

    def disk(pt, dy=0):
        img = np.zeros((480, 640, 3), np.uint8)
        cv2.circle(img, (int(round(pt[0])), int(round(pt[1])) + dy), 12, (0, 255, 0), -1)
        return img

    assert tracker.process(disk(pa), disk(pb), 1 / 60).detected
    r = tracker.process(disk(pa), disk(pb, dy=80), 1 / 60)
    assert r.mismatch and not r.detected and r.send is None
    assert r.blob_a is not None and r.blob_b is not None  # still shown in the overlay
    assert tracker.last_pose is None
    r = tracker.process(disk(pa), disk(pb), 1 / 60)
    assert r.detected and r.marker_filtered == pytest.approx(r.marker)  # filter restarted


def test_wrong_marker_b_distance_falls_back_to_the_target(scene, synthetic_calib):
    s = settings(marker_b_local_offset_cm=(0.0, -6.0, 16.0), target_point_cm=(0.0, 0.0, 0.0))
    tracker = DualTracker(synthetic_calib, s, {"a": LARGE, "b": LARGE})
    r = tracker.process(*render(scene, 0.5), 1 / 60)
    assert r.marker2_ignored and r.marker2 is None
    assert r.marker_distance_cm == pytest.approx(math.hypot(6.0, 4.0), abs=1.5)
    assert r.eye_method == "target"
    tracker.update_settings(s.model_copy(update={"marker_b_distance_tolerance_cm": 0.0}))  # check off
    r = tracker.process(*render(scene, 0.5), 1 / 60)
    assert not r.marker2_ignored and r.eye_method == "two_markers"


def test_head_rotation_is_held_while_marker_b_is_briefly_lost(scene, synthetic_calib):
    s = settings(target_point_cm=(0.0, 0.0, 0.0))
    tracker = DualTracker(synthetic_calib, s, {"a": LARGE, "b": LARGE})
    r = tracker.process(*render(scene, 0.5), 1 / 60)
    assert r.eye_method == "two_markers"
    forward = r.head_forward
    # marker B's colour no longer matches anything
    tracker.update_settings(s.model_copy(update={"hsv_lower_b": (90, 250, 250), "hsv_upper_b": (91, 255, 255)}))
    r = tracker.process(*render(scene, 0.5), 0.2)
    assert r.marker2 is None and r.eye_method == "held"
    assert r.head_forward == pytest.approx(forward)
    rot = np.column_stack([np.cross(r.head_up, r.head_forward), r.head_up, r.head_forward])
    expected = np.asarray(r.marker_filtered) + rot @ np.asarray(s.marker_to_eye_offset_cm)
    assert r.eye == pytest.approx(tuple(expected), abs=1e-6)
    assert tracker.process(*render(scene, 0.5), 0.2).eye_method == "held"
    assert tracker.process(*render(scene, 0.5), 0.2).eye_method == "target"  # 0.6 s > HOLD_ROTATION_S


def test_outlier_limit_grows_with_the_time_since_the_last_accepted_pose(scene, synthetic_calib):
    s = settings(use_two_markers=False, max_jump_cm_per_s=100.0, max_consecutive_rejects=10)
    tracker = DualTracker(synthetic_calib, s, {"a": LARGE, "b": LARGE})
    frames = render(scene, 0.0)
    r = tracker.process(*frames, 1 / 60)
    tracker.last_pose = (r.marker[0] + 4.0, r.marker[1], r.marker[2])  # 4 cm away
    # 100 cm/s: 1.7 cm after one frame, 3.3 after two, 5 after three
    assert [tracker.process(*frames, 1 / 60).rejected for _ in range(3)] == [True, True, False]


def test_find_blobs_lists_the_largest_first():
    img = np.zeros((480, 640, 3), np.uint8)
    for x, radius in ((100, 8), (300, 20), (500, 14)):
        cv2.circle(img, (x, 240), radius, (0, 255, 0), -1)
    blobs = find_blobs(img, (51, 94, 31), (116, 255, 255), 20, 20000, limit=2)
    assert [round(b[0]) for b in blobs] == [300, 500]


def test_capture_times_align_the_views_of_unsynchronised_cameras(synthetic_calib):
    """Camera B captures 6 ms after A while the marker moves 3 m/s sideways: with the
    capture times B's blob is interpolated back to A's moment."""
    tri = Triangulator(synthetic_calib, origin_mode="cam_a")
    delay = 0.006

    def point(t):
        return (-60.0 + 300.0 * t, 10.0, 300.0)

    def disk(pt):  # sub-pixel centre (shift=4: 1/16 px)
        img = np.zeros((480, 640, 3), np.uint8)
        cv2.circle(img, (int(round(pt[0] * 16)), int(round(pt[1] * 16))), 12 * 16, (0, 255, 0), -1, shift=4)
        return img

    errors = {}
    for aligned in (False, True):
        tracker = DualTracker(synthetic_calib, settings(use_two_markers=False, max_jump_cm_per_s=1000.0),
                              {"a": LARGE, "b": LARGE})
        errs = []
        for k in range(20):
            t = k / 75
            pa = tri.project_to_cameras(point(t))[0]
            pb = tri.project_to_cameras(point(t + delay))[1]
            r = tracker.process(disk(pa), disk(pb), 1 / 75, (t, t + delay) if aligned else None)
            if k:  # the first frame has no previous one to interpolate from
                errs.append(math.dist(r.marker, point(t)))
        errors[aligned] = max(errs)
    assert errors[False] > 1.0
    assert errors[True] < 0.2


def test_no_interpolation_across_a_gap(synthetic_calib):
    tracker = DualTracker(synthetic_calib, settings(use_two_markers=False), {"a": LARGE, "b": LARGE})
    tri = tracker.triangulator
    pa, pb = tri.project_to_cameras((0.0, 0.0, 300.0))
    far_b = tri.project_to_cameras((30.0, 0.0, 300.0))[1]

    def disk(pt):
        img = np.zeros((480, 640, 3), np.uint8)
        cv2.circle(img, (int(round(pt[0])), int(round(pt[1]))), 12, (0, 255, 0), -1)
        return img

    tracker.process(disk(pa), disk(far_b), 1 / 75, (0.0, 0.006))
    # 0.2 s later: far too long ago to interpolate from, the blobs are used as they are
    r = tracker.process(disk(pa), disk(pb), 0.2, (0.2, 0.206))
    assert r.marker == pytest.approx(tri.triangulate(r.blob_a, r.blob_b), abs=1e-6)
