"""Recoverable, per-file operations. SQLite commits never imply a batch transaction."""

import json
import os
import sqlite3
from contextlib import ExitStack, contextmanager
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from .feedback import error_message
from .models import (
    BatchResult,
    FileMode,
    OperationState,
    PlanItem,
    Snapshot,
    SortWeaveError,
    UncertainMove,
)
from .native import locked_file, new_file, pin_directory, supported_platform, workspace_mutex
from .paths import (
    EXTENSIONS,
    LEGACY_OUTPUTS,
    OUTPUT,
    component,
    reject_reparse,
    validate_destination,
    validate_root,
)
from .storage import state_directory, workspace_directory, workspace_key


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Journal:
    def __init__(self, root: Path):
        self.conn = sqlite3.connect(workspace_directory(root) / "operations.sqlite3", timeout=2)
        try:
            self._initialize_schema()
        except BaseException:
            self.conn.close()
            raise

    def _initialize_schema(self) -> None:
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA synchronous=FULL")
        self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS operations (
                id INTEGER PRIMARY KEY, created TEXT NOT NULL, updated TEXT NOT NULL,
                source TEXT NOT NULL, destination TEXT NOT NULL, snapshot TEXT NOT NULL,
                state TEXT NOT NULL, error TEXT
            );
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY, operation_id INTEGER NOT NULL,
                at TEXT NOT NULL, state TEXT NOT NULL, message TEXT
            );
        """)
        columns = {row["name"] for row in self.conn.execute("PRAGMA table_info(operations)")}
        with self.conn:
            for name, definition in (
                ("mode", "TEXT NOT NULL DEFAULT 'move'"),
                ("target_snapshot", "TEXT"),
                ("copy_complete", "INTEGER NOT NULL DEFAULT 0"),
            ):
                if name not in columns:
                    self.conn.execute(f"ALTER TABLE operations ADD COLUMN {name} {definition}")

    def prepare(self, item: PlanItem) -> int:
        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO operations(created,updated,source,destination,snapshot,state,mode) VALUES (?,?,?,?,?,?,?)",
                (
                    _now(),
                    _now(),
                    str(item.source),
                    str(item.destination),
                    json.dumps(asdict(item.snapshot)),
                    OperationState.PREPARED,
                    item.mode,
                ),
            )
            op_id = cur.lastrowid
            self.conn.execute(
                "INSERT INTO events(operation_id,at,state) VALUES (?,?,?)",
                (op_id, _now(), OperationState.PREPARED),
            )
        return op_id

    def copy_snapshot(self, op_id: int, snapshot: Snapshot, *, complete: bool = False) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE operations SET target_snapshot=?,copy_complete=?,updated=? WHERE id=?",
                (json.dumps(asdict(snapshot)), int(complete), _now(), op_id),
            )

    def transition(self, op_id: int, state: str, message: str | None = None) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE operations SET state=?,error=?,updated=? WHERE id=?",
                (state, message, _now(), op_id),
            )
            self.conn.execute(
                "INSERT INTO events(operation_id,at,state,message) VALUES (?,?,?,?)",
                (op_id, _now(), state, message),
            )

    def rows(self) -> list[dict]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM operations ORDER BY id DESC")]

    def close(self) -> None:
        self.conn.close()


@contextmanager
def workspace(root: Path):
    """Hold an OS-released interprocess lock and pin path ancestors."""
    supported_platform()

    root = validate_root(root)
    with ExitStack() as stack:
        for ancestor in reversed((root, *root.parents)):
            stack.enter_context(pin_directory(ancestor))
        stack.enter_context(workspace_mutex(root, workspace_key(root)))
        state_dir = workspace_directory(root)
        stack.enter_context(state_directory(state_dir))
        lock_path = state_dir / "session.lock"
        if os.path.lexists(lock_path):
            if reject_reparse(lock_path).st_nlink != 1:
                raise SortWeaveError("Invalid journal lock: multiple hard links.")
        lock = stack.enter_context(lock_path.open("a+b"))
        lock.seek(0, os.SEEK_END)
        if lock.tell() == 0:
            lock.write(b"0")
            lock.flush()
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise SortWeaveError(
                "Another SortWeave operation is already in progress for this folder."
            ) from exc
        try:
            from .migration import migrate_legacy

            migrate_legacy(root, state_dir)
            for filename in (
                "operations.sqlite3",
                "operations.sqlite3-journal",
                "operations.sqlite3-wal",
                "operations.sqlite3-shm",
            ):
                path = state_dir / filename
                if os.path.lexists(path):
                    reject_reparse(path)
                    if path.stat().st_nlink != 1:
                        raise SortWeaveError("Invalid journal: multiple hard links.")
            journal = Journal(root)
            try:
                yield root, journal
            finally:
                journal.close()
        finally:
            lock.seek(0)
            if os.name == "nt":
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def _identity_equal(actual: Snapshot, expected: Snapshot) -> bool:
    return actual == expected


def _validate_item(root: Path, item: PlanItem, *, destination_may_exist: bool = False) -> None:
    if not isinstance(item.mode, str) or item.mode not in {FileMode.COPY, FileMode.MOVE}:
        raise SortWeaveError("Invalid plan mode.")
    if item.source.parent != root or item.source.suffix.lower() not in EXTENSIONS:
        raise SortWeaveError("Invalid plan source.")
    component(item.source.name, max_units=255)
    if item.source == item.destination or item.destination.suffix != item.source.suffix:
        raise SortWeaveError("Invalid extension or destination.")
    component(item.destination.name)
    if destination_may_exist:
        # Validate the exact path without treating its existing file as a collision.
        try:
            parts = item.destination.relative_to(root).parts
        except ValueError as exc:
            raise SortWeaveError("The recorded path is outside the selected folder.") from exc
        if not 3 <= len(parts) <= 6 or parts[0] not in {OUTPUT, *LEGACY_OUTPUTS}:
            raise SortWeaveError("Invalid recorded path.")
        for part in parts:
            component(part)
        current = root
        for part in parts:
            current /= part
            if os.path.lexists(current):
                reject_reparse(current)
    else:
        validate_destination(root, item.destination)


def _from_row(root: Path, row: dict) -> PlanItem:
    try:
        item = PlanItem(
            Path(row["source"]),
            Path(row["destination"]),
            Snapshot(**json.loads(row["snapshot"])),
            row.get("mode", FileMode.MOVE),
        )
        _validate_item(root, item, destination_may_exist=True)
        return item
    except (ValueError, TypeError, KeyError) as exc:
        raise SortWeaveError("Invalid journal: manual recovery is required.") from exc


def _matches(path: Path, expected: Snapshot) -> bool:
    if not os.path.lexists(path):
        return False
    with locked_file(path) as file:
        return _identity_equal(file.snapshot(), expected)


def _recover(root: Path, journal: Journal) -> list[int]:
    unresolved = []
    for row in journal.rows():
        state = row["state"]
        if state not in {OperationState.PREPARED, OperationState.UNDO_PREPARED}:
            continue
        item = _from_row(root, row)
        try:
            if item.mode == FileMode.COPY:
                _recover_copy(item, row, journal, unresolved)
                continue
            src_exists, dst_exists = os.path.lexists(item.source), os.path.lexists(item.destination)
            if src_exists and not dst_exists and _matches(item.source, item.snapshot):
                journal.transition(
                    row["id"],
                    OperationState.UNDONE
                    if state == OperationState.UNDO_PREPARED
                    else OperationState.FAILED,
                    "Recovered after restart: file at the source.",
                )
            elif dst_exists and not src_exists and _matches(item.destination, item.snapshot):
                journal.transition(
                    row["id"],
                    OperationState.MOVED,
                    "Recovered after restart: file at the destination.",
                )
            else:
                unresolved.append(row["id"])
        except (OSError, SortWeaveError):
            unresolved.append(row["id"])
    return unresolved


def _target_snapshot(row: dict) -> Snapshot | None:
    try:
        return (
            Snapshot(**json.loads(row["target_snapshot"])) if row.get("target_snapshot") else None
        )
    except (TypeError, ValueError, KeyError) as exc:
        raise SortWeaveError("Invalid copy identity in the journal.") from exc


def _recover_copy(item: PlanItem, row: dict, journal: Journal, unresolved: list[int]) -> None:
    destination_exists = os.path.lexists(item.destination)
    expected = _target_snapshot(row)
    if row["state"] == OperationState.UNDO_PREPARED:
        if not destination_exists:
            journal.transition(
                row["id"],
                OperationState.UNDONE,
                "Recovered: copy removed, original unaffected.",
            )
        elif expected and row["copy_complete"] and _matches(item.destination, expected):
            journal.transition(
                row["id"],
                OperationState.COPIED,
                "Recovered: copy undo was not performed.",
            )
        else:
            unresolved.append(row["id"])
    elif not destination_exists and (expected is None or _matches(item.source, item.snapshot)):
        journal.transition(
            row["id"],
            OperationState.FAILED,
            "Recovered: copy absent; no copy to undo.",
        )
    elif destination_exists and expected is not None:
        with locked_file(item.destination) as file:
            actual = file.snapshot()
        if row["copy_complete"]:
            matches = actual == expected
        else:
            matches = (actual.device, actual.inode, actual.sha256, actual.size) == (
                expected.device,
                expected.inode,
                item.snapshot.sha256,
                item.snapshot.size,
            )
        if matches:
            journal.copy_snapshot(row["id"], actual, complete=True)
            journal.transition(
                row["id"], OperationState.COPIED, "Recovered: complete copy verified."
            )
        else:
            unresolved.append(row["id"])
    else:
        unresolved.append(row["id"])


def _copy_contents(source, destination, expected: Snapshot) -> Snapshot:
    remaining = expected.size
    source.stream.seek(0)
    while remaining:
        chunk = source.stream.read(min(1024 * 1024, remaining))
        if not chunk:
            raise SortWeaveError("The source changed while copying.")
        destination.stream.write(chunk)
        remaining -= len(chunk)
    if source.stream.read(1):
        raise SortWeaveError("The source changed while copying.")
    destination.stream.flush()
    os.fsync(destination.stream.fileno())
    actual = destination.snapshot()
    if source.snapshot() != expected or (actual.sha256, actual.size) != (
        expected.sha256,
        expected.size,
    ):
        raise SortWeaveError("Content changed while copying. Manual review is required.")
    return actual


def history(root: Path) -> tuple[list[dict], list[int]]:
    with workspace(root) as (root, journal):
        unresolved = _recover(root, journal)
        return journal.rows(), unresolved


def _pin_destination(stack: ExitStack, root: Path, parent: Path) -> None:
    current = root
    for part in parent.relative_to(root).parts:
        current /= part
        current.mkdir(exist_ok=True)
        stack.enter_context(pin_directory(current))


def _preflight(root: Path, items: tuple[PlanItem, ...]) -> None:
    sources, destinations = set(), set()
    for item in items:
        _validate_item(root, item)
        sk, dk = str(item.source).casefold(), str(item.destination).casefold()
        if sk in sources or dk in destinations:
            raise SortWeaveError("Duplicate sources or destinations in the plan.")
        sources.add(sk)
        destinations.add(dk)
        with locked_file(item.source) as file:
            if not _identity_equal(file.snapshot(), item.snapshot):
                raise SortWeaveError(
                    f"{item.source.name}: file modified or replaced after preview. Analyze it again."
                )


def apply(root: Path, items: tuple[PlanItem, ...], *, confirmed: bool = False) -> BatchResult:
    if confirmed is not True:
        raise SortWeaveError("Explicit plan confirmation is required.")
    if not items:
        raise SortWeaveError("No proposals have been approved.")
    completed = []
    with workspace(root) as (root, journal):
        if _recover(root, journal):
            raise SortWeaveError(
                "Interrupted operations have an uncertain outcome. Check History before continuing."
            )
        _preflight(root, items)
        for item in items:
            op_id = None
            renamed = False
            copy_created = False
            try:
                # Recheck immediately before each move; lock the same file we rename.
                with (
                    locked_file(item.source, movable=item.mode == FileMode.MOVE) as file,
                    ExitStack() as stack,
                ):
                    if not _identity_equal(file.snapshot(), item.snapshot):
                        raise SortWeaveError("The file changed after preview. Analyze it again.")
                    _validate_item(root, item)
                    _pin_destination(stack, root, item.destination.parent)
                    _validate_item(root, item)
                    op_id = journal.prepare(item)
                    if item.mode == FileMode.COPY:
                        with new_file(item.destination) as target:
                            copy_created = True
                            journal.copy_snapshot(op_id, target.snapshot())
                            snapshot = _copy_contents(file, target, item.snapshot)
                            journal.copy_snapshot(op_id, snapshot, complete=True)
                        journal.transition(op_id, OperationState.COPIED)
                    else:
                        file.rename(item.destination)
                        renamed = True
                        journal.transition(op_id, OperationState.MOVED)
                    completed.append(op_id)
            except (OSError, SortWeaveError, sqlite3.Error) as exc:
                if isinstance(exc, UncertainMove):
                    renamed = True
                message = error_message(exc, context="apply")
                if op_id is not None and not renamed and not copy_created:
                    try:
                        journal.transition(op_id, OperationState.FAILED, message)
                    except sqlite3.Error:
                        pass  # Keep the durable prepared record for startup reconciliation.
                if renamed:
                    message = "The move completed, but its final journal entry is uncertain. Reopen History to recover the operation."
                if copy_created:
                    message = (
                        "Copy interrupted or journal entry uncertain. The original was retained. Preserve the copy and check History for recovery. "
                        + message
                    )
                return BatchResult(tuple(completed), f"{item.source.name}: {message}")
    return BatchResult(tuple(completed))


def undo(root: Path, op_id: int, *, confirmed: bool = False) -> None:
    if confirmed is not True:
        raise SortWeaveError("Explicit undo confirmation is required.")
    with workspace(root) as (root, journal):
        if _recover(root, journal):
            raise SortWeaveError(
                "Interrupted operations have an uncertain outcome. Manual recovery is required."
            )
        row = next((r for r in journal.rows() if r["id"] == op_id), None)
        if not row or row["state"] not in {OperationState.MOVED, OperationState.COPIED}:
            raise SortWeaveError("The operation cannot be undone or has already been undone.")
        item = _from_row(root, row)
        if item.mode == FileMode.COPY:
            _undo_copy(root, item, row, journal)
            return
        try:
            with ExitStack() as stack:
                current = root
                for part in item.destination.parent.relative_to(root).parts:
                    current /= part
                    stack.enter_context(pin_directory(current))
                if os.path.lexists(item.source):
                    raise SortWeaveError("Undo blocked: the original path is occupied.")
                with locked_file(item.destination, movable=True) as file:
                    if not _identity_equal(file.snapshot(), item.snapshot):
                        raise SortWeaveError(
                            "Undo blocked: the file has been modified or replaced."
                        )
                    journal.transition(op_id, OperationState.UNDO_PREPARED)
                    renamed = False
                    try:
                        file.rename(item.source)
                        renamed = True
                        journal.transition(op_id, OperationState.UNDONE)
                    except (OSError, sqlite3.Error):
                        if not renamed:
                            journal.transition(
                                op_id,
                                OperationState.MOVED,
                                "Undo was not performed: the destination is occupied or a filesystem error occurred.",
                            )
                        raise
        except (OSError, sqlite3.Error) as exc:
            raise SortWeaveError(
                "Undo incomplete. " + error_message(exc, context="undo_move")
            ) from exc
        except SortWeaveError as exc:
            if not isinstance(exc, UncertainMove):
                journal.transition(op_id, OperationState.MOVED, str(exc))
            raise


def _undo_copy(root: Path, item: PlanItem, row: dict, journal: Journal) -> None:
    expected = _target_snapshot(row)
    if row["state"] != OperationState.COPIED or not row["copy_complete"] or expected is None:
        raise SortWeaveError("Unverified copy: undo is blocked.")
    removed = False
    try:
        with ExitStack() as stack:
            current = root
            for part in item.destination.parent.relative_to(root).parts:
                current /= part
                stack.enter_context(pin_directory(current))
            with locked_file(item.destination, movable=True) as file:
                if file.snapshot() != expected:
                    raise SortWeaveError("Undo blocked: the copy has been modified or replaced.")
                journal.transition(row["id"], OperationState.UNDO_PREPARED)
                file.remove()
                removed = True
        journal.transition(row["id"], OperationState.UNDONE)
    except (OSError, SortWeaveError, sqlite3.Error) as exc:
        if not removed:
            journal.transition(
                row["id"],
                OperationState.COPIED,
                str(exc)
                if isinstance(exc, SortWeaveError)
                else "Copy not removed: the file is in use or a journal error occurred.",
            )
        raise SortWeaveError(
            "Copy undo incomplete. The original was not modified. "
            + error_message(exc, context="undo_copy")
        ) from exc
