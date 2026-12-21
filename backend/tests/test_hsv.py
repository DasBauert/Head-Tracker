import cv2
import numpy as np
import pytest

from ps3eye.dual.color_detect import detect_marker, detect_near, hsv_in_range, widen_hue
from ps3eye.dual.hsv import sample_hsv, suggest_range


def test_sample_hsv_median_of_patch():
    img = np.zeros((100, 100, 3), np.uint8)
    img[:, :] = (0, 200, 0)  # BGR green -> H=60
    img[50, 50] = (255, 255, 255)  # an outlier pixel in the window does not affect the median
    h, s, v = sample_hsv(img, 50, 50)
    assert (h, s, v) == (60, 255, 200)


def test_sample_hsv_at_border_and_outside():
    img = np.full((40, 60, 3), 128, np.uint8)
    assert sample_hsv(img, 0, 0)[2] == 128
    with pytest.raises(ValueError):
        sample_hsv(img, 100, 10)


def test_sample_hsv_of_red_across_the_end_of_the_scale():
    hsv = np.zeros((20, 20, 3), np.uint8)
    hsv[..., 1:] = 200
    hsv[:, :10, 0] = 178
    hsv[:, 10:, 0] = 2
    h, _s, _v = sample_hsv(cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR), 10, 10)
    assert h in (178, 179, 0, 1, 2)


def test_suggest_range_clamps_sat_and_val_and_wraps_the_hue():
    lower, upper = suggest_range((3, 240, 30))
    assert lower == (175, 170, 0)
    assert upper == (11, 255, 100)
    lower, upper = suggest_range((175, 100, 200))
    assert (lower[0], upper[0]) == (167, 3)


def hue_image(*hues):
    """One column per hue, fully saturated."""
    hsv = np.zeros((10, len(hues), 3), np.uint8)
    hsv[..., 0] = np.array(hues, np.uint8)
    hsv[..., 1:] = 255
    return hsv


def test_hue_range_across_the_end_of_the_scale():
    mask = hsv_in_range(hue_image(119, 120, 179, 0, 5, 6), (120, 50, 50), (5, 255, 255))
    assert mask[0].tolist() == [0, 255, 255, 255, 255, 0]


def test_wrapped_hue_range_still_checks_saturation_and_value():
    hsv = hue_image(175, 2)
    hsv[..., 1] = 10
    assert not hsv_in_range(hsv, (170, 50, 50), (5, 255, 255)).any()


def test_plain_hue_range_is_unchanged():
    mask = hsv_in_range(hue_image(9, 10, 20, 21), (10, 50, 50), (20, 255, 255))
    assert mask[0].tolist() == [0, 255, 255, 0]


@pytest.mark.parametrize("hue", [175, 0, 4])
def test_detection_finds_a_marker_in_a_wrapped_range(hue):
    hsv = np.zeros((240, 320, 3), np.uint8)
    cv2.circle(hsv, (100, 120), 15, (hue, 255, 200), -1)
    img = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    lower, upper = (170, 100, 50), (5, 255, 255)
    assert detect_marker(img, lower, upper, 20, 20000)[0][:2] == pytest.approx((100, 120), abs=0.5)
    assert detect_near(img, lower, upper, 20, 20000, (100, 120), 40)[:2] == pytest.approx((100, 120), abs=0.5)


def test_widen_hue():
    assert widen_hue(50, 60, 12) == (38, 72)
    assert widen_hue(5, 170, 12) == (0, 179)  # nothing stays out
    assert widen_hue(170, 5, 12) == (158, 17)
    assert widen_hue(3, 10, 12) == (171, 22)


def test_suggested_range_detects_sampled_colour():
    img = np.zeros((120, 160, 3), np.uint8)
    cv2.circle(img, (80, 60), 15, (40, 180, 220), -1)  # orange-yellow
    lower, upper = suggest_range(sample_hsv(img, 80, 60))
    mask = cv2.inRange(cv2.cvtColor(img, cv2.COLOR_BGR2HSV), np.array(lower), np.array(upper))
    assert mask[60, 80] == 255 and mask[5, 5] == 0
