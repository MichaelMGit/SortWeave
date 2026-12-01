"""Portable application data: never use a document folder or the working directory."""

import hashlib
import os
import sys
from contextlib import ExitStack, contextmanager
from pathlib import Path

from .models import SortWeaveError
from .native import pin_directory
from .paths import reject_reparse

_application_directory: Path | None = None


def configure(directory: Path) -> None:
    global _application_directory
    _application_directory = Path(directory).absolute()
    application_directory()  # Fail before starting the GUI if the location is invalid.


def application_directory() -> Path:
    directory = _application_directory
    if directory is None and os.environ.get("SORTWEAVE_HOME"):
        directory = Path(os.environ["SORTWEAVE_HOME"]).absolute()
    if directory is None:
        for candidate in (Path(__file__).resolve().parents[2], Path(sys.prefix).parent):
            if (candidate / "SortWeave.pyw").is_file():
                directory = candidate
                break
    if directory is None:
        raise SortWeaveError(
            "Could not locate the SortWeave directory. Launch SortWeave.pyw from the project folder or provide the application directory with --app-directory."
        )
    if not directory.is_dir():
        raise SortWeaveError("The SortWeave directory does not exist or cannot be accessed.")
    for ancestor in reversed((directory, *directory.parents)):
        if sys.platform == "darwin" and str(ancestor) in {"/var", "/tmp", "/etc"}:
            continue
        reject_reparse(ancestor)
    return directory.resolve()


def data_directory() -> Path:
    return application_directory() / ".sortweave"


def workspace_key(root: Path) -> str:
    canonical = os.path.normcase(str(root.resolve()))
    return hashlib.sha256(os.fsencode(canonical)).hexdigest()


def workspace_directory(root: Path) -> Path:
    return data_directory() / "workspaces" / workspace_key(root)


def validate_selection(root: Path) -> None:
    data = data_directory()
    selected = root.resolve()
    if selected == data or selected in data.parents or data in selected.parents:
        raise SortWeaveError(
            "This folder contains SortWeave application data or is located inside it. Select a document folder separate from the main application directory."
        )


@contextmanager
def state_directory(directory: Path):
    """Create and pin only descendants of the application directory."""
    base = application_directory()
    try:
        parts = directory.relative_to(base).parts
    except ValueError as exc:
        raise SortWeaveError("Invalid SortWeave application-data path.") from exc
    with ExitStack() as stack:
        try:
            for ancestor in reversed((base, *base.parents)):
                stack.enter_context(pin_directory(ancestor))
            current = base
            for part in parts:
                current /= part
                current.mkdir(exist_ok=True)
                stack.enter_context(pin_directory(current))
        except OSError as exc:
            raise SortWeaveError(
                "SortWeave application data cannot be accessed in the application directory. Check available space and permissions. Preserve the operation history. The document folder will not be used as a fallback."
            ) from exc
        yield directory
