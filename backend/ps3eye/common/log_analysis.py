"""Analysis of positions_log.csv.

Works for both variants - recognised by the columns: single logs n_points
(number of bright blobs), dual found_a/found_b (marker found per camera).
Looks for stutter candidates:
  - frame gaps: interval > 2x median and > 10 ms (camera/USB/driver stalls)
  - tracking gaps: consecutive frames without complete detection
  - rejected outliers (rejected=True)
  - single: frames with more than 3 blobs (stray light/reflection)
"""

import csv
import statistics
from pathlib import Path

MAX_LISTED = 500      # longer lists are truncated (the total is reported alongside)
TIMELINE_POINTS = 1500


class LogError(ValueError):
    pass


def _float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _runs(flags):
    """Consecutive True runs as (start, end), inclusive."""
    runs, start = [], None
    for i, bad in enumerate(flags):
        if bad and start is None:
            start = i
        elif not bad and start is not None:
            runs.append((start, i - 1))
            start = None
    if start is not None:
        runs.append((start, len(flags) - 1))
    return runs


def _timeline(intervals, ok):
    """Condense to <= TIMELINE_POINTS points: per bucket the largest interval
    (stutter should stay visible) and the share of detected frames."""
    n = len(intervals)
    step = max(1, -(-n // TIMELINE_POINTS))
    out = []
    for i in range(0, n, step):
        iv = [v for v in intervals[i:i + step] if v is not None]
        chunk = ok[i:i + step]
        out.append({"row": i, "interval_ms": round(max(iv), 2) if iv else None,
                    "detected": round(sum(chunk) / len(chunk), 3)})
    return out


def analyze(path: Path) -> dict:
    if not path.exists():
        raise FileNotFoundError(path)
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter=";")
        rows = list(reader)
        fields = reader.fieldnames or []
    if "n_points" in fields:
        variant = "single"
        ok = [int(r["n_points"] or 0) >= 3 for r in rows]
    elif "found_a" in fields and "found_b" in fields:
        variant = "dual"
        ok = [r["found_a"] == "True" and r["found_b"] == "True" for r in rows]
    else:
        raise LogError("not a positions_log.csv (neither n_points nor found_a/found_b columns)")

    report = {"path": str(path), "variant": variant, "frames": len(rows)}
    if not rows:
        return {**report, "empty": True}

    intervals = [_float(r["capture_interval_ms"]) for r in rows]
    valid = [v for v in intervals if v is not None and v > 0]
    median = statistics.median(valid) if valid else 0.0
    epochs = [_float(r["capture_epoch"]) for r in rows]
    duration = (epochs[-1] - epochs[0]) if epochs[0] is not None and epochs[-1] is not None else None

    frame_gaps = [
        {"row": i, "epoch": epochs[i], "interval_ms": v, "detected": ok[i]}
        for i, v in enumerate(intervals)
        if v is not None and v > 2 * median and v > 10
    ]
    tracking_gaps = [{"start": a, "end": b, "frames": b - a + 1, "epoch": epochs[a]}
                     for a, b in _runs([not o for o in ok])]

    report.update({
        "empty": False,
        "duration_s": duration,
        "median_interval_ms": median,
        "fps": 1000.0 / median if median > 0 else None,
        "detection_rate": sum(ok) / len(rows),
        "frame_gaps_total": len(frame_gaps),
        "frame_gaps": frame_gaps[:MAX_LISTED],
        "tracking_gaps_total": len(tracking_gaps),
        "tracking_gaps": tracking_gaps[:MAX_LISTED],
        "longest_tracking_gap": max((g["frames"] for g in tracking_gaps), default=0),
        "rejected": sum(r.get("rejected") == "True" for r in rows),
        "timeline": _timeline(intervals, ok),
    })
    if variant == "single":
        extra = [{"row": i, "epoch": epochs[i], "n_points": int(r["n_points"]), "areas": r.get("areas") or ""}
                 for i, r in enumerate(rows) if int(r["n_points"] or 0) > 3]
        report["extra_blobs_total"] = len(extra)
        report["extra_blobs"] = extra[:MAX_LISTED]
    else:
        report["missing_a"] = sum(r["found_a"] != "True" for r in rows)
        report["missing_b"] = sum(r["found_b"] != "True" for r in rows)
    return report
