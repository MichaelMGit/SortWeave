# SortWeave — Usage and advanced setup

For a short introduction and quick start, see the [README](../README.md).

**Give your documents useful names. Keep every change under your control.**

SortWeave is a small desktop app that reads local documents, asks a local
Ollama model for naming and category suggestions, and lets you review, edit,
approve or exclude each suggestion before copying or moving anything.

```text
documento_003.pdf
  → Organized/Home/Utilities/2026-10_Bolletta_Internet.pdf
```

Version 0.1 is a source-distributed MVP. The interface is in English. Document titles preserve the original source language. Windows is
locally verified; macOS support is experimental pending native validation.
No hosted service is required.

## What it does

- Reads text-based PDFs, DOCX, XLSX, PPTX, ODT and UTF-8 text/data files directly inside one selected folder.
- Describes standalone static JPEG, PNG, WebP, BMP, TIFF and GIF images with installed vision-capable models.
- Uses an available EXIF capture/digitization date for images, showing its source.
- Remembers the last selected model and folder without automatically analyzing files.
- Starts and stops its own hidden, local-only Ollama server automatically.
- Shows scan progress, the current document and the completed/total file count.
- Lists installed local Ollama models; never downloads models automatically.
- Shows proposed names, destinations, reasons and verbatim supporting excerpts.
- Autosaves name/category edits in the preview; categories can be selected or typed.
- Lets you approve via row checkboxes or the select-all header, exclude proposals and retry analysis.
- Falls back to manual entry when the document is readable but model output fails.
- Copies approved files by default, keeping originals; moving is an explicit choice.
- Adds `_1`, `_2`, etc. to occupied/duplicate destination names before approval.
- Requires a final review and explicit confirmation before applying approved operations.
- Keeps a durable operation journal and supports guarded undo after restarting.
- Includes a synthetic demo with ambiguous dates, unreadable files and prompt injection.

## Install on Windows

Prerequisites: **Python 3.13+**, including Tcl/Tk, and a recent
[Ollama](https://ollama.com/download/windows) version with `/api/status`, structured
outputs and a local GGUF text/chat model. Ollama 0.40.15 was used for the local check.
Internet access is needed to install dependencies or download a model initially;
document analysis works without internet after setup.

From the repository directory in PowerShell:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -c constraints.txt -e ".[dev]"
```

Activation is optional; these commands work without changing execution policy.
To verify Tcl/Tk installation, run `py -3.13 -m tkinter`.

### Launch with a double click

After the one-time installation, double-click **[SortWeave.pyw](../SortWeave.pyw)**.
The launcher uses the repository's `.venv` automatically and opens no terminal.
No separate `ollama serve` command or manual environment variables are required.

For a Windows shortcut with the application icon, double-click
**[Create SortWeave Shortcut.cmd](../Create%20SortWeave%20Shortcut.cmd)** once.
The console reports success or shows the error and waits for a key. The helper
uses a temporary process execution-policy override; it does not change the
Windows execution policy permanently.

Then double-click `SortWeave.lnk` in the repository folder. The shortcut is local
and is not committed to Git.

SortWeave finds the installed Ollama executable, starts a private server on an
available loopback port, waits for it to become ready, and loads the installed
models. The window shows startup progress and actionable errors. **Refresh models** retries startup if necessary.

The server's cloud features are disabled for that child process only. Your
permanent environment, Ollama configuration and any server already running remain
unchanged. Existing model files are reused; models are never downloaded automatically.
Closing SortWeave also closes its own server and model runners through a Windows
Job Object. Other Ollama processes are not stopped.

### Local-only verification

SortWeave **refuses to send document text or images** unless the local Ollama server reports
`cloud.disabled: true`. An API on localhost alone does not prove local inference.
Remote models are also excluded using model metadata.

Use an existing suitable model first. If none is installed, download a model
through Ollama separately, then click
**Refresh models**. Model quality and performance vary; the app does not require
a particular model brand or size.

Ollama's local-only configuration is documented in its [official FAQ](https://docs.ollama.com/faq).
If `/api/status` is missing, update Ollama; SortWeave deliberately has no unsafe fallback.

### Command-line options (optional)

The same automatic startup is used when launching from a terminal:

```powershell
.\.venv\Scripts\python.exe -m sortweave
```

Optional arguments:

```powershell
.\.venv\Scripts\python.exe -m sortweave --folder "C:\Users\you\Documents\Inbox"
.\.venv\Scripts\python.exe -m sortweave --categories .\my-categories.json
.\.venv\Scripts\python.exe -m sortweave --port 11435
```

`--port` is an advanced opt-out: it connects to a server you already run on that
loopback port and does not manage its lifecycle. That server must still report
cloud features disabled. Remote server URLs are not accepted. Normal use requires
no port argument.

## Try on macOS (experimental)

Install Python 3.13+ with a working Tcl/Tk and [Ollama](https://ollama.com/download/mac).
In the checkout, using the matching Python executable:

```sh
python3.13 -m tkinter
python3.13 -m venv .venv
.venv/bin/python -m pip install -c constraints.txt -e '.[dev]'
.venv/bin/python -m sortweave
```

Optionally run `.venv/bin/python scripts/build_macos_app.py` and double-click
the resulting `SortWeave.app`. This launches the existing checkout and venv;
it is not a standalone installer. Keep both in place. The icon includes an ICNS asset.
macOS has exclusive no-replace renames and guarded undo, but advisory file locks
are weaker than Windows sharing restrictions. Native Mac execution remains to
be verified; see [SAFETY.md](SAFETY.md).

The [Mac testing guide](MAC_TESTING.md) provides automated checks and a
synthetic manual trial for a future tester. No Mac is required for Windows use.

## Static images and preferences

**PDFs always use text extraction. They are never converted to images or sent
through the vision pipeline.** Scanned PDFs without usable text remain unsupported.

The **Read images** option is available when the selected installed
model reports vision support. It applies to standalone `.jpg`, `.jpeg`, `.png`, `.webp`, `.bmp`, `.tif`,
`.tiff` and `.gif` files containing exactly one static frame. With a text-only model or the option disabled, image rows explain
the limitation and remain available for manual naming. Every visual suggestion
requires human review; checking a model's transcript against its own title is
not independent verification of the image contents.

**Test image reading** runs a real local check on a generated image containing a
random six-digit code; it does not read your folder or rename files. SortWeave also
runs this check automatically before a model's first image analysis in the current
session. A declared `vision` capability alone does not prove that the installed
model/runtime can read images correctly. A failed check gives an actionable error
and blocks sending document images to that model; no alternate model is selected
silently. Select another installed model and retry. The explicit check button can
repeat the test. Passing this simple check does not establish accuracy on photos
or documents, so every actual suggestion still needs review.

At most two generated challenges are used, to avoid rejecting a working model for
one recognition miss. Leading-zero ambiguity is avoided. User documents are not
automatically resubmitted as part of this check; failed transports are reported.

If the model returns no title, the row is marked for manual entry with an error,
rather than presented as a successful proposal that retains the original name.
**Approve proposal** only includes a row in the final plan; **Save selected…** and its explicit confirmation perform the selected copy or move.

Images are limited to 10 MB and 20 megapixels, with no animation. A temporary
in-memory copy is oriented and resized to at most 1600 pixels per side for local
inference; the original file is unchanged. GPS and other unnecessary EXIF fields
are omitted from the outgoing copy. The optional filename date comes only from
valid EXIF `DateTimeOriginal`, falling back to `DateTimeDigitized`. Its provenance
appears in the details. If absent, no date is added automatically. Filesystem
creation/modification time and a model's guessed dates are not used for images.

Last model, folder and image-option preference are stored in
`<SortWeave directory>/.sortweave/preferences.json` on both platforms. No document
contents, preview edits or approvals are stored there. Restoring a folder does
not start a scan. An unavailable previous folder/model is reported.

For a reproducible image-only check, run
`scripts/verify_images.py --model "your-installed-vision-model"` with the venv's
Python. It creates five synthetic images under `artifacts/` and exercises the real
Tk application: a receipt JPEG with an EXIF date, a landscape PNG, a transparent
PNG, a tall JPEG and a large JPEG. It checks proposed names, date provenance and
unchanged source hashes, and writes a report. It never applies moves by default.
The opt-in `--exercise-moves` additionally approves, renames/moves and undoes one
newly generated JPEG after restarting the app; it never uses personal documents.
`--visible` shows the actual QA window.
`--exercise-copies` instead checks approval, copying and guarded removal of the
generated copy after restarting, preserving the source throughout.

## Copy, move and duplicate names

The checkbox on each proposal includes that row in the save plan; clearing it
revokes approval. **All** in the table header approves all eligible proposals
in the background. A second click clears the selection. Error/manual-fallback,
invalid, excluded and already applied rows are never selected by the bulk action.
Individual correction/approval remains available for manual fallbacks. **Space**
toggles the current row; **Ctrl+A** selects all eligible proposals.

The bottom **Save selected (N)…** button shows the included-file count and
opens the final confirmation for that exact selection. No file operation happens
when a checkbox is clicked. Edits revoke that row's approval; changing copy/move
revokes all approvals. Model uncertainty remains visible in details and is also
summarized in the final confirmation.

The bottom bar defaults to **Copy (keep originals)** each time the app
starts. Approved files are copied into their proposed `Organized` destinations;
the sources stay in place. **Move originals** explicitly transfers them
instead. Changing this choice revokes existing approvals. The final confirmation
states the chosen operation and every exact destination.

Names already present in the destination category, including other proposals in
the preview and case-only duplicates, receive `_1`, `_2`, etc. before the extension.
The result is shown in the preview. Manually entered duplicates are resolved on
approval and the field updates visibly. Different categories can use the same
filename. No existing file is overwritten. A new collision after approval stops
the operation; SortWeave never silently changes a confirmed plan during execution.

History distinguishes **Copied** and **Moved**. Undo of a copy explicitly removes
only that created copy, after verifying its identity/content; it never changes the
source, even if you have edited it since. Undo blocks if the copy was changed or
replaced. Undo of a move restores the original path and blocks if that path is
occupied. File bytes and embedded EXIF are retained in either mode; copies receive
new filesystem identity/timestamps rather than copying every OS metadata field.

## Try the reproducible demo

Create a **new** demo folder and open it:

```powershell
.\.venv\Scripts\python.exe -m sortweave --demo .\demo-work
```

1. Select an installed model and click **Analyze documents**.
2. Inspect each proposal and its supporting excerpts.
3. Edit a filename or type a category/subfolder. The preview updates automatically;
   click **Approve proposal** when the row is correct.
4. Exclude another proposal with **Exclude / include**.
5. Click **Save selected…** in the fixed bottom bar, inspect the
   complete plan, and confirm.
6. Open **History**, select a copied/moved operation, and undo it with confirmation.
7. Restart the app to check the persistent history.

While scanning, the activity panel first shows an animation while the folder is
being read, then a progress bar based on completed files and the current document.
Unreadable files count as examined and appear as errors in the table. A slow model
does not produce an invented percentage within a file. Cancelling preserves the
completed count rather than jumping to 100%. The panel collapses after completion
to leave more room for reviewing results. The first proposal is selected for you.

Name/category edits save automatically in the **current preview**, not on disk.
**Approve proposal** marks that row for the final plan; it does not move anything.
The row status becomes **Approved**, and **Save selected…** opens
the separate final confirmation. The bottom bar remains visible while the table
and document excerpts resize and scroll. Feedback appears directly below the row
buttons. Editing an approved proposal requires approving it again. Temporary
invalid input is retained per row and blocks approval until corrected, without
interrupting typing with popups. Preview edits are not persisted across app restarts.

The demo contains seven synthetic files. `demo-work/expected.json` describes
expected facts and error cases, not exact model-generated filenames. The original
PDF example should yield an internet-bill suggestion with month `2026-10`.
The contract with two different dates should have no date in its suggested name.
The empty PDF and TXT are intentionally unreadable. The injected instructions are
document data and must not control the app.

The generator never overwrites an existing demo. To reopen it, use:

```powershell
.\.venv\Scripts\python.exe -m sortweave --folder .\demo-work\Documents
```

An optional real-model verification automatically starts a private Ollama server,
creates a fresh synthetic corpus under
`artifacts/`, prints results, and writes a JSON report. It never applies moves:

```powershell
.\.venv\Scripts\python.exe scripts\verify_demo.py --model "your-installed-model"
```

The full automatic-startup/Tk integration can also be checked with
`scripts/verify_startup.py --model "your-installed-model"`. Both checks shut down
their own server afterward.

## Categories

The 40 default categories cover household documents, purchases, finance, work,
study, health, personal records, vehicles, travel, leisure, technology, cooking,
images and manual review. Stable internal category IDs are preserved. New
destinations use English category paths; historical journal paths remain usable
for recovery and undo. Select a row and use **Category / subfolder** to choose one
or type a new path, such as `Home/Insurance`.
The path is relative to `Organized`. New manual paths are also available in the
dropdown for the current preview. No category-import button is needed.

For advanced configuration of the model's category vocabulary, pass a JSON file
at startup with `--categories`. An example entry is:

```json
[
  {
    "id": "utilities",
    "path": "Home/Utilities",
    "description": "Household electricity, gas, water and internet bills."
  }
]
```

Category paths are relative to `Organized`, have at most four levels, and must
use `/`. IDs are unique lower-case ASCII identifiers. At most 64 categories are
accepted. A new startup configuration requires a new analysis. The shipped example is in
[`src/sortweave/categories.json`](../src/sortweave/categories.json).
Manual row choices do not modify that configuration or authorize the model to
generate arbitrary paths. They are separately validated as explicit user input.

Category descriptions are sent with each document. More categories use more of
the model context budget; custom lists should stay concise. The budget guard
continues to reject oversized requests before sending document text.

## Safety and data handling

The model proposes metadata. Python constructs and validates paths and performs
the operations. Document contents and model responses are untrusted data: no shell
commands, tool calls or arbitrary model-provided destinations are executed.

- Every proposal starts unapproved. Editing its fields revokes approval immediately.
- Dates are optional and restricted to explicit, unambiguous dates detected in text.
  Multiple dates force omission and manual review. Filesystem timestamps are never
  used to invent a document date. Image dates instead come from the EXIF fields
  described above and are identified as image metadata, not a document issue date.
- Proposed title words must occur in verified document excerpts. This checks
  textual grounding, **not semantic correctness**; the user must still review.
- Original extensions are preserved. Unsafe Windows names, traversal, case-folded
  collisions, links and reparse points are rejected.
- Identity, size, modification time and SHA-256 are checked again before moving.
  On Windows the checked file handle is held against writes/deletion and is used
  for the rename itself. Existing destinations are never replaced.
- Moves stay on the same volume. There is no copy/delete fallback.
- The batch stops at the first error. Completed operations remain in history; the batch
  is not an all-or-nothing transaction.
- Move undo blocks if the original path is occupied or the moved file was changed,
  replaced or removed. Copy undo only removes an unchanged, recorded copy.
- Intent is committed before creating a copy or renaming a source. Interrupted
  operations are reconciled using recorded identities; ambiguous cases block mutations.
  Partial copies are preserved for inspection, never automatically deleted or replaced.

The application-root `.sortweave/workspaces/<folder-key>/` directory contains
a separate SQLite journal, event history and OS-released lock for each analyzed folder. It stores paths, fingerprints and operational
errors, **not document text or prompts**. Paths and filenames can themselves contain
sensitive information. Do not publish your real journals.

See [SAFETY.md](SAFETY.md) for recovery and the threat model.

## Application data stays with SortWeave

SortWeave stores its service files only under its own main directory:

```text
SortWeave/
  SortWeave.pyw
  .sortweave/
    preferences.json
    diagnostics.log
    workspaces/<folder-key>/
      operations.sqlite3
      session.lock
```

The stable folder key is derived from the canonical absolute input path, so two
folders with the same name keep separate histories. Selecting a folder, analyzing
it or reading its history creates no service files in that folder. Confirmed
organized document outputs still go into its `Organized/` directory.

On reopening a folder used by an older version, SortWeave automatically transfers
its old `.sortweave` journal into the application directory. It preserves a central
backup and undo history, verifies the transfer, then removes only the recognized
old service files and their empty directory. Running old versions, unknown files,
changed data or conflicting histories block migration with an actionable warning;
nothing is overwritten or merged automatically. Close old SortWeave windows first.
Preferences and diagnostics are read and written only under the app directory.
There is no fallback to a previous product namespace or user-profile preferences.
Do not run an older product build alongside this version.

The double-click launcher fixes this location independently of the working
directory. A standalone wheel installation can select an existing writable app
directory with `--app-directory`; advanced integrations can use `SORTWEAVE_HOME`.
There is no silent fallback to the input folder, current directory or user profile
if the app directory is not writable. Keep `.sortweave` with SortWeave when relocating
or backing up the installation: deleting it loses operation history and undo.
The selected input cannot contain, or be inside, the application's service data.

## Architecture

```text
Tkinter/ttk UI → reader → Ollama → validated proposal → user review
                                                        ↓ explicit confirmation
                                         planner → native file adapter + SQLite
                                                        ↓
                                                guarded undo / recovery
```

`models.py` holds the data contracts. `reader.py` extracts bounded text; `images.py`
handles standalone static-image validation, metadata and inference copies. `ollama.py`
owns the loopback client, JSON schema and grounded response checks. `paths.py`
validates naming and builds immutable plans. `native.py` wraps Windows handles
and the experimental macOS exclusive-rename adapter.
`storage.py` locates portable application data; `migration.py` safely relocates legacy journals.
`operations.py` handles locking, journaling, copies, moves, recovery and undo. `runtime.py`
owns the hidden Ollama process tree and its temporary local-only settings. `ui.py` runs
document analysis and file operations in a worker thread; only the main thread touches Tk.
`preferences.py` stores local UI preferences; `icons.py` loads packaged app assets.
The three runtime Python dependencies are pypdf, Pillow and defusedxml.

See [ARCHITECTURE.md](ARCHITECTURE.md) for decisions and operation states.

## Limits

- Windows verified, macOS experimental; local ordinary folders. Network shares, junctions, symlinks and
  hard-linked documents are unsupported. Cross-volume destinations are unavailable.
- One folder level, up to 100 supported entries per session. Subfolders are not scanned.
- Up to 10 MB per file, 50 PDF pages, 24,000 extracted characters. A stricter
  conservative model-context budget may reject shorter documents. Oversized input
  is excluded with an explanation; it is never silently truncated by SortWeave.
- Proposed/manual destination names are limited to 120 UTF-16 units and full
  destination paths to 240. Original source components may use Windows' 255-unit limit.
- Text PDFs only; no PDF OCR, PDF rasterization or encrypted PDFs. PDF extraction can lose layout or reorder text.
- DOCX body/tables, visible XLSX sheet values, PPTX slide text/tables and ODT body/tables only.
  Images, charts, layout, comments, headers, footers and presentation notes are not interpreted.
  Spreadsheet formulas are never evaluated; cached results may be stale and date serials remain raw numbers.
  Legacy DOC/XLS/PPT, macro-enabled and encrypted Office packages are unsupported.
- UTF-8 text/data: TXT, MD/Markdown, RST, CSV/TSV, JSON/JSONL, YAML/YML, TOML, INI/CFG and LOG.
  HTML is UTF-8 text extraction without scripts or fetched resources. XML rejects DTDs and entities.
- Office archives: at most 2,048 entries, 32 MB expanded, 200:1 per-entry compression ratio,
  2 MB per XML part, 50 slides/sheets and 10,000 cells. Excessive XML nesting/size is rejected.
- JPEG/PNG/WebP/BMP/TIFF/GIF must contain exactly one static frame. Animations and multipage images are rejected.
- Date recognition initially covers ISO years/months/dates, explicit `DD/MM/YYYY`,
  and English or Italian month names followed by a year. Unknown formats are omitted.
- Analysis is sequential. Cancel waits for the active document request to finish
  or time out. No automatic retry and no background folder monitoring.
- Automatic server startup has a 60-second readiness limit and runs off the UI
  thread. Installing Ollama and downloading the first model remain one-time
  prerequisites. Running other model servers simultaneously can use additional RAM/VRAM.
- Model hallucinations and document prompt injection cannot be eliminated by a
  prompt or schema. Path validation and user confirmation remain independent.
- Move undo restores location/name; copy undo removes only the unchanged recorded
  output. Neither restores previous content versions or OS metadata changed by other
  software. Empty directories created for an operation are left in place.
- No installer, automatic updates, telemetry or cloud API integration.

## Troubleshooting

The **Help** button explains analysis, approval, copy/move and undo. Errors and
warnings say what happened and how to proceed. Unexpected technical errors show
an `SW-…` reference for a bounded local diagnostic log beside user preferences;
exception messages, document bodies, prompts and model responses are excluded.
Damaged preferences fall back with a warning; unknown callback errors revoke
approvals instead of silently breaking the interface. See the
[message and recovery guide](ERRORS.md).

The editor scrolls when large fonts or a smaller window need more room. Approval
and final apply controls remain separate; while analysis is running, the editor
is hidden to leave room for progress/results. File renaming is never triggered by
typing, checking a model or running the default local verification command.

## Tests

On Windows, double-click **Verify SortWeave.cmd** after installing the dev
dependencies. It runs local lint, formatting, tests and dependency checks, leaves the console
open, and writes logs plus a JSON/JUnit report under a new `artifacts/local-check-*`
folder. It does not start Ollama, download models or use GitHub Actions.
The same command on either supported platform is:

```sh
python scripts/verify_local.py
```

Use the checkout's venv Python. Real local Ollama checks are optional:

```sh
python scripts/verify_local.py --model "installed-text-model" --image-model "installed-vision-model"
```

These generate synthetic fixtures only, never apply document moves, and record
their own outcome. Without the optional flags, real-model behavior is not checked.
Skipped macOS tests are reported separately and do not establish Mac compatibility.

To run just the test suite:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Tests use temporary documents and simulated model responses. They cover real
Windows moves and undo, final-moment collisions, modified/replaced files, occupied
original paths, links/junctions, interprocess locking, partial batches, interrupted
move/undo recovery, malformed model responses, privacy gates, and real Tk widgets.
Tests are run locally.

See [VALIDATION.md](VALIDATION.md) for the local validation record and its limits.

Ruff is a development-only dependency; runtime dependencies are pypdf, Pillow and defusedxml.
Local style commands are `python -m ruff check src scripts tests SortWeave.pyw`
and `python -m ruff format --check src scripts tests SortWeave.pyw`.
To check a rebuilt wheel in a new venv using local dependency wheels:

```sh
python scripts/verify_install.py --wheel artifacts/dist/sortweave_local-0.1.0-py3-none-any.whl --links artifacts/dist
```

Build the wheel first with `python -m pip wheel --no-deps . --wheel-dir artifacts/dist`
and collect the pinned pypdf/Pillow/defusedxml wheels there. The install check itself is offline,
imports the installed package under an isolated interpreter, checks packaged assets
and real Tk copy/move/undo on new synthetic data, and never starts Ollama.

## Roadmap

- [x] Bounded document extraction and synthetic demo.
- [x] Guarded Windows operations, journal, recovery and undo.
- [x] Local-only Ollama integration with structured, validated suggestions.
- [x] Desktop review, edits, exclusions, confirmation and persistent history.
- [x] Local preferences, standalone JPEG/PNG vision and EXIF date provenance.
- [x] Modern application icon and source-checkout launchers.
- [ ] Validate experimental macOS support locally on a Mac.
- [ ] Consider a packaged Windows executable after source-install feedback.

PDF OCR and automatic monitoring remain deferred.

## License

[MIT](../LICENSE).
