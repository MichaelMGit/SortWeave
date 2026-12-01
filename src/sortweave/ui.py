import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

from . import operations
from .diagnostics import log_path, record_error
from .feedback import error_message
from .models import FileMode, OperationState, SortWeaveError, Suggestion
from .ollama import Ollama, proposal_for
from .paths import (
    build_plan,
    load_categories,
    validate_root,
)
from .preferences import PreferenceStore
from .reader import inventory, inventory_notice, read_document
from .review import ReviewSession
from .runtime import LocalRuntime
from .storage import data_directory
from .ui_layout import LayoutMixin, confirm_plan


class App(LayoutMixin):
    def __init__(
        self,
        window: tk.Tk,
        *,
        folder: Path | None = None,
        categories_path: Path | None = None,
        port: int | None = None,
        preferences_path: Path | None = None,
    ):
        self.window = window
        self.categories = load_categories(categories_path)
        self.runtime = LocalRuntime() if port is None else None
        self.ollama = Ollama(port if port is not None else 11434)
        self.preference_store = PreferenceStore(preferences_path)
        self.preferences = self.preference_store.load()
        self.loading_preferences = False
        self.model_capabilities = {}
        self.root: Path | None = None
        self.review = ReviewSession(self.categories)
        self.proposals = self.review.proposals
        self.errors = self.review.errors
        self.paths = self.review.paths
        self.finished = self.review.finished
        self.drafts = self.review.drafts
        self.invalid_forms = self.review.invalid_forms
        self.events = queue.Queue()
        self.stop = threading.Event()
        self.busy = False
        self.close_pending = False
        self.destroyed = False
        self.handling_error = False
        self.form_key = None
        self.setting_form = False
        self.controls = []
        self.task_kind = None
        self.progress_total = 0
        self.progress_completed = 0
        self.scan_notice = ""
        self._build()
        if self.preference_store.warning:
            self.status.set(self.preference_store.warning)
        self.window.report_callback_exception = self._callback_error
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self._poll_id = self.window.after(80, self._poll)
        if folder is None and self.preferences.folder:
            try:
                folder = validate_root(Path(self.preferences.folder))
            except (OSError, SortWeaveError):
                self.status.set("The previous folder is unavailable. Choose a folder to begin.")
        if folder:
            self.set_folder(folder)
        self._startup_id = self.window.after(150, self.refresh_models)
        self.filename.trace_add("write", self._form_changed)
        self.category.trace_add("write", self._form_changed)
        self.model.trace_add("write", self._model_changed)
        self.images_enabled.trace_add("write", self._images_changed)
        self.operation_mode.trace_add("write", self._mode_changed)
        self._update_row_actions()

    def category_values(self):
        return list(
            dict.fromkeys(
                [c.path for c in self.categories.values()]
                + [p.category_path for p in self.proposals.values() if p.category_path]
            )
        )

    def category_path(self, proposal):
        return self.review.category_path(proposal)

    def _set_detail(self, text):
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("1.0", text)
        self.detail.configure(state="disabled")

    def _clear(self):
        self.scan_notice = ""
        self.form_key = None
        self.review.clear()
        self.category_box.configure(values=self.category_values())
        self.table.delete(*self.table.get_children())
        self.filename.set("")
        self.category.set("")
        self._set_detail("Select a row to view its explanation and supporting excerpts.")
        self.review_feedback.set(
            "Check the proposals to save; use All to approve eligible rows together. Space toggles a checkbox; Ctrl+A selects all eligible rows."
        )
        self.update_counts()

    def _selected(self):
        selection = self.table.selection()
        return selection[0] if selection else None

    def _update_row_actions(self):
        key = self._selected()
        proposal = self.proposals.get(key)
        editable = (
            not self.busy
            and proposal is not None
            and key not in self.finished
            and key == self.form_key
        )
        for button, enabled in (
            (
                self.approve_button,
                editable
                and key not in self.invalid_forms
                and (not proposal.approved or proposal.excluded),
            ),
            (self.exclude_button, editable),
            (
                self.retry_button,
                not self.busy
                and key in self.paths
                and key not in self.finished
                and bool(self.model.get()),
            ),
            (
                self.apply_button,
                not self.busy
                and any(p.approved and not p.excluded for p in self.proposals.values()),
            ),
        ):
            button.configure(state="normal" if enabled else "disabled")
        self.filename_entry.configure(state="normal" if editable else "disabled")
        self.category_box.configure(state="normal" if editable else "disabled")
        self.images_checkbox.configure(
            state="normal"
            if not self.busy and "vision" in self.model_capabilities.get(self.model.get(), ())
            else "disabled"
        )
        self.vision_check_button.configure(
            state="normal"
            if not self.busy and "vision" in self.model_capabilities.get(self.model.get(), ())
            else "disabled"
        )
        for control in self.mode_controls:
            control.configure(state="disabled" if self.busy else "normal")
        selection = self.history_table.selection()
        undoable = bool(
            selection
            and self.history_rows.get(selection[0], {}).get("state")
            in {OperationState.COPIED, OperationState.MOVED}
        )
        self.undo_button.configure(state="normal" if not self.busy and undoable else "disabled")
        self._update_checks()

    def _update_checks(self):
        candidates = self.review.bulk_candidates()
        selected = sum(
            p.approved and not p.excluded and key not in self.finished
            for key, p in self.proposals.items()
        )
        state = (
            "disabled"
            if self.busy or (not candidates and not selected)
            else "checked"
            if candidates and all(self.proposals[key].approved for key in candidates)
            else "mixed"
            if selected
            else "unchecked"
        )
        self.table.heading("#0", image=self.check_images[state])
        self.apply_button.configure(text=f"Save selected ({selected})…")

    def _checkbox_click(self, event):
        if self.table.identify_column(event.x) == "#0" and self.table.identify_region(
            event.x, event.y
        ) in {"tree", "cell"}:
            key = self.table.identify_row(event.y)
            if key:
                self.toggle_proposal(key)
                return "break"

    def _checkbox_key(self, event):
        key = self._selected()
        if key:
            self.toggle_proposal(key)
        return "break"

    def _check_all_key(self, event):
        self.toggle_all_proposals(select_only=True)
        return "break"

    def toggle_proposal(self, key):
        if not self._ready():
            return
        self.table.focus_set()
        self.table.selection_set(key)
        self.table.focus(key)
        self.show_detail()
        proposal = self.proposals.get(key)
        if (
            proposal is None
            or key in self.finished
            or proposal.excluded
            or key in self.invalid_forms
        ):
            self._review_message(
                "This row cannot be selected. Correct its errors or include the proposal again. Completed operations are available in History."
            )
            return
        if proposal.approved:
            proposal.approved = False
            self.render_row(key)
            self.update_counts()
            self._review_message("Selection cleared: this file will not be saved.")
        else:
            self.approve()

    def toggle_all_proposals(self, *, select_only=False):
        if not self._ready() or not self.root:
            return
        candidates = self.review.bulk_candidates()
        selected = any(p.approved and not p.excluded for p in self.proposals.values())
        all_checked = candidates and all(self.proposals[key].approved for key in candidates)
        if selected and (all_checked or not candidates) and not select_only:
            self.review.revoke_approvals()
            message = "All checkboxes cleared. No files are selected for saving."
        elif not candidates:
            self.status.set(
                "No proposals are eligible for bulk selection. Review rows with errors, correct them or include excluded proposals again."
            )
            return
        else:
            root, mode = self.root, self.operation_mode.get()
            self.status.set("Validating selected proposals…")
            self._run(
                lambda: self.review.approve_many(root, mode),
                self._bulk_approved,
                kind="approval",
            )
            return
        self._refresh_checked_rows(message)

    def _bulk_approved(self, result, error):
        if error:
            self.review.revoke_approvals()
            message = "Bulk selection interrupted; all checkboxes cleared. " + error
        else:
            message = f"Eligible proposals approved: {len(result.approved)}."
            if result.renamed:
                message += f" {len(result.renamed)} names adjusted to avoid duplicates. Review the names in the table."
            attention = len(result.failed) + sum(
                key not in self.finished
                and (key in self.errors or key in self.invalid_forms)
                and (key not in self.proposals or not self.proposals[key].approved)
                for key in result.skipped
            )
            if attention:
                message += f" {attention} rows with issues were omitted from bulk selection. Review them individually."
            excluded = sum(p.excluded for p in self.proposals.values())
            if excluded:
                message += f" Excluded proposals retained: {excluded}."
            message += " Use Save selected… to review the summary and confirm."
        self._refresh_checked_rows(message)
        if error:
            messagebox.showerror("Selection incomplete", message, parent=self.window)

    def _refresh_checked_rows(self, message):
        for key in self.paths:
            self.render_row(key)
        self.show_detail()
        self.update_counts()
        self.status.set(message)
        self._review_message(message)

    def _mode_changed(self, *unused):
        self.review.revoke_approvals()
        for key in self.proposals:
            self.render_row(key)
        self.update_counts()
        self._review_message(
            "Operation mode changed. Review and approve the proposals again. "
            + (
                "The original files will be retained."
                if self.operation_mode.get() == FileMode.COPY
                else "The files will be moved from their original folder."
            )
        )

    def _save_preferences(self):
        try:
            self.preference_store.save(self.preferences)
        except (OSError, SortWeaveError) as exc:
            record_error("preferences_save", exc)
            self.status.set(
                "Preferences could not be saved. Check available space and permissions in the SortWeave application directory. You can continue using SortWeave."
            )

    def _model_changed(self, *unused):
        self.loading_preferences = True
        try:
            capable = "vision" in self.model_capabilities.get(self.model.get(), ())
            self.images_enabled.set(self.preferences.images_enabled if capable else False)
            self.image_option_label.set(
                "Read images" if capable else "Images require a vision model"
            )
            self.vision_feedback.set(
                "Vision model selected. Test its image-reading capability."
                if capable
                else "This model does not advertise image support. Select a vision model."
            )
        finally:
            self.loading_preferences = False
        if self.model.get():
            self.preferences.model = self.model.get()
            self._save_preferences()
        self._update_row_actions()

    def _images_changed(self, *unused):
        if not self.loading_preferences:
            self.preferences.images_enabled = self.images_enabled.get()
            self._save_preferences()

    def _review_message(self, text):
        self.review_feedback.set(text)
        self.status.set(text)

    def _busy(self, value: bool, *, cancellable=False):
        self.busy = value
        for control in self.controls:
            control.configure(state="disabled" if value else "normal")
        self.model_box.configure(state="disabled" if value else "readonly")
        self.category_box.configure(state="disabled" if value else "normal")
        self.filename_entry.configure(state="disabled" if value else "normal")
        self.cancel_button.configure(state="normal" if value and cancellable else "disabled")
        if value:
            self.editor_container.grid_remove()
            self.row_actions_frame.grid_remove()
            self.review_page.rowconfigure(1, minsize=0)
        else:
            self.editor_container.grid()
            self.row_actions_frame.grid()
            self.review_page.rowconfigure(1, minsize=60)
        self._update_row_actions()

    def _start_progress(self, kind):
        self.task_kind = kind
        self.progress_total = 0
        self.progress_completed = 0
        self.progress_value.set(0)
        titles = {
            "analysis": "Scanning folder",
            "approval": "Validating selection",
            "models": "Preparing Ollama",
            "retry": "Analyzing the document again",
            "apply": "Applying changes",
            "undo": "Undoing operation",
        }
        self.activity_title.set(titles.get(kind, "Operation in progress"))
        self.activity_detail.set(
            "Reading the document list…" if kind == "analysis" else "Waiting for completion…"
        )
        self.progress_count.set("")
        self.progress_bar.stop()
        # Animation has no numerical meaning; keep it separate from real completion.
        self.progress_bar.configure(mode="indeterminate", variable="", value=0)
        self.progress_bar.start(12)
        self.progress_frame.grid()

    def _analysis_total(self, total):
        self.progress_total = total
        self.progress_bar.stop()
        self.progress_bar.configure(mode="determinate", variable=self.progress_value)
        self.progress_value.set(0)
        self.activity_title.set("Analyzing documents")
        self.progress_count.set(f"0 / {total} files")

    def _analysis_completed(self, count):
        self.progress_completed = min(count, self.progress_total)
        self.progress_value.set(
            100 * self.progress_completed / self.progress_total if self.progress_total else 0
        )
        self.progress_count.set(f"{self.progress_completed} / {self.progress_total} files")

    def _finish_progress(self, error):
        self.progress_bar.stop()
        self.progress_bar.configure(mode="determinate", variable=self.progress_value)
        if self.task_kind != "analysis":
            self.progress_value.set(100 if not error and not self.stop.is_set() else 0)
        elif error or self.stop.is_set():
            self.progress_value.set(
                100 * self.progress_completed / self.progress_total if self.progress_total else 0
            )
            self.activity_title.set("Analysis interrupted")
        else:
            self.activity_title.set(
                "Analysis complete" if self.progress_total else "No supported files found"
            )
        self.progress_frame.grid_remove()

    def _run(self, work, done, *, cancellable=False, kind="work"):
        if self.busy:
            return
        self.stop.clear()
        self._start_progress(kind)
        self._busy(True, cancellable=cancellable)

        def worker():
            try:
                result = work()
                self.events.put(("done", (done, result, None)))
            except Exception as exc:
                self.events.put(("done", (done, None, error_message(exc, context=kind))))

        threading.Thread(target=worker, daemon=True).start()

    def _poll(self):
        try:
            while True:
                event, value = self.events.get_nowait()
                if event == "row":
                    key, path, proposal, error = value
                    self.review.receive(self.root, key, path, proposal, error)
                    self.render_row(key)
                    self.table.see(key)
                    self.update_counts()
                elif event == "progress":
                    self.status.set(value)
                elif event == "connection":
                    self.connection.set(value)
                    self.activity_detail.set(value)
                elif event == "analysis_total":
                    self._analysis_total(value)
                elif event == "scan_notice":
                    self.scan_notice = value
                elif event == "analysis_file":
                    self.activity_detail.set("Processing: " + value)
                elif event == "analysis_completed":
                    self._analysis_completed(value)
                elif event == "done":
                    callback, result, error = value
                    self._finish_progress(error)
                    self._busy(False)
                    callback(result, error)
                    if (
                        self.task_kind == "analysis"
                        and not self.table.selection()
                        and self.table.get_children()
                    ):
                        first = next(iter(self.proposals), self.table.get_children()[0])
                        self.table.selection_set(first)
                        self.table.see(first)
                        self.show_detail()
                    if self.close_pending:
                        self._destroy()
                        return
        except queue.Empty:
            pass
        except Exception as exc:
            self._callback_error(type(exc), exc, exc.__traceback__)
        if not self.destroyed:
            self._poll_id = self.window.after(80, self._poll)

    def _callback_error(self, exception_type, error, trace):
        reference = record_error("tk_callback", error)
        if self.handling_error or self.destroyed:
            return
        self.handling_error = True
        try:
            self.stop.set()
            self.review.revoke_approvals()
            self._update_row_actions()
            self.status.set(
                f"The interface encountered an error. Check History before retrying and open Help and diagnostics. Reference: {reference}."
            )
            messagebox.showerror("Operation interrupted", self.status.get(), parent=self.window)
        finally:
            self.handling_error = False

    def show_help(self):
        messagebox.showinfo(
            "Help and diagnostics",
            "1. Select a folder and model, then choose Analyze documents.\n"
            "2. Edit and check the proposals. All selects eligible rows together; errors and excluded rows are omitted. Space toggles a checkbox; Ctrl+A selects all eligible rows. Analysis does not modify documents.\n"
            "3. Copy retains originals; Move transfers them. Save selected requires final confirmation.\n"
            "4. Test image reading checks only the model; it does not rename files.\n"
            "5. To undo an operation, select it in History.\n\n"
            "If an error occurs, record the displayed SW reference. The local diagnostic log contains technical information only, without document contents or model responses:\n"
            + str(log_path())
            + "\n\nHistory and settings are stored in the application directory:\n"
            + str(data_directory())
            + "\nNo service files are created in analyzed folders. Preserve this application data to retain operation history and undo. ",
            parent=self.window,
        )

    def _ready(self):
        if self.busy:
            self.status.set(
                "An operation is already in progress. Wait for completion or use Stop analysis when available."
            )
            return False
        return True

    def choose_folder(self):
        selected = filedialog.askdirectory(title="Select a local folder", parent=self.window)
        if selected:
            self.set_folder(Path(selected))

    def set_folder(self, folder: Path):
        if not self._ready():
            return
        try:
            root = validate_root(folder)
            if self.proposals and not messagebox.askyesno(
                "Change folder?",
                "The current proposals will be discarded. Your files will remain in place.",
                parent=self.window,
            ):
                return
            self.root = root
            self.preferences.folder = str(root)
            self.folder_label.set(str(root))
            self._clear()
            self.refresh_history()
            self._save_preferences()
        except (OSError, SortWeaveError) as exc:
            messagebox.showerror(
                "Folder unavailable",
                error_message(exc, context="choose_folder"),
                parent=self.window,
            )

    def refresh_models(self):
        if self.busy:
            return
        self.connection.set(
            "Starting local Ollama automatically…"
            if self.runtime
            else "Checking the local server and installed models…"
        )

        def done(catalog, error):
            models, capabilities = catalog if catalog else ([], {})
            remembered_model = self.preferences.model
            self.model_capabilities = capabilities
            self.model_box.configure(values=models or [])
            if error:
                self.model.set("")
                self.connection.set(error)
            elif not models:
                self.model.set("")
                self.connection.set(
                    "No local GGUF model is installed. Install a model in Ollama, then refresh the list."
                )
            else:
                if self.model.get() not in models:
                    self.model.set(
                        self.preferences.model if self.preferences.model in models else models[0]
                    )
                else:
                    self._model_changed()
                self.connection.set(
                    f"Local only · Ollama cloud disabled · Available models: {len(models)}"
                )
                if remembered_model and remembered_model not in models:
                    self.connection.set(
                        "The saved model is unavailable. An alternative model has been selected; review it before analyzing documents."
                    )

        def work():
            if self.runtime:
                port = self.runtime.ensure_running(
                    self.stop, lambda message: self.events.put(("connection", message))
                )
                self.ollama = Ollama(port)
            client = Ollama(int(self.ollama.base.rsplit(":", 1)[1]), timeout=5)
            models = client.models()
            capabilities = {}
            for model in models:
                try:
                    capabilities[model] = (
                        client.capabilities(model)
                        if hasattr(client, "capabilities")
                        else frozenset()
                    )
                except SortWeaveError:
                    capabilities[model] = frozenset()
            return models, capabilities

        self._run(work, done, kind="models")

    def analyze(self):
        if not self._ready():
            return
        if not self.root or not self.model.get():
            messagebox.showinfo(
                "Setup",
                "Select a folder and an available local model.",
                parent=self.window,
            )
            return
        if self.proposals and not messagebox.askyesno(
            "Repeat analysis?",
            "The current edits and approvals will be discarded.",
            parent=self.window,
        ):
            return
        self._clear()
        root, model, images_enabled = self.root, self.model.get(), self.images_enabled.get()

        def work():
            paths = inventory(root)
            self.events.put(("scan_notice", inventory_notice(root)))
            self.events.put(("analysis_total", len(paths)))
            for n, path in enumerate(paths):
                if self.stop.is_set():
                    break
                self.events.put(("progress", f"Analysis {n + 1}/{len(paths)} · {path.name}"))
                self.events.put(("analysis_file", path.name))
                self._analyze_one(str(n), path, model, images_enabled=images_enabled)
                self.events.put(("analysis_completed", n + 1))
            return len(paths)

        def done(count, error):
            if error:
                self.status.set(error)
            elif self.stop.is_set():
                self.status.set(
                    "Analysis stopped. Original files are unchanged; you can review the results already available."
                )
            elif not count:
                self.status.set(
                    "No supported files found. Use text-based PDF, DOCX, XLSX, PPTX, ODT, text/data, HTML/XML or static images directly in the selected folder. Subfolders are not scanned."
                )
            else:
                self.status.set(
                    f"Analysis complete · {count} documents found, {len(self.proposals)} proposals, {len(self.errors)} issues. Original files are unchanged. "
                    + (
                        "Select rows with issues for resolution details."
                        if self.errors
                        else "Review and approve the proposals."
                    )
                )

            if self.scan_notice and not error:
                self.status.set(self.status.get() + " Note: " + self.scan_notice + ".")

        self._run(work, done, cancellable=True, kind="analysis")

    def verify_images(self):
        model = self.model.get()
        if not model or self.busy:
            return
        self.vision_feedback.set("Testing the model with a synthetic image…")

        def done(result, error):
            self.vision_feedback.set(
                "Test failed. Select another model."
                if error
                else "Test passed. Analyze supported static images and review the proposed names."
            )
            if error:
                messagebox.showwarning("Image-reading test failed", error, parent=self.window)
            self.status.set(
                "Image-reading test failed. Select another model."
                if error
                else "Image-reading test passed. Your files remain in place."
            )

        self._run(lambda: self.ollama.check_vision(model, force=True), done, kind="vision_check")

    def _analyze_one(self, key, path, model, *, images_enabled=False):
        try:
            document = read_document(path)
        except (SortWeaveError, OSError) as exc:
            self.events.put(("row", (key, path, None, str(exc))))
            return
        try:
            if document.media_type == "image":
                if not images_enabled:
                    raise SortWeaveError(
                        "Image reading is disabled. Select a vision model and enable Read images."
                    )
                suggestion = self.ollama.analyze_image(document, model, self.categories)
            else:
                suggestion = self.ollama.analyze(document, model, self.categories)
            proposal = proposal_for(document, suggestion)
            self.events.put(("row", (key, path, proposal, None)))
        except (SortWeaveError, OSError) as exc:
            fallback = "altro" if "altro" in self.categories else next(iter(self.categories))
            suggestion = Suggestion(
                "",
                fallback,
                None,
                f"Analysis unavailable: {exc}\nEnter the filename and category manually, or retry analysis.",
                (),
                True,
            )
            self.events.put(("row", (key, path, proposal_for(document, suggestion), str(exc))))

    def retry(self):
        if not self._ready():
            return
        key = self._selected()
        if not key or key in self.finished or not self.model.get():
            return
        path, model, enabled = self.paths[key], self.model.get(), self.images_enabled.get()

        def done(result, error):
            self.status.set(
                error
                or (
                    "Analysis retry failed. Review the selected row for details, choose another model or complete the fields manually."
                    if key in self.errors
                    else "Analysis retry complete. Review the proposal."
                )
            )
            self.show_detail()

        self._run(
            lambda: self._analyze_one(key, path, model, images_enabled=enabled),
            done,
            cancellable=True,
            kind="retry",
        )

    def render_row(self, key):
        path = self.paths[key]
        p = self.proposals.get(key)
        if p:
            state = (
                "Applied"
                if key in self.finished
                else "Excluded"
                if p.excluded
                else "Needs correction"
                if key in self.invalid_forms
                else "Approved"
                if p.approved
                else "Needs input"
                if key in self.errors
                else "Needs review"
                if p.suggestion.needs_review
                else "Awaiting approval"
            )
            name, category = self.drafts.get(key, (p.filename, self.category_path(p)))
            values = (path.name, name, category, state)
            tags = (
                ("excluded",)
                if p.excluded
                else ("approved",)
                if p.approved
                else ("warning",)
                if key in self.invalid_forms or p.suggestion.needs_review
                else ()
            )
        else:
            values = (path.name, "—", "—", "Cannot analyze")
            tags = ("error",)
        index = self.table.index(key) if self.table.exists(key) else len(self.table.get_children())
        tags = ("odd" if index % 2 else "even",) + tags
        checked = (
            "disabled"
            if not p or p.excluded or key in self.finished or key in self.invalid_forms
            else "checked"
            if p.approved
            else "unchecked"
        )
        image = self.check_images[checked]
        if self.table.exists(key):
            self.table.item(key, values=values, tags=tags, image=image)
        else:
            self.table.insert("", "end", iid=key, values=values, tags=tags, image=image)

    def show_detail(self):
        key = self._selected()
        if key is None:
            self._update_row_actions()
            return
        self.form_key = key
        self.setting_form = True
        try:
            self._show_detail(key)
        finally:
            self.setting_form = False
        self._update_row_actions()
        self.editor_canvas.yview_moveto(0)

    def reveal_editor(self, widget):
        """Keep a focused field reachable even at large Windows font scales."""
        self.window.update_idletasks()
        top = widget.winfo_rooty() - self.editor_body.winfo_rooty()
        height = max(1, self.editor_body.winfo_height())
        first, last = self.editor_canvas.yview()
        viewport = self.editor_canvas.winfo_height()
        if top < first * height:
            self.editor_canvas.yview_moveto(max(0, top / height))
        elif top + widget.winfo_height() > first * height + viewport:
            self.editor_canvas.yview_moveto(
                max(0, (top + widget.winfo_height() - viewport) / height)
            )

    def _form_changed(self, *args):
        if self.setting_form or self.busy:
            return
        key = self.form_key
        if key in self.proposals and key not in self.finished:
            self._sync_form(key)
        self._update_row_actions()

    def _show_detail(self, key):
        p = self.proposals.get(key)
        if not p:
            self.filename.set("")
            self.category.set("")
            self._set_detail(self.errors.get(key, ""))
            self.review_feedback.set(
                "This document cannot be read. Retry analysis after resolving the issue."
            )
            return
        name, category = self.drafts.get(key, (p.filename, self.category_path(p)))
        self.filename.set(name)
        self.category.set(category)
        parts = [p.suggestion.reason]
        if key in self.review.notices:
            parts.insert(0, self.review.notices[key])
        parts.extend(f"{label}: {value}" for label, value in p.document.metadata)
        if p.suggestion.date_source:
            parts.append(
                f"Filename date: {p.suggestion.date} · {p.suggestion.date_source}. Confirm that this is the date you intend to use."
            )
        elif p.document.media_type == "image":
            parts.append("No usable EXIF date is available. No date was added automatically.")
        if p.suggestion.needs_review:
            parts.append("Review required: the model reported uncertainty.")
        parts.extend(f"Excerpt: {q}" for q in p.suggestion.evidence)
        if not p.suggestion.evidence:
            parts.append(
                "Document beginning (partial preview for manual entry):\n" + p.document.text[:800]
            )
        parts.append(
            "Excerpts are untrusted document text. Verify their meaning, dates and references before approving."
        )
        self._set_detail("\n\n".join(parts))
        if key in self.finished:
            self.review_feedback.set(
                "This operation has already been applied. Open History to undo it."
            )
        elif key in self.invalid_forms:
            self.review_feedback.set("Needs correction: " + self.invalid_forms[key])
        elif p.excluded:
            self.review_feedback.set(
                "This proposal is excluded from the plan. Include it again or edit and approve it."
            )
        elif p.approved:
            self.review_feedback.set("Proposal approved. Use Save selected… in the bottom bar.")
        elif key in self.errors:
            self.review_feedback.set(
                "Analysis failed. Review the details below, choose another model and select Retry analysis, or enter a filename manually."
            )
        else:
            self.review_feedback.set(
                "Filename and category changes are saved automatically in the preview. Approve the proposal when they are correct."
            )

    def _sync_form(self, key):
        """Store safe edits immediately; retain invalid in-progress drafts per row."""
        if key not in self.proposals or key in self.finished:
            return False
        result = self.review.edit(self.root, key, self.filename.get(), self.category.get())
        if result.valid:
            self.category_box.configure(values=self.category_values())
        else:
            self._review_message("Needs correction: " + result.error)
        self.render_row(key)
        self.update_counts()
        if result.valid and result.changed:
            self._review_message(
                "Your changes were saved automatically in the preview. Approve the proposal to include it."
            )
        return result.valid

    def approve(self):
        if not self._ready():
            return
        key = self._selected()
        if key not in self.proposals or key in self.finished or not self._sync_form(key):
            return
        p = self.proposals[key]
        p.excluded = False
        try:
            previous = p.filename
            changed = self.review.approve(self.root, key, self.operation_mode.get())
            if changed:
                self.setting_form = True
                try:
                    self.filename.set(p.filename)
                finally:
                    self.setting_form = False
        except (SortWeaveError, OSError) as exc:
            p.approved = False
            messagebox.showerror(
                "Cannot approve proposal",
                error_message(exc, context="approve"),
                parent=self.window,
            )
            self._review_message("Proposal not approved. Resolve the reported issue and try again.")
        else:
            self._review_message(
                (f"Name already in use. Assigned {p.filename}. " if previous != p.filename else "")
                + "Proposal approved. Use Save selected… in the bottom bar."
            )
        self.render_row(key)
        self.update_counts()

    def exclude(self):
        if not self._ready():
            return
        key = self._selected()
        if key in self.proposals and key not in self.finished:
            p = self.proposals[key]
            p.excluded = not p.excluded
            p.approved = False
            self.render_row(key)
            self.update_counts()
            self._review_message(
                "Proposal excluded from the plan."
                if p.excluded
                else "Proposal included again. Review and approve it."
            )

    def update_counts(self):
        approved = sum(p.approved and not p.excluded for p in self.proposals.values())
        excluded = sum(p.excluded for p in self.proposals.values())
        self.counts.set(
            f"{len(self.proposals)} proposals · {approved} selected · {excluded} excluded · {len(self.errors)} errors"
        )
        self._update_row_actions()

    def apply_approved(self):
        if not self._ready():
            return
        try:
            if not self.root:
                raise SortWeaveError("Select a folder.")
            plan = build_plan(
                self.root,
                list(self.proposals.values()),
                self.categories,
                mode=self.operation_mode.get(),
            )
            if not plan:
                raise SortWeaveError("Approve at least one proposal.")
            copying = plan[0].mode == FileMode.COPY
            lines = [
                "COPY: all original files remain in the source folder."
                if copying
                else "MOVE: files are transferred and will no longer remain in the source folder."
            ]
            uncertain = sum(
                p.approved and not p.excluded and p.suggestion.needs_review
                for p in self.proposals.values()
            )
            if uncertain:
                lines.append(
                    f"Warning: {uncertain} selected proposals were flagged as uncertain by the model. Verify names, dates and categories before confirming."
                )
            lines.extend(
                f"{item.source.name}\n→ {item.destination.relative_to(self.root)}" for item in plan
            )
            lines.append(
                "The displayed names are final. If a destination becomes occupied after preview, the operation stops without overwriting it. The batch stops on the first error; check History."
            )
            operation = (
                ("copy" if len(plan) == 1 else "copies")
                if copying
                else ("move" if len(plan) == 1 else "moves")
            )
            if not confirm_plan(self.window, f"Confirm {len(plan)} {operation}", lines):
                return
        except (SortWeaveError, OSError) as exc:
            messagebox.showerror(
                "Cannot apply plan", error_message(exc, context="plan"), parent=self.window
            )
            return
        root = self.root

        def done(result, error):
            self._refresh_history()
            # Invalidate the complete preview, including failures and uncertain commits.
            self.review.mark_applied(list(self.history_rows.values()), plan)
            for row_key in self.proposals:
                self.render_row(row_key)
            self.update_counts()
            message = (
                error
                or result.error
                or f"{('Copies completed' if copying else 'Moves completed')}: {len(result.completed)}. {('Original files retained. ' if copying else '')}Undo is available from History."
            )
            self.status.set(message)
            if error or result.error:
                messagebox.showerror("Batch interrupted", message, parent=self.window)

        self.status.set("Applying the plan…")
        self._run(lambda: operations.apply(root, plan, confirmed=True), done, kind="apply")

    def _refresh_history(self):
        self.history_table.delete(*self.history_table.get_children())
        self.history_rows = {}
        if not self.root:
            return
        try:
            rows, pending = operations.history(self.root)
            self.history_rows = {str(r["id"]): r for r in rows}
            labels = {
                OperationState.MOVED: "Moved",
                OperationState.COPIED: "Copied",
                OperationState.UNDONE: "Undone",
                OperationState.FAILED: "Not performed",
                OperationState.PREPARED: "Recovery required",
                OperationState.UNDO_PREPARED: "Undo uncertain",
            }
            for row in rows:
                self.history_table.insert(
                    "",
                    "end",
                    iid=str(row["id"]),
                    values=(
                        row["id"],
                        row["created"],
                        labels.get(row["state"], row["state"]),
                        Path(row["source"]).name,
                        row["destination"],
                    ),
                )
            self.history_note.set(
                f"{len(rows)} recorded operations."
                if not pending
                else f"WARNING: operations requiring recovery {pending}. New changes are blocked. Preserve the files and journal, open Help and refer to the SAFETY recovery guide in the project."
            )
        except Exception as exc:
            self.history_note.set(error_message(exc, context="history"))
        self._update_row_actions()

    def refresh_history(self):
        if self._ready():
            self._refresh_history()

    def show_history_detail(self):
        self._update_row_actions()
        selection = self.history_table.selection()
        if selection:
            row = self.history_rows[selection[0]]
            self.history_note.set(
                f"{('Copy' if row.get('mode') == FileMode.COPY else 'Move')}: {row['source']} → {row['destination']}\n{row['error'] or 'No errors recorded.'}"
            )

    def undo_selected(self):
        if not self._ready():
            return
        selection = self.history_table.selection()
        if not selection or not self.root:
            self.status.set("Select an operation in History to undo it.")
            return
        row = self.history_rows[selection[0]]
        if row["state"] not in {OperationState.MOVED, OperationState.COPIED}:
            messagebox.showinfo(
                "Undo",
                "Select an operation with Copied or Moved status.",
                parent=self.window,
            )
            return
        lines = (
            [
                f"Remove only the created copy:\n{row['destination']}",
                f"The original remains unchanged:\n{row['source']}",
                "Undo is blocked if the copy has been modified or replaced.",
            ]
            if row.get("mode") == FileMode.COPY
            else [
                f"From: {row['destination']}\nTo: {row['source']}",
                "Undo will be blocked if the file has changed or the original path is occupied.",
            ]
        )
        if not confirm_plan(self.window, "Confirm undo", lines):
            return
        root = self.root

        def done(result, error):
            self._clear()
            self._refresh_history()
            self.status.set(
                error or "Operation undone. Analyze the folder again to create new proposals."
            )
            if error:
                messagebox.showerror("Undo blocked", error, parent=self.window)

        self._run(lambda: operations.undo(root, row["id"], confirmed=True), done, kind="undo")

    def cancel(self):
        self.stop.set()
        self.activity_title.set("Stop requested")
        self.cancel_button.configure(state="disabled")
        self.status.set(
            "Stop requested. Waiting for the current document to finish. A slow model may take time; original files are unchanged during analysis."
        )

    def close(self):
        if self.busy:
            self.close_pending = True
            self.cancel()
            self.status.set("Close requested. Waiting for the current operation to finish.")
        else:
            self._destroy()

    def _destroy(self):
        if self.destroyed:
            return
        self.destroyed = True
        for timer in (self._poll_id, self._startup_id):
            self.window.after_cancel(timer)
        try:
            self.shutdown()
        finally:
            self.window.destroy()

    def shutdown(self):
        if self.runtime:
            self.runtime.close()
