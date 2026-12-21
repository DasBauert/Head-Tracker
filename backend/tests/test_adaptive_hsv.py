"""EXPERIMENTAL test mode: colour range that follows the marker (dual/adaptive_hsv.py)."""

import cv2
import numpy as np
import pytest

from ps3eye.dual import adaptive_hsv
from ps3eye.dual.adaptive_hsv import AdaptiveHsvDetector
from ps3eye.dual.color_detect import detect_marker
from ps3eye.dual.settings import DualSettings
from ps3eye.dual.tracker import DualTracker

GREEN = ((51, 94, 31), (116, 255, 255))
RED = ((0, 128, 69), (29, 255, 255))
AREA = (20, 20000)


def frame_with(*disks, background=30, seed=1):
    """disks: ((x, y), radius, (h, s, v)); grey background with some noise."""
    noise = np.random.default_rng(seed).normal(0, 2, (480, 640, 3))
    img = np.clip(background + noise, 0, 255).astype(np.uint8)
    for center, radius, hsv in disks:
        bgr = cv2.cvtColor(np.uint8([[hsv]]), cv2.COLOR_HSV2BGR)[0, 0]
        cv2.circle(img, center, radius, tuple(int(c) for c in bgr), -1)
    return img


def test_first_frame_searches_everything_then_near_the_marker():
    d = AdaptiveHsvDetector()
    blob = d.detect("a", frame_with(((400, 120), 12, (60, 255, 200))), *GREEN, *AREA)
    assert blob[:2] == pytest.approx((400, 120), abs=0.5) and d.status()["a"]["mode"] == "full"
    blob = d.detect("a", frame_with(((405, 123), 12, (60, 255, 200))), *GREEN, *AREA)
    assert blob[:2] == pytest.approx((405, 123), abs=0.5) and d.status()["a"]["mode"] == "near"


def test_range_is_built_around_the_colour_of_the_last_frame():
    d = AdaptiveHsvDetector()
    d.detect("a", frame_with(((400, 120), 12, (70, 200, 150))), *GREEN, *AREA)
    assert d.status()["a"]["lower"] == pytest.approx((60, 150, 90), abs=2)  # colour conversion rounds
    assert d.status()["a"]["upper"] == pytest.approx((80, 250, 210), abs=2)


def test_follows_a_marker_getting_darker_than_the_configured_range():
    d = AdaptiveHsvDetector()
    for v in range(200, 19, -5):
        frame = frame_with(((300, 200), 15, (60, 255, v)))
        assert d.detect("a", frame, *GREEN, *AREA) is not None, f"lost at V={v}"
    assert d.status()["a"]["mode"] == "near"
    assert detect_marker(frame, *GREEN, *AREA)[0] is None  # the normal search does not find it anymore


def test_red_marker_across_the_end_of_the_hue_scale():
    d = AdaptiveHsvDetector()
    for hue in (6, 4, 2, 0, 178, 176, 178, 0, 3):
        blob = d.detect("b", frame_with(((200, 300), 15, (hue, 255, 200))), *RED, *AREA)
        assert blob is not None and blob[:2] == pytest.approx((200, 300), abs=0.5), f"lost at hue {hue}"
    assert d.status()["b"]["mode"] == "near"


def test_stays_on_the_marker_when_something_larger_appears_elsewhere():
    d = AdaptiveHsvDetector()
    marker = ((100, 100), 12, (60, 255, 200))
    d.detect("a", frame_with(marker), *GREEN, *AREA)
    frame = frame_with(marker, ((500, 400), 40, (60, 255, 200)))
    assert d.detect("a", frame, *GREEN, *AREA)[:2] == pytest.approx((100, 100), abs=0.5)
    assert detect_marker(frame, *GREEN, *AREA)[0][:2] == pytest.approx((500, 400), abs=0.5)  # normal search jumps


def test_finds_a_marker_again_that_jumped_far_away():
    d = AdaptiveHsvDetector()
    d.detect("a", frame_with(((100, 100), 12, (60, 255, 200))), *GREEN, *AREA)
    assert d.detect("a", frame_with(((550, 400), 12, (60, 255, 200))), *GREEN, *AREA)[:2] == pytest.approx((550, 400), abs=0.5)
    assert d.status()["a"]["mode"] == "full"


def test_short_cover_in_the_dark_does_not_lose_the_followed_colour():
    d = AdaptiveHsvDetector()
    for v in range(200, 19, -5):
        d.detect("a", frame_with(((300, 200), 15, (60, 255, v))), *GREEN, *AREA)
    for _ in range(10):
        assert d.detect("a", frame_with(), *GREEN, *AREA) is None
    assert d.status()["a"]["mode"] == "lost"
    assert d.detect("a", frame_with(((310, 205), 15, (60, 255, 20))), *GREEN, *AREA) is not None


def test_forgets_the_range_after_being_lost_for_long():
    d = AdaptiveHsvDetector()
    d.detect("a", frame_with(((300, 200), 15, (60, 255, 200))), *GREEN, *AREA)
    for _ in range(adaptive_hsv.LOST_LIMIT + 1):
        d.detect("a", frame_with(), *GREEN, *AREA)
    assert d.status()["a"]["lower"] is None
    # a dark marker is out of the configured range and no followed range is left
    assert d.detect("a", frame_with(((300, 200), 15, (60, 255, 20))), *GREEN, *AREA) is None


def test_hue_distance_of_a_wrapped_range():
    assert adaptive_hsv._hue_distance(175, 170, 5) == 0
    assert adaptive_hsv._hue_distance(2, 170, 5) == 0
    assert adaptive_hsv._hue_distance(10, 170, 5) == 5
    assert adaptive_hsv._hue_distance(160, 170, 5) == 10


def test_hue_cannot_drift_away_from_the_configured_range():
    d = AdaptiveHsvDetector()
    configured = ((51, 94, 31), (80, 255, 255))
    last_found = None
    for hue in range(60, 140, 4):
        if d.detect("a", frame_with(((300, 200), 15, (hue, 255, 200))), *configured, *AREA) is not None:
            last_found = hue
    assert last_found <= 80 + adaptive_hsv.HUE_MARGIN + adaptive_hsv.HUE_WINDOW
    assert d.detect("a", frame_with(((300, 200), 15, (130, 255, 200))), *configured, *AREA) is None


def test_sudden_growth_is_not_followed():
    """The background takes on the marker colour: not a marker, the region must not stick to it."""
    d = AdaptiveHsvDetector()
    d.detect("a", frame_with(((300, 200), 8, (60, 255, 200))), *GREEN, *AREA)
    assert d.status()["a"]["mode"] == "full"
    frame = frame_with(((300, 200), 60, (60, 255, 200)))
    d.detect("a", frame, *GREEN, *AREA)
    assert d.status()["a"]["mode"] == "full"  # back to the search with the configured range


def test_exclusion_zones_apply_in_the_near_search():
    d = AdaptiveHsvDetector()
    marker = ((300, 200), 12, (60, 255, 200))
    d.detect("a", frame_with(marker), *GREEN, *AREA)
    assert d.detect("a", frame_with(marker), *GREEN, *AREA, [(280, 180, 320, 220)], (640, 480)) is None


def test_setting_a_new_colour_by_hand_starts_over():
    d = AdaptiveHsvDetector()
    frame = frame_with(((300, 200), 12, (60, 255, 200)))
    d.detect("a", frame, *GREEN, *AREA)
    d.detect("a", frame, (50, 94, 31), (116, 255, 255), *AREA)
    assert d.status()["a"]["mode"] == "full"


def test_marker_at_the_image_border():
    d = AdaptiveHsvDetector()
    for _ in range(3):
        blob = d.detect("a", frame_with(((3, 476), 15, (60, 255, 200))), *GREEN, *AREA)
    assert blob is not None and d.status()["a"]["mode"] == "near"


def tracker(synthetic_calib, **settings):
    return DualTracker(synthetic_calib, DualSettings(**settings), {"a": (640, 480), "b": (640, 480)})


def test_tracker_mode_is_off_by_default_and_reports_nothing(synthetic_calib):
    t = tracker(synthetic_calib, use_two_markers=False)
    assert DualSettings().adaptive_hsv_test is False
    frame = frame_with(((300, 200), 12, (60, 255, 200)))
    r = t.process(frame, frame, 1 / 60)
    assert r.adaptive_hsv is None and t.adaptive.status() == {}


def test_tracker_uses_the_mode_for_all_markers_and_cameras(synthetic_calib):
    t = tracker(synthetic_calib, adaptive_hsv_test=True)
    frame = frame_with(((300, 200), 12, (60, 255, 200)), ((340, 200), 12, (10, 255, 200)))
    assert t.process(frame, frame, 1 / 60).detected
    r = t.process(frame, frame, 1 / 60)
    assert set(r.adaptive_hsv) == {"marker_a_cam_a", "marker_a_cam_b", "marker_b_cam_a", "marker_b_cam_b"}
    assert all(s["mode"] == "near" for s in r.adaptive_hsv.values())


def test_switching_the_mode_off_and_on_starts_over(synthetic_calib):
    t = tracker(synthetic_calib, use_two_markers=False, adaptive_hsv_test=True)
    frame = frame_with(((300, 200), 12, (60, 255, 200)))
    t.process(frame, frame, 1 / 60)
    assert t.adaptive.status()
    t.update_settings(t.settings.model_copy(update={"adaptive_hsv_test": False}))
    assert t.process(frame, frame, 1 / 60).adaptive_hsv is None
    t.update_settings(t.settings.model_copy(update={"adaptive_hsv_test": True}))
    assert t.process(frame, frame, 1 / 60).adaptive_hsv["marker_a_cam_a"]["mode"] == "full"
