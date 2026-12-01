import sys
from types import SimpleNamespace

import pytest

from sortweave import __main__
from sortweave.models import SortWeaveError


@pytest.mark.skipif(sys.platform != "win32", reason="Native Windows bootstrap dialog")
def test_startup_error_falls_back_to_windows_dialog_if_tk_is_unavailable(monkeypatch):
    import ctypes

    from sortweave.startup import show_startup_error

    calls = []

    def no_tk(*args, **kwargs):
        raise RuntimeError("Tk unavailable")

    monkeypatch.setattr("tkinter.messagebox.showerror", no_tk)
    monkeypatch.setattr(ctypes.windll.user32, "MessageBoxW", lambda *args: calls.append(args))
    show_startup_error("Completa l'installazione di Python con Tcl/Tk.")
    assert len(calls) == 1 and "Tcl/Tk" in calls[0][1]


@pytest.mark.parametrize("gui", [False, True])
@pytest.mark.parametrize("unexpected", [False, True])
def test_startup_failure_is_visible_and_destroys_incomplete_window(
    monkeypatch, capsys, gui, unexpected
):
    closed = []
    messages = []
    monkeypatch.setattr(sys, "argv", ["sortweave"])
    monkeypatch.setattr("tkinter.Tk", lambda: SimpleNamespace(destroy=lambda: closed.append(True)))

    def fail(*args, **kwargs):
        if unexpected:
            raise RuntimeError("PRIVATE_DOCUMENT_CONTENT")
        raise SortWeaveError("Configurazione categorie non valida: correggi il file e riapri.")

    monkeypatch.setattr("sortweave.ui.App", fail)
    monkeypatch.setattr("tkinter.messagebox.showerror", lambda title, text: messages.append(text))
    with pytest.raises(SystemExit) as caught:
        __main__.main(gui_errors=gui)
    assert caught.value.code == 1 and closed == [True]
    shown = messages[0] if gui else capsys.readouterr().err
    assert shown and "PRIVATE_DOCUMENT_CONTENT" not in shown
    assert ("SW-" if unexpected else "Configurazione categorie") in shown
