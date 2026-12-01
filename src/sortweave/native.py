"""Native no-overwrite adapters: Windows handles and experimental Darwin rename.

Windows denies write/delete sharing. macOS uses advisory locks and checks before
and after RENAME_EXCL; uncertain results remain journaled for manual recovery.
"""

import ctypes
import hashlib
import os
import stat
import sys
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path

from .models import Snapshot, SortWeaveError, UncertainMove
from .paths import reject_reparse

if os.name == "nt":
    import msvcrt

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    kernel.CreateMutexW.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.ReleaseMutex.argtypes = [wintypes.HANDLE]
    kernel.ReleaseMutex.restype = wintypes.BOOL
    kernel.SetFileInformationByHandle.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    kernel.SetFileInformationByHandle.restype = wintypes.BOOL

    class RenameInfo(ctypes.Structure):
        _fields_ = [
            ("replace", wintypes.BOOLEAN),
            ("root", wintypes.HANDLE),
            ("length", wintypes.DWORD),
            ("name", wintypes.WCHAR * 1),
        ]


def windows_only() -> None:
    if os.name != "nt":
        raise SortWeaveError("This adapter performs file operations only on Windows.")


def supported_platform() -> None:
    if os.name != "nt" and sys.platform != "darwin":
        raise SortWeaveError("SortWeave supports Windows and experimental macOS operation.")


@contextmanager
def workspace_mutex(root: Path, key: str):
    """Coordinate different app installations without writing into the input folder."""
    message = "Another SortWeave operation is already in progress for this folder."
    if sys.platform == "darwin":
        import fcntl

        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise SortWeaveError(message) from exc
            yield
        finally:
            os.close(fd)
        return
    handle = kernel.CreateMutexW(None, False, "Local\\SortWeave.Workspace." + key)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    acquired = False
    try:
        status = kernel.WaitForSingleObject(handle, 0)
        acquired = status in {0, 0x80}  # WAIT_OBJECT_0 / WAIT_ABANDONED
        if not acquired:
            if status == 0x102:  # WAIT_TIMEOUT
                raise SortWeaveError(message)
            raise ctypes.WinError(ctypes.get_last_error())
        yield
    finally:
        if acquired:
            kernel.ReleaseMutex(handle)
        kernel.CloseHandle(handle)


def _open(path: Path, access: int, share: int, flags: int, *, creation: int = 3) -> int:
    windows_only()
    handle = kernel.CreateFileW(str(path), access, share, None, creation, flags, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    return handle


@contextmanager
def pin_directory(path: Path):
    """Deny deletion/replacement of an existing ordinary directory."""
    info = reject_reparse(path)
    if not stat.S_ISDIR(info.st_mode):
        raise SortWeaveError("The path is not a folder.")
    if sys.platform == "darwin":
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            reject_reparse(path)
            yield
        finally:
            os.close(fd)
        return
    handle = _open(path, 0x80, 3, 0x02000000 | 0x00200000)
    try:
        reject_reparse(path)
        yield
    finally:
        kernel.CloseHandle(handle)


class LockedFile:
    def __init__(self, stream):
        self.stream = stream

    def snapshot(self) -> Snapshot:
        self.stream.seek(0)
        before = os.fstat(self.stream.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
            raise SortWeaveError("Only regular files with a single hard link are supported.")
        digest = hashlib.file_digest(self.stream, "sha256").hexdigest()
        after = os.fstat(self.stream.fileno())
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise SortWeaveError("The file changed while it was being read.")
        self.stream.seek(0)
        self.last_snapshot = Snapshot(
            digest, after.st_size, after.st_mtime_ns, after.st_dev, after.st_ino
        )
        return self.last_snapshot

    def rename(self, destination: Path) -> None:
        encoded = str(destination).encode("utf-16-le")
        offset = RenameInfo.name.offset
        buf = ctypes.create_string_buffer(max(ctypes.sizeof(RenameInfo), offset + len(encoded) + 2))
        info = RenameInfo.from_buffer(buf)
        info.replace = False
        info.root = None
        info.length = len(encoded)
        ctypes.memmove(ctypes.addressof(buf) + offset, encoded, len(encoded))
        handle = msvcrt.get_osfhandle(self.stream.fileno())
        if not kernel.SetFileInformationByHandle(handle, 3, buf, len(buf)):
            raise ctypes.WinError(ctypes.get_last_error())

    def remove(self) -> None:
        """Explicit undo only: delete the checked handle, never reopen by pathname."""
        disposition = wintypes.BOOLEAN(True)
        handle = msvcrt.get_osfhandle(self.stream.fileno())
        if not kernel.SetFileInformationByHandle(
            handle, 4, ctypes.byref(disposition), ctypes.sizeof(disposition)
        ):
            raise ctypes.WinError(ctypes.get_last_error())


@contextmanager
def new_file(path: Path):
    """Create a private, exclusive destination; an existing entry always fails."""
    if sys.platform == "darwin":
        import fcntl

        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "r+b") as stream:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield MacLockedFile(stream, path)
        return
    handle = _open(path, 0xC0010000, 0, 0x80 | 0x00200000, creation=1)  # CREATE_NEW
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDWR | os.O_BINARY)
    except BaseException:
        kernel.CloseHandle(handle)
        raise
    with os.fdopen(fd, "r+b") as stream:
        yield LockedFile(stream)


@contextmanager
def locked_file(path: Path, *, movable: bool = False):
    reject_reparse(path)
    if sys.platform == "darwin":
        import fcntl

        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as stream:
            fcntl.flock(fd, (fcntl.LOCK_EX if movable else fcntl.LOCK_SH) | fcntl.LOCK_NB)
            yield MacLockedFile(stream, path)
        return
    handle = _open(path, 0x80000000 | (0x10000 if movable else 0), 1, 0x00200000)
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        kernel.CloseHandle(handle)
        raise
    with os.fdopen(fd, "rb") as stream:
        reject_reparse(path)
        yield LockedFile(stream)


class MacLockedFile(LockedFile):
    """Advisory lock plus Darwin's exclusive rename; no POSIX overwrite fallback."""

    def __init__(self, stream, path):
        super().__init__(stream)
        self.path = path

    def remove(self):
        expected = self.last_snapshot
        if self.snapshot() != expected:
            raise SortWeaveError("The copy changed before undo.")
        directory = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            actual = os.stat(self.path.name, dir_fd=directory, follow_symlinks=False)
            if (actual.st_dev, actual.st_ino) != (expected.device, expected.inode):
                raise SortWeaveError("The copy was replaced before undo.")
            os.unlink(self.path.name, dir_fd=directory)
        finally:
            os.close(directory)

    def rename(self, destination: Path):
        expected = self.last_snapshot
        if self.snapshot() != expected:
            raise SortWeaveError("The file changed while preparing the move.")
        libc = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
        rename = libc.renameatx_np
        rename.argtypes = [
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_uint,
        ]
        rename.restype = ctypes.c_int
        for ancestor in (*self.path.parents, *destination.parent.parents, destination.parent):
            reject_reparse(ancestor)
        source_dir = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            target_dir = os.open(destination.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        except BaseException:
            os.close(source_dir)
            raise
        try:
            source = os.stat(self.path.name, dir_fd=source_dir, follow_symlinks=False)
            if (source.st_dev, source.st_ino) != (expected.device, expected.inode):
                raise SortWeaveError("The file was replaced before the move.")
            if (
                rename(
                    source_dir,
                    os.fsencode(self.path.name),
                    target_dir,
                    os.fsencode(destination.name),
                    4,
                )
                != 0
            ):  # RENAME_EXCL
                code = ctypes.get_errno()
                raise OSError(code, os.strerror(code), str(destination))
            self.path = destination
            if self.snapshot() != expected:
                raise UncertainMove(
                    "The file changed during the move. Its outcome requires recovery in History."
                )
        finally:
            os.close(target_dir)
            os.close(source_dir)


if sys.platform == "darwin":
    LockedFile = MacLockedFile
