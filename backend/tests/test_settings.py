import json
import sys
import threading

import pytest
from pydantic import ValidationError

from ps3eye import paths
from ps3eye.common.settings_store import SettingsStore
from ps3eye.dual.settings import DualSettings
from ps3eye.single.settings import SingleSettings

MODELS = {"single": SingleSettings, "dual": DualSettings}


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("PS3EYE_DATA_DIR", str(tmp_path))
    return tmp_path


def _norm(value):
    """Tuples vs. lists (JSON/pydantic) - normalise for the comparison."""
    if isinstance(value, (list, tuple)):
        return [_norm(v) for v in value]
    return value


def _contains(actual, expected):
    """expected is contained in actual - converted values (e.g. camera config)
    only fill part of the fields, the rest are defaults."""
    if isinstance(expected, dict):
        return all(k in actual and _contains(actual[k], v) for k, v in expected.items())
    return _norm(actual) == _norm(expected)


# --- models ---

@pytest.mark.parametrize("model", MODELS.values())
def test_defaults_are_valid(model):
    model()


@pytest.mark.parametrize("model", MODELS.values())
def test_schema_has_ui_metadata(model):
    props = model.model_json_schema()["properties"]
    for name, prop in props.items():
        assert prop["title"], name
        assert prop["group"], name
        assert prop["apply"] in ("live", "restart", "mixed"), name


@pytest.mark.parametrize("changes", [
    {"hsv_lower": (200, 0, 0)},           # Hue > 179
    {"hsv_lower": (51, 200, 0), "hsv_upper": (116, 100, 255)},  # S lower > upper
    {"hsv_lower": (51, 0, 200), "hsv_upper": (116, 255, 100)},  # V lower > upper
    {"min_blob_area": 30000},             # min > max
    {"udp_port": 0},
    {"cam_res": "HUGE"},
    {"exclude_zones_a": {"rects": [(1, 2, 3)]}},           # a zone needs 4 values
    {"camera_a": "1"},
    {"camera_b": {"device": {"backend": "pseyepy", "id": "1"}}},  # same device as A
    {"camera_a": {"device": {"backend": "pseyepy", "id": "1"}, "resolution": (8, 8)}},
    {"camera_a": {"device": {"backend": "pseyepy", "id": "1"}, "res": "LARGE"}},  # unknown field
    {"not_a_setting": 1},                 # typos are not silently ignored
])
def test_invalid_dual_values(changes):
    with pytest.raises(ValidationError):
        DualSettings.model_validate({**DualSettings().model_dump(), **changes})


def test_hue_range_may_run_across_the_end_of_the_circle():
    s = DualSettings(hsv_lower=(120, 0, 0), hsv_upper=(5, 255, 255))
    assert (s.hsv_lower[0], s.hsv_upper[0]) == (120, 5)


def test_settings_are_immutable():
    with pytest.raises(ValidationError):
        DualSettings().cam_fps = 30


# --- Store ---

def test_store_defaults_without_file(tmp_path):
    store = SettingsStore(tmp_path / "settings.json", SingleSettings)
    assert store.current == SingleSettings()
    assert not (tmp_path / "settings.json").exists()


def test_store_update_persists_and_notifies(tmp_path):
    path = tmp_path / "settings.json"
    store = SettingsStore(path, DualSettings)
    seen = []
    store.subscribe(lambda old, new: seen.append((old.max_jump_cm_per_s, new.max_jump_cm_per_s)))

    store.update({"max_jump_cm_per_s": 33.0, "exclude_zones_a": {"size": (640, 480), "rects": [(1, 2, 30, 40)]}})

    assert seen == [(400.0, 33.0)]
    assert json.loads(path.read_text())["max_jump_cm_per_s"] == 33.0
    reloaded = SettingsStore(path, DualSettings).current
    assert reloaded == store.current
    assert reloaded.exclude_zones_a.rects == [(1, 2, 30, 40)]
    assert reloaded.exclude_zones_a.size == (640, 480)


def test_store_update_nested_camera(tmp_path):
    store = SettingsStore(tmp_path / "s.json", DualSettings)
    cam_b = {**store.current.camera_b.model_dump(), "exposure": 120, "resolution": None}
    store.update({"camera_b": cam_b})
    assert store.current.camera_b.exposure == 120
    assert store.current.camera_a.exposure is None  # camera A untouched


def test_store_invalid_update_changes_nothing(tmp_path):
    path = tmp_path / "settings.json"
    store = SettingsStore(path, DualSettings)
    store.update({"udp_port": 5000})
    before = path.read_text()

    with pytest.raises(ValidationError):
        store.update({"udp_port": 0})

    assert store.current.udp_port == 5000
    assert path.read_text() == before
    assert [p.name for p in tmp_path.iterdir() if p.name.endswith(".tmp")] == []  # no temp leftovers


def test_store_concurrent_updates_keep_both_changes(tmp_path):
    """Two PATCHes of different fields at the same time (e.g. the hue wheel sends
    lower and upper at once): neither may overwrite the other with a stale copy."""
    store = SettingsStore(tmp_path / "s.json", DualSettings)
    old_interval = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)  # switch threads as often as possible - provokes the race
    try:
        for i in range(60):
            barrier = threading.Barrier(2)

            def run(changes):
                barrier.wait()
                store.update(changes)

            threads = [threading.Thread(target=run, args=(c,))
                       for c in ({"min_blob_area": 100 + i}, {"min_blob_area_b": 200 + i})]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            assert (store.current.min_blob_area, store.current.min_blob_area_b) == (100 + i, 200 + i)
    finally:
        sys.setswitchinterval(old_interval)


def test_store_listener_may_update_the_store(tmp_path):
    store = SettingsStore(tmp_path / "s.json", SingleSettings)
    store.subscribe(lambda old, new: old.threshold != new.threshold and store.update({"min_blob_area": 7}))
    store.update({"threshold": 50})
    assert (store.current.threshold, store.current.min_blob_area) == (50, 7)


def test_store_reset(tmp_path):
    store = SettingsStore(tmp_path / "s.json", SingleSettings)
    store.update({"threshold": 99})
    assert store.reset() == SingleSettings()
