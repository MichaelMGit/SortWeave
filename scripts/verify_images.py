"""Real Tk + local vision check on five new synthetic JPEG/PNG files, never PDFs.

--exercise-moves additionally approves, moves and undoes one generated JPEG,
including history after a restart. Personal files are never used.
--exercise-copies checks default copy/undo, keeping every source in place.
"""

import argparse
import hashlib
import json
import time
import tkinter as tk
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from sortweave.demo import create_image_demo
from sortweave.storage import configure
from sortweave.ui import App


def wait(app, timeout=900):
    deadline = time.monotonic() + timeout
    while app.busy:
        if time.monotonic() >= deadline:
            raise TimeoutError("Image GUI worker did not finish")
        app.window.update()
        time.sleep(0.02)
    app.window.update()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    exercise = parser.add_mutually_exclusive_group()
    exercise.add_argument("--exercise-moves", action="store_true")
    exercise.add_argument("--exercise-copies", action="store_true")
    parser.add_argument("--visible", action="store_true", help="Show the actual QA window")
    parser.add_argument(
        "--hold",
        type=int,
        default=0,
        help="Keep the successful preview visible for this many seconds",
    )
    args = parser.parse_args()
    target = Path("artifacts") / (
        "vision-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
    )
    folder = create_image_demo(target / "Images")
    configure(target.resolve())
    expected = json.loads((folder / "expected-images.json").read_text())["files"]
    before = {name: hashlib.sha256((folder / name).read_bytes()).hexdigest() for name in expected}
    print(f"Synthetic images: {folder}", flush=True)
    report = {
        "model": args.model,
        "passed": False,
        "rows": [],
        "move_undo_after_restart": "not requested",
        "copy_undo_after_restart": "not requested",
    }
    window = tk.Tk()
    if not args.visible:
        window.withdraw()
    app = App(window, folder=folder, preferences_path=target / ".sortweave/preferences.json")
    window.title("SortWeave — JPEG and PNG integration check")
    process = None
    try:
        window.after_cancel(app._startup_id)
        app.refresh_models()
        wait(app, 75)
        if args.model not in app.model_box.cget("values"):
            raise AssertionError(app.connection.get())
        process = app.runtime.process
        app.model.set(args.model)
        assert app.images_checkbox.instate(["!disabled"]), "Model has no advertised vision support"
        app.images_enabled.set(True)
        app.verify_images()
        wait(app)
        assert app.ollama.vision_status(args.model), app.vision_feedback.get()
        print("Random-code image probe: PASS", flush=True)
        app.analyze()
        wait(app)
        assert not app.errors, app.errors
        assert len(app.proposals) == len(expected)
        for key, proposal in app.proposals.items():
            name = proposal.document.path.name
            facts = expected[name]
            assert proposal.suggestion.date == facts["date"], name
            assert proposal.suggestion.title and any(
                word in proposal.suggestion.title.casefold() for word in facts["title_any"]
            ), name
            assert proposal.suggestion.needs_review and not proposal.approved
            assert proposal.filename != name
            row = {
                "file": name,
                "filename": proposal.filename,
                "date": proposal.suggestion.date,
                "date_source": proposal.suggestion.date_source,
                "approved": proposal.approved,
            }
            report["rows"].append(row)
            print(json.dumps(row, ensure_ascii=False), flush=True)
        assert not (folder / "Organized").exists()
        assert before == {
            name: hashlib.sha256((folder / name).read_bytes()).hexdigest() for name in expected
        }
        report["source_hashes_unchanged"] = True

        if args.hold and args.visible:
            deadline = time.monotonic() + args.hold
            while time.monotonic() < deadline:
                app.window.update()
                time.sleep(0.05)

        if args.exercise_moves or args.exercise_copies:
            mode = "copy" if args.exercise_copies else "move"
            app.operation_mode.set(mode)
            key = next(
                key for key, p in app.proposals.items() if p.document.path.name == "img_001.jpg"
            )
            app.table.selection_set(key)
            app.show_detail()
            app.approve()
            assert app.proposals[key].approved
            # Explicit test mode, restricted above to a newly created synthetic corpus.
            with patch("sortweave.ui.confirm_plan", return_value=True):
                app.apply_approved()
                wait(app)
            moved = [
                row
                for row in app.history_rows.values()
                if row["state"] == ("copied" if mode == "copy" else "moved")
            ]
            assert len(moved) == 1 and (folder / "img_001.jpg").exists() == (mode == "copy")
            destination = Path(moved[0]["destination"])
            assert hashlib.sha256(destination.read_bytes()).hexdigest() == before["img_001.jpg"]
            app.close()
            assert process.wait(timeout=5) is not None
            window = tk.Tk()
            if not args.visible:
                window.withdraw()
            app = App(
                window,
                folder=folder,
                port=11434,
                preferences_path=target / ".sortweave/preferences.json",
            )
            window.after_cancel(
                app._startup_id
            )  # Only journal/undo: no model connection after restart.
            app.history_table.selection_set(str(moved[0]["id"]))
            with patch("sortweave.ui.confirm_plan", return_value=True):
                app.undo_selected()
                wait(app)
            assert app.history_rows[str(moved[0]["id"])]["state"] == "undone"
            assert not destination.exists()
            assert before == {
                name: hashlib.sha256((folder / name).read_bytes()).hexdigest() for name in expected
            }
            report[f"{mode}_undo_after_restart"] = "passed"
            print(f"Actual GUI approval, {mode}, restart, history and undo: PASS", flush=True)
        report["passed"] = True
    except Exception as exc:
        report["error"] = str(exc)
        raise
    finally:
        app.shutdown()
        app.close()
        if process:
            assert process.wait(timeout=5) is not None
        (target / "report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    print(
        "Five JPEG/PNG GUI proposals, EXIF provenance, unchanged originals, owned server shutdown: PASS",
        flush=True,
    )


if __name__ == "__main__":
    main()
