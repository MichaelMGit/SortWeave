"""Exercise an installed wheel in an isolated interpreter on fresh synthetic data."""

import argparse
import hashlib
import json
import sys
import time
import tkinter as tk
import zipfile
from importlib.resources import files
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import sortweave
from sortweave.demo import create_demo, create_image_demo
from sortweave.models import Suggestion
from sortweave.ollama import proposal_for
from sortweave.paths import load_categories
from sortweave.reader import read_document
from sortweave.storage import configure, workspace_directory
from sortweave.ui import App


def wait(app):
    deadline = time.monotonic() + 20
    while app.busy and time.monotonic() < deadline:
        app.window.update()
        time.sleep(0.01)
    assert not app.busy, "Installed UI worker timed out"
    app.window.update()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    target = args.output.resolve()
    target.mkdir(parents=True, exist_ok=False)
    configure(target)
    installed = Path(sortweave.__file__).resolve()
    assert Path(sys.prefix).resolve() in installed.parents, (
        "Imported checkout instead of installed wheel"
    )
    categories = load_categories()
    assert len(categories) == 40
    assets = files("sortweave").joinpath("assets")
    for name in ("icon.png", "logo.png", "icon.ico", "icon.icns"):
        assert assets.joinpath(name).is_file()
    with assets.joinpath("icon.png").open("rb") as source, Image.open(source) as icon:
        icon.verify()
    folder = create_demo(target / "corpus")
    assert "Bolletta Internet" in read_document(folder / "documento_003.pdf").text
    image_folder = create_image_demo(target / "images")
    image_doc = read_document(image_folder / "img_001.jpg")
    assert image_doc.date_hint == "2024-06-15"
    from sortweave.images import encoded_image

    assert encoded_image(image_doc)

    # Exercise new extraction dependencies and dispatch from the installed wheel.
    formats = target / "formats"
    formats.mkdir()
    office = formats / "unclear.docx"
    with zipfile.ZipFile(office, "w") as package:
        package.writestr(
            "[Content_Types].xml",
            '<Types><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        )
        package.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Internet bill</w:t></w:r></w:p></w:body></w:document>',
        )
    assert read_document(office).text == "Internet bill"
    xml = formats / "data.xml"
    xml.write_text("<bill>Internet bill</bill>", encoding="utf-8")
    assert read_document(xml).text == "Internet bill"
    webp = formats / "photo.webp"
    Image.new("RGB", (40, 30), "coral").save(webp)
    assert encoded_image(read_document(webp))

    source = folder / "file_12.txt"
    original = source.read_bytes()
    window = tk.Tk()
    window.withdraw()
    app = App(
        window, folder=folder, port=11434, preferences_path=target / ".sortweave/preferences.json"
    )
    window.after_cancel(app._startup_id)  # No model or server is needed for packaging checks.
    try:
        assert app.operation_mode.get() == "copy"
        for mode in ("copy", "move"):
            app.operation_mode.set(mode)
            document = read_document(source)
            proposal = proposal_for(
                document,
                Suggestion(
                    "Ricevuta acquisto tastiera",
                    "acquisti",
                    None,
                    "Documento sintetico di prova",
                    ("Ricevuta acquisto tastiera",),
                    False,
                ),
            )
            app.review.receive(folder, "0", source, proposal, None)
            app.render_row("0")
            app.table.selection_set("0")
            app.show_detail()
            if mode == "copy":
                app.table.tk.call(app.table.heading("#0", "command"))
                wait(app)
                assert app.apply_button.cget("text") == "Save selected (1)…"
            else:
                app.approve()
            assert proposal.approved
            with patch("sortweave.ui.confirm_plan", return_value=True):
                app.apply_approved()
                wait(app)
            completed = next(
                row
                for row in app.history_rows.values()
                if row["state"] == ("copied" if mode == "copy" else "moved")
            )
            destination = Path(completed["destination"])
            assert destination.read_bytes() == original
            assert source.exists() == (mode == "copy")
            app.history_table.selection_set(str(completed["id"]))
            with patch("sortweave.ui.confirm_plan", return_value=True):
                app.undo_selected()
                wait(app)
            assert source.read_bytes() == original and not destination.exists()
    finally:
        app.close()
    assert not (folder / ".sortweave").exists()
    assert not (image_folder / ".sortweave").exists()
    assert (workspace_directory(folder) / "operations.sqlite3").is_file()
    assert workspace_directory(folder).is_relative_to(target / ".sortweave")
    report = {
        "passed": True,
        "installed_module": str(installed),
        "checks": [
            "packaged modules/categories/icons",
            "PDF text extraction",
            "JPEG/EXIF/inference copy",
            "Tk review/checkbox select-all/approval",
            "default copy and undo",
            "explicit move and undo",
            "application-root state, no service files in input folders",
        ],
        "original_sha256": hashlib.sha256(original).hexdigest(),
        "ollama": "not started",
        "github_actions": "not used",
    }
    (target / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report), flush=True)


if __name__ == "__main__":
    main()
