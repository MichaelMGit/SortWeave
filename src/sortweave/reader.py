import io
import stat
from pathlib import Path

from pypdf import PdfReader

from .extractors import markup_text, office_text
from .feedback import error_message
from .formats import IMAGE_EXTENSIONS, MARKUP_EXTENSIONS, OFFICE_EXTENSIONS
from .images import image_document
from .models import Document, SortWeaveError
from .native import locked_file
from .paths import EXTENSIONS, reject_reparse, validate_root

MAX_FILES = 100
MAX_BYTES = 10 * 1024 * 1024
MAX_PAGES = 50
MAX_CHARS = 24_000


def inventory_notice(root: Path) -> str:
    """Explain intentionally skipped entries without traversing subfolders."""
    unsupported, folders = 0, 0
    for path in root.iterdir():
        if path.suffix.lower() in EXTENSIONS or path.name == ".sortweave":
            continue
        try:
            directory = stat.S_ISDIR(path.lstat().st_mode)
        except OSError:
            directory = False
        if directory:
            folders += 1
        else:
            unsupported += 1
    notes = []
    if unsupported:
        notes.append(f"{unsupported} unsupported files skipped")
    if folders:
        notes.append(f"{folders} subfolders not scanned")
    return "; ".join(notes)


def inventory(root: Path) -> list[Path]:
    root = validate_root(root)
    paths = sorted(
        (p for p in root.iterdir() if p.suffix.lower() in EXTENSIONS),
        key=lambda p: p.name.casefold(),
    )
    if len(paths) > MAX_FILES:
        raise SortWeaveError("More than 100 documents. Select a smaller folder.")
    return paths


def read_document(path: Path) -> Document:
    try:
        info = reject_reparse(path)
        if path.suffix.lower() not in EXTENSIONS or not stat.S_ISREG(info.st_mode):
            raise SortWeaveError("Unsupported format or non-regular file path.")
        if info.st_size > MAX_BYTES:
            raise SortWeaveError("The file exceeds the 10 MB limit.")
        with locked_file(path) as locked:
            snap = locked.snapshot()
            if snap.size > MAX_BYTES:
                raise SortWeaveError("The file exceeds the 10 MB limit.")
            data = locked.stream.read(MAX_BYTES + 1)
            extension = path.suffix.lower()
            if extension in IMAGE_EXTENSIONS:
                return image_document(path, data, snap)
            page_count = 0
            metadata = ()
            if extension in OFFICE_EXTENSIONS:
                text, metadata = office_text(extension, data, MAX_CHARS)
            elif extension in MARKUP_EXTENSIONS:
                text, metadata = markup_text(extension, data, MAX_CHARS)
            elif extension == ".pdf":
                reader = PdfReader(io.BytesIO(data))
                if reader.is_encrypted:
                    raise SortWeaveError(
                        "Encrypted PDF: password-protected files are not supported in this version."
                    )
                if len(reader.pages) > MAX_PAGES:
                    raise SortWeaveError("The PDF exceeds the 50-page limit.")
                page_count = len(reader.pages)
                chunks = []
                count = 0
                for page in reader.pages:
                    chunk = page.extract_text() or ""
                    count += len(chunk) + 1
                    if count > MAX_CHARS:
                        raise SortWeaveError("Text exceeds the 24,000-character limit.")
                    chunks.append(chunk)
                text = "\n".join(chunks).strip()
            else:
                text = data.decode("utf-8-sig").strip()
            if len(text) > MAX_CHARS:
                raise SortWeaveError("Text exceeds the 24,000-character limit.")
            if not text or "\x00" in text:
                if extension in OFFICE_EXTENSIONS:
                    raise SortWeaveError(
                        "No readable body, cell or slide text was found. Embedded images and linked objects are not read."
                    )
                raise SortWeaveError("Text is absent or unusable. PDF files may require OCR.")
            return Document(path, text, snap, page_count, metadata=metadata)
    except SortWeaveError:
        raise
    except UnicodeError as exc:
        raise SortWeaveError("Unsupported encoding. Save the document as UTF-8.") from exc
    except OSError as exc:
        raise SortWeaveError(error_message(exc, context="read_document")) from exc
    except Exception as exc:
        raise SortWeaveError(
            "The document is unreadable, corrupt or in use by another program. Open it in a reader, close any programs using it and retry. PDFs without extractable text require external OCR."
        ) from exc
