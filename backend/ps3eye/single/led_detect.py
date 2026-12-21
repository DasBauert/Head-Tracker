import cv2


def detect_leds(gray, threshold, min_area, max_area, max_points=6):
    """Finds bright blobs (IR LEDs) in the greyscale image.

    Uses the binary mask centroid from connectedComponentsWithStats. (An attempt
    to make this more subpixel-accurate by brightness weighting turned out
    worse: with small, almost binary-bright blobs, weighting by raw brightness
    amplifies normal sensor noise more than the fixed threshold decision does.)

    Returns a list of (x, y, area) sorted by area, descending.
    """
    _, mask = cv2.threshold(gray, threshold, 255, cv2.THRESH_BINARY)
    n, _labels, stats, centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)

    points = []
    for i in range(1, n):  # 0 = background
        area = stats[i, cv2.CC_STAT_AREA]
        if min_area <= area <= max_area:
            cx, cy = centroids[i]
            points.append((cx, cy, area))

    points.sort(key=lambda p: p[2], reverse=True)
    return points[:max_points]
