import json
import os
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict

import pytest

from sortweave import operations as ops
from sortweave.models import SortWeaveError
from sortweave.native import LockedFile, locked_file
from sortweave.paths import build_plan
from sortweave.reader import read_document


@pytest.fixture
def item(root, proposal, categories):
    return build_plan(root, [proposal], categories, mode="copy")[0]


def test_copy_preserves_original_and_undo_removes_only_verified_copy(root, item):
    original = item.source.read_bytes()
    result = ops.apply(root, (item,), confirmed=True)
    assert not result.error and len(result.completed) == 1
    assert item.source.read_bytes() == item.destination.read_bytes() == original
    rows, pending = ops.history(root)
    assert not pending and rows[0]["state"] == "copied" and rows[0]["mode"] == "copy"
    assert read_document(item.source).snapshot == item.snapshot
    assert read_document(item.destination).snapshot.inode != item.snapshot.inode
    ops.undo(root, result.completed[0], confirmed=True)
    assert item.source.read_bytes() == original and not item.destination.exists()
    assert ops.history(root)[0][0]["state"] == "undone"


def test_copy_undo_is_independent_of_original_edits_or_removal(root, item):
    result = ops.apply(root, (item,), confirmed=True)
    item.source.write_text("Edited original, keep this")
    ops.undo(root, result.completed[0], confirmed=True)
    assert item.source.read_text() == "Edited original, keep this" and not item.destination.exists()


@pytest.mark.parametrize("change", ["edit", "replace", "missing"])
def test_changed_replaced_or_missing_copy_blocks_undo(root, item, change):
    result = ops.apply(root, (item,), confirmed=True)
    if change == "edit":
        item.destination.write_text("User modified the copy")
    elif change == "replace":
        replacement = root / "replacement.bin"
        replacement.write_bytes(item.destination.read_bytes())
        os.replace(replacement, item.destination)
    else:
        item.destination.rename(root / "relocated.bin")
    with pytest.raises(SortWeaveError):
        ops.undo(root, result.completed[0], confirmed=True)
    assert read_document(item.source).snapshot == item.snapshot
    if change == "edit":
        assert item.destination.read_text() == "User modified the copy"
    assert ops.history(root)[0][0]["state"] == "copied"


def test_copy_undo_requires_explicit_confirmation(root, item):
    result = ops.apply(root, (item,), confirmed=True)
    with pytest.raises(SortWeaveError, match="Explicit .*confirmation"):
        ops.undo(root, result.completed[0])
    assert item.source.exists() and item.destination.exists()


def test_last_moment_copy_collision_never_overwrites_or_records_foreign_file(
    root, item, monkeypatch
):
    create = ops.new_file

    @contextmanager
    def collision(path):
        path.write_bytes(b"Other application")
        with create(path) as target:
            yield target

    monkeypatch.setattr(ops, "new_file", collision)
    result = ops.apply(root, (item,), confirmed=True)
    assert result.error and not result.completed
    assert item.destination.read_bytes() == b"Other application"
    assert read_document(item.source).snapshot == item.snapshot
    rows, pending = ops.history(root)
    assert not pending and rows[0]["state"] == "failed" and rows[0]["target_snapshot"] is None


def test_modified_source_blocks_copy_before_creating_destination(root, item):
    item.source.write_text("Changed after preview")
    with pytest.raises(SortWeaveError, match="modified"):
        ops.apply(root, (item,), confirmed=True)
    assert not item.destination.exists()


def test_interrupted_copy_is_preserved_and_blocks_new_mutations(root, item, monkeypatch):
    def partial(source, target, expected):
        target.stream.write(b"partial")
        target.stream.flush()
        raise OSError("disk full")

    monkeypatch.setattr(ops, "_copy_contents", partial)
    result = ops.apply(root, (item,), confirmed=True)
    assert result.error and not result.completed
    assert item.destination.read_bytes() == b"partial"
    assert read_document(item.source).snapshot == item.snapshot
    rows, pending = ops.history(root)
    assert pending == [rows[0]["id"]] and rows[0]["state"] == "prepared"
    with pytest.raises(SortWeaveError, match="uncertain outcome"):
        ops.apply(root, (item,), confirmed=True)
    # Manual salvage, never automatic deletion: preserve the partial output elsewhere.
    backup = root / "partial-saved.bin"
    item.destination.rename(backup)
    rows, pending = ops.history(root)
    assert not pending and rows[0]["state"] == "failed" and backup.read_bytes() == b"partial"


@pytest.mark.parametrize("failure_phase", ["initial_binding", "final_snapshot", "completion"])
def test_copy_journal_failures_preserve_files_and_only_recover_known_identity(
    root, item, monkeypatch, failure_phase
):
    with monkeypatch.context() as patch:
        if failure_phase == "completion":
            transition = ops.Journal.transition

            def fail(self, op_id, state, message=None):
                if state == "copied":
                    raise sqlite3.OperationalError("journal commit failed")
                return transition(self, op_id, state, message)

            patch.setattr(ops.Journal, "transition", fail)
        else:
            record = ops.Journal.copy_snapshot

            def fail(self, op_id, snapshot, *, complete=False):
                if complete == (failure_phase == "final_snapshot"):
                    raise sqlite3.OperationalError("snapshot commit failed")
                return record(self, op_id, snapshot, complete=complete)

            patch.setattr(ops.Journal, "copy_snapshot", fail)
        result = ops.apply(root, (item,), confirmed=True)
        assert result.error and item.source.exists() and item.destination.exists()
    rows, pending = ops.history(root)
    if failure_phase == "initial_binding":
        assert pending and rows[0]["state"] == "prepared"
    else:
        assert not pending and rows[0]["state"] == "copied"
        ops.undo(root, rows[0]["id"], confirmed=True)
        assert not item.destination.exists()
    assert read_document(item.source).snapshot == item.snapshot


def test_foreign_identical_copy_does_not_reconcile_interrupted_copy(root, item, monkeypatch):
    record = ops.Journal.copy_snapshot
    with monkeypatch.context() as patch:

        def fail(self, op_id, snapshot, *, complete=False):
            if complete:
                raise sqlite3.OperationalError("failed final binding")
            return record(self, op_id, snapshot, complete=complete)

        patch.setattr(ops.Journal, "copy_snapshot", fail)
        assert ops.apply(root, (item,), confirmed=True).error
    replacement = root / "identical.bin"
    replacement.write_bytes(item.source.read_bytes())
    os.replace(replacement, item.destination)
    assert ops.history(root)[1]
    assert item.source.exists() and item.destination.exists()


def test_copy_undo_crash_after_removal_reconciles_without_touching_original(
    root, item, monkeypatch
):
    result = ops.apply(root, (item,), confirmed=True)
    transition = ops.Journal.transition
    with monkeypatch.context() as patch:

        def fail(self, op_id, state, message=None):
            if state == "undone":
                raise sqlite3.OperationalError("commit failed")
            return transition(self, op_id, state, message)

        patch.setattr(ops.Journal, "transition", fail)
        with pytest.raises(SortWeaveError):
            ops.undo(root, result.completed[0], confirmed=True)
    rows, pending = ops.history(root)
    assert not pending and rows[0]["state"] == "undone"
    assert read_document(item.source).snapshot == item.snapshot and not item.destination.exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows sharing protection")
def test_copy_undo_holds_the_same_file_against_replacement(root, item, monkeypatch):
    result = ops.apply(root, (item,), confirmed=True)
    original_remove = LockedFile.remove
    foreign = root / "foreign.bin"
    foreign.write_bytes(b"foreign")

    def remove(file):
        with pytest.raises(PermissionError):
            item.destination.write_bytes(b"changed")
        with pytest.raises(PermissionError):
            os.replace(foreign, item.destination)
        original_remove(file)

    monkeypatch.setattr(LockedFile, "remove", remove)
    ops.undo(root, result.completed[0], confirmed=True)
    assert item.source.exists() and foreign.exists() and not item.destination.exists()


def test_old_move_journal_migrates_and_undo_still_restores_original(root, proposal, categories):
    item = build_plan(root, [proposal], categories)[0]
    state = root / ".sortweave"
    state.mkdir()
    item.destination.parent.mkdir(parents=True)
    with locked_file(item.source, movable=True) as file:
        file.snapshot()
        file.rename(item.destination)
    with sqlite3.connect(state / "operations.sqlite3") as connection:
        connection.execute(
            "CREATE TABLE operations(id INTEGER PRIMARY KEY,created TEXT NOT NULL,updated TEXT NOT NULL,source TEXT NOT NULL,destination TEXT NOT NULL,snapshot TEXT NOT NULL,state TEXT NOT NULL,error TEXT)"
        )
        connection.execute(
            "INSERT INTO operations VALUES(1,'old','old',?,?,?,'moved',NULL)",
            (str(item.source), str(item.destination), json.dumps(asdict(item.snapshot))),
        )
    connection.close()  # sqlite3's context manager commits, but does not close.
    rows, pending = ops.history(root)
    assert not pending and rows[0]["mode"] == "move"
    assert not state.exists()
    ops.undo(root, 1, confirmed=True)
    assert item.source.exists() and not item.destination.exists()
