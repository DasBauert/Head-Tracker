import sys

from ps3eye import paths


def test_home_from_source_installed_and_overridden(tmp_path, monkeypatch):
    monkeypatch.delenv("PS3EYE_HOME", raising=False)
    monkeypatch.delenv("PS3EYE_DATA_DIR", raising=False)
    assert paths.home_dir() == paths.PROJECT_ROOT
    assert paths.data_dir() == paths.PROJECT_ROOT / "data"

    # installed app (PyInstaller bundle): the program folder is not writable
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    assert paths.data_dir() == tmp_path / "roaming" / "Head Tracker" / "data"

    monkeypatch.setenv("PS3EYE_HOME", str(tmp_path / "home"))
    assert paths.data_dir() == tmp_path / "home" / "data"
    assert paths.fake_data_dir() == tmp_path / "home" / "data-fake"
    monkeypatch.setenv("PS3EYE_DATA_DIR", str(tmp_path / "explicit"))
    assert paths.data_dir() == tmp_path / "explicit"


def test_fake_data_starts_as_a_copy_of_the_real_data(tmp_path, monkeypatch):
    monkeypatch.setenv("PS3EYE_HOME", str(tmp_path))
    monkeypatch.delenv("PS3EYE_DATA_DIR", raising=False)
    (tmp_path / "data" / "dual" / "logs").mkdir(parents=True)
    (tmp_path / "data" / "dual" / "active_setup.json").write_text("{}", encoding="utf-8")
    assert paths.use_fake_data_dir() == tmp_path / "data-fake"
    assert (tmp_path / "data-fake" / "dual" / "active_setup.json").exists()
    assert not (tmp_path / "data-fake" / "dual" / "logs").exists()
    assert paths.data_dir() == tmp_path / "data-fake"
