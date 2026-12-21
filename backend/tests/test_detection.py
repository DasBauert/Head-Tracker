"""color_detect (dual) and led_detect (single) on synthetic images."""

import cv2
import numpy as np
import pytest

from ps3eye.common.camera_utils import to_bgr
from ps3eye.dual.color_detect import apply_exclude_zones, detect_marker
from ps3eye.single.led_detect import detect_leds

GREEN_LOWER = (51, 94, 31)
GREEN_UPPER = (116, 255, 255)


def _frame_with_disks(disks, size=(640, 480)):
    img = np.zeros((size[1], size[0], 3), np.uint8)
    for (x, y), r, bgr in disks:
        cv2.circle(img, (x, y), r, bgr, -1)
    return img


def test_detect_green_marker_center():
    frame = _frame_with_disks([((400, 120), 12, (0, 255, 0))])
    blob, mask = detect_marker(frame, GREEN_LOWER, GREEN_UPPER, 20, 20000)
    assert blob is not None
    assert blob[0] == pytest.approx(400, abs=0.5)
    assert blob[1] == pytest.approx(120, abs=0.5)
    assert mask.shape == (480, 640)


def test_largest_blob_wins_and_red_is_ignored():
    frame = _frame_with_disks([
        ((100, 100), 6, (0, 255, 0)),
        ((300, 300), 15, (0, 255, 0)),
        ((500, 300), 30, (0, 0, 255)),
    ])
    blob, _ = detect_marker(frame, GREEN_LOWER, GREEN_UPPER, 20, 20000)
    assert blob[:2] == pytest.approx((300, 300), abs=0.5)


def test_exclude_zone_removes_marker():
    frame = _frame_with_disks([((400, 120), 12, (0, 255, 0))])
    blob, _ = detect_marker(frame, GREEN_LOWER, GREEN_UPPER, 20, 20000, [(380, 100, 420, 140)], "LARGE")
    assert blob is None


def test_exclude_zones_are_rescaled():
    mask = np.full((240, 320), 255, np.uint8)  # SMALL image, zone in LARGE pixels
    apply_exclude_zones(mask, [(0, 0, 100, 100)], "LARGE")
    assert mask[:50, :50].max() == 0
    assert mask[51, 51] == 255


def test_to_bgr_swaps_channels():
    rgb = np.zeros((2, 2, 3), np.uint8)
    rgb[..., 0] = 255  # rot in RGB
    assert to_bgr(rgb)[0, 0].tolist() == [0, 0, 255]


def test_detect_leds_sorted_by_area():
    gray = np.zeros((480, 640), np.uint8)
    for (x, y), r in [((100, 200), 3), ((300, 200), 6), ((200, 100), 4)]:
        cv2.circle(gray, (x, y), r, 255, -1)
    pts = detect_leds(gray, 200, 5, 500)
    assert [round(p[0]) for p in pts] == [300, 200, 100]
