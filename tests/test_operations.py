import os
import sqlite3
import subprocess

import pytest

from sortweave import operations as ops
from sortweave.models import PlanItem, SortWeaveError
from sortweave.native import LockedFile, locked_file
from sortweave.paths import build_plan
from sortweave.reader import read_document
from sortweave.storage import workspace_directory


def plan(root, proposal, categories):
    return build_plan(root, [proposal], categories)


def test_failed_journal_initialization_closes_its_database_connection(root, monkeypatch):
    state = workspace_directory(root)
    state.mkdir(parents=True)
    (state / "operations.sqlite3").write_bytes(b"not a database")
    connect = sqlite3.connect
    connections = []

    def capture(*args, **kwargs):
        connection = connect(*args, **kwargs)
        connections.append(connection)
        return connection

    monkeypatch.setattr(ops.sqlite3, "connect", capture)
    with pytest.raises(sqlite3.DatabaseError):
        ops.Journal(root)
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        connections[0].execute("SELECT 1")


def test_move_and_undo_persist_after_reopen(root, proposal, categories):
    items = plan(root, proposal, categories)
    source, dest = items[0].source, items[0].destination
    content = source.read_bytes()
    result = ops.apply(root, items, confirmed=True)
    assert result.error is None
    assert len(result.completed) == 1
    assert not source.exists() and dest.read_bytes() == content
    rows, pending = ops.history(root)
    assert not pending and rows[0]["state"] == "moved"
    ops.undo(root, rows[0]["id"], confirmed=True)
    assert source.read_bytes() == content and not dest.exists()
    assert ops.history(root)[0][0]["state"] == "undone"
    with pytest.raises(SortWeaveError, match="already been undone"):
        ops.undo(root, rows[0]["id"], confirmed=True)


@pytest.mark.parametrize("confirmed", [False, None, 1, "yes"])
def test_explicit_confirmation_required_no_side_effects(root, proposal, categories, confirmed):
    with pytest.raises(SortWeaveError, match="Explicit .*confirmation"):
        ops.apply(root, plan(root, proposal, categories), confirmed=confirmed)
    assert proposal.document.path.exists()
    assert not (root / "Organized").exists()
    assert not (root / ".sortweave").exists()


def test_only_approved_nonexcluded_are_planned(root, proposal, categories):
    proposal.approved = False
    assert not plan(root, proposal, categories)
    proposal.approved, proposal.excluded = True, True
    assert not plan(root, proposal, categories)


def test_manual_change_revokes_approval(root, proposal):
    proposal.edit("Nome_corretto.txt", "utenze")
    assert not proposal.approved


def test_no_overwrite_existing_collision(root, proposal, categories):
    item = plan(root, proposal, categories)[0]
    item.destination.parent.mkdir(parents=True)
    item.destination.write_bytes(b"keep me")
    with pytest.raises(SortWeaveError, match="occupied"):
        ops.apply(root, (item,), confirmed=True)
    assert item.destination.read_bytes() == b"keep me"
    assert item.source.exists()


def test_collision_created_at_native_rename_is_not_overwritten(
    root, proposal, categories, monkeypatch
):
    item = plan(root, proposal, categories)[0]
    original = LockedFile.rename

    def collide(self, destination):
        destination.write_bytes(b"new independent file")
        original(self, destination)

    monkeypatch.setattr(LockedFile, "rename", collide)
    result = ops.apply(root, (item,), confirmed=True)
    assert result.error and not result.completed
    assert item.destination.read_bytes() == b"new independent file" and item.source.exists()
    assert ops.history(root)[0][0]["state"] == "failed"


def test_modified_file_same_size_and_mtime_is_blocked(root, proposal, categories):
    items = plan(root, proposal, categories)
    src = items[0].source
    original = src.stat()
    data = bytearray(src.read_bytes())
    data[0] = ord("X")
    src.write_bytes(data)
    os.utime(src, ns=(original.st_atime_ns, original.st_mtime_ns))
    with pytest.raises(SortWeaveError, match="modified"):
        ops.apply(root, items, confirmed=True)
    assert not items[0].destination.exists()


def test_replaced_file_identical_bytes_and_mtime_is_blocked(root, proposal, categories):
    items = plan(root, proposal, categories)
    source = items[0].source
    before, data = source.stat(), source.read_bytes()
    # Keep the old inode alive, preventing NTFS from immediately reusing it.
    source.rename(root / "old.bin")
    source.write_bytes(data)
    os.utime(source, ns=(before.st_atime_ns, before.st_mtime_ns))
    with pytest.raises(SortWeaveError, match="replaced"):
        ops.apply(root, items, confirmed=True)
    assert source.exists() and not items[0].destination.exists()


def test_recheck_after_batch_preflight(root, proposal, categories, monkeypatch):
    items = plan(root, proposal, categories)
    original = ops._preflight

    def change(root, items):
        original(root, items)
        items[0].source.write_bytes(b"changed after preflight")

    monkeypatch.setattr(ops, "_preflight", change)
    result = ops.apply(root, items, confirmed=True)
    assert result.error and not items[0].destination.exists()


def test_write_and_replace_denied_while_handle_is_held(root, proposal):
    src = proposal.document.path
    with locked_file(src, movable=True):
        with pytest.raises(PermissionError):
            src.write_text("concurrent writer")
        with pytest.raises(PermissionError):
            src.rename(root / "different.txt")


def test_undo_original_occupied_preserves_both_files(root, proposal, categories):
    item = plan(root, proposal, categories)[0]
    result = ops.apply(root, (item,), confirmed=True)
    item.source.write_text("unrelated original", encoding="utf-8")
    content = item.destination.read_bytes()
    with pytest.raises(SortWeaveError, match="occupied"):
        ops.undo(root, result.completed[0], confirmed=True)
    assert item.source.read_text() == "unrelated original"
    assert item.destination.read_bytes() == content
    row = ops.history(root)[0][0]
    assert row["state"] == "moved" and "occupied" in row["error"]


def test_undo_modified_destination_preserves_edit(root, proposal, categories):
    item = plan(root, proposal, categories)[0]
    result = ops.apply(root, (item,), confirmed=True)
    item.destination.write_text("user edit", encoding="utf-8")
    with pytest.raises(SortWeaveError, match="modified"):
        ops.undo(root, result.completed[0], confirmed=True)
    assert item.destination.read_text() == "user edit" and not item.source.exists()


def test_undo_replaced_destination_identical_bytes_is_blocked(root, proposal, categories):
    item = plan(root, proposal, categories)[0]
    result = ops.apply(root, (item,), confirmed=True)
    before, data = item.destination.stat(), item.destination.read_bytes()
    item.destination.rename(item.destination.with_suffix(".old"))
    item.destination.write_bytes(data)
    os.utime(item.destination, ns=(before.st_atime_ns, before.st_mtime_ns))
    with pytest.raises(SortWeaveError, match="replaced"):
        ops.undo(root, result.completed[0], confirmed=True)
    assert not item.source.exists()


def test_undo_collision_at_rename_preserves_both(root, proposal, categories, monkeypatch):
    item = plan(root, proposal, categories)[0]
    result = ops.apply(root, (item,), confirmed=True)
    original = LockedFile.rename

    def collide(self, destination):
        destination.write_text("new original")
        original(self, destination)

    monkeypatch.setattr(LockedFile, "rename", collide)
    with pytest.raises(SortWeaveError):
        ops.undo(root, result.completed[0], confirmed=True)
    assert item.source.read_text() == "new original" and item.destination.exists()
    assert ops.history(root)[0][0]["state"] == "moved"


def test_crash_before_rename_reconciles_as_failed(root, proposal, categories, monkeypatch):
    item = plan(root, proposal, categories)[0]
    with monkeypatch.context() as m:
        m.setattr(LockedFile, "rename", lambda *a: (_ for _ in ()).throw(KeyboardInterrupt()))
        with pytest.raises(KeyboardInterrupt):
            ops.apply(root, (item,), confirmed=True)
    rows, pending = ops.history(root)
    assert not pending and rows[0]["state"] == "failed"
    assert item.source.exists() and not item.destination.exists()


def test_crash_after_rename_reconciles_as_moved(root, proposal, categories, monkeypatch):
    item = plan(root, proposal, categories)[0]
    original = ops.Journal.transition
    with monkeypatch.context() as m:

        def fail(self, op_id, state, message=None):
            if state == "moved":
                raise sqlite3.OperationalError("simulated disk failure")
            original(self, op_id, state, message)

        m.setattr(ops.Journal, "transition", fail)
        result = ops.apply(root, (item,), confirmed=True)
        assert result.error and item.destination.exists()
    rows, pending = ops.history(root)
    assert not pending and rows[0]["state"] == "moved"
    ops.undo(root, rows[0]["id"], confirmed=True)
    assert item.source.exists()


def test_crash_during_undo_reconciles_as_undone(root, proposal, categories, monkeypatch):
    item = plan(root, proposal, categories)[0]
    result = ops.apply(root, (item,), confirmed=True)
    original = ops.Journal.transition
    with monkeypatch.context() as m:

        def fail(self, op_id, state, message=None):
            if state == "undone":
                raise sqlite3.OperationalError("simulated disk failure")
            original(self, op_id, state, message)

        m.setattr(ops.Journal, "transition", fail)
        with pytest.raises(SortWeaveError):
            ops.undo(root, result.completed[0], confirmed=True)
    rows, pending = ops.history(root)
    assert not pending and rows[0]["state"] == "undone"
    assert item.source.exists() and not item.destination.exists()


def test_ambiguous_interruption_blocks_new_mutations(root, proposal, categories):
    item = plan(root, proposal, categories)[0]
    with ops.workspace(root) as (_, journal):
        op_id = journal.prepare(item)
    item.destination.parent.mkdir(parents=True)
    item.destination.write_bytes(item.source.read_bytes())
    rows, pending = ops.history(root)
    assert pending == [op_id] and rows[0]["state"] == "prepared"
    with pytest.raises(SortWeaveError, match="uncertain outcome"):
        ops.apply(root, (item,), confirmed=True)
    assert item.source.exists() and item.destination.exists()


def test_partial_batch_stops_and_keeps_history(root, proposal, categories, monkeypatch):
    first = plan(root, proposal, categories)[0]
    second_source = root / "second.txt"
    second_source.write_text("second")
    second = PlanItem(
        second_source,
        first.destination.with_name("second.txt"),
        read_document(second_source).snapshot,
    )
    third_source = root / "third.txt"
    third_source.write_text("third")
    third = PlanItem(
        third_source, first.destination.with_name("third.txt"), read_document(third_source).snapshot
    )
    original = LockedFile.rename

    def fail_second(self, destination):
        if destination == second.destination:
            raise PermissionError("locked")
        original(self, destination)

    monkeypatch.setattr(LockedFile, "rename", fail_second)
    result = ops.apply(root, (first, second, third), confirmed=True)
    assert result.error and len(result.completed) == 1
    assert first.destination.exists() and second.source.exists() and third.source.exists()
    assert [r["state"] for r in ops.history(root)[0]] == ["failed", "moved"]


def test_second_workspace_cannot_operate_on_same_root(root):
    with ops.workspace(root):
        with pytest.raises(SortWeaveError, match="already in progress"):
            with ops.workspace(root):
                pytest.fail("second lock acquired")


def test_hard_link_is_rejected(root, proposal):
    alias = root / "alias.txt"
    os.link(proposal.document.path, alias)
    with pytest.raises(SortWeaveError, match="single hard link"):
        read_document(proposal.document.path)


def test_junction_destination_is_rejected(root, proposal, categories, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    linked = root / "Organized"
    result = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(linked), str(outside)], capture_output=True
    )
    if result.returncode:
        pytest.skip("Junction creation unavailable")
    with pytest.raises(SortWeaveError, match="reparse"):
        plan(root, proposal, categories)
    assert not list(outside.iterdir())


def test_invalid_direct_plan_cannot_escape_root(root, proposal, tmp_path):
    dest = tmp_path / "escape.txt"
    item = PlanItem(proposal.document.path, dest, proposal.document.snapshot)
    with pytest.raises(SortWeaveError):
        ops.apply(root, (item,), confirmed=True)
    assert not dest.exists() and item.source.exists()


def test_undo_requires_explicit_confirmation(root, proposal, categories):
    item = plan(root, proposal, categories)[0]
    result = ops.apply(root, (item,), confirmed=True)
    with pytest.raises(SortWeaveError, match="Explicit .*confirmation"):
        ops.undo(root, result.completed[0])
    assert item.destination.exists()


def test_all_items_preflighted_before_any_move(root, proposal, categories):
    first = plan(root, proposal, categories)[0]
    p = root / "second.txt"
    p.write_text("Second")
    second = PlanItem(p, first.destination.with_name("Second.txt"), read_document(p).snapshot)
    p.write_text("Modified before apply")
    with pytest.raises(SortWeaveError, match="modified"):
        ops.apply(root, (first, second), confirmed=True)
    assert first.source.exists() and second.source.exists()
    assert not (root / "Organized").exists()


def test_failed_intent_commit_never_moves_file(root, proposal, categories, monkeypatch):
    item = plan(root, proposal, categories)[0]

    def fail(*args):
        raise sqlite3.OperationalError("no durable intent")

    monkeypatch.setattr(ops.Journal, "prepare", fail)
    result = ops.apply(root, (item,), confirmed=True)
    assert result.error and not result.completed
    assert item.source.exists() and not item.destination.exists()


def test_deleted_destination_blocks_undo(root, proposal, categories):
    item = plan(root, proposal, categories)[0]
    result = ops.apply(root, (item,), confirmed=True)
    # Simulate another application moving the file elsewhere; never destroy it.
    elsewhere = root / "outside.bin"
    item.destination.rename(elsewhere)
    with pytest.raises(SortWeaveError):
        ops.undo(root, result.completed[0], confirmed=True)
    assert elsewhere.exists() and not item.source.exists()


def test_uncertain_native_move_stays_pending_and_blocks_recovery(
    root, proposal, categories, monkeypatch
):
    from sortweave.models import UncertainMove

    item = plan(root, proposal, categories)[0]
    original = LockedFile.rename

    def uncertain(self, destination):
        original(self, destination)
        raise UncertainMove("uncertain post-move check")

    monkeypatch.setattr(LockedFile, "rename", uncertain)
    result = ops.apply(root, (item,), confirmed=True)
    assert result.error and item.destination.exists()
    with ops.workspace(root) as (_, journal):
        assert journal.rows()[0]["state"] == "prepared"
    item.destination.write_text("changed outside SortWeave")
    assert ops.history(root)[1]


@pytest.mark.parametrize("mode", ["copy", "move"])
@pytest.mark.parametrize("interrupted", [False, True])
def test_legacy_italian_output_paths_remain_recoverable_and_undoable(
    root, proposal, mode, interrupted
):
    """Locale changes must not strand previously recorded files or pending work."""
    source = proposal.document.path
    content = source.read_bytes()
    destination = root / "Organizzati" / "Casa" / "Utenze" / proposal.filename
    destination.parent.mkdir(parents=True)
    item = PlanItem(source, destination, proposal.document.snapshot, mode)
    with ops.workspace(root) as (_, journal):
        operation = journal.prepare(item)
        if mode == "copy":
            destination.write_bytes(content)
            journal.copy_snapshot(operation, read_document(destination).snapshot, complete=True)
        else:
            with locked_file(source, movable=True) as file:
                file.snapshot()
                file.rename(destination)
        if not interrupted:
            journal.transition(operation, "copied" if mode == "copy" else "moved")
    rows, pending = ops.history(root)
    assert not pending and rows[0]["destination"] == str(destination)
    assert rows[0]["state"] == ("copied" if mode == "copy" else "moved")
    ops.undo(root, operation, confirmed=True)
    assert source.read_bytes() == content and not destination.exists()
    assert not (root / "Organized").exists()


def test_legacy_output_path_is_allowed_only_for_existing_journal_recovery(root, proposal):
    item = PlanItem(
        proposal.document.path,
        root / "Organizzati" / "Casa" / "Utenze" / proposal.filename,
        proposal.document.snapshot,
    )
    with pytest.raises(SortWeaveError, match="under Organized"):
        ops.apply(root, (item,), confirmed=True)
    assert item.source.exists() and not (root / "Organizzati").exists()
