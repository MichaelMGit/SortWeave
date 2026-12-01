"""Double-click launcher: use this checkout's venv without opening a terminal."""

import os
import subprocess
import sys
from pathlib import Path


def launch():
    root = Path(__file__).resolve().parent
    environment = root / ".venv"
    python = environment / ("Scripts/pythonw.exe" if os.name == "nt" else "bin/python")
    if python.is_file() and Path(sys.prefix).resolve() != environment.resolve():
        subprocess.Popen(
            [str(python), str(Path(__file__).resolve()), *sys.argv[1:]],
            cwd=root,
            **(
                {"creationflags": subprocess.CREATE_NO_WINDOW}
                if os.name == "nt"
                else {"start_new_session": True}
            ),
        )
        return
    try:
        from sortweave.__main__ import main
    except ImportError:
        raise RuntimeError(
            "The SortWeave environment is not ready. Complete the initial setup described in the README, then reopen SortWeave.pyw."
        ) from None
    main(gui_errors=True, application_directory=root)


if __name__ == "__main__":
    try:
        launch()
    except Exception as exc:
        try:
            from sortweave.feedback import error_message
            from sortweave.startup import show_startup_error
        except ImportError:
            message = "The SortWeave environment is not ready. Follow the README setup instructions with Python 3.13+ and Tcl/Tk, then reopen SortWeave."
            if os.name == "nt":
                import ctypes

                ctypes.windll.user32.MessageBoxW(None, message, "SortWeave startup", 0x10)
            else:
                print(message, file=sys.stderr)
        else:
            show_startup_error(error_message(exc, context="startup"))
