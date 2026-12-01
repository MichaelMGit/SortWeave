"""Bounded local diagnostics without exception messages, locals or document data."""

import json
import os
import re
import traceback
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import preferences
from .models import SortWeaveError
from .paths import reject_reparse
from .storage import state_directory

MAX_LOG_BYTES = 256 * 1024


def log_path() -> Path:
    return preferences.default_path().parent / "diagnostics.log"


def record_error(context: str, error: BaseException) -> str:
    reference = "SW-" + uuid.uuid4().hex[:10].upper()
    record = {
        "at": datetime.now(timezone.utc).isoformat(),
        "reference": reference,
        "context": re.sub(r"[^a-zA-Z0-9_-]", "_", context)[:60],
        "type": type(error).__name__,
        "errno": getattr(error, "errno", None),
        "winerror": getattr(error, "winerror", None),
        # Never format the traceback: it could include paths, source or exception text.
        "frames": [
            {"module": Path(frame.filename).name, "function": frame.name, "line": frame.lineno}
            for frame in traceback.extract_tb(error.__traceback__, limit=16)
        ],
    }
    try:
        path = log_path()
        with state_directory(path.parent):
            if os.path.lexists(path) and reject_reparse(path).st_nlink != 1:
                return reference
            if path.exists() and path.stat().st_size >= MAX_LOG_BYTES:
                os.replace(path, path.with_suffix(".log.1"))
            with path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record, ensure_ascii=True) + "\n")
    except (OSError, TypeError, ValueError, SortWeaveError):
        pass  # Diagnostics must never hide the original failure or block recovery.
    return reference
