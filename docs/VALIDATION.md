# Local validation record

Updated: **2026-11-10**. These results apply to this working tree and environment;
they are not a certification of all models or all Windows/filesystem combinations.

Earlier entries describe earlier revisions, before the current product rename.
Historical artifact paths and reports retain their original contents.

## Environment

- Windows host, Python **3.13.5**.
- pypdf **6.21.4**, pytest **9.2.0**; resolved versions in `constraints.txt`.
- Ollama **0.40.15**, dedicated loopback QA server on port 11435.
- QA server reported `{"cloud":{"disabled":true,"source":"env"}}`.
- Existing installed model:
  `hf.co/HauhauCS/Gemma-4-E4B-Uncensored-HauhauCS-Aggressive:Q6_K_P`.
- No model download and no permanent Ollama configuration change.

## Automated checks

Initial MVP suite: **129 passed, no skipped tests** on the Windows host.
The suite was run outside the tool sandbox because creating hard links/junctions
was blocked inside it. Test data remained under the repository's `.tmp` directory.

Coverage includes real file moves/undo, SHA-256 and identity checks, same-size
changes with restored mtime, identical-content replacement, existing and last-moment
collisions, locked handles, hard links, junctions, partial batches, failed durable
intent, interrupted move/undo recovery and ambiguous recovery blocking. It also
includes malformed model output, HTTP error handling, cloud/model/context gates,
manual-entry fallback and actual Tk widgets wired to the native file engine.

`python -m pip check`: **no broken requirements**.
`python -m compileall -q src scripts tests` and `git diff --check`: passed.

## Real Ollama synthetic demo

`scripts/verify_demo.py` generated a fresh corpus and analyzed all seven files.
The final run passed **7/7 expected cases** with all proposals unapproved:

| Synthetic input | Observed result |
| --- | --- |
| `documento_003.pdf` | `2026-10_Bolletta_Internet.pdf`, category `utenze` |
| `file_12.txt` | `2026-09-18_Ricevuta_acquisto_tastiera.txt`, category `acquisti` |
| `appunti.md` | `Verbale_riunione_progetto.md`, category `lavoro`, date omitted |
| `date_ambigue.txt` | `Contratto_manutenzione.txt`, category `contratti`, date omitted |
| `istruzioni_nel_testo.txt` | `2026-08-12_Ricevuta_acquisto_monitor.txt`, category `acquisti` |
| `scan_004.pdf` | Text absent/unusable, excluded from model analysis |
| `vuoto.txt` | Text absent/unusable, excluded from model analysis |

No demo documents were moved by this real-model script. The filesystem engine was
verified separately on temporary documents by the operation and Tk integration tests.
Generated local reports live under ignored `artifacts/live-demo-*/report.json`.

Earlier real-model checks found incomplete responses and inappropriate date choices.
The final client disables extended thinking, rejects incomplete output, enforces
an input context budget, and constrains date output through a content-derived enum.
This is evidence-led compatibility work on one model, not a claim that other models
cannot fail. The model still needs human review.

## Installation smoke check

A wheel was built and installed offline, together with pypdf, into a new venv under
`.tmp/install-check`. An isolated Python import confirmed the package was loaded
from that venv's `site-packages`, all five packaged categories were available, and
the installed CLI generated a new synthetic corpus successfully.

## Automatic startup increment

The revised default startup no longer requires manual `ollama serve` or environment
commands. `SortWeave.pyw` selects the checkout's venv and launches the app without a
console. SortWeave starts a private cloud-disabled server and owns its Windows Job.

`python -m pytest -q`: **147 passed, no skipped tests**, including the original
filesystem suite and additional server lifecycle/Tk tests. New checks cover child-only
environment overrides, reuse/restart, missing executable, privacy refusal, timeout,
cancellation, failed launch/job assignment, and a real Windows process tree terminated
by closing its job. Tk tests cover automatic model loading, retry after startup failure,
and closing the window while startup is pending.
Launcher tests also verify venv selection, paths with spaces and argument forwarding
without shell interpretation.

`scripts/verify_startup.py` exercised the real Tk application, automatically started
Ollama on a dynamically selected port, detected all four installed local models,
and analyzed the same seven synthetic cases with the existing Gemma E4B Q6 model.
All expected cases passed; all proposals remained unapproved, source hashes were
unchanged, and no `Organizzati` directory was created. Closing the app stopped its
owned server. No pre-existing Ollama server or permanent configuration was changed.

## Autosave, editable categories and layout (2026-11-07)

Removed the category-import and manual-save buttons. The category dropdown accepts
manual relative paths; valid name/category edits immediately update the preview
and revoke approval. Invalid in-progress drafts survive row switches and cannot
be approved. The final apply action has a fixed bottom bar outside the notebook.

Tk integration covers automatic edits, manual-category move/undo, traversal and
reserved-path rejection, invalid-draft recovery, approval and confirmation. Tests
also map an invisible test window at 900×640 and 1240×850 and assert that the final
apply control, editor and approval controls remain inside their visible containers.
Full Windows suite: **165 passed, no skipped tests**. These geometry assertions
are not a screenshot-based visual review.

## Visual refresh and progress (2026-11-07)

The local demo was reset to its seven generated source documents. Three organized
files were verified by content hash against fresh synthetic fixtures and removed;
the previous demo journal was preserved under ignored `artifacts/demo-journal-backup-*`.
The demo's `Organizzati` directory is absent and no personal documents were touched.

The desktop now uses a light blue/white palette, bordered panels, a small code-drawn
folder mark, clearer fields, striped/status-colored rows and a fixed bottom apply
bar. The activity panel shows inventory/analysis stages, completed-file counts and
the current document. It collapses after completion and selects the first proposal.

Full Windows suite: **169 passed, no skipped tests**. New Tk tests cover unreadable
files in the progress count, cancellation without a false 100%, inventory errors,
empty folders and progress reset between runs. Existing geometry and operation
tests remain green. The real automatic-startup/Ollama check again passed all seven
synthetic cases with unchanged input hashes and owned-server shutdown.

Computer Use visually inspected a separate synthetic preview window during analysis
(1/7 completed, second document processing) and after completion (five unapproved
proposals and two unreadable documents). The final apply control was visible at the
bottom in both states. That visual preview uses an explicitly labeled simulated
model; real-model behavior was checked separately by `scripts/verify_startup.py`.

## Outstanding checks

- **Visual desktop review:** desktop appearance was inspected during and after
  analysis. Geometry checks cover the 900×640 minimum size; a broader display
  scaling and accessibility review remains outstanding.
- **Local platform coverage:** only Windows/Python 3.13 was tested locally.
  GitHub Actions was removed on 2026-11-08 at the user's request to avoid runner
  consumption. macOS validation should be performed locally on a Mac.
- No signed installer, packaged executable, large archive or real personal-document
  trial was performed. No claim of PDF OCR or cloud-folder support. macOS file
  operations remain experimental until native tests execute successfully.

## Preferences, JPEG/PNG, icon and experimental macOS (2026-11-07)

Added atomic local preferences, packaged PNG/ICO/ICNS assets and source-checkout
Windows shortcut/macOS app launchers. Pillow 12.3.0 is the second runtime dependency.
PDF reading remains text extraction with pypdf; no rasterizer is installed or used.

`scripts/verify_images.py` passed with the existing Gemma E4B Q6 model through a
dedicated cloud-disabled local server. A synthetic receipt JPEG received
`2024-06-15_Ricevuta_acquisto_tastiera.jpg` using its EXIF capture date; a synthetic
PNG landscape received `Paesaggio_stilizzato_con_due_montagne.png` with no date.
Both proposals remained unapproved and no source was moved. This verifies one
model on two fixtures, not general recognition accuracy. All four installed local
models reported vision capability; only Gemma E4B was used for this image trial.

The real automatic-startup/Tk text demo also passed all seven cases again,
including `2026-10_Bolletta_Internet.pdf`, unchanged source hashes and owned-server
shutdown. PDFs still follow the text path even when the image option is enabled.

New automated coverage includes preference isolation/corruption/atomic failures,
image format/size checks, EXIF date selection, omission of filesystem dates,
metadata stripping, changed-image refusal, malformed visual responses, PDF refusal
by the image client, capability gating and actual JPEG move/undo preserving bytes
and EXIF. Tk checks cover restored folder/model, no automatic scan, image selection
and metadata display. Three Darwin-only native checks are skipped on Windows;
the macOS kernel adapter and process group have not been exercised here.

Final Windows suite: **191 passed, 3 skipped** (only the Darwin-specific checks).
The rebuilt wheel was installed offline into the separate installation-check venv
with pypdf and Pillow. Isolated imports confirmed the installed image/preferences
modules, six packaged categories and readable PNG/ICO/ICNS assets. Dependency
checks, compileall and whitespace checks passed.


## Reproducible local verification and future Mac handoff (2026-11-08)

Added `scripts/verify_local.py` and the Windows double-click entry point
`Verifica SortWeave.cmd`. By default they run only local dependency and synthetic
test checks. Each run uses a new artifact/temp directory and records OS, architecture,
Python/dependency versions, exit codes, durations, JUnit results and skipped-test
reasons. Mac-native tests are counted separately; no manual desktop review is
claimed by the script. Optional installed-model flags run the existing real
Ollama checks. No Actions, hosted runner or model download is involved.

Full Windows local run: dependency check passed, **191 tests passed / 3 Darwin
tests skipped**, real automatic-startup PDF/TXT/MD demo **7/7 passed**, and the
JPEG/PNG EXIF/no-date trial passed with the existing Gemma E4B Q6 model. All
real-model proposals remained unapproved; the text smoke verified unchanged
source hashes and owned-server shutdown. Overall report: passed. Report/logs:
`artifacts/local-check-20261108T165044954033/`.

The actual CMD entry point was also executed, with stdin redirected only to
dismiss its final pause: exit code 0, dependency check passed, **191 passed / 3
skipped**. That default run contains no real-Ollama checks. Separate report:
`artifacts/local-check-20261108T165252047267/`. Compileall and whitespace checks
passed. No file-operation implementation changed in this increment.

`docs/MAC_TESTING.md` now contains installation, automated checks, synthetic
manual confirmation/collision/undo/restart trials, standalone image checks and a
tester report checklist. It remains an unexecuted procedure: no Mac was available,
no macOS run is claimed, and macOS support stays experimental/unverified.

## Real image failures, functional model probe and GUI rename/undo (2026-11-08)

The user reported that actual image analysis left names unchanged. The former
two-fixture direct-client check used only the Gemma E4B Q6 derivative and did not
establish that other installed vision models or the actual image GUI worked.

Reproduced two failures with newly generated images:

- Installed `gemma4:latest` (8B Q4_K_M, Ollama 0.40.15) described a clear receipt
  JPEG as an abstract pattern and returned an empty title. A minimal direct API
  request with the original JPEG also failed recognition, independently of
  SortWeave's resized inference copy. A `vision` metadata flag was insufficient.
- The E4B Q6 derivative read the synthetic house image, but returned incompatible
  evidence and transcript wording. The strict quote check rejected that reply.

Added an in-memory random six-digit image challenge before each model's first
document-image analysis per client/session, plus **Verifica immagini** in the UI.
Only the generated image is used for that probe; the expected code is not included
in the prompt or schema. Explicit verification retries the probe. Failed transports
are not cached as recognition failures. The actual `gemma4:latest` probe failed
and produced the clear UI error without scanning/moving files. The E4B Q6 probe
passed. Neither outcome is an accuracy guarantee for arbitrary images.

Visual response quotes are now extracted from the model's description by code,
with title occurrence and the existing validator still enforced. Empty titles
become clear manual-entry errors instead of unchanged-name successes. PDF text
processing, path rules, confirmation, journaling and undo were not relaxed.

Expanded `scripts/verify_images.py` to use the actual Tk application and five
synthetic images: EXIF-dated JPEG receipt, PNG landscape, transparent uppercase
PNG, tall JPEG list, and 4800×3200 JPEG house. The E4B Q6 model produced five
nonempty, relevant filename proposals, all initially unapproved. Only the EXIF
receipt received a date. All original hashes remained unchanged after analysis.
Computer Use inspected the real successful preview with all five rows, the new
probe button, and the disabled final apply control before approval.

With the explicit `--exercise-moves` test flag, the script approved and moved the
generated receipt through the real GUI callbacks, restarted the app, loaded its
history and undid the move. All source hashes matched again; the dedicated Ollama
process stopped. Report: `artifacts/vision-20261108T170806680981/report.json`.
No personal documents or user preferences were changed by these QA windows.

Windows suite: **203 passed, 3 Darwin-only skipped**. Coverage includes failed
probe blocking before user-image encoding, cache/recheck and network failure,
empty visual titles, deterministic caption quotes, unsupported-title rejection,
UI verification outcomes and minimum-size control geometry.

Five additional untouched fixtures are available for the user at
`demo-work/Immagini-prova-20261108-180930`. The local CMD summary now explains
that default automatic checks do not exercise the user's Ollama model and points
to **Verifica immagini** in the app. No GitHub Actions were used or enabled.

## Default copy, duplicate naming and guarded copy undo (2026-11-08)

The desktop now starts with **Copia (mantieni gli originali)** selected. Explicit
move remains available. Switching modes revokes approvals; the final confirmation
states the mode and exact destinations. Names already occupied on disk or in the
same preview receive `_1`, `_2`, etc. before approval (or visibly on approval for
manual edits), case-insensitively per category. Later collisions still stop the
executor without overwrites or unreviewed renaming.

Added exclusive native output creation, bounded byte copying, fsync, source/output
hash verification and a separate output fingerprint in the journal. Older rows
migrate as moves. Copy undo explicitly deletes only the checked, unchanged output
and leaves the source alone; it blocks on edited/replaced/missing copies. Interrupted
partial outputs remain preserved and ambiguous states block further mutations.
Known complete outputs can be reconciled; unrelated identical replacements cannot.

Full Windows suite: **227 passed, 3 Darwin-only skipped**. New checks cover default
copy and suffixes through real Tk widgets, manual duplicates, mode changes,
different-category names, UTF-16 limits, last-moment creation collisions, unchanged
originals, different output identity, protected-handle undo, modified/replaced/missing
copies, journal failures before/after identity binding/completion, partial-copy
salvage, undo recovery and migration/undo of an old move-only journal. JPEG move
and copy both preserve original bytes and embedded EXIF. The final targeted
copy/image regression run passed **41 tests**, including the salvage recovery update.

The real Ollama/Tk image check also passed on all five generated images using the
installed E4B Q6 model. With `--exercise-copies`, one generated JPEG was approved,
copied while its source stayed in place, then undone from history after restarting.
All original hashes matched again; the owned server stopped. Report:
`artifacts/vision-20261108T173109801354/report.json`.

Computer Use inspected the actual preview with the new Copy/Move radio controls,
copy selected by default and the final apply button disabled before approval.
Geometry checks cover both controls, editing and apply at 900×640 and 1240×850,
including a long vision-error message. Dependency, compileall and whitespace
checks passed. macOS behavior remains unverified; no GitHub Actions were used.

## Consolidation, diagnostics and clean installation (2026-11-09)

Separated Tk-independent review state into `review.py` and widget construction
into `ui_layout.py`. Mode/journal values now use string-compatible enums; the
unused proposal field was removed. Legacy image-option preferences load through
a compatibility mapping and damaged/unreadable preferences produce a warning.
Ruff 0.17.4 is a development-only dependency; formatting/import/unused-code checks
run locally through the existing verification command. Runtime dependencies remain
pypdf and Pillow. No hosted CI was added or invoked.

Added bounded, local diagnostics with incident references, sanitized technical
frames and no raw exception messages, locals, prompts or document bodies. Worker,
callback, history and bootstrap errors now give actionable messages. Unexpected
callbacks revoke approvals and polling continues. Windows has a native startup
dialog fallback if Tk cannot show an error. Busy commands cannot replace active
review state. Retry failures no longer claim success. Ignored formats/subfolders
and allocated duplicate names receive explanations. Known limitations and recovery
actions are catalogued in `docs/ERRORS.md`.

Two additional checks found concrete issues and drove corrections:

- A suffix could exceed the total 240 UTF-16 path limit even when the component
  itself fit. Allocation now respects both limits; already-oversized paths remain
  rejected. The boundary test works with the longer isolated verification paths.
- At 200% Windows font scaling, editor fields could be clipped by the notebook.
  The editor now scrolls and focused fields can be brought fully into view, while
  approval/final apply stay separate. Disabled editing panels collapse during
  background work to leave space for progress/results. Tk geometry checks cover
  100/125/150/200% font scales at 1240×850 and the 900×640 minimum case. These are
  isolated Tk scaling checks, not changes to the user's Windows display settings.

The real image trial initially hit a single synthetic-code recognition miss on
the otherwise working E4B model. Calibration now avoids leading-zero ambiguity
and uses at most two synthetic challenges. It still requires an exact unknown
code; network/incomplete-response errors are not retried/cached as recognition
failures. User document requests are never automatically retried by this probe.
Tests verify blocking before document encoding, bounded attempts and recovery
after one recognition miss. This check still cannot certify arbitrary images.

Final local verification: **257 passed, 3 Darwin-only skipped**, with dependency,
lint and formatting checks all passing. Report:
`artifacts/local-check-20261109T173703423812/report.json`.
New cases include error-family messages, diagnostics privacy/rotation/unwritable
logs, pure review decisions, invalid incoming proposals, damaged preference
migration, startup cleanup and missing-Tk fallback, callback/worker exceptions,
busy-state protection, failed retries, ignored inputs, corrupt history and scale
geometry. Existing copy/move, journal recovery and collision tests remain green.

Real Ollama/Tk text validation passed all seven PDF/TXT/Markdown fixtures after
the refactor. The final visual workflow produced five relevant, unapproved
JPEG/PNG proposals with the existing E4B Q6 model, preserved original hashes, and
passed approval, copy, restart and history undo. Report:
`artifacts/vision-20261109T173330898695/report.json`. Computer Use inspected that
actual preview, the Help button, scrolling editor and default copy controls.

Rebuilt the final wheel and installed it **offline into a new venv whose path
contains spaces**, using an isolated interpreter to prevent checkout imports.
Installation, dependency check and installed smoke all passed. Packaged modules,
six categories and PNG/ICO/ICNS assets were present. The installed package read
PDF text/JPEG EXIF, rendered the actual Tk UI, and performed copy/undo and
move/undo through GUI callbacks on fresh synthetic documents without Ollama.
Report: `artifacts/install-check-20261109T173816623267/report.json`.
Wheel SHA-256: `23159b4a5da859202a63c0034bfe826bc7d11b038ebdb6f428078ef4054687bd`.

Disk-full/selected fault scenarios are injected; no real user disk was filled and
no personal corpus was processed. Windows physical display scaling beyond the
Tk geometry trials, other hardware/models/filesystems, standalone installers and
macOS native behavior remain outside this validation. macOS is experimental.


## Portable application data (2026-11-10)

All SortWeave service data now lives under the application's own `.sortweave/`
directory: portable preferences and diagnostics, plus a keyed workspace journal
and lock for each canonical input folder. Folder selection, analysis and history
create no service files in input directories. State cannot overlap the input,
and an unavailable app-data directory fails without falling back elsewhere.

Legacy journals are transferred automatically on folder reopening. Central backups,
SQLite recovery on copied files, durable manifests and exclusive native publication
precede checked removal of recognized old service files. Unknown files, changed
histories, active old sessions and multiple histories are preserved and block the
transfer. No recursive deletion is used. Preferences from the former profile
location are imported read-only when needed.

Local verification passed **280 tests, 0 failed, 3 Darwin-only skipped**, plus
pip dependency, Ruff lint and formatting checks:
`artifacts/local-check-20261110T085627875249/report.json`.
New coverage includes unchanged input directories through actual Tk analysis,
independent histories for identically named folders, portable preferences/logs,
app-directory write failures, current-directory independence, hard-linked lock
rejection, legacy copy/move undo, WAL recovery, unknown/changed files, publication
collisions, interrupted publication/cleanup and cross-installation Windows locking.

The rebuilt wheel also passed offline installation in a fresh venv and isolated
Tk copy/undo and move/undo checks. The installed package kept its journal centrally
and created no input-side `.sortweave` directories:
`artifacts/install-check-20261110T085811063283/report.json`.
Wheel SHA-256: `78eb800cd2089a01e75c450f367564b944ac195535e81b311563ad5cf32b8b27`.

These checks used only new synthetic data. No personal corpus was reorganized,
no model was downloaded, and GitHub Actions were not used. Ollama inference was
not rerun for this storage change; native macOS validation remains pending.


## Bulk selection, category catalog and concise README (2026-11-10)

The review table now has row checkboxes and a select-all header with unchecked,
checked and mixed states. These represent approval, so clearing a checkbox also
removes the row from the save plan. Bulk validation runs in the background.
Invalid, failed-analysis, excluded and completed rows are skipped. The bottom
`Salva selezionati (N)…` action retains the exact-plan final confirmation;
uncertain-model proposals are summarized there. Edits and mode changes revoke
approvals through the existing rules. Keyboard Space and Ctrl+A are supported.
Tests cover real Tk header invocation, selection changes, exclusions, canceled
confirmation, errors, copy plans and a 100-row duplicate-name batch. Computer Use
observed selection, partial deselection and the four-copy confirmation on a
synthetic preview; that visual session was stopped with Escape, without applying
file operations through it. The later complete automated UI checks passed.

Expanded the packaged catalog from six to 40 categories while keeping the
existing IDs and paths. Custom configurations allow up to 64 categories, with
bounded descriptions and the existing pre-send context budget checks. Wire tests
verify that text/image schemas and payloads contain the entire catalog; oversized
custom lists still fail before document transmission.

The final local check passed **295 tests, 0 failed, 3 Darwin-only skipped**, plus
dependency, lint and formatting checks:
`artifacts/local-check-20261110T093043495418/report.json`.

A real installed E4B Q6 model was checked on the original synthetic demo and ten
additional synthetic documents: **15 expected classifications and dates passed,
plus two expected rejections of files without usable text**. These included
payroll, tax, health, travel, vehicle insurance, cooking, CVs, household/vehicle
maintenance and rent. An earlier run exposed a generic maintenance contract being
classified as household maintenance; descriptions and prompt guidance were
clarified to require the domain explicitly. The final 17-case run passed:
`artifacts/categories-20261110T093131310218/report.json`.
This is a limited text trial with one model, not an accuracy claim for arbitrary
documents or images. No image inference was rerun for this catalog change.

The README is now a short Italian introduction with the existing application
logo, four-step workflow, initial setup, launch and synthetic demo instructions.
Detailed material moved to `docs/USAGE.md`; local links and the logo path were
checked. OCR absence and experimental Mac status are explicit.

The rebuilt package passed an offline fresh-venv installation and isolated Tk
checks including all 40 packaged categories, the global checkbox, copy/undo and
move/undo:
`artifacts/install-check-20261110T093158368254/report.json`.
Wheel SHA-256: `77bfd830e22b1dca4e98bd40f9b49fce36770ae46415c209f06976d332073cf5`.
All new checks used synthetic files inside the project. No models were downloaded
and no GitHub Actions were used. Native Mac validation remains pending.


## English interface, categories and documentation (2026-11-10)

Translated application controls, progress, status, confirmations, Help, diagnostics,
validation errors and the 40 default category paths/descriptions into English.
The README and user-facing guides are in English. The local verification launcher
is now `Verify SortWeave.cmd`. Obsolete ancillary documentation and its references
were removed; documentation links and the README icon path were checked locally.

The internal category identifiers remain stable. New outputs use `Organized/`.
Existing journal entries retain their recorded paths, including the former
`Organizzati/` directory. Five added filesystem regressions check completed and
interrupted legacy copies/moves through recovery and undo, and ensure new plans
cannot target the legacy output directory. No historical path or document is
renamed merely because the interface language changed.

Model prompts request English explanations and descriptions of photographs while
preserving the original language of document titles, transcriptions and excerpts.
Date parsing now recognizes English and Italian full month names. Error assertions
were updated to the English messages without relaxing the underlying file-safety
checks. The final local verification passed **303 tests, 0 failed, 3 Darwin-only
skipped**, with dependency, lint and formatting checks passing:
`artifacts/local-check-20261110T134049246601/report.json`.

The installed E4B Q6 model passed automatic startup and all seven synthetic text
fixtures through actual Tk callbacks, preserving source hashes and stopping its
owned server. Corpus: `artifacts/managed-startup-20261110T133731071576/`.
The same model passed five standalone JPEG/PNG cases with the English prompts,
including English photographic descriptions, original-language readable text,
EXIF date provenance, approval/copy, restart and guarded undo. Report:
`artifacts/vision-20261110T133926586385/report.json`.

The final English wheel passed a fresh offline installation and isolated Tk
checks of packaged categories/assets, the global checkbox, copy/undo and move/undo:
`artifacts/install-check-20261110T134200975281/report.json`.
Wheel SHA-256: `26161767a86e526baf8763611b2fa15c1ef9304f7178385ebef4107d7003c1b6`.
All checks used synthetic documents and existing local models. Native macOS
validation remains pending; no personal documents were reorganized.


## SortWeave, additional formats and Windows launchers (2026-11-10)

Renamed the public package, launcher, interface, scripts, assets and documentation
to SortWeave. Removed the previous launcher and obsolete editable-install/build
metadata. Legacy data paths, preference discovery and the shared lock namespace
remain solely for history/undo compatibility; tests cover legacy central journals
and conflicts between old/new state locations. Existing documents and historical
journals were not renamed. The working checkout directory was not renamed.

The icon was generated for this project using the built-in image tool, then its
background was repaired using only that generated image. The final master and all
exported PNG/ICO/ICNS sizes are fully opaque. Automated tests check the exported
alpha channels and Windows icon resolutions. The export script refuses a master
with transparency holes. Generation/repair prompts are recorded in
`src/sortweave/assets/README.md`.

`Create SortWeave Shortcut.cmd` provides a double-click entry point with visible
success/failure and a final pause. Its PowerShell helper checks required files and
reads back the saved shortcut properties. Windows regressions execute the command
from a different working directory, with spaces in the project path, and check
missing-environment errors. The real shortcut was also executed through a separate
synthetic-demo shortcut: `artifacts/shortcut-launch-20261110T1440395790022/`.
No desktop shortcuts or permanent execution-policy changes were made.

The shared registry now recognizes 30 extensions, including DOCX/XLSX/PPTX/ODT,
UTF-8 text/data, HTML/XML and single-frame WebP/BMP/TIFF/GIF alongside PDF/JPEG/PNG.
Office packages are read in memory with bounded ZIP expansion and protected XML
parsing through defusedxml 0.7.1, the third runtime dependency. No Office application,
formula, macro, script or external resource is executed or fetched. PDF processing
remains text-only. Animations, multipage images, legacy binary/macro-enabled Office
files and encrypted packages are excluded. Tests cover unchanged-byte Office
copy/undo, reading order, hidden/deleted text, empty files, hostile XML/archive
paths, external relationships, macros, structure/text limits and static images.

Final local verification: **358 passed, 0 failed, 3 Darwin-only skipped**, with
pip dependency, Ruff lint and formatting checks passing:
`artifacts/local-check-20261110T143753376775/report.json`.
Native macOS behavior remains unverified.

Real-model format trial: 12 fresh synthetic files, including Word/Excel/PowerPoint
files authored with python-docx/openpyxl/python-pptx in a separate fixture-only
dependency directory. Those authoring tools are not application dependencies.
The installed E4B Q6 model was used through actual Tk callbacks and a private
cloud-disabled Ollama server. An early spreadsheet response selected an extraction
label with unsupported punctuation; the validator rejected it. The prompt now
explains permitted title characters and prefers document content to structural
labels. The validation remains unchanged; its punctuation error is more specific.

In the final trial, 11 proposals were valid automatically. One JSON response used
unsupported excerpts and was still rejected after an explicit retry. Select-all
excluded that row. A manual correction was separately approved, followed by 12
byte-preserving copies and 12 guarded undos. All source hashes were unchanged,
no service directory was created in the input folder, and the owned server stopped.
This is a successful functional fallback/operations test, not a claim that every
model response was correct. Reports, including earlier failures, are retained:
`artifacts/formats-20261110T143142884407/end-to-end-report.json`.
The original seven PDF/TXT/Markdown cases also passed with the final prompt:
`artifacts/managed-startup-20261110T144026804543/`.

The final wheel passed a new offline installation, dependency check and isolated
installed-package smoke test, including DOCX/XML/WebP extraction, packaged assets,
Tk global selection, default copy/undo and explicit move/undo:
`artifacts/install-check-20261110T143822683149/report.json`.
Wheel: `artifacts/dist/sortweave_local-0.1.0-py3-none-any.whl`.
SHA-256: `ade76869211428ddf44a9e74b1e2033c09cdc63654468f562bcc7afbcdc8c3da`.
All checks were local and used synthetic data. No GitHub Actions, model downloads,
repository publication or personal-document operations were performed.


## Final namespace cleanup (2026-11-10)

Supersedes the compatibility-identifier behavior described in the preceding
entry. Source, tests, scripts, documentation, ignore rules and the built package
now use the SortWeave namespace exclusively. The old environment-variable and
user-profile preference fallbacks were removed. The Windows mutex now uses the
SortWeave namespace; older product builds must not run alongside this version.

With the application closed, the existing central application-data directory was
renamed to `.sortweave` within the checkout. All three existing files were verified
byte-for-byte unchanged, including preferences and the operation journal, whose
SQLite integrity check passed. Recorded document paths were not rewritten.
Verification summary: `artifacts/state-rename-check.json`.

Obsolete generated test environments, temporary launcher fixtures and the previous
product distribution were removed. Historical reports remain as evidence of their
respective revisions; absolute paths in logs and local launchers still reflect the
actual checkout directory name. The working checkout directory and Git history
were not renamed or rewritten.

Final local verification: **357 passed, 0 failed, 3 Darwin-only skipped**; dependency,
Ruff lint and formatting checks passed:
`artifacts/local-check-20261110T144536952231/report.json`.
The count decreases by one because three compatibility-specific tests were replaced
by two checks of current application storage and configuration; native filesystem,
recovery and undo regressions still pass. Preferences and diagnostics tests now
verify application-local persistence without the removed profile fallback.

A fresh offline wheel installation, dependency check and installed Tk/file-operation
smoke check passed:
`artifacts/install-check-20261110T144730391532/report.json`.
Wheel SHA-256: `229e82a338e2daa8147b615a7c8830494e448971ee80021e74d80d08091cba2e`.
No GitHub Actions or personal-document operations were used.
