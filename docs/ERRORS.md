# Messages, warnings and recovery

Analysis does not modify documents. Saving requires approved proposals and final
confirmation of the plan. If a batch stops, completed operations remain recorded;
check **History** before retrying.

| Condition | Application response | Recommended action |
| --- | --- | --- |
| Missing dependencies, unavailable Tk or startup failure | Visible error; Windows provides a native fallback dialog when Tk fails | Complete the README installation with Python 3.13+ and Tcl/Tk |
| Damaged or unreadable preferences | Warning and restored defaults; analysis does not start automatically | Select the model and folder again; check permissions if preferences cannot be saved |
| Missing folder or disconnected drive | Error requesting another folder or drive reconnection | Reconnect the drive or select an accessible folder |
| Command during an active operation | Waiting message; the folder and review are retained | Wait or use Stop analysis when available |
| Empty folder, unsupported formats or subfolders | Empty result with a note about skipped entries | Place supported files directly in the selected folder |
| Corrupt, empty, encrypted or unreadable file | Row marked Cannot analyze with a reason; approval unavailable | Open the file in a reader or provide a supported copy |
| File, page, text, image or file-count limit exceeded | Explicit error without silent truncation | Use a smaller folder, smaller files or shorter text |
| Ollama unavailable or startup timeout | Status message with installation/update advice and Refresh models | Retry from the application; normal use does not require another terminal |
| Cloud features enabled or remote model detected | Analysis blocked before the document is sent | Update Ollama and retry managed startup; --port requires a correctly configured external server |
| Unsupported Office type, macros, encryption or missing package parts | Cannot analyze with a specific reason | Export a non-macro DOCX/XLSX/PPTX/ODT or UTF-8 text copy |
| Unsafe XML/archive or extraction limit exceeded | Extraction refused; no external resources fetched or files extracted | Use a trusted, smaller supported export |
| Empty Office text | No readable body, cell or slide text; embedded images are not read | Export readable text; scanned PDFs still need external OCR |
| Animated or multipage image | Explicit refusal rather than reading only one frame | Supply separate static images |
| Model without vision support | Read images option disabled with an explanation | Select a local vision model |
| Vision model fails the synthetic test | Warning from Test image reading or a row error | Select another model; the application does not switch models automatically |
| One incorrect synthetic-code reading | At most one additional challenge before reporting failure | This does not retry a user document; a passed probe does not establish general image accuracy |
| Incomplete model response, invalid JSON, empty or unsupported title | Manual-entry proposal with an error; no automatic approval | Select another model and Retry analysis, or enter the filename manually |
| Image without a usable EXIF date | Note explaining that no date was added automatically | Review the name; a manually entered date remains the user decision |
| Duplicate destination name | Visible _1, _2 suffix and explanation | Review the final name before approving |
| Unsafe name/path, invalid Unicode or excessive path length | Invalid draft retained; approval blocked | Correct the field or choose a source folder nearer the drive root |
| Destination occupied after approval | Operation blocked without overwrite or hidden renaming | Review the name and plan |
| Source modified or replaced after preview | Copy or move blocked | Analyze and approve the file again |
| Access denied or file in use | Error requesting permissions or closure of other programs | Check History before retrying |
| Full disk or journal failure | Error; partial copies are preserved | Free space, preserve files and journal, and consult the safety guide |
| Unreadable or damaged SQLite journal | History warning with diagnostic reference; no unchecked undo | Preserve .sortweave in the application directory and follow the recovery guide |
| Changed/replaced copy or occupied original path during undo | Undo blocked with an explanation | Preserve all files and resolve the specific conflict manually |
| Interrupted operation with an uncertain outcome | Persistent History warning; new changes blocked | Follow [SAFETY.md](SAFETY.md); no force-undo action is provided |
| Unexpected exception | SW reference; interface errors revoke approvals | Consult Help and diagnostics and check History before retrying |

**Stop analysis** waits for the current document request. Each request has its own
timeout; there is no fixed 120-second limit for the whole batch. Closing waits for
the current operation. Copy/move operations are not canceled midway by that button.
Canceling final confirmation does not apply any operations.

## Local diagnostics and privacy

**Help** explains the workflow and displays the diagnostics.log location alongside
application preferences. The log is created only when needed. It records timestamps,
incident references, error types, OS codes and a bounded list of modules, functions
and line numbers. It excludes raw exception messages, local variables, document
contents, prompts and model responses. The log is bounded to approximately 256 KB,
plus one rotated copy. Logging failure never replaces the original error.

Verification reports use synthetic fixtures. Before sharing reports or screenshots,
check for personal names and paths. Do not share actual documents or operation
journals from a personal archive.

These cases are checked with unit tests, real temporary file operations and Tk
widgets. Disk-full conditions and selected faults are injected; the user drive is
not filled. Native macOS behavior remains experimental until tested on a Mac.

## Application-data storage

| Condition | Behavior | Recommended action |
| --- | --- | --- |
| Application directory is not writable | Explicit warning; no fallback to the analyzed folder | Check free space and permissions in the SortWeave directory |
| Legacy journal is in use | Transfer suspended; original service files retained | Close other SortWeave versions and reopen History |
| Legacy .sortweave contains unknown files or conflicting histories | No automatic removal or merge | Preserve both locations and inspect the data before recovery |
| Transfer interrupted after publication | A central manifest and backup permit verified resumption | Reopen the folder; changed legacy files keep the transfer blocked |
