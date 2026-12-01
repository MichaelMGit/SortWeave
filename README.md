<p align="center">
  <img src="src/sortweave/assets/icon.png" alt="SortWeave application icon" width="104">
</p>

<h1 align="center">SortWeave</h1>

<p align="center">Local document organization with explicit review.</p>
<p align="center"><strong>Desktop · Local Ollama · Windows · Experimental macOS support</strong></p>

SortWeave analyzes documents in a selected folder and proposes descriptive filenames
and category folders. Review the suggestions, make any corrections and select the
files to save. Processing takes place on your computer; documents are not sent to
cloud services.

```text
file_003.pdf
    → Organized/Home/Utilities/2026-10_Internet_bill.pdf
```

## How it works

1. **Select a folder and an installed local model.**
2. **Analyze the documents** and review the proposed names and explanations.
3. **Edit and select:** check individual proposals or use **All**.
4. **Select Save selected…** and confirm the operation summary.

SortWeave **copies files and retains originals by default**. Moving files is an
explicit option, and recorded operations can be undone from History. Existing
files are never overwritten.

The application includes **40 categories** covering household documents, purchases,
finance, work, education, health, travel and other common records. Custom category
paths can also be entered directly.

## Quick start on Windows

Install **Python 3.13+ with Tcl/Tk** and **[Ollama](https://ollama.com/download)**,
with at least one local model already available.

Download or clone this repository, open PowerShell in its directory and run:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -c constraints.txt -e .
```

Then double-click **[SortWeave.pyw](SortWeave.pyw)**.
For an application shortcut with its icon, double-click
**[Create SortWeave Shortcut.cmd](Create%20SortWeave%20Shortcut.cmd)** once.
SortWeave starts its own local Ollama server and lists the installed models.
A separate Ollama terminal is not required.

For macOS, see the [validation guide](docs/MAC_TESTING.md). Support is experimental
and has not yet been validated on a physical Mac.

## Try the demo

Create a synthetic document set without using personal files:

```powershell
.\.venv\Scripts\python.exe -m sortweave --demo .\demo-work\first-demo
```

Choose a new directory; the demo does not overwrite existing folders. The demo
includes Italian documents to illustrate processing in the source language.

## Supported formats

- **Documents:** text-based PDF, DOCX, XLSX, PPTX and ODT.
- **Text and data:** TXT, Markdown, RST, CSV, TSV, JSON/JSONL, YAML, TOML,
  INI/CFG, logs, HTML and XML. Plain text and HTML must be UTF-8.
- **Static images:** JPEG, PNG, WebP, BMP, TIFF and GIF, with a compatible vision
  model and image reading enabled. Animations and multipage images are excluded.
  Use **Test image reading** to check the model before analyzing images.

Office files provide text only: formulas, macros, scripts and linked content are
never executed. Legacy DOC/XLS/PPT and macro-enabled files are unsupported.
OCR is not integrated. Scanned PDFs without extractable text require external OCR;
SortWeave does not convert PDF pages to images. It analyzes direct files only, up
to 100 per session. The interface and default categories are in English; document
titles retain the source language. Always review model suggestions before confirming.

## Documentation

[User guide](docs/USAGE.md) · [Architecture](docs/ARCHITECTURE.md) ·
[Safety and undo](docs/SAFETY.md) · [Troubleshooting](docs/ERRORS.md)

## License

[MIT](LICENSE)
