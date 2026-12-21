"""Locations of the runtime data (settings, calibration, logs, dataset).

The default is <home>/data/{single,dual}/ - can be redirected with the
environment variable PS3EYE_DATA_DIR (e.g. for tests). <home> is the project
root when running from source, %APPDATA%/Head Tracker in the installed app
(PyInstaller bundle), or PS3EYE_HOME if set. Settings and
calibration live in the variant's active setup (setups/<id>/), logs/dataset/
model directly in the variant folder.
"""

import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
APP_NAME = "Head Tracker"
VARIANTS = ("single", "dual")
_selected_setups: dict[str, str] = {}  # use_setup(): only for this process


def home_dir() -> Path:
    """Folder holding data/ and data-fake/."""
    if "PS3EYE_HOME" in os.environ:
        return Path(os.environ["PS3EYE_HOME"])
    if getattr(sys, "frozen", False):  # installed app: the program folder is not writable
        base = os.environ.get("APPDATA") or os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
        return Path(base) / APP_NAME
    return PROJECT_ROOT


def data_dir() -> Path:
    return Path(os.environ.get("PS3EYE_DATA_DIR", home_dir() / "data"))


def variant_dir(variant: str) -> Path:
    if variant not in VARIANTS:
        raise ValueError(f"unknown variant {variant!r}, expected one of {VARIANTS}")
    return data_dir() / variant


def setups_dir(variant: str) -> Path:
    """All setups of a variant: setups/<id>/{setup.json, settings.json, calibration.json}."""
    return variant_dir(variant) / "setups"


def active_setup_file(variant: str) -> Path:
    return variant_dir(variant) / "active_setup.json"


def use_setup(variant: str, setup_id: str) -> None:
    """This process works with the given setup; the active setup of the app stays as it is."""
    _selected_setups[variant] = setup_id


def active_setup_dir(variant: str) -> Path | None:
    """Folder of the active setup - None as long as none is created/selected."""
    import json

    if variant in _selected_setups:
        d = setups_dir(variant) / _selected_setups[variant]
        return d if d.is_dir() else None
    f = active_setup_file(variant)
    if not f.exists():
        return None
    try:
        setup_id = json.loads(f.read_text(encoding="utf-8")).get("id")
    except (OSError, ValueError):
        return None
    d = setups_dir(variant) / str(setup_id) if setup_id else None
    return d if d is not None and d.is_dir() else None


def settings_file(variant: str) -> Path | None:
    d = active_setup_dir(variant)
    return d / "settings.json" if d else None


def calibration_file(variant: str) -> Path | None:
    d = active_setup_dir(variant)
    return d / "calibration.json" if d else None


LEGACY_LOG_NAME = "positions_log.csv"  # before one log per tracking run


def logs_dir(variant: str) -> Path:
    """Position logs, one CSV per tracking run."""
    return variant_dir(variant) / "logs"


def new_log_file(variant: str) -> Path:
    """Path for the log of a tracking run that starts now (not created yet)."""
    from datetime import datetime

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = logs_dir(variant) / f"positions_{stamp}.csv"
    n = 2
    while path.exists():  # two runs within one second
        path = logs_dir(variant) / f"positions_{stamp}_{n}.csv"
        n += 1
    return path


def log_files(variant: str) -> list[Path]:
    """All position logs of the variant, newest first (including the old single log file)."""
    files = list(logs_dir(variant).glob("positions_*.csv")) if logs_dir(variant).is_dir() else []
    legacy = variant_dir(variant) / LEGACY_LOG_NAME
    if legacy.exists():
        files.append(legacy)
    return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)


def latest_log_file(variant: str) -> Path | None:
    files = log_files(variant)
    return files[0] if files else None


def fake_data_dir() -> Path:
    return home_dir() / "data-fake"


def use_fake_data_dir() -> Path:
    """Fake cameras (--fake) work on their own copy of the data so that
    calibrations/settings from synthetic images never overwrite the real ones.
    The first time, data/ is copied (without dataset/logs). An explicitly set
    PS3EYE_DATA_DIR takes precedence."""
    import shutil

    if "PS3EYE_DATA_DIR" in os.environ:
        return data_dir()
    fake = fake_data_dir()
    if not fake.exists():
        source = home_dir() / "data"
        if source.exists():
            shutil.copytree(source, fake, ignore=shutil.ignore_patterns("dataset", "logs", LEGACY_LOG_NAME))
        else:
            fake.mkdir(parents=True)
    os.environ["PS3EYE_DATA_DIR"] = str(fake)
    return fake
