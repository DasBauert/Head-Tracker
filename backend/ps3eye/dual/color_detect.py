"""Detects the coloured headband marker via an HSV colour threshold.

Why HSV instead of an RGB threshold: in HSV space the hue (H) is separate from
the brightness (V) - the "marker colour vs. rest" decision then hardly depends
on lighting variations, which matter much more in a 5 m tracking area with
uneven room light than on a small desktop rig.
"""

import math

import cv2
import numpy as np

SEARCH_BUFFER_PX = 15  # on top of the possible movement and the marker size
MIN_NEAREST_DEPTH_CM = 10.0
_OPEN_KERNEL = np.ones((3, 3), np.uint8)
_CLOSE_KERNEL = np.ones((7, 7), np.uint8)

# Old resolution names - for converting exclusion zones that were defined at
# another resolution (see apply_exclude_zones).
_RES_SIZE = {"SMALL": (320, 240), "LARGE": (640, 480)}


def hsv_in_range(hsv, lower, upper):
    """cv2.inRange for HSV thresholds. The hue is a circle: with lower hue > upper
    hue the range runs across the end of the scale (e.g. 170..5 for red)."""
    if lower[0] <= upper[0]:
        return cv2.inRange(hsv, np.array(lower), np.array(upper))
    return cv2.bitwise_or(cv2.inRange(hsv, np.array(lower), np.array((179, upper[1], upper[2]))),
                          cv2.inRange(hsv, np.array((0, lower[1], lower[2])), np.array(upper)))


def widen_hue(hue_lower, hue_upper, margin):
    """The hue range made larger by margin on both sides; the whole circle if nothing stays out."""
    if (hue_upper - hue_lower) % 180 + 2 * margin >= 179:
        return 0, 179
    return (hue_lower - margin) % 180, (hue_upper + margin) % 180


def apply_exclude_zones(mask, zones, zones_res=None):
    """Sets all pixels inside the exclusion zones to 0 - no marker can be found
    there anymore. Changes mask IN PLACE and returns it.

    zones: list of (x1, y1, x2, y2) in pixels, as stored in the settings
    (exclude_zones_a/_b). Meant for fixed distractors in the image that happen
    to glow in the marker colour (plant, lamp, poster) - instead of narrowing
    the HSV threshold and thereby losing the real marker, this image area is
    simply masked out.

    zones_res: image size (width, height) the zones were defined at (or the old
    resolution name "SMALL"/"LARGE"). If it differs from the current image
    size, the rectangles are scaled along - otherwise a zone drawn at 640x480
    would be off by a factor of 2 at 320x240. None = no scaling.
    """
    if not zones:
        return mask
    h, w = mask.shape[:2]
    sx = sy = 1.0
    ref = _RES_SIZE.get(zones_res) if isinstance(zones_res, str) else zones_res
    if ref is not None and (ref[0] != w or ref[1] != h):
        sx, sy = w / float(ref[0]), h / float(ref[1])
    for zone in zones:
        x1, y1, x2, y2 = zone
        x_lo = max(int(round(min(x1, x2) * sx)), 0)
        x_hi = min(int(round(max(x1, x2) * sx)), w)
        y_lo = max(int(round(min(y1, y2) * sy)), 0)
        y_hi = min(int(round(max(y1, y2) * sy)), h)
        if x_hi > x_lo and y_hi > y_lo:
            mask[y_lo:y_hi, x_lo:x_hi] = 0
    return mask


def detect_marker(frame_bgr, hsv_lower, hsv_upper, min_area, max_area,
                  exclude_zones=None, zones_res=None):
    """Finds the largest blob within the HSV threshold in the image.

    Returns (blob, mask). blob is (cx, cy, area) of the largest matching blob
    or None if none lies within [min_area, max_area]. mask is returned as well
    (e.g. for the mask view of the marker colour page).

    exclude_zones/zones_res: optional exclusion zones (see apply_exclude_zones)
    - image areas that are not searched at all.
    """
    mask = marker_mask(frame_bgr, hsv_lower, hsv_upper, exclude_zones, zones_res)
    blobs = blobs_in_mask(mask, min_area, max_area, limit=1)
    return (blobs[0] if blobs else None), mask


def marker_mask(frame_bgr, hsv_lower, hsv_upper, exclude_zones=None, zones_res=None):
    """Pixels within the HSV threshold, exclusion zones removed, cleaned up."""
    hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
    mask = hsv_in_range(hsv, hsv_lower, hsv_upper)
    # Remove exclusion zones BEFORE the morphology: afterwards a bright distractor
    # can no longer grow into a neighbouring real blob through closing (7x7 kernel)
    # and pull its centroid.
    apply_exclude_zones(mask, exclude_zones, zones_res)
    # Remove noise (open) and close small gaps in the band (close) before the
    # area centroid is determined.
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, _OPEN_KERNEL)
    return cv2.morphologyEx(mask, cv2.MORPH_CLOSE, _CLOSE_KERNEL)


def blobs_in_mask(mask, min_area, max_area, limit=None) -> list[tuple[float, float, int]]:
    """Blobs (cx, cy, area) within [min_area, max_area], largest first."""
    n, _labels, stats, centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)
    blobs = [
        (float(centroids[i][0]), float(centroids[i][1]), int(stats[i, cv2.CC_STAT_AREA]))
        for i in range(1, n)  # 0 = background
        if min_area <= stats[i, cv2.CC_STAT_AREA] <= max_area
    ]
    blobs.sort(key=lambda b: b[2], reverse=True)
    return blobs[:limit] if limit is not None else blobs


def find_blobs(frame_bgr, hsv_lower, hsv_upper, min_area, max_area, exclude_zones=None, zones_res=None,
               limit=3) -> list[tuple[float, float, int]]:
    """The limit largest blobs in the marker colour - candidates when the largest
    one does not fit the other camera's view (a distractor of the same colour)."""
    mask = marker_mask(frame_bgr, hsv_lower, hsv_upper, exclude_zones, zones_res)
    return blobs_in_mask(mask, min_area, max_area, limit)


def search_half_px(f_px, depth_cm, speed_cm_s, dt_s, area) -> int:
    """How far around its last position a marker can be in the next frame: the
    movement possible until then, seen from its distance to the camera, plus the
    marker's own radius and a buffer."""
    movement_cm = speed_cm_s * dt_s
    nearest_cm = max(depth_cm - movement_cm, MIN_NEAREST_DEPTH_CM)  # it may also come closer meanwhile
    return int(f_px * movement_cm / nearest_cm + math.sqrt(area / math.pi) + SEARCH_BUFFER_PX)


def detect_near(frame_bgr, hsv_lower, hsv_upper, min_area, max_area, center, half,
                exclude_zones=None, zones_res=None):
    """detect_marker only in a square around center. Returns the blob (x, y, area)
    in image coordinates or None; also None if the blob touches the edge of the
    square, because it may be cut off there and its centroid wrong."""
    h, w = frame_bgr.shape[:2]
    x0, y0 = max(int(center[0]) - half, 0), max(int(center[1]) - half, 0)
    x1, y1 = min(int(center[0]) + half + 1, w), min(int(center[1]) + half + 1, h)
    if x1 <= x0 or y1 <= y0:
        return None
    hsv = cv2.cvtColor(frame_bgr[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
    mask = hsv_in_range(hsv, hsv_lower, hsv_upper)
    if exclude_zones:  # the zones are given for the whole image
        full = np.zeros((h, w), np.uint8)
        full[y0:y1, x0:x1] = mask
        mask = apply_exclude_zones(full, exclude_zones, zones_res)[y0:y1, x0:x1]
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, _OPEN_KERNEL)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, _CLOSE_KERNEL)
    n, _labels, stats, centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)
    best = None
    for i in range(1, n):
        area = stats[i, cv2.CC_STAT_AREA]
        if min_area <= area <= max_area and (best is None or area > stats[best, cv2.CC_STAT_AREA]):
            best = i
    if best is None:
        return None
    left, top = stats[best, cv2.CC_STAT_LEFT], stats[best, cv2.CC_STAT_TOP]
    right, bottom = left + stats[best, cv2.CC_STAT_WIDTH], top + stats[best, cv2.CC_STAT_HEIGHT]
    if (left == 0 and x0 > 0) or (top == 0 and y0 > 0) or (right == x1 - x0 and x1 < w) or (bottom == y1 - y0 and y1 < h):
        return None
    cx, cy = centroids[best]
    return cx + x0, cy + y0, stats[best, cv2.CC_STAT_AREA]


def color_halo_mask(frame_bgr, hue_lower, hue_upper, s_min=15, v_min=25):
    """Wider hue range than detect_marker(): same hue range, but much lower
    minimum saturation/value - also catches the faint, washed-out halo/reflex
    of the marker on skin/hair, which is too weak for the actual position
    detection but still looks visibly coloured in the image. Only meant for
    inpainting masks (see dual/dataset.py, for both markers/colours) - for the
    position detection the narrower threshold of detect_marker() stays decisive.
    """
    hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
    return hsv_in_range(hsv, (hue_lower, s_min, v_min), (hue_upper, 255, 255))
