"""Windows naming and containment rules, also enforced for manual edits."""

import json
import os
import re
import stat
import sys
import unicodedata
from importlib.resources import files
from pathlib import Path

from .formats import EXTENSIONS
from .formats import IMAGE_EXTENSIONS as IMAGE_EXTENSIONS
from .formats import TEXT_EXTENSIONS as TEXT_EXTENSIONS
from .models import Category, FileMode, PlanItem, Proposal, SortWeaveError

OUTPUT = "Organized"
LEGACY_OUTPUTS = frozenset({"Organizzati"})
MAX_CATEGORIES = 64
_RESERVED = re.compile(r"^(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])$", re.I)


def component(value: str, *, max_units: int = 120) -> str:
    if not isinstance(value, str) or not value:
        raise SortWeaveError(f"Empty or overly long name (maximum {max_units} UTF-16 units).")
    try:
        units = len(value.encode("utf-16-le"))
    except UnicodeError as exc:
        raise SortWeaveError(
            "Invalid name: unsupported Unicode characters. Enter the name again."
        ) from exc
    if units > max_units * 2:
        raise SortWeaveError(f"Name too long (maximum {max_units} UTF-16 units). Shorten the name.")
    if value != value.strip() or value.endswith(".") or value in {".", ".."}:
        raise SortWeaveError(
            "The name contains surrounding spaces, trailing periods or invalid path segments."
        )
    if any(c in '<>:"/\\|?*' or unicodedata.category(c).startswith("C") for c in value):
        raise SortWeaveError("The name contains unsupported characters.")
    if _RESERVED.fullmatch(value.split(".")[0]):
        raise SortWeaveError("This name is reserved by Windows.")
    return value


def relative_parts(value: str) -> tuple[str, ...]:
    if not isinstance(value, str) or "\\" in value:
        raise SortWeaveError("Categories must use relative paths separated by '/'.")
    parts = tuple(value.split("/"))
    if len(parts) > 4:
        raise SortWeaveError("Category paths may have at most four levels.")
    for part in parts:
        component(part)
    return parts


def load_categories(path: Path | None = None) -> dict[str, Category]:
    try:
        raw = (
            path.read_text(encoding="utf-8")
            if path
            else files("sortweave").joinpath("categories.json").read_text(encoding="utf-8")
        )
        data = json.loads(raw)
        if not isinstance(data, list) or not 1 <= len(data) <= MAX_CATEGORIES:
            raise ValueError()
        result = {}
        seen = set()
        for item in data:
            if set(item) != {"id", "path", "description"}:
                raise ValueError()
            key, rel, desc = item["id"], item["path"], item["description"]
            if not isinstance(key, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", key):
                raise ValueError()
            relative_parts(rel)
            if not isinstance(desc, str) or not 1 <= len(desc) <= 500:
                raise ValueError()
            normalized = rel.casefold()
            if key in result or normalized in seen:
                raise ValueError()
            seen.add(normalized)
            result[key] = Category(key, rel, desc)
        return result
    except (OSError, ValueError, TypeError, KeyError, UnicodeError) as exc:
        raise SortWeaveError("The category configuration is invalid or cannot be read.") from exc


def reject_reparse(path: Path) -> os.stat_result:
    s = path.lstat()
    if stat.S_ISLNK(s.st_mode) or getattr(s, "st_file_attributes", 0) & 0x400:
        raise SortWeaveError("Symbolic links and reparse points are not supported.")
    return s


def validate_root(root: Path) -> Path:
    root = Path(os.path.abspath(root))
    if os.name == "nt" and (not re.fullmatch(r"[A-Za-z]:\\", root.anchor) or len(root.parts) < 2):
        raise SortWeaveError("Select a local folder rather than a whole drive or a network path.")
    if sys.platform == "darwin" and root == Path(root.anchor):
        raise SortWeaveError("Select a folder rather than the drive root.")
    if not root.is_dir():
        raise SortWeaveError("The folder does not exist or cannot be accessed.")
    for p in reversed((root, *root.parents)):
        if sys.platform == "darwin" and str(p) in {"/var", "/tmp", "/etc"}:
            continue  # macOS system aliases; user-created symlinks remain rejected.
        reject_reparse(p)
    from .storage import validate_selection

    validate_selection(root)
    return root.resolve() if sys.platform == "darwin" else root


def validate_destination(root: Path, path: Path, *, allow_existing: bool = False) -> None:
    try:
        rel = path.relative_to(root)
    except ValueError as exc:
        raise SortWeaveError("The destination is outside the selected folder.") from exc
    if len(rel.parts) < 3 or rel.parts[0] != OUTPUT:
        raise SortWeaveError("The destination must be under Organized and a category folder.")
    for part in rel.parts:
        component(part)
    if len(str(path).encode("utf-16-le")) > 480:
        raise SortWeaveError("Path too long (maximum 240 UTF-16 units).")
    current = root
    for part in rel.parts:
        # Also detect collisions on case-sensitive directories on Windows.
        if current.exists():
            for existing in current.iterdir():
                if (
                    existing.name.casefold() == part.casefold()
                    and existing.name != part
                    and not (allow_existing and current / part == path)
                ):
                    raise SortWeaveError("Conflicting names differ only in letter case.")
        current /= part
        if os.path.lexists(current):
            info = reject_reparse(current)
            if current != path and not stat.S_ISDIR(info.st_mode):
                raise SortWeaveError("Part of the destination path is a file rather than a folder.")
    if not allow_existing and os.path.lexists(path):
        raise SortWeaveError(
            "The destination is already occupied. Edit the name or exclude the proposal."
        )


def proposal_destination(
    root: Path, p: Proposal, categories: dict[str, Category], *, allow_existing=False
) -> Path:
    if p.document.path.parent != root or p.document.path.suffix.lower() not in EXTENSIONS:
        raise SortWeaveError(
            "Invalid source: only direct children of the selected folder are allowed."
        )
    component(p.filename)
    if Path(p.filename).suffix != p.document.path.suffix:
        raise SortWeaveError("The original file extension must be preserved.")
    if p.category_id not in categories:
        raise SortWeaveError("Category unavailable. Review the proposal.")
    category = p.category_path if p.category_path is not None else categories[p.category_id].path
    destination = root / OUTPUT / Path(*relative_parts(category)) / p.filename
    validate_destination(root, destination, allow_existing=allow_existing)
    return destination


def available_filename(
    root: Path, p: Proposal, categories: dict[str, Category], others: list[Proposal]
) -> str:
    """Resolve occupied/preview names before approval, never during file mutation."""
    destination = proposal_destination(root, p, categories, allow_existing=True)
    occupied = (
        {entry.name.casefold() for entry in destination.parent.iterdir()}
        if destination.parent.exists()
        else set()
    )
    for other in others:
        if other is p or other.excluded:
            continue
        try:
            other_path = proposal_destination(root, other, categories, allow_existing=True)
        except (SortWeaveError, OSError):
            continue
        if str(other_path.parent).casefold() == str(destination.parent).casefold():
            occupied.add(other.filename.casefold())
    if p.filename.casefold() not in occupied:
        return p.filename
    extension = p.document.path.suffix
    stem = p.filename[: -len(extension)]
    for number in range(1, 10001):
        ending = f"_{number}{extension}"
        shortened = stem
        while shortened and (
            len((shortened + ending).encode("utf-16-le")) > 240
            or len(str(destination.with_name(shortened + ending)).encode("utf-16-le")) > 480
        ):
            shortened = shortened[:-1]
        candidate = shortened + ending
        if shortened and candidate.casefold() not in occupied:
            component(candidate)
            validate_destination(root, destination.with_name(candidate))
            return candidate
    raise SortWeaveError("Too many names are already occupied. Choose another name.")


def build_plan(
    root: Path,
    proposals: list[Proposal],
    categories: dict[str, Category],
    *,
    mode: str = FileMode.MOVE,
) -> tuple[PlanItem, ...]:
    root = validate_root(root)
    if not isinstance(mode, str) or mode not in {FileMode.COPY, FileMode.MOVE}:
        raise SortWeaveError("Invalid mode. Select Copy or Move.")
    items, sources, targets = [], set(), set()
    for p in proposals:
        if not p.approved or p.excluded:
            continue
        source = p.document.path
        dest = proposal_destination(root, p, categories)
        src_key, dst_key = str(source).casefold(), str(dest).casefold()
        if src_key in sources or dst_key in targets:
            raise SortWeaveError("Two proposals use the same source or destination.")
        sources.add(src_key)
        targets.add(dst_key)
        items.append(PlanItem(source, dest, p.document.snapshot, mode))
    return tuple(items)
