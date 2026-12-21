import cv2
import numpy as np
import pytest

from ps3eye.common.smoothing import OneEuroFilter


def test_filter_first_value_passes_through():
    f = OneEuroFilter(0.01, 0.01)
    assert f.update(42.0, 0.0125) == 42.0


def test_filter_constant_input_stays_constant():
    f = OneEuroFilter(0.01, 0.01)
    for _ in range(50):
        out = f.update(5.0, 0.0125)
    assert out == pytest.approx(5.0)


def test_filter_smooths_step_but_converges():
    f = OneEuroFilter(1.0, 0.3)
    f.update(0.0, 0.0125)
    first = f.update(10.0, 0.0125)
    assert 0.0 < first < 10.0
    for _ in range(2000):
        out = f.update(10.0, 0.0125)
    assert out == pytest.approx(10.0, abs=1e-3)
