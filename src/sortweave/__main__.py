import argparse
import sys
from pathlib import Path

from .demo import create_demo
from .feedback import error_message
from .native import supported_platform
from .startup import show_startup_error
from .storage import configure


def main(*, gui_errors: bool = False, application_directory: Path | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="SortWeave — organize documents with local Ollama and explicit review."
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--folder",
        type=Path,
        help="Open an existing folder without starting analysis automatically.",
    )
    group.add_argument(
        "--demo", type=Path, help="Create a new synthetic demo and open it in the interface."
    )
    group.add_argument(
        "--make-demo",
        type=Path,
        help="Create a new synthetic demo without opening the interface.",
    )
    parser.add_argument("--categories", type=Path, help="Category configuration JSON file.")
    parser.add_argument(
        "--app-directory",
        type=Path,
        help="Main application directory and local application-data location.",
    )
    parser.add_argument(
        "--port",
        type=int,
        help="Advanced: connect to an existing server on this local port without managing its lifecycle.",
    )
    args = parser.parse_args()
    try:
        if args.app_directory or application_directory:
            configure(args.app_directory or application_directory)
        if args.make_demo:
            print(create_demo(args.make_demo))
            return
        supported_platform()
        folder = create_demo(args.demo) if args.demo else args.folder
        import tkinter as tk

        from .ui import App

        window = tk.Tk()
        app = None
        try:
            app = App(window, folder=folder, categories_path=args.categories, port=args.port)
            window.mainloop()
        finally:
            if app is not None:
                app.shutdown()
            try:
                window.destroy()
            except tk.TclError:
                pass
    except Exception as exc:
        message = error_message(exc, context="startup")
        if gui_errors:
            show_startup_error(message)
        else:
            print(f"SortWeave: {message}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
