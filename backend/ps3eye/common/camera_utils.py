"""Small shared camera helper for all frame sources.

pseyepy delivers frames in RGB channel order, but OpenCV (cv2.cvtColor with
*2HSV/GRAY, imwrite, ...) expects BGR - without correction red and blue are
swapped in the shown/saved image, AND the HSV colour detection
(color_detect.py) works with swapped channels (measurable for a green that is
not perfectly pure). Convert once centrally here instead of at every call site.
"""

import cv2


def to_bgr(frame):
    """Converts a frame read by pseyepy (RGB) to BGR (OpenCV convention)."""
    return cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
