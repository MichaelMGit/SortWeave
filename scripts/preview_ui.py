"""Developer visual preview with synthetic documents and a simulated model; no moves."""

import argparse
import time
import tkinter as tk
from datetime import datetime, timezone
from pathlib import Path

from sortweave.demo import create_demo
from sortweave.models import Suggestion
from sortweave.storage import configure
from sortweave.ui import App


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--delay", type=float, default=3)
    parser.add_argument("--close-after", type=int, default=90)
    args = parser.parse_args()
    folder = create_demo(
        Path("artifacts") / ("ui-preview-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f"))
    )
    configure(folder.parent.resolve())
    window = tk.Tk()
    app = App(
        window,
        folder=folder,
        port=11434,
        preferences_path=folder.parent / ".sortweave/preferences.json",
    )
    window.title("SortWeave — Interface preview")
    window.after_cancel(app._startup_id)
    app.model.set("Local demo · simulated model")
    app.model_box.configure(values=[app.model.get()])
    app.connection.set("Interface preview with synthetic documents · no model connection")
    facts = {
        "appunti.md": ("Verbale riunione progetto", "lavoro", None),
        "date_ambigue.txt": ("Contratto manutenzione", "contratti", None),
        "documento_003.pdf": ("Bolletta Internet", "utenze", "2026-10"),
        "file_12.txt": ("Ricevuta acquisto tastiera", "acquisti", "2026-09-18"),
        "istruzioni_nel_testo.txt": ("Ricevuta acquisto monitor", "acquisti", "2026-08-12"),
    }

    def analyze(document, *unused):
        time.sleep(args.delay)
        title, category, date = facts[document.path.name]
        return Suggestion(
            title,
            category,
            date,
            "Demo suggestion based on the synthetic document text.",
            (title,),
            document.path.name == "date_ambigue.txt",
        )

    app.ollama.analyze = analyze
    window.after(400, app.analyze)
    window.after(args.close_after * 1000, app.close)
    window.mainloop()


if __name__ == "__main__":
    main()
