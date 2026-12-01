import base64
import os
import tkinter as tk
from importlib.resources import as_file, files


def logo(master):
    return tk.PhotoImage(
        master=master,
        data=base64.b64encode(files("sortweave").joinpath("assets/logo.png").read_bytes()),
    )


def apply_icon(window):
    try:
        window._sortweave_icon = tk.PhotoImage(
            master=window,
            data=base64.b64encode(files("sortweave").joinpath("assets/icon.png").read_bytes()),
        )
        window.iconphoto(True, window._sortweave_icon)
        if os.name == "nt":
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SortWeave.Desktop")
            with as_file(files("sortweave").joinpath("assets/icon.ico")) as icon:
                window.iconbitmap(str(icon))
    except (OSError, tk.TclError):
        pass  # An icon must never prevent the app from opening.
