"""Opt-in real Tk + automatic Ollama lifecycle check on a new synthetic corpus."""

import argparse
import hashlib
import json
import time
import tkinter as tk
from datetime import datetime, timezone
from pathlib import Path

from sortweave.demo import create_demo
from sortweave.storage import configure
from sortweave.ui import App


def wait(app, timeout):
    deadline = time.monotonic() + timeout
    while app.busy:
        if time.monotonic() >= deadline:
            raise TimeoutError("GUI worker did not finish")
        app.window.update()
        time.sleep(0.02)
    app.window.update()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    args = parser.parse_args()
    target = Path("artifacts") / (
        "managed-startup-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
    )
    folder = create_demo(target)
    configure(target.resolve())
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()}
    window = tk.Tk()
    window.withdraw()  # Functional Tk check, not a visual review.
    app = App(window, folder=folder, preferences_path=target / ".sortweave/preferences.json")
    process = None
    try:
        window.after_cancel(app._startup_id)
        app.refresh_models()
        wait(app, 75)
        if args.model not in app.model_box.cget("values"):
            raise AssertionError(app.connection.get())
        process = app.runtime.process
        port = app.runtime.port
        print(
            json.dumps(
                {
                    "startup": "ready",
                    "port": port,
                    "pid": process.pid,
                    "status": app.connection.get(),
                }
            ),
            flush=True,
        )
        app.model.set(args.model)
        app.analyze()
        wait(app, 600)
        expected = json.loads((target / "expected.json").read_text(encoding="utf-8"))["files"]
        assert len(app.proposals) == 5 and len(app.errors) == 2, app.errors
        for proposal in app.proposals.values():
            name = proposal.document.path.name
            assert proposal.category_id == expected[name]["category"], name
            assert proposal.suggestion.date == expected[name]["date"], name
            assert not proposal.approved
            print(
                json.dumps(
                    {
                        "file": name,
                        "filename": proposal.filename,
                        "category": proposal.category_id,
                        "approved": proposal.approved,
                    }
                ),
                flush=True,
            )
        assert not (folder / "Organized").exists()
        after = {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in folder.iterdir()
            if p.is_file()
        }
        assert before == after
    finally:
        app.close()
        if process:
            assert process.wait(timeout=5) is not None
    print(
        "Automatic startup, 7 synthetic cases, no document changes, owned server shutdown: PASS",
        flush=True,
    )


if __name__ == "__main__":
    main()
