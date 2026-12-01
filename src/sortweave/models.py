from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path


class FileMode(StrEnum):
    COPY = "copy"
    MOVE = "move"


class OperationState(StrEnum):
    PREPARED = "prepared"
    COPIED = "copied"
    MOVED = "moved"
    UNDO_PREPARED = "undo_prepared"
    UNDONE = "undone"
    FAILED = "failed"


class SortWeaveError(Exception):
    """An actionable error safe to show without document contents."""


class UncertainMove(SortWeaveError):
    """A native move happened but its final content identity is uncertain."""


@dataclass(frozen=True)
class Category:
    id: str
    path: str
    description: str


@dataclass(frozen=True)
class Snapshot:
    sha256: str
    size: int
    mtime_ns: int
    device: int
    inode: int


@dataclass(frozen=True)
class Document:
    path: Path
    text: str
    snapshot: Snapshot
    page_count: int = 0
    media_type: str = "text"
    metadata: tuple[tuple[str, str], ...] = ()
    date_hint: str | None = None
    date_source: str = ""


@dataclass(frozen=True)
class Suggestion:
    title: str
    category_id: str
    date: str | None
    reason: str
    evidence: tuple[str, ...]
    needs_review: bool
    date_source: str = ""


@dataclass
class Proposal:
    document: Document
    suggestion: Suggestion
    filename: str
    category_id: str
    approved: bool = False
    excluded: bool = False
    category_path: str | None = None  # Explicit user override; never supplied by the LLM.

    def edit(self, filename: str, category_id: str, category_path: str | None = None) -> None:
        if (self.filename, self.category_id, self.category_path) != (
            filename,
            category_id,
            category_path,
        ):
            self.filename = filename
            self.category_id = category_id
            self.category_path = category_path
            self.approved = False


@dataclass(frozen=True)
class PlanItem:
    source: Path
    destination: Path
    snapshot: Snapshot
    mode: FileMode | str = FileMode.MOVE  # Preserve legacy plans; the UI defaults to copy.


@dataclass(frozen=True)
class BatchResult:
    completed: tuple[int, ...]
    error: str | None = None
