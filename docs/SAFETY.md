# Safety, undo and recovery

## Intended environment

Ordinary local Windows folders controlled by the user, with a trusted local Ollama
installation. SortWeave does not provide an OS sandbox for compromised applications,
kernel code, hostile users on the same account, modified SQLite journals or malicious
Ollama servers. It is not a backup/versioning system.

Document text and model responses are untrusted. The model has no tools. A prompt
can influence a poor suggestion, but cannot supply executable commands or bypass
the path checks and explicit confirmation in the file engine.

Symbolic links, junctions and all filesystem reparse points are excluded. This can
also exclude cloud-backed files/folders; support for synchronized archives is not
claimed. Hard-linked documents are rejected. Network shares and whole-drive roots
are unsupported.

On Windows, file handles deny normal concurrent writes/deletes while reading and moving.
Other software can still modify files before/after those handles are held; the
preview and undo checks detect identity/content/mtime changes. Windows ACLs,
read-only media, antivirus or open editor handles can legitimately block operations.
The app stops and reports the error rather than relaxing its protection.

macOS support is experimental and has not been executed on a Mac in this validation
record. Its locks are advisory: another program can ignore them, and open directory
handles do not deny directory replacement. Exclusive `renameatx_np(RENAME_EXCL)`
prevents replacing an existing destination without a copy/delete fallback.
Identity/content checks surround the rename; an uncertain result remains in the
journal and blocks subsequent mutations until reconciliation. These checks do not
provide the same concurrent-write protection as Windows sharing restrictions.

## Automatically managed Ollama

Normal startup launches an installed Ollama executable as a hidden child process
on a private loopback port. Cloud functionality is disabled only in the copied
child environment and verified through the API before document text or images are sent.
Existing models are reused. Unused-model pruning and request logging are disabled
for the child. SortWeave does not rewrite Ollama configuration, download models or
stop an existing Ollama application/server.

The new server and its model runners belong to a Windows Job Object, closed when
SortWeave exits. The OS also releases that handle on unexpected termination.
Startup errors, cancellation and timeouts clean up the newly created process.
If process ownership cannot be established, startup fails instead of continuing.
The optional `--port` mode uses an externally managed server and leaves it running
on exit; it retains the same cloud-disabled and local-model checks.

On macOS, normal exit stops a dedicated, verified process group. An abrupt kill
of SortWeave can leave its Ollama group running; Windows Job Object crash cleanup
does not apply on that platform. Pre-existing servers are never stopped by name.

## Text PDFs and standalone images

PDFs are only read through text extraction. There is no PDF-to-image conversion,
visual PDF check or PDF OCR fallback. Image inference accepts supported single-frame JPEG, PNG, WebP, BMP, TIFF and GIF files, with a local model reporting vision capability and passing a basic synthetic
random-code image check before its first document-image analysis in the session.
Only the generated challenge is sent for that check; its expected digits are never
included in the prompt/schema. A failed model is reported without silently trying
another one. This check can have false negatives and does not prove correctness
on other images. The original is fingerprinted
again before an in-memory inference copy is created; moving/undoing preserves its
bytes and EXIF. GPS and unnecessary metadata are stripped from the copy sent locally.

The model's visual transcript and suggested title can both be wrong even when
internally consistent. All image proposals need human review. Only valid EXIF
capture/digitization dates can automatically populate an image filename; they are
identified as image dates and do not establish a photographed document's issue date.
If absent, automatic image dates are omitted. Visible dates may be entered manually.

Local preferences store the last model, folder and image-option state, never
document contents or approval state. A stored folder path may itself be sensitive.

## Before applying

Review every selected name, destination and supporting excerpt. Excerpts establish
literal occurrence; they do not prove that a date is an issue date rather than a
due date, or that an instruction-like title is appropriate. The model can still
misclassify documents. Correct the proposal or exclude it.

Name/category edits save only to the in-memory preview as you type; source files
are untouched. Invalid in-progress edits cannot be approved and remain visible
when switching rows. Manually typed category paths have the same traversal,
reserved-name and containment restrictions as configured paths. A user override
does not allow the model to supply arbitrary paths.

Changing an approved row or the copy/move mode revokes approval. The final
confirmation is separate from per-row approval. Duplicate/occupied names receive
`_1`, `_2`, etc. in the preview or on manual approval. The resulting name is visible
before final confirmation. A collision created after approval blocks execution;
there is no automatic overwrite or unreviewed suffix during execution.

## Undo

Undo is per operation and requires confirmation. For a **move**, it is allowed only if:

1. The journal says the move completed and has not been undone.
2. The moved file exists at the recorded destination.
3. Its identity, SHA-256, size and mtime still match the recorded snapshot.
4. The original path is completely free.
5. The paths and directory chain pass the same containment/reparse checks.

If the original is occupied, both files stay where they are. If the moved file was
edited, renamed elsewhere, replaced by an identical copy or removed, undo blocks.
It does not discard edits, overwrite another file, choose another name or recreate
missing contents. Empty folders created by SortWeave are left in place.

**Copy is the default UI mode.** It creates a new file with an exclusive native
create operation and verifies the bytes, leaving the original untouched. Explicit
copy undo removes only this recorded output through the checked Windows handle;
the copy must still match its recorded identity, hash, size and mtime. An edited,
replaced, linked or missing copy blocks undo. The source can have been edited,
renamed or removed independently: it is never restored, deleted or overwritten by
copy undo. macOS removal uses directory-relative unlink with advisory checks and
retains the experimental concurrency limitations stated above.

Copy intent is committed before exclusive creation. The new output identity is
committed before writing, then full content and output identity are verified and
recorded before completion. An interruption before identity binding, a partial
copy or an unexplained replacement remains pending and blocks new mutations.
The partial output is preserved; the app does not auto-delete it or automatically
adopt a foreign identical file. A complete copy with a known identity can be
reconciled after restart. Older journals migrate with existing rows kept as moves.

For a partial-copy interruption, close SortWeave and preserve the journal and
partial output. After identifying the affected paths, the user may move that
partial output to a separate free backup location. If the source still matches
its original fingerprint and the recorded destination is now free, history can
reconcile the absent copy as failed. If the source changed or identity is unclear,
recovery stays blocked. SortWeave never performs this salvage or deletion itself.

Native references: [exclusive creation](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew),
[checked-handle deletion for explicit copy undo](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-file_disposition_info).

## Interrupted operation

The journal is at `<SortWeave directory>/.sortweave/workspaces/<folder-key>/operations.sqlite3`.
**Help and diagnostics** shows the application data directory. Do not delete it
to make an error disappear; it is the only durable record needed for undo.

Open **History** and click **Refresh history** after a restart. Recovery
checks pending operations and records a completed or unperformed move only when
one matching location is unambiguous. Recovery itself never changes documents.
After an uncertain result, repeat the analysis before approving another plan.

If an operation remains ambiguous:

1. Stop using SortWeave on that folder and close the app.
2. Preserve a backup of both relevant files and the entire `.sortweave` directory
   with the app closed. Do not overwrite either candidate file.
3. Inspect both recorded paths and the expected snapshot in the journal using a
   read-only SQLite viewer. Check hashes and identity, not just filenames or sizes.
4. If a new unrelated file occupies one path, move that unrelated file yourself
   to a separate free location only after establishing its identity.
5. Reopen history. If exactly one original matching file can be identified at a
   recorded location, SortWeave can reconcile the pending operation automatically.
6. If neither location contains the original matching file, or identity cannot be
   established, recovery remains a manual task. SortWeave deliberately provides no
   “force undo” or button to mark an uncertain operation successful.

The current MVP blocks **all** new mutations in the workspace when a pending record
is ambiguous. Ordinary blocked undo attempts are logged but are not pending states;
they can be retried after their specific conflict has been resolved.

## Journal privacy and durability

The journal contains filenames, absolute paths, fingerprints, timestamps and
operational errors. It does not contain document bodies, excerpts, model prompts or
model responses. These sensitive document details exist in memory during preview.
Native file metadata and disk/OS caches are outside SortWeave's control.

The journal is not encrypted or tamper-proof, and paths may expose personal data.
Never upload journals from real archives to a public repository. `.gitignore`
excludes application data, legacy per-folder journals, generated demos and local verification artifacts.

Committed intent precedes the rename; committed completion follows it. Process
termination is handled by reconciliation. Power loss, disk corruption, hardware
write-cache behavior and tampering cannot be made harmless by SQLite settings
alone; independent backups are still the user's responsibility.


## Portable service data and legacy transfer

Preferences, diagnostics, locks and journals are stored only below the application
root, independently of the process working directory. Folder selection, analysis
and history never create service files in the input folder. Document outputs
require the existing explicit approval and confirmation flow. The application
root must be writable; failure is reported without choosing another location.

A Windows named mutex keyed to the canonical input path coordinates new app
instances even across separate installations. The central session byte lock also
protects the individual journal. Experimental macOS uses an advisory lock on the
opened input directory descriptor without creating a file there.

For a legacy `.sortweave` folder, migration takes exclusive checked handles to its
recognized files, including the old session lock. It copies them centrally and
recovers any SQLite rollback journal or WAL **only on that central copy**. A
validated standalone backup, a durable migration manifest and an exclusive native
rename precede removal of any old service file. The manifest allows interrupted
publication/cleanup to resume. Foreign files, competing histories, modified old
files, reparse points and multiple hard links block migration; none are deleted.
Only an empty old directory is removed, never recursively. The central backup is
retained for manual recovery. Disk/hardware failures retain the general durability
limits described above; the manifest and journal are not tamper-proof.


## Language and historical destinations

The interface, default category paths and descriptions are in English. New plans
use `Organized/`; existing journal entries under the former `Organizzati/` output
remain valid for recovery and guarded undo. Historical absolute paths and file
names are not rewritten. New plans cannot use the legacy output location.
Document titles and evidence retain their source language; model explanations
and generated descriptions of photographs are requested in English.

## Office and markup extraction

DOCX/XLSX/PPTX/ODT are read as bounded in-memory packages; no Office application,
macro, formula or converter is run. Embedded objects and external relationships
are never executed or fetched. Macro payloads, unsafe/duplicate archive paths,
encryption and excessive expansion are rejected. XML uses defusedxml with DTDs,
entities and external references forbidden, plus byte/node/depth limits.
HTML is text extraction only, without scripts/styles or fetched resources.
Plain text/data formats are treated as untrusted UTF-8 text, not programs.
Partial extraction excludes unsupported visual/layout features and is identified
in the document metadata; it is not a complete rendering of an Office document.
