"""Own a private, local-only Ollama process without changing the user's server."""

import ctypes
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

from .models import SortWeaveError
from .native import supported_platform, windows_only
from .ollama import Ollama


class WindowsJob:
    """Kill this job's server and model runners when its non-inheritable handle closes.

    Windows also closes the handle if SortWeave is terminated unexpectedly. No
    existing Ollama instance is assigned to this job or terminated by name.
    """

    def __init__(self):
        windows_only()

        class BasicLimits(ctypes.Structure):
            _fields_ = [
                ("process_time", ctypes.c_longlong),
                ("job_time", ctypes.c_longlong),
                ("flags", wintypes.DWORD),
                ("min_working_set", ctypes.c_size_t),
                ("max_working_set", ctypes.c_size_t),
                ("active_processes", wintypes.DWORD),
                ("affinity", ctypes.c_size_t),
                ("priority", wintypes.DWORD),
                ("scheduling", wintypes.DWORD),
            ]

        class IO(ctypes.Structure):
            _fields_ = [
                (name, ctypes.c_ulonglong)
                for name in (
                    "reads",
                    "writes",
                    "other",
                    "read_bytes",
                    "written_bytes",
                    "other_bytes",
                )
            ]

        class ExtendedLimits(ctypes.Structure):
            _fields_ = [
                ("basic", BasicLimits),
                ("io", IO),
                ("process_memory", ctypes.c_size_t),
                ("job_memory", ctypes.c_size_t),
                ("peak_process_memory", ctypes.c_size_t),
                ("peak_job_memory", ctypes.c_size_t),
            ]

        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        self.kernel.CreateJobObjectW.restype = wintypes.HANDLE
        self.kernel.SetInformationJobObject.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        self.kernel.SetInformationJobObject.restype = wintypes.BOOL
        self.kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self.kernel.OpenProcess.restype = wintypes.HANDLE
        self.kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        self.kernel.AssignProcessToJobObject.restype = wintypes.BOOL
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.kernel.CloseHandle.restype = wintypes.BOOL
        self.handle = self.kernel.CreateJobObjectW(None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = ExtendedLimits()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not self.kernel.SetInformationJobObject(
            self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)
        ):
            error = ctypes.WinError(ctypes.get_last_error())
            self.close()
            raise error

    def attach(self, pid: int) -> None:
        handle = self.kernel.OpenProcess(0x0101, False, pid)  # SET_QUOTA | TERMINATE
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if not self.kernel.AssignProcessToJobObject(self.handle, handle):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            self.kernel.CloseHandle(handle)

    def close(self) -> None:
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None


def find_ollama() -> Path:
    candidate = shutil.which("ollama")
    if candidate:
        return Path(candidate).resolve()
    if sys.platform == "darwin":
        for candidate in (
            Path("/Applications/Ollama.app/Contents/Resources/ollama"),
            Path("/opt/homebrew/bin/ollama"),
            Path("/usr/local/bin/ollama"),
        ):
            if candidate.is_file():
                return candidate.resolve()
    for variable, suffix in (
        ("LOCALAPPDATA", "Programs/Ollama/ollama.exe"),
        ("ProgramFiles", "Ollama/ollama.exe"),
    ):
        if os.environ.get(variable):
            candidate = Path(os.environ[variable]) / suffix
            if candidate.is_file():
                return candidate.resolve()
    raise SortWeaveError(
        "Ollama is not installed or could not be found. Install Ollama, then select Refresh models."
    )


def free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as reservation:
        reservation.bind(("127.0.0.1", 0))
        return reservation.getsockname()[1]


class LocalRuntime:
    def __init__(self, *, startup_timeout: float = 60):
        self.startup_timeout = startup_timeout
        self.process = None
        self.job = None
        self.port = None
        self.closed = False
        self.lock = threading.Lock()

    def ensure_running(self, stop: threading.Event, progress=lambda message: None) -> int:
        with self.lock:
            if self.closed or stop.is_set():
                raise SortWeaveError("Ollama startup interrupted.")
            if self.process is not None and self.process.poll() is None:
                return self.port
            self._cleanup()
            supported_platform()
            executable = find_ollama()
            progress("Starting local Ollama automatically…")
            try:
                self.port = free_loopback_port()
                env = os.environ.copy()
                env.update(
                    {
                        "OLLAMA_HOST": f"127.0.0.1:{self.port}",
                        "OLLAMA_NO_CLOUD": "1",
                        "OLLAMA_NOPRUNE": "1",
                        "OLLAMA_NOHISTORY": "true",
                        "OLLAMA_DEBUG_LOG_REQUESTS": "false",
                    }
                )
                self.job = WindowsJob() if os.name == "nt" else MacProcessGroup()
                platform_options = (
                    {"creationflags": subprocess.CREATE_NO_WINDOW}
                    if os.name == "nt"
                    else {"start_new_session": True}
                )
                self.process = subprocess.Popen(
                    [str(executable), "serve"],
                    cwd=executable.parent,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    close_fds=True,
                    **platform_options,
                )
                self.job.attach(self.process.pid)
                client = Ollama(self.port, timeout=0.5)
                deadline = time.monotonic() + self.startup_timeout
                while time.monotonic() < deadline:
                    if stop.is_set():
                        raise SortWeaveError("Ollama startup interrupted.")
                    if self.process.poll() is not None:
                        raise SortWeaveError(
                            "Ollama failed to start. Select Refresh models to retry. Update Ollama if the problem persists."
                        )
                    try:
                        status = client._request("/api/status")
                    except SortWeaveError:
                        pass  # Startup can include GPU discovery before the API responds.
                    else:
                        if (
                            not isinstance(status.get("cloud"), dict)
                            or status["cloud"].get("disabled") is not True
                        ):
                            raise SortWeaveError(
                                "The dedicated server did not confirm local-only mode. Analysis is blocked. Update Ollama and retry."
                            )
                        if self.process.poll() is not None:
                            raise SortWeaveError(
                                "The dedicated server stopped during startup. Select Refresh models to retry."
                            )
                        progress("Local Ollama is ready. Loading installed models…")
                        return self.port
                    stop.wait(min(0.2, max(0, deadline - time.monotonic())))
                raise SortWeaveError(
                    "Ollama startup timed out. Select Refresh models to retry. No document was sent."
                )
            except BaseException as exc:
                self._cleanup()
                if isinstance(exc, OSError):
                    raise SortWeaveError(
                        "Could not start the dedicated Ollama server. Check installation and permissions, then select Refresh models."
                    ) from exc
                raise

    def _cleanup(self):
        if self.job is not None:
            self.job.close()
            self.job = None
        if self.process is not None:
            if self.process.poll() is None:
                # Also handles a process whose job assignment failed at startup.
                self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)
            self.process = None
        self.port = None

    def close(self):
        with self.lock:
            self.closed = True
            self._cleanup()


class MacProcessGroup:
    """Own only the new server's private session; never terminate processes by name."""

    def __init__(self):
        self.pid = None

    def attach(self, pid):
        if os.getpgid(pid) != pid or os.getsid(pid) != pid:
            raise OSError("The server does not belong to a dedicated session.")
        self.pid = pid

    def close(self):
        if self.pid is not None:
            try:
                os.killpg(self.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            self.pid = None
