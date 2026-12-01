import errno
import json
import sqlite3

import pytest

from sortweave import diagnostics
from sortweave.feedback import error_message
from sortweave.models import SortWeaveError


@pytest.mark.parametrize(
    "error,expected",
    [
        (FileExistsError("private"), "destination"),
        (FileNotFoundError("private"), "no longer available"),
        (PermissionError("private"), "Access denied"),
        (OSError(errno.ENOSPC, "private"), "Insufficient disk space"),
        (sqlite3.OperationalError("private"), "journal"),
        (RuntimeError("private"), "unexpected error"),
    ],
)
def test_user_errors_are_actionable_without_raw_exception_data(error, expected):
    message = error_message(error)
    assert expected in message and "private" not in message


def test_expected_domain_error_keeps_its_actionable_message():
    assert (
        error_message(SortWeaveError("Nome riservato: scegli un altro nome."))
        == "Nome riservato: scegli un altro nome."
    )


def test_diagnostics_excludes_exception_message_paths_locals_and_chained_secrets():
    secret = "SENSITIVE_DOCUMENT_BODY-and-personal-filename.pdf"
    try:
        raise ValueError(secret)
    except ValueError as error:
        reference = diagnostics.record_error("worker", error)
    text = diagnostics.log_path().read_text(encoding="utf-8")
    record = json.loads(text)
    assert secret not in text and "SENSITIVE" not in text
    assert record["reference"] == reference and record["type"] == "ValueError"
    assert record["frames"] and all(
        set(frame) == {"module", "function", "line"} for frame in record["frames"]
    )
    assert all(
        "/" not in frame["module"] and "\\" not in frame["module"] for frame in record["frames"]
    )


def test_diagnostic_log_is_bounded_and_write_failure_does_not_hide_error(monkeypatch):
    monkeypatch.setattr(diagnostics, "MAX_LOG_BYTES", 1)
    first = diagnostics.record_error("first", ValueError("secret"))
    second = diagnostics.record_error("second", ValueError("secret"))
    assert first != second and diagnostics.log_path().with_suffix(".log.1").exists()

    def fail():
        raise PermissionError("unwritable diagnostics")

    monkeypatch.setattr(diagnostics, "log_path", fail)
    assert diagnostics.record_error("third", ValueError("secret")).startswith("SW-")
