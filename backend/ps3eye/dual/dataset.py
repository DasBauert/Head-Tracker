"""Training data for a later model "find head/eyes without markers".

Label = eye position computed via triangulation + two-marker head rotation,
projected back into each camera. In the saved training image the markers are
removed locally (inpaint the core, decolour the coloured halo); the raw image
is stored as well as a safety net.
"""

import csv
import os
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .. import paths
from .color_detect import color_halo_mask, widen_hue

LABEL_HEADER = [
    "cam", "filename", "x_px", "y_px",
    "marker_x_px", "marker_y_px", "area_px", "depth_cm", "capture_epoch",
    "marker2_x_px", "marker2_y_px", "yaw_deg",
]
CAMS = {"a": "camA", "b": "camB"}

MIN_SAVE_INTERVAL_S = 0.2   # neighbouring frames are almost identical - do not save every one
DISCARD_EDGE_COUNT = 5      # discard the first/last examples of a detection series
INPAINT_RADIUS = 8
MASK_DILATE_PX = 6
REMOVE_RADIUS_CM = 10.0     # Marker A (Stirnband)
REMOVE_RADIUS_CM_B = 3.0    # marker B (mast above the head) - smaller, otherwise face/hair would go too
HALO_HUE_MARGIN = 12
HALO_S_MIN = 4
HALO_V_MIN = 5


def dataset_dir() -> Path:
    return paths.variant_dir("dual") / "dataset"


def labels_file() -> Path:
    return dataset_dir() / "labels.csv"


# --- removing markers --------------------------------------------------------------


def _local_area_mask(shape, center, radius_px):
    m = np.zeros(shape[:2], dtype=np.uint8)
    cv2.circle(m, (int(round(center[0])), int(round(center[1]))), max(int(round(radius_px)), 1), 255, -1)
    return m


def _suppress_hue(frame_bgr, mask, roi, ring_width_px=25):
    """Replace hue/saturation of the mask by the median of a ring outside the
    ROI, cap the brightness at the surroundings."""
    if not np.any(mask):
        return frame_bgr
    hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV).astype(np.int32)
    ring = cv2.subtract(cv2.dilate(roi, np.ones((ring_width_px, ring_width_px), np.uint8)), roi)
    ring_pixels = hsv[ring > 0]
    if len(ring_pixels) == 0:
        return frame_bgr
    local = np.median(ring_pixels, axis=0).astype(int)
    out = hsv.copy()
    m = mask > 0
    out[..., 0][m] = local[0]
    out[..., 1][m] = local[1]
    out[..., 2][m] = np.minimum(out[..., 2][m], local[2])
    return cv2.cvtColor(out.astype(np.uint8), cv2.COLOR_HSV2BGR)


def remove_marker(frame_bgr, strict_mask, blob, depth_cm, K, hue_lower, hue_upper, radius_cm):
    """Remove one marker locally: decolour the halo, then inpaint the core.
    Radius in pixels from the real depth (f * r / z)."""
    x, y, _area = blob
    f_px = (K[0, 0] + K[1, 1]) / 2.0
    roi = _local_area_mask(frame_bgr.shape, (x, y), f_px * radius_cm / depth_cm)
    core = cv2.dilate(cv2.bitwise_and(strict_mask, roi), np.ones((MASK_DILATE_PX, MASK_DILATE_PX), np.uint8))
    halo = color_halo_mask(frame_bgr, *widen_hue(hue_lower, hue_upper, HALO_HUE_MARGIN),
                           s_min=HALO_S_MIN, v_min=HALO_V_MIN)
    halo_only = cv2.bitwise_and(cv2.bitwise_and(halo, roi), cv2.bitwise_not(core))
    cleaned = _suppress_hue(frame_bgr, halo_only, roi)
    return cv2.inpaint(cleaned, core, INPAINT_RADIUS, cv2.INPAINT_NS)


@dataclass
class CameraSample:
    """Everything needed for one example of one camera."""
    frame: np.ndarray
    mask_a: np.ndarray
    blob_a: tuple
    depth_a: float
    mask_b: np.ndarray | None
    blob_b: tuple | None
    depth_b: float | None
    eye_px: tuple
    K: np.ndarray


def remove_markers(s: CameraSample, settings) -> np.ndarray:
    out = remove_marker(s.frame, s.mask_a, s.blob_a, s.depth_a, s.K, settings.hsv_lower[0], settings.hsv_upper[0],
                        REMOVE_RADIUS_CM)
    if s.blob_b is not None and s.depth_b is not None:
        out = remove_marker(out, s.mask_b, s.blob_b, s.depth_b, s.K, settings.hsv_lower_b[0], settings.hsv_upper_b[0],
                            REMOVE_RADIUS_CM_B)
    return out


# --- saving ----------------------------------------------------------------------


def migrate_labels_header(path: Path) -> None:
    """Extend an existing labels.csv additively to LABEL_HEADER (old rows stay)."""
    with open(path, newline="") as f:
        rows = list(csv.reader(f))
    if not rows or rows[0] == LABEL_HEADER or rows[0] != LABEL_HEADER[: len(rows[0])]:
        return
    pad = len(LABEL_HEADER) - len(rows[0])
    with open(path, "w", newline="") as f:
        csv.writer(f).writerows([LABEL_HEADER] + [r + [""] * pad for r in rows[1:]])


class DatasetWriter:
    def __init__(self, session_id: int, settings):
        self.session_id = session_id
        self.settings = settings
        self.index = {"a": 0, "b": 0}
        root = dataset_dir()
        for kind in ("images", "raw"):
            for cam in CAMS.values():
                (root / kind / cam).mkdir(parents=True, exist_ok=True)
        path = labels_file()
        new = not path.exists()
        if not new:
            migrate_labels_header(path)
        self._file = open(path, "a", newline="")
        self._writer = csv.writer(self._file)
        if new:
            self._writer.writerow(LABEL_HEADER)

    def save(self, role: str, s: CameraSample, yaw_deg: float, epoch: float) -> str:
        cam = CAMS[role]
        filename = f"{self.session_id}_{self.index[role]:06d}.png"
        self.index[role] += 1
        root = dataset_dir()
        cv2.imwrite(str(root / "raw" / cam / filename), s.frame)
        cv2.imwrite(str(root / "images" / cam / filename), remove_markers(s, self.settings))
        self._writer.writerow([
            cam, filename, f"{s.eye_px[0]:.2f}", f"{s.eye_px[1]:.2f}",
            f"{s.blob_a[0]:.2f}", f"{s.blob_a[1]:.2f}", f"{s.blob_a[2]:.0f}", f"{s.depth_a:.2f}", f"{epoch:.6f}",
            f"{s.blob_b[0]:.2f}" if s.blob_b is not None else "",
            f"{s.blob_b[1]:.2f}" if s.blob_b is not None else "",
            f"{yaw_deg:.1f}",
        ])
        self._file.flush()
        return filename

    def close(self) -> None:
        self._file.close()


@dataclass
class SaveGate:
    """When is an example really saved? At most every MIN_SAVE_INTERVAL_S; never
    the first DISCARD_EDGE_COUNT of a detection series, and if the series breaks
    off, the last DISCARD_EDGE_COUNT (not yet confirmed) are discarded - at the
    edge of a series (marker half covered, motion blur) the labels are least
    reliable."""

    interval_s: float = MIN_SAVE_INTERVAL_S
    edge: int = DISCARD_EDGE_COUNT
    _last: float = -1e9
    _streak: int = 0
    _pending: deque = field(default_factory=deque)

    def push(self, candidate, now: float) -> list:
        """candidate = None (no valid example in this frame) or an example.
        Returns the (confirmed) examples to save now."""
        if candidate is None:
            self._streak = 0
            self._pending.clear()
            return []
        if now - self._last < self.interval_s:
            return []
        self._last = now
        self._streak += 1
        if self._streak <= self.edge:
            return []
        self._pending.append(candidate)
        if len(self._pending) > self.edge:
            return [self._pending.popleft()]
        return []

    @property
    def pending(self) -> int:
        return len(self._pending)


# --- reading (review) -------------------------------------------------------------


def read_rows(cam: str | None = None) -> list[dict]:
    path = labels_file()
    if not path.exists():
        return []
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    return [r for r in rows if cam is None or r["cam"] == cam]


def stats() -> dict:
    rows = read_rows()
    root = dataset_dir()
    size = sum(f.stat().st_size for f in root.rglob("*.png")) if root.exists() else 0
    return {
        "path": str(root),
        "total": len(rows),
        "per_cam": {cam: sum(1 for r in rows if r["cam"] == cam) for cam in CAMS.values()},
        "sessions": len({r["filename"].split("_")[0] for r in rows}),
        "size_mb": round(size / 1e6, 1),
    }


def image_path(kind: str, cam: str, filename: str) -> Path:
    """Path of an image - strictly validated (no path escape via the API)."""
    if kind not in ("images", "raw") or cam not in CAMS.values() or os.path.basename(filename) != filename \
            or not filename.endswith(".png"):
        raise ValueError("invalid image reference")
    return dataset_dir() / kind / cam / filename


def delete_example(cam: str, filename: str) -> bool:
    """Remove one example (CSV row + both images), e.g. because the marker
    removal failed."""
    path = labels_file()
    rows = read_rows()
    keep = [r for r in rows if not (r["cam"] == cam and r["filename"] == filename)]
    if len(keep) == len(rows):
        return False
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=LABEL_HEADER, restval="", extrasaction="ignore")
        w.writeheader()
        w.writerows(keep)
    for kind in ("images", "raw"):
        p = image_path(kind, cam, filename)
        if p.exists():
            p.unlink()
    return True
