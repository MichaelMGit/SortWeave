import json

from sortweave.preferences import Preferences, PreferenceStore


def test_preferences_roundtrip_stores_only_settings(tmp_path):
    store = PreferenceStore(tmp_path / "settings/preferences.json")
    expected = Preferences("my-model", "C:/Documents", True)
    store.save(expected)
    assert store.load() == expected
    assert set(json.loads(store.path.read_text())) == {"model", "folder", "images_enabled"}
    assert not list(store.path.parent.glob("*.tmp"))


def test_missing_or_malformed_preferences_do_not_block_startup(tmp_path):
    store = PreferenceStore(tmp_path / "preferences.json")
    assert store.load() == Preferences()
    assert not store.warning
    for data in ("not JSON", "[]", '{"model":5}', '{"visual_check":"yes"}', "x" * 20000):
        store.path.write_text(data)
        assert store.load() == Preferences()
        assert store.warning


def test_old_image_preference_migrates_without_losing_user_choice(tmp_path):
    store = PreferenceStore(tmp_path / "preferences.json")
    store.path.write_text('{"model":"saved","visual_check":false}', encoding="utf-8")
    preferences = store.load()
    assert not preferences.images_enabled and not store.warning
    store.save(preferences)
    data = json.loads(store.path.read_text(encoding="utf-8"))
    assert data["images_enabled"] is False and "visual_check" not in data


def test_atomic_save_failure_keeps_previous_preferences(tmp_path, monkeypatch):
    import pytest

    store = PreferenceStore(tmp_path / "preferences.json")
    store.save(Preferences("old", "", False))

    def fail(*args):
        raise PermissionError("simulated")

    monkeypatch.setattr("sortweave.preferences.os.replace", fail)
    with pytest.raises(PermissionError):
        store.save(Preferences("new", "", True))
    assert store.load().model == "old"
    assert not list(tmp_path.glob("*.tmp"))
