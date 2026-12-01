"""Portable state and conservative migration tested against real native files."""

import json
import os
import sqlite3
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from sortweave import migration, operations, storage
from sortweave.diagnostics import log_path, record_error
from sortweave.models import SortWeaveError
from sortweave.native import LockedFile, MacLockedFile
from sortweave.paths import build_plan, validate_root
from sortweave.preferences import Preferences, PreferenceStore

NativeFile = MacLockedFile if sys.platform == "darwin" else LockedFile


def test_application_data_and_undo_survive_a_fresh_configuration(root, proposal, categories):
    item = replace(build_plan(root, [proposal], categories)[0], mode="copy")
    result = operations.apply(root, (item,), confirmed=True)
    storage.configure(storage.application_directory())
    assert storage.data_directory().name == ".sortweave"
    assert operations.history(root)[0][0]["state"] == "copied"
    operations.undo(root, result.completed[0], confirmed=True)
    assert item.source.exists() and not item.destination.exists()


def test_application_directory_environment_is_supported(tmp_path, monkeypatch):
    monkeypatch.setenv("SORTWEAVE_HOME", str(tmp_path))
    assert storage.application_directory() == tmp_path.resolve()


def legacy_copy(root, proposal, categories):
    item = replace(build_plan(root, [proposal], categories)[0], mode="copy")
    operation = operations.apply(root, (item,), confirmed=True).completed[0]
    legacy = root / ".sortweave"
    legacy.mkdir()
    (storage.workspace_directory(root) / "operations.sqlite3").rename(legacy / "operations.sqlite3")
    (legacy / "session.lock").write_bytes(b"0")
    return item, operation, legacy


def test_empty_history_writes_only_under_application_root(root):
    (root / "keep.txt").write_bytes(b"untouched")
    before = {path.name: path.read_bytes() for path in root.iterdir()}
    assert operations.history(root) == ([], [])
    assert before == {path.name: path.read_bytes() for path in root.iterdir()}
    state = storage.workspace_directory(root)
    assert state.is_relative_to(storage.application_directory())
    assert (state / "operations.sqlite3").is_file() and (state / "session.lock").is_file()


def test_same_basename_folders_have_independent_persistent_histories(
    root, proposal, categories, tmp_path
):
    other = tmp_path / "another" / root.name
    other.mkdir(parents=True)
    item = replace(build_plan(root, [proposal], categories)[0], mode="copy")
    operations.apply(root, (item,), confirmed=True)
    assert storage.workspace_directory(root) != storage.workspace_directory(other)
    assert not operations.history(other)[0]
    assert operations.history(root)[0][0]["state"] == "copied"
    assert not (root / ".sortweave").exists() and not (other / ".sortweave").exists()


def test_preferences_and_diagnostics_are_portable():
    store = PreferenceStore()
    expected = Preferences("saved-model", "", False)
    store.save(expected)
    assert PreferenceStore().load() == expected
    assert store.path == storage.data_directory() / "preferences.json"
    record_error("storage-test", RuntimeError("private"))
    assert log_path().is_relative_to(storage.data_directory()) and log_path().is_file()


@pytest.mark.parametrize("location", ["application", "data", "workspace", "parent"])
def test_input_cannot_contain_or_be_inside_application_data(location):
    locations = {
        "application": storage.application_directory(),
        "data": storage.data_directory(),
        "workspace": storage.data_directory() / "workspaces",
        "parent": storage.application_directory().parent,
    }
    root = locations[location]
    root.mkdir(parents=True, exist_ok=True)
    with pytest.raises(SortWeaveError, match="SortWeave application data"):
        validate_root(root)


def test_app_data_write_failure_has_no_fallback_or_input_writes(root, monkeypatch):
    data = storage.data_directory()
    mkdir = Path.mkdir

    def denied(path, *args, **kwargs):
        if path == data:
            raise PermissionError("app directory is read-only")
        return mkdir(path, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", denied)
    with pytest.raises(SortWeaveError, match="application directory"):
        operations.history(root)
    assert not list(root.iterdir()) and not data.exists()


def test_default_app_directory_does_not_follow_working_directory(tmp_path, monkeypatch):
    monkeypatch.delenv("SORTWEAVE_HOME")
    unrelated = tmp_path / "unrelated"
    unrelated.mkdir()
    monkeypatch.chdir(unrelated)
    assert storage.application_directory() == Path(__file__).resolve().parents[1]
    assert not list(unrelated.iterdir())


def test_installed_package_requires_explicit_app_directory_when_not_discoverable(
    tmp_path, monkeypatch
):
    monkeypatch.delenv("SORTWEAVE_HOME")
    monkeypatch.setattr(storage, "__file__", str(tmp_path / "site-packages/sortweave/storage.py"))
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "python"))
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SortWeaveError, match="--app-directory"):
        storage.application_directory()
    assert not (tmp_path / ".sortweave").exists()


def test_hardlinked_session_file_cannot_write_outside_app_data(root, tmp_path):
    state = storage.workspace_directory(root)
    state.mkdir(parents=True)
    foreign = tmp_path / "foreign-empty-file"
    foreign.touch()
    os.link(foreign, state / "session.lock")
    with pytest.raises(SortWeaveError, match="multiple hard links"):
        operations.history(root)
    assert foreign.read_bytes() == b"" and not list(root.iterdir())


def test_legacy_copy_is_relocated_and_undo_survives_restart(root, proposal, categories):
    item, operation, legacy = legacy_copy(root, proposal, categories)
    original = item.source.read_bytes()
    rows, pending = operations.history(root)
    assert not pending and rows[0]["mode"] == "copy" and not legacy.exists()
    state = storage.workspace_directory(root)
    assert list(state.glob("legacy-backup-*/imported.sqlite3"))
    operations.undo(root, operation, confirmed=True)
    assert item.source.read_bytes() == original and not item.destination.exists()
    assert operations.history(root)[0][0]["state"] == "undone"


def test_unrecognized_legacy_files_are_never_removed(root, proposal, categories):
    item, _, legacy = legacy_copy(root, proposal, categories)
    (legacy / "personal.txt").write_bytes(b"foreign file")
    before = {path.name: path.read_bytes() for path in legacy.iterdir()}
    with pytest.raises(SortWeaveError, match="unrecognized files"):
        operations.history(root)
    assert before == {path.name: path.read_bytes() for path in legacy.iterdir()}
    assert item.source.exists() and item.destination.exists()
    assert not (storage.workspace_directory(root) / "operations.sqlite3").exists()


def test_conflicting_histories_are_preserved_without_merging(root, proposal, categories):
    _, _, legacy = legacy_copy(root, proposal, categories)
    central = storage.workspace_directory(root) / "operations.sqlite3"
    central.write_bytes(b"another independent history")
    before = (legacy / "operations.sqlite3").read_bytes()
    with pytest.raises(SortWeaveError, match="two different histories"):
        operations.history(root)
    assert central.read_bytes() == b"another independent history"
    assert (legacy / "operations.sqlite3").read_bytes() == before


def test_old_running_app_prevents_migration(root, proposal, categories):
    _, _, legacy = legacy_copy(root, proposal, categories)
    with (legacy / "session.lock").open("a+b") as lock:
        if sys.platform == "darwin":
            import fcntl

            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(SortWeaveError, match="in use"):
            operations.history(root)
    assert (legacy / "operations.sqlite3").exists()
    assert not (storage.workspace_directory(root) / "operations.sqlite3").exists()


def test_migration_resumes_after_publication_before_manifest_commit(
    root, proposal, categories, monkeypatch
):
    _, _, legacy = legacy_copy(root, proposal, categories)
    save = migration._save_manifest
    with monkeypatch.context() as patch:

        def interrupted(path, data):
            if data["phase"] == "published":
                raise OSError("simulated interruption")
            save(path, data)

        patch.setattr(migration, "_save_manifest", interrupted)
        with pytest.raises(OSError):
            operations.history(root)
    state = storage.workspace_directory(root)
    assert json.loads((state / "legacy-import.json").read_text())["phase"] == "ready"
    assert (state / "operations.sqlite3").exists() and (legacy / "operations.sqlite3").exists()
    assert operations.history(root)[0][0]["state"] == "copied"
    assert not legacy.exists()


def test_migration_resumes_after_partial_service_file_cleanup(
    root, proposal, categories, monkeypatch
):
    _, _, legacy = legacy_copy(root, proposal, categories)
    remove = NativeFile.remove
    with monkeypatch.context() as patch:

        def interrupted(file):
            if file.last_snapshot.size > 1:
                raise PermissionError("simulated antivirus lock")
            remove(file)

        patch.setattr(NativeFile, "remove", interrupted)
        with pytest.raises(PermissionError):
            operations.history(root)
    assert not (legacy / "session.lock").exists() and (legacy / "operations.sqlite3").exists()
    assert operations.history(root)[0][0]["state"] == "copied"
    assert not legacy.exists()


def test_changed_old_history_after_interruption_is_preserved(
    root, proposal, categories, monkeypatch
):
    _, _, legacy = legacy_copy(root, proposal, categories)
    with monkeypatch.context() as patch:

        def interrupted(file):
            raise PermissionError("simulated cleanup interruption")

        patch.setattr(NativeFile, "remove", interrupted)
        with pytest.raises(PermissionError):
            operations.history(root)
    database = legacy / "operations.sqlite3"
    database.write_bytes(b"changed by an old SortWeave version")
    with pytest.raises(SortWeaveError, match="data changed"):
        operations.history(root)
    assert database.read_bytes() == b"changed by an old SortWeave version"
    assert (storage.workspace_directory(root) / "operations.sqlite3").exists()


def test_migration_publication_never_replaces_a_concurrent_file(
    root, proposal, categories, monkeypatch
):
    _, _, legacy = legacy_copy(root, proposal, categories)
    rename = NativeFile.rename
    with monkeypatch.context() as patch:

        def collide(file, destination):
            destination.write_bytes(b"independent history")
            rename(file, destination)

        patch.setattr(NativeFile, "rename", collide)
        with pytest.raises(FileExistsError):
            operations.history(root)
    database = storage.workspace_directory(root) / "operations.sqlite3"
    assert database.read_bytes() == b"independent history"
    assert (legacy / "operations.sqlite3").exists()
    with pytest.raises(SortWeaveError, match="two different histories"):
        operations.history(root)
    assert database.read_bytes() == b"independent history"


def test_corrupt_old_database_is_preserved(root):
    legacy = root / ".sortweave"
    legacy.mkdir()
    database = legacy / "operations.sqlite3"
    database.write_bytes(b"broken original history")
    with pytest.raises(sqlite3.DatabaseError):
        operations.history(root)
    assert database.read_bytes() == b"broken original history"
    assert not (storage.workspace_directory(root) / "operations.sqlite3").exists()


def test_legacy_wal_is_recovered_only_in_central_copy(root, proposal, categories):
    _, _, legacy = legacy_copy(root, proposal, categories)
    code = """
import os, sqlite3, sys
connection = sqlite3.connect(sys.argv[1])
connection.execute('PRAGMA journal_mode=WAL')
connection.execute("UPDATE operations SET error='committed-wal-marker'")
connection.commit()
os._exit(0)
"""
    subprocess.run([sys.executable, "-c", code, str(legacy / "operations.sqlite3")], check=True)
    assert (legacy / "operations.sqlite3-wal").exists()
    rows, pending = operations.history(root)
    assert rows[0]["error"] == "committed-wal-marker" and not pending and not legacy.exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows named mutex")
def test_other_app_installation_cannot_operate_on_same_folder(root, tmp_path):
    other_app = tmp_path / "second-installation"
    other_app.mkdir()
    code = """
import sys
from pathlib import Path
from sortweave.operations import history
from sortweave.models import SortWeaveError
try:
    history(Path(sys.argv[1]))
except SortWeaveError as error:
    assert 'already in progress' in str(error)
else:
    raise AssertionError('Acquired the same folder from another installation')
"""
    env = os.environ.copy()
    env["SORTWEAVE_HOME"] = str(other_app)
    with operations.workspace(root):
        subprocess.run([sys.executable, "-c", code, str(root)], env=env, check=True)
    assert not list(other_app.iterdir())
    assert not list(root.iterdir())
