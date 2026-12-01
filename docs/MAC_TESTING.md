# Local macOS validation (experimental)

This procedure is intended for a tester with authorized repository access. It has
not yet been performed on a Mac. GitHub Actions and paid services are not required.
Use only synthetic fixtures or copies, rather than personal documents.

## Installation and automated checks

From the checkout, with Python 3.13+ and a working Tcl/Tk installation:

```sh
python3.13 -m tkinter
python3.13 -m venv .venv
.venv/bin/python -m pip install -c constraints.txt -e '.[dev]'
.venv/bin/python scripts/verify_local.py
```

The first command should open a Tk window. Close it before continuing.
Local verification does not start Ollama or download models. It writes a new JSON
report, logs and tests.xml under artifacts/local-check-*. Temporary directories
are separate from personal document folders.

Inspect overall_passed, tests.failed_or_errored, tests.skipped_tests and
tests.macos_native_passed in the report. On a Mac, all three native tests in
`tests/test_macos.py` must run and pass. Windows-specific tests will be skipped;
those skips do not validate the weaker advisory-lock protection on macOS.
A Windows report does not validate Mac operation.

Install Ollama and at least one local model. Use `ollama list` to find actual
installed model names, then run the optional integration checks:

```sh
.venv/bin/python scripts/verify_local.py --model 'LOCAL_TEXT_MODEL' --image-model 'LOCAL_VISION_MODEL'
```

Omit --image-model when no vision model is available. The omitted check is not
considered passed. SortWeave manages its own cloud-disabled Ollama server; a
separate `ollama serve` command is not required.

The text check covers PDF text, TXT and Markdown. The image check uses five
standalone JPEG/PNG fixtures and actual Tk widgets. No PDF is rendered as an
image. Suggestions remain unapproved and these default checks do not move files.
To exercise approval, a move, restart and undo for one synthetic JPEG:

```sh
.venv/bin/python scripts/verify_images.py --model 'LOCAL_VISION_MODEL' --exercise-moves
```

## Manual interface checks

1. Create a new demo folder:
   `.venv/bin/python -m sortweave --demo ./artifacts/mac-demo-01`.
   If it already exists, choose another name rather than deleting the previous run.
2. Inspect the icon, folder/model controls and bottom action bar. Analyze the seven
   documents. Expect five proposals and two errors for files without readable text.
   PDF processing must use text extraction without a vision pass.
3. Edit a filename and category. Changes must update the preview without moving a
   document. Approve a row, edit it again and verify that approval is revoked.
4. Use the All header checkbox. Error, excluded, invalid and completed rows must
   remain outside bulk selection. Clear a single checkbox and verify the selected
   count. Space toggles a row; Ctrl+A selects all eligible proposals. Open Save
   selected, cancel confirmation and verify that every file remains in place.
5. Verify that Copy (keep originals) is the default. Confirm a single copy and check
   that source and output both exist and History shows Copied. Restart and undo it:
   only the recorded copy should be removed. Repeat after modifying the copy; undo
   must be blocked and preserve the modification. Test duplicate proposals and an
   existing destination: _1, _2 suffixes must appear before confirmation, and no
   existing file may be overwritten. Switching operation mode must revoke approvals.
6. Select Move originals, approve again and confirm one move. Check its destination
   and history. Restart with the same folder and undo the operation. The source
   must return to its original name and location. Repeat with an unrelated file at
   the original path, then with a modified moved file; both undo attempts must be
   blocked without losing either file or discarding edits.
7. Select a vision model and use Test image reading. It must read a random code from
   a generated challenge without scanning or renaming documents. Failure must be
   reported and allow another model to be selected. Advertised vision support alone
   does not count as a pass. Open a newly generated artifacts/vision-* image folder,
   enable JPEG/PNG and analyze it. The JPEG should propose 2024-06-15 with EXIF as its
   source; the PNG without EXIF must not receive an automatic date. Review actual
   descriptions and titles as well as date prefixes.
8. Restart and confirm that the model and folder are remembered without automatic
   analysis. Close SortWeave normally: its owned server must stop, while any existing
   independent Ollama instance must remain running. History and preferences must
   stay under the application directory, with no new input-side service directory.
9. Optionally run `.venv/bin/python scripts/build_macos_app.py`, then open
   SortWeave.app in Finder. Check the icon and startup with spaces in the checkout
   path. The project and venv must remain present; this is a source launcher rather
   than a signed standalone installer.

## Reporting results

Share the report and relevant logs after checking for personal names and paths.
Record the macOS version, Apple Silicon/Intel hardware, Python/Tk version, Ollama
version and model, and each successful or failed manual step. Do not attach actual
personal documents, credentials or user configuration.

Results apply to the tested hardware and versions. One successful Mac run does not
validate every macOS version, architecture or filesystem. Until native validation
is available, Mac support remains **experimental and unverified**. Advisory-lock
and process-termination limitations are documented in [SAFETY.md](SAFETY.md).
