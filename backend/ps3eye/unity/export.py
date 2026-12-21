"""Writes the head-tracking scripts and the solved screen layout into a Unity
project (Assets/HeadTracking/). HeadTrackingReceiver receives the head
position, HeadTrackingProjection does the off-axis projection and
HeadTrackingScreens places monitors and cameras for it.

The C# sources lie in template/ next to this file and are copied unchanged;
the layout is JSON in cm that Unity reads with JsonUtility (vectors as
{"x","y","z"}), in rig coordinates: the main screen (lowest Unity display) sits
at the rig's origin, aligned with its axes (right = X, up = Y, into = Z); the
tracking origin is placed and turned accordingly, so the head still lands where
it is. An open editor notices the new layout on its next refresh and
updates the scene itself; a build request file makes it set up the scene.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np


from ..common.screens import ScreenLayout, SolvedLayout, solve_layout
from .project import ASSET_FOLDER, check_project

TEMPLATE_DIR = Path(__file__).parent / "template"
LAYOUT_FILE = "HeadTrackingLayout.json"
BUILD_REQUEST = ".build-request"  # hidden from Unity's asset database (leading dot)
LAYOUT_VERSION = 1


def _vec(v) -> dict:
    x, y, z = (float(c) for c in v)
    return {"x": round(x, 4), "y": round(y, 4), "z": round(z, 4)}


def unity_layout(layout: ScreenLayout, solved: SolvedLayout, *, variant: str, setup: str, udp_port: int) -> dict:
    """The layout as Unity reads it, in rig cm: the main screen at the origin,
    aligned with the axes (see module docstring). Screens that could not be
    placed are left out."""
    placed = [s for s in solved.screens if s.pose is not None]
    main = min(placed, key=lambda s: s.display).pose if placed else None
    # tracking -> rig: p_rig = M (p - c), M = rows right/up/into of the main screen
    M = np.vstack([main.right, main.up, main.into]) if main else np.eye(3)
    c = main.center if main else np.zeros(3)
    screens = [{"name": s.name, "display": s.display, "center": _vec(M @ (s.pose.center - c)),
                "right": _vec(M @ s.pose.right), "up": _vec(M @ s.pose.up),
                "width": round(s.pose.width, 4), "height": round(s.pose.height, 4)} for s in placed]
    return {
        "version": LAYOUT_VERSION,
        "variant": variant,
        "setup": setup,
        "generated": datetime.now().isoformat(timespec="seconds"),
        "udpPort": udp_port,
        "scenePath": layout.unity.scene_path,
        "screens": screens,
        # the tracking origin in the rig: position and its Z/Y axes
        "origin": {"position": _vec(M @ -c), "forward": _vec(M[:, 2]), "up": _vec(M[:, 1])},
    }


def template_files() -> list[Path]:
    return sorted(p for p in TEMPLATE_DIR.rglob("*.cs"))


def export(layout: ScreenLayout, *, variant: str, setup: str, udp_port: int,
           request_build: bool = False) -> list[str]:
    """Write scripts + layout into the linked project. Returns the written
    paths (relative to the project)."""
    import json

    project = check_project(layout.unity.project_path)
    solved = solve_layout(layout)
    if not any(s.pose is not None for s in solved.screens):
        raise ValueError("place at least one screen first")
    target = project / ASSET_FOLDER
    written = []
    for src in template_files():
        rel = src.relative_to(TEMPLATE_DIR)
        dst = target / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        content = src.read_bytes()
        if not dst.exists() or dst.read_bytes() != content:  # unchanged scripts: no recompile in Unity
            dst.write_bytes(content)
        written.append(f"{ASSET_FOLDER}/{rel.as_posix()}")
    data = unity_layout(layout, solved, variant=variant, setup=setup, udp_port=udp_port)
    with open(target / LAYOUT_FILE, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    written.append(f"{ASSET_FOLDER}/{LAYOUT_FILE}")
    request = target / BUILD_REQUEST
    if request_build:
        request.write_text(datetime.now().isoformat(timespec="seconds") + "\n", encoding="utf-8")
    else:
        request.unlink(missing_ok=True)
    return written
