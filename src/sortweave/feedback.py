"""Actionable user messages; raw unexpected exception text is never displayed."""

import errno
import sqlite3

from .diagnostics import record_error
from .models import SortWeaveError


def error_message(error: Exception, *, context: str = "operation") -> str:
    if isinstance(error, SortWeaveError):
        return str(error)
    if isinstance(error, ImportError):
        return "Incomplete SortWeave installation. Follow the README setup instructions with Python 3.13+ and Tcl/Tk, then reopen the application."
    if isinstance(error, FileExistsError):
        return "The destination is already occupied. No existing file was overwritten. Edit or approve the revised name and retry."
    if isinstance(error, FileNotFoundError):
        return "The file or folder is no longer available. Reconnect the drive or select the folder again, then repeat analysis."
    if isinstance(error, PermissionError):
        return "Access denied or file in use. Close programs using the file and check folder permissions, then retry. Check History before repeating changes."
    if isinstance(error, OSError) and (
        error.errno == errno.ENOSPC or getattr(error, "winerror", None) == 112
    ):
        return "Insufficient disk space. Free some space and check History. Preserve any partial copies. Originals are not deleted to complete a copy."
    reference = record_error(context, error)
    if context == "startup":
        return f"SortWeave could not start. Check the Python installation, Tcl/Tk and the dependencies listed in the README, then reopen the application. Diagnostic reference: {reference}."
    if isinstance(error, sqlite3.Error):
        return f"The operation journal is unavailable. Check space and permissions in the application directory, then reopen History before retrying. Do not delete the .sortweave folder in the SortWeave directory. Reference: {reference}."
    return f"Operation interrupted by an unexpected error. Check History before retrying and consult Help and diagnostics. Reference: {reference}."
