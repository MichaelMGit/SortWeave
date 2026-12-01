import os
import subprocess
import sys
import threading

import pytest

from sortweave import runtime
from sortweave.models import SortWeaveError


@pytest.fixture
def fake_runtime(monkeypatch, tmp_path):
    processes, jobs, requests = [], [], []
    executable = tmp_path / "ollama.exe"
    executable.touch()
    monkeypatch.setattr(runtime, "find_ollama", lambda: executable)
    monkeypatch.setattr(runtime, "free_loopback_port", lambda: 51234)

    class Process:
        def __init__(self, args, **kwargs):
            self.args, self.kwargs = args, kwargs
            self.pid = 100 + len(processes)
            self.returncode = None
            self.terminated = False
            processes.append(self)

        def poll(self):
            return self.returncode

        def terminate(self):
            self.terminated = True
            self.returncode = 1

        kill = terminate

        def wait(self, timeout):
            assert self.returncode is not None
            return self.returncode

    class Job:
        def __init__(self):
            self.process = None
            self.closed = False
            jobs.append(self)

        def attach(self, pid):
            self.process = next(p for p in processes if p.pid == pid)

        def close(self):
            self.closed = True
            if self.process:
                self.process.returncode = 1

    class Client:
        def __init__(self, port, timeout):
            assert port == 51234 and timeout <= 0.5

        def _request(self, endpoint):
            requests.append(endpoint)
            return {"cloud": {"disabled": True}}

    monkeypatch.setattr(runtime.subprocess, "Popen", Process)
    monkeypatch.setattr(runtime, "WindowsJob", Job)
    monkeypatch.setattr(runtime, "Ollama", Client)
    manager = runtime.LocalRuntime()
    yield manager, processes, jobs, requests
    manager.close()


def test_private_hidden_server_overrides_only_child_environment(fake_runtime, monkeypatch):
    manager, processes, jobs, requests = fake_runtime
    monkeypatch.setenv("OLLAMA_HOST", "some-other-server:11434")
    monkeypatch.setenv("OLLAMA_NO_CLOUD", "0")
    monkeypatch.setenv("OLLAMA_MODELS", "D:/my-models")
    before = dict(os.environ)
    port = manager.ensure_running(threading.Event())
    assert port == 51234 and len(processes) == 1
    process = processes[0]
    assert process.args[1:] == ["serve"]
    assert process.kwargs["creationflags"] == subprocess.CREATE_NO_WINDOW
    assert process.kwargs["stdin"] == subprocess.DEVNULL
    assert process.kwargs["stdout"] == subprocess.DEVNULL
    assert process.kwargs["stderr"] == subprocess.DEVNULL
    env = process.kwargs["env"]
    assert env["OLLAMA_HOST"] == "127.0.0.1:51234"
    assert env["OLLAMA_NO_CLOUD"] == "1" and env["OLLAMA_NOPRUNE"] == "1"
    assert env["OLLAMA_MODELS"] == "D:/my-models"
    assert dict(os.environ) == before
    assert requests == ["/api/status"]
    assert jobs[0].process is process


def test_repeated_refresh_reuses_own_process_and_close_is_idempotent(fake_runtime):
    manager, processes, jobs, _ = fake_runtime
    stop = threading.Event()
    assert manager.ensure_running(stop) == manager.ensure_running(stop)
    assert len(processes) == 1
    manager.close()
    manager.close()
    assert jobs[0].closed and processes[0].poll() is not None
    with pytest.raises(SortWeaveError, match="interrupted"):
        manager.ensure_running(stop)


def test_exited_server_is_restarted_on_refresh(fake_runtime):
    manager, processes, jobs, _ = fake_runtime
    manager.ensure_running(threading.Event())
    processes[0].returncode = 1
    manager.ensure_running(threading.Event())
    assert len(processes) == 2 and jobs[0].closed and not jobs[1].closed


def test_missing_ollama_does_not_spawn_process(fake_runtime, monkeypatch):
    manager, processes, jobs, _ = fake_runtime

    def missing():
        raise SortWeaveError("Ollama non trovato")

    monkeypatch.setattr(runtime, "find_ollama", missing)
    with pytest.raises(SortWeaveError, match="non trovato"):
        manager.ensure_running(threading.Event())
    assert not processes and not jobs


def test_timeout_kills_owned_server(fake_runtime, monkeypatch):
    manager, processes, jobs, _ = fake_runtime
    manager.startup_timeout = 0.01

    def unavailable(*args):
        raise SortWeaveError("not ready")

    monkeypatch.setattr(runtime.Ollama, "_request", unavailable)
    with pytest.raises(SortWeaveError, match="timed out"):
        manager.ensure_running(threading.Event())
    assert processes[0].poll() is not None and jobs[0].closed
    assert manager.process is None and manager.port is None


def test_cancellation_during_startup_cleans_up(fake_runtime, monkeypatch):
    manager, processes, jobs, _ = fake_runtime
    stop = threading.Event()

    def cancel(*args):
        stop.set()
        raise SortWeaveError("not ready")

    monkeypatch.setattr(runtime.Ollama, "_request", cancel)
    with pytest.raises(SortWeaveError, match="interrupted"):
        manager.ensure_running(stop)
    assert jobs[0].closed and processes[0].poll() is not None


@pytest.mark.parametrize(
    "status", [{}, {"cloud": {"disabled": False}}, {"cloud": {"disabled": "true"}}]
)
def test_unverified_privacy_status_stops_owned_server(fake_runtime, monkeypatch, status):
    manager, processes, jobs, _ = fake_runtime
    monkeypatch.setattr(runtime.Ollama, "_request", lambda *args: status)
    with pytest.raises(SortWeaveError, match="local-only mode"):
        manager.ensure_running(threading.Event())
    assert jobs[0].closed and processes[0].poll() is not None


def test_job_assignment_failure_never_leaves_server_running(fake_runtime, monkeypatch):
    manager, processes, jobs, _ = fake_runtime

    def fail(*args):
        raise PermissionError("cannot assign job")

    monkeypatch.setattr(runtime.WindowsJob, "attach", fail)
    with pytest.raises(SortWeaveError, match="permissions"):
        manager.ensure_running(threading.Event())
    assert jobs[0].closed and processes[0].terminated


def test_start_failure_closes_empty_job(fake_runtime, monkeypatch):
    manager, processes, jobs, _ = fake_runtime

    def fail(*args, **kwargs):
        raise OSError("cannot start")

    monkeypatch.setattr(runtime.subprocess, "Popen", fail)
    with pytest.raises(SortWeaveError, match="Could not start"):
        manager.ensure_running(threading.Event())
    assert not processes and jobs[0].closed


def test_find_ollama_falls_back_to_standard_windows_install(monkeypatch, tmp_path):
    executable = tmp_path / "Programs" / "Ollama" / "ollama.exe"
    executable.parent.mkdir(parents=True)
    executable.touch()
    monkeypatch.setattr(runtime.shutil, "which", lambda name: None)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert runtime.find_ollama() == executable.resolve()


def test_real_windows_job_stops_its_process_tree():
    # No model required: a parent spawns a child after it is assigned to the job.
    import ctypes
    from ctypes import wintypes

    code = "import subprocess,sys,time; input(); p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(30)']); print(p.pid,flush=True); time.sleep(30)"
    process = subprocess.Popen(
        [sys.executable, "-c", code],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    job = runtime.WindowsJob()
    child_handle = None
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    try:
        job.attach(process.pid)
        process.stdin.write("ready\n")
        process.stdin.flush()
        child_pid = int(process.stdout.readline())
        child_handle = kernel.OpenProcess(0x100000, False, child_pid)  # SYNCHRONIZE
        assert child_handle
        job.close()
        assert process.wait(timeout=5) is not None
        assert kernel.WaitForSingleObject(child_handle, 5000) == 0
    finally:
        job.close()
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=5)
        if child_handle:
            kernel.CloseHandle(child_handle)
        process.stdin.close()
        process.stdout.close()
