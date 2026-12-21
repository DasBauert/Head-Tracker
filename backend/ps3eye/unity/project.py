"""A linked Unity project: checks, its editor version and executable, and
whether the editor currently has it open."""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

ASSET_FOLDER = "Assets/HeadTracking"


class UnityProjectError(ValueError):
    pass


@dataclass
class ProjectInfo:
    path: Path
    version: str | None
    editor: Path | None
    is_open: bool


def check_project(project_path: str) -> Path:
    """The project folder - must contain Assets/ and ProjectSettings/."""
    if not project_path.strip():
        raise UnityProjectError("choose the folder of a Unity project")
    path = Path(project_path.strip()).expanduser()
    if not path.is_dir():
        raise UnityProjectError(f"folder not found: {path}")
    if not (path / "Assets").is_dir() or not (path / "ProjectSettings").is_dir():
        raise UnityProjectError("not a Unity project (Assets/ and ProjectSettings/ are missing)")
    return path


def editor_version(project: Path) -> str | None:
    """m_EditorVersion from ProjectSettings/ProjectVersion.txt, e.g. "2022.3.62f3"."""
    f = project / "ProjectSettings" / "ProjectVersion.txt"
    if not f.exists():
        return None
    m = re.search(r"^m_EditorVersion:\s*(\S+)", f.read_text(encoding="utf-8", errors="replace"), re.M)
    return m.group(1) if m else None


def _hub_roots() -> list[Path]:
    roots = []
    appdata = os.environ.get("APPDATA")
    if appdata:  # custom install folder chosen in Unity Hub
        f = Path(appdata) / "UnityHub" / "secondaryInstallPath.json"
        try:
            custom = json.loads(f.read_text(encoding="utf-8")) if f.exists() else ""
        except (OSError, ValueError):
            custom = ""
        if custom:
            roots.append(Path(custom))
    for env in ("ProgramFiles", "ProgramW6432"):
        if os.environ.get(env):
            roots.append(Path(os.environ[env]) / "Unity" / "Hub" / "Editor")
    roots += [Path("/Applications/Unity/Hub/Editor"), Path.home() / "Unity" / "Hub" / "Editor"]
    return list(dict.fromkeys(roots))


def _executable(version_dir: Path) -> Path:
    if sys.platform == "darwin":
        return version_dir / "Unity.app" / "Contents" / "MacOS" / "Unity"
    if sys.platform.startswith("win"):
        return version_dir / "Editor" / "Unity.exe"
    return version_dir / "Editor" / "Unity"


def find_editor(version: str | None, override: str = "", roots: list[Path] | None = None) -> Path | None:
    """Unity executable: the configured one, else the Hub install of the project's version."""
    if override.strip():
        p = Path(override.strip())
        return p if p.is_file() else None
    if not version:
        return None
    for root in roots if roots is not None else _hub_roots():
        exe = _executable(root / version)
        if exe.is_file():
            return exe
    return None


def is_open(project: Path) -> bool:
    """Does a Unity editor have the project open? The editor holds Temp/UnityLockfile
    open exclusively; a lock file left behind by a crashed editor can be opened."""
    lock = project / "Temp" / "UnityLockfile"
    if not lock.exists():
        return False
    try:
        with open(lock, "a"):
            pass
    except PermissionError:
        return True
    except OSError:
        return True
    return not sys.platform.startswith("win") and lock.exists()


def list_scenes(project: Path) -> list[str]:
    """All scenes of the project, as paths relative to the project ("Assets/...")."""
    scenes = []
    for folder, _subdirs, files in os.walk(project / "Assets"):
        scenes += [(Path(folder) / f).relative_to(project).as_posix() for f in files if f.endswith(".unity")]
    return sorted(scenes, key=str.lower)


def info(project_path: str, editor_override: str = "") -> ProjectInfo:
    path = check_project(project_path)
    version = editor_version(path)
    return ProjectInfo(path=path, version=version, editor=find_editor(version, editor_override), is_open=is_open(path))
