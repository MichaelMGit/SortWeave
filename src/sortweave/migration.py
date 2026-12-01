"""Relocate old per-folder journals without losing undo or deleting foreign files."""

import json
import os
import re
import shutil
import sqlite3
import stat
import uuid
from contextlib import ExitStack, closing
from dataclasses import asdict
from pathlib import Path

from .models import SortWeaveError
from .native import locked_file, pin_directory
from .paths import reject_reparse

_DATABASE = "operations.sqlite3"
_KNOWN = {
    _DATABASE,
    *(_DATABASE + suffix for suffix in ("-journal", "-wal", "-shm")),
    "session.lock",
}
_CONFLICT = "The legacy journal cannot be transferred safely: data changed or two different histories exist. No document was modified. Close other SortWeave instances and preserve both journals for recovery. Do not delete them."


def _save_manifest(path: Path, data: dict) -> None:
    temporary = path.with_name(".migration-" + uuid.uuid4().hex + ".tmp")
    try:
        with temporary.open("x", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=True)
            stream.flush()
            os.fsync(stream.fileno())
        if os.path.lexists(path):
            info = reject_reparse(path)
            if info.st_nlink != 1 or not stat.S_ISREG(info.st_mode):
                raise SortWeaveError(_CONFLICT)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _read_manifest(path: Path, root: Path) -> dict | None:
    if not os.path.lexists(path):
        return None
    with locked_file(path) as file:
        if file.snapshot().size > 65_536:
            raise SortWeaveError(_CONFLICT)
        try:
            data = json.load(file.stream)
            if (
                os.path.normcase(data["root"]) != os.path.normcase(str(root))
                or data["phase"] not in {"ready", "published"}
                or not isinstance(data["files"], dict)
                or not set(data["files"]) <= _KNOWN
                or (
                    _DATABASE in data["files"] and not re.fullmatch(r"[0-9a-f]{64}", data["sha256"])
                )
                or (
                    data["phase"] == "ready"
                    and not re.fullmatch(r"\.imported-[0-9a-f]{32}\.sqlite3", data["temporary"])
                )
            ):
                raise ValueError()
            return data
        except (ValueError, TypeError, KeyError) as exc:
            raise SortWeaveError(_CONFLICT) from exc


def _hash(path: Path) -> str:
    with locked_file(path) as file:
        return file.snapshot().sha256


def _prepare_database(backup: Path, destination: Path) -> str:
    # Open only the central copy: SQLite may recover WAL/journals or create SHM.
    imported = backup / "imported.sqlite3"
    with closing(sqlite3.connect(backup / _DATABASE, timeout=2)) as source:
        if source.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise SortWeaveError(
                "The legacy journal is damaged. The original was preserved; recovery is required."
            )
        columns = {row[1] for row in source.execute("PRAGMA table_info(operations)")}
        if (
            not {"id", "created", "updated", "source", "destination", "snapshot", "state", "error"}
            <= columns
        ):
            raise SortWeaveError("Unrecognized legacy journal. No file was removed.")
        with closing(sqlite3.connect(imported)) as target:
            source.backup(target)
    # Keep a complete central backup; publish a second, fsynced copy atomically.
    with imported.open("rb") as source, destination.open("xb") as target:
        shutil.copyfileobj(source, target)
        target.flush()
        os.fsync(target.fileno())
    return _hash(destination)


def migrate_legacy(root: Path, state: Path) -> None:
    """Called under the central workspace lock, before opening its SQLite database."""
    legacy = root / ".sortweave"
    if not os.path.lexists(legacy):
        return
    reject_reparse(legacy)
    if not legacy.is_dir():
        raise SortWeaveError("The legacy .sortweave path is not a folder. No file was modified.")
    manifest_path = state / "legacy-import.json"
    manifest = _read_manifest(manifest_path, root)
    destination = state / _DATABASE
    with ExitStack() as stack:
        stack.enter_context(pin_directory(legacy))
        names = {path.name for path in legacy.iterdir()}
        if not names <= _KNOWN:
            raise SortWeaveError(
                "The legacy .sortweave folder contains unrecognized files. Transfer is suspended to preserve them. Close SortWeave and inspect the folder."
            )
        files = {}
        fingerprints = {}
        try:
            # The old session lock must be acquired first. On Windows its open
            # sharing mode also excludes a running old version's writable handle.
            for name in sorted(names, key=lambda name: name != "session.lock"):
                file = stack.enter_context(locked_file(legacy / name, movable=True))
                files[name] = file
                fingerprints[name] = asdict(file.snapshot())
        except OSError as exc:
            raise SortWeaveError(
                "The legacy journal is in use or cannot be accessed. Close all other SortWeave windows and check permissions. No document was modified."
            ) from exc
        if manifest:
            if any(manifest["files"].get(name) != value for name, value in fingerprints.items()):
                raise SortWeaveError(_CONFLICT)
            if manifest["phase"] == "ready":
                if not os.path.lexists(destination):
                    temporary = state / manifest["temporary"]
                    if temporary.parent != state or _hash(temporary) != manifest["sha256"]:
                        raise SortWeaveError(_CONFLICT)
                    with locked_file(temporary, movable=True) as file:
                        file.snapshot()
                        file.rename(destination)
                elif _hash(destination) != manifest["sha256"]:
                    raise SortWeaveError(_CONFLICT)
                manifest["phase"] = "published"
                _save_manifest(manifest_path, manifest)
            elif manifest["sha256"] is not None:
                if not destination.is_file() or _hash(destination) != manifest["sha256"]:
                    raise SortWeaveError(_CONFLICT)
        else:
            if os.path.lexists(destination) and _DATABASE in files:
                raise SortWeaveError(_CONFLICT)
            if _DATABASE not in files and names - {"session.lock"}:
                raise SortWeaveError(_CONFLICT)
            manifest = {
                "root": str(root),
                "files": fingerprints,
                "phase": "published",
                "sha256": None,
            }
            if _DATABASE in files:
                backup = state / ("legacy-backup-" + uuid.uuid4().hex)
                backup.mkdir()
                for name, file in files.items():
                    with (backup / name).open("xb") as target:
                        file.stream.seek(0)
                        shutil.copyfileobj(file.stream, target)
                        target.flush()
                        os.fsync(target.fileno())
                temporary = state / (".imported-" + uuid.uuid4().hex + ".sqlite3")
                digest = _prepare_database(backup, temporary)
                manifest.update(
                    phase="ready", sha256=digest, temporary=temporary.name, backup=backup.name
                )
                _save_manifest(manifest_path, manifest)
                with locked_file(temporary, movable=True) as file:
                    file.snapshot()
                    file.rename(destination)  # Native exclusive rename: never replace.
                manifest["phase"] = "published"
            _save_manifest(manifest_path, manifest)
        # Only checked service files are removed, after durable central publication.
        # Interrupted cleanup is resumable; unknown or changed files always block it.
        for name, file in files.items():
            if asdict(file.snapshot()) != fingerprints[name]:
                raise SortWeaveError(_CONFLICT)
        for file in files.values():
            file.remove()
        directory_identity = legacy.stat()
    current = legacy.stat()
    if (current.st_dev, current.st_ino) != (directory_identity.st_dev, directory_identity.st_ino):
        raise SortWeaveError(_CONFLICT)
    legacy.rmdir()  # Empty directory only; never recursive deletion.
