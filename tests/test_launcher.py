import runpy
import subprocess
from pathlib import Path
from types import SimpleNamespace


def test_double_click_launcher_selects_checkout_venv_without_shell(tmp_path, monkeypatch):
    source = Path(__file__).parents[1] / "SortWeave.pyw"
    launcher = tmp_path / "project with spaces" / "SortWeave.pyw"
    launcher.parent.mkdir()
    launcher.write_bytes(source.read_bytes())
    pythonw = launcher.parent / ".venv" / "Scripts" / "pythonw.exe"
    pythonw.parent.mkdir(parents=True)
    pythonw.touch()
    launch = runpy.run_path(str(launcher))["launch"]
    launch.__globals__["sys"] = SimpleNamespace(
        prefix=str(tmp_path / "other-python"), argv=[str(launcher), "--folder", "C:/my documents"]
    )
    calls = []
    monkeypatch.setattr(subprocess, "Popen", lambda *args, **kwargs: calls.append((args, kwargs)))
    launch()
    args, kwargs = calls[0]
    assert args[0] == [str(pythonw), str(launcher), "--folder", "C:/my documents"]
    assert kwargs["cwd"] == launcher.parent
    assert kwargs["creationflags"] == subprocess.CREATE_NO_WINDOW
    assert "shell" not in kwargs


def test_launcher_in_venv_runs_app_in_same_process(monkeypatch):
    from sortweave import __main__

    launch = runpy.run_path(str(Path(__file__).parents[1] / "SortWeave.pyw"))["launch"]
    root = Path(launch.__globals__["__file__"]).parent
    launch.__globals__["sys"] = SimpleNamespace(prefix=str(root / ".venv"), argv=["SortWeave.pyw"])
    called = []
    monkeypatch.setattr(__main__, "main", lambda **kwargs: called.append(kwargs.get("gui_errors")))
    launch()
    assert called == [True]
