"""Visible bootstrap failures, including a Python installation without working Tk."""

import os
import sys


def show_startup_error(message: str) -> None:
    try:
        from tkinter import messagebox

        messagebox.showerror("SortWeave startup failed", message)
    except Exception:
        if os.name == "nt":
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, message, "SortWeave startup failed", 0x10)
        else:
            print("SortWeave: " + message, file=sys.stderr)
