"""Actual Tk widgets wired to the real filesystem engine, without an LLM."""

import threading
import time
import tkinter as tk

import pytest

from sortweave.models import Suggestion
from sortweave.ollama import proposal_for
from sortweave.reader import read_document
from sortweave.ui import App


@pytest.fixture(scope="session")
def tk_session():
    window = tk.Tk()
    window.withdraw()
    yield window
    window.destroy()


@pytest.fixture
def app(root, monkeypatch, tk_session):
    window = tk.Toplevel(tk_session)
    window.withdraw()
    monkeypatch.setattr(App, "refresh_models", lambda self: None)
    ui = App(window, folder=root, port=11434)
    ui.model.set("test:local")
    yield ui
    ui.close()


def settle(app):
    deadline = time.monotonic() + 5
    while app.busy and time.monotonic() < deadline:
        app.window.update()
        time.sleep(0.01)
    assert not app.busy
    app.window.update()


def add_review_row(app, root, key, *, error=None, uncertain=False):
    path = root / f"{key}.txt"
    path.write_text("Bolletta Internet", encoding="utf-8")
    proposal = proposal_for(
        read_document(path),
        Suggestion("Bolletta Internet", "utenze", None, "Testo", ("Bolletta Internet",), uncertain),
    )
    app.review.receive(root, key, path, proposal, error)
    app.render_row(key)
    app.update_counts()
    return proposal


def test_header_checkbox_selects_all_and_deselects_without_writing_documents(app, root):
    rows = [add_review_row(app, root, str(n)) for n in range(3)]
    command = app.table.heading("#0", "command")
    app.table.tk.call(command)
    settle(app)
    assert all(p.approved for p in rows)
    assert str(app.check_images["checked"]) in str(app.table.heading("#0", "image"))
    assert app.apply_button.cget("text") == "Save selected (3)…"
    assert not (root / "Organized").exists()
    app.table.tk.call(command)
    assert not any(p.approved for p in rows)
    assert app.apply_button.instate(["disabled"])
    assert not (root / "Organized").exists()


def test_individual_uncheck_removes_file_from_actual_global_copy_plan(app, root, monkeypatch):
    rows = [add_review_row(app, root, str(n)) for n in range(3)]
    app.toggle_all_proposals()
    settle(app)
    app.toggle_proposal("1")
    assert not rows[1].approved
    assert str(app.check_images["mixed"]) in str(app.table.heading("#0", "image"))
    confirmations = []
    monkeypatch.setattr(
        "sortweave.ui.confirm_plan",
        lambda parent, title, lines: confirmations.append(lines) or True,
    )
    app.apply_button.invoke()
    settle(app)
    assert app.finished == {"0", "2"}
    assert len(app.history_rows) == 2
    assert all((root / f"{n}.txt").exists() for n in range(3))
    assert "1.txt" not in "\n".join(confirmations[0])
    assert app.apply_button.cget("text") == "Save selected (0)…"
    assert str(app.check_images["disabled"]) in str(app.table.item("0", "image"))
    app.toggle_all_proposals()
    settle(app)
    assert rows[1].approved and not rows[0].approved and not rows[2].approved


def test_bulk_selection_skips_problem_rows_and_keeps_exclusions(app, root):
    good = add_review_row(app, root, "good")
    fallback = add_review_row(app, root, "fallback", error="Model failed")
    excluded = add_review_row(app, root, "excluded")
    excluded.excluded = True
    app.render_row("excluded")
    app.review.receive(root, "unreadable", root / "broken.pdf", None, "Unreadable PDF")
    app.render_row("unreadable")
    app.toggle_all_proposals()
    settle(app)
    assert good.approved and not fallback.approved and not excluded.approved and excluded.excluded
    assert "2 rows with issues" in app.status.get()
    assert "Excluded proposals retained: 1" in app.status.get()
    assert app.apply_button.cget("text") == "Save selected (1)…"


def test_edits_revoke_checkbox_and_mode_change_revokes_entire_global_selection(app, root):
    rows = [add_review_row(app, root, str(n)) for n in range(2)]
    app.toggle_all_proposals()
    settle(app)
    app.table.selection_set("0")
    app.show_detail()
    app.filename.set("Corretto.txt")
    assert not rows[0].approved and rows[1].approved
    assert str(app.check_images["unchecked"]) in str(app.table.item("0", "image"))
    assert app.apply_button.cget("text") == "Save selected (1)…"
    app.operation_mode.set("move")
    assert not any(p.approved for p in rows) and app.apply_button.instate(["disabled"])


def test_canceling_global_save_preserves_selection_and_all_sources(app, root, monkeypatch):
    rows = [add_review_row(app, root, str(n), uncertain=True) for n in range(2)]
    app.toggle_all_proposals()
    settle(app)
    confirmations = []
    monkeypatch.setattr(
        "sortweave.ui.confirm_plan",
        lambda parent, title, lines: confirmations.append(lines) and False,
    )
    app.apply_button.invoke()
    assert not app.busy and all(p.approved for p in rows)
    assert not (root / "Organized").exists()
    assert all((root / f"{n}.txt").exists() for n in range(2))
    assert "2 selected proposals" in "\n".join(confirmations[0])


def test_bulk_selection_failure_revokes_partial_selection_and_reports_error(app, root, monkeypatch):
    rows = [add_review_row(app, root, str(n)) for n in range(2)]
    messages = []
    monkeypatch.setattr(
        "sortweave.ui.messagebox.showerror", lambda *args, **kwargs: messages.append(args[1])
    )

    def fail(*args):
        rows[0].approved = True
        raise RuntimeError("PRIVATE_DOCUMENT_BODY")

    monkeypatch.setattr(app.review, "approve_many", fail)
    app.toggle_all_proposals()
    settle(app)
    assert not any(p.approved for p in rows)
    assert messages and "SW-" in messages[0] and "PRIVATE_DOCUMENT_BODY" not in messages[0]
    assert not (root / "Organized").exists() and app.apply_button.instate(["disabled"])


def test_keyboard_space_and_ctrl_a_use_the_same_checkboxes(app, root):
    rows = [add_review_row(app, root, str(n)) for n in range(2)]
    app.window.attributes("-alpha", 0)
    app.window.deiconify()
    app.window.update()
    app.table.selection_set("0")
    app.table.focus_force()
    app.table.event_generate("<KeyPress-space>")
    app.window.update()
    assert rows[0].approved and not rows[1].approved
    app.table.event_generate("<Control-KeyPress-a>")
    settle(app)
    assert all(p.approved for p in rows)
    app.table.event_generate("<Control-KeyPress-a>")
    settle(app)
    assert all(p.approved for p in rows)


def test_approval_is_blocked_while_busy(app, root):
    row = add_review_row(app, root, "one")
    app._busy(True)
    app.toggle_all_proposals()
    app.toggle_proposal("one")
    assert not row.approved and "already in progress" in app.status.get()
    app._busy(False)


def test_full_100_row_batch_can_be_selected_without_any_file_operations(app, root):
    rows = [add_review_row(app, root, str(n)) for n in range(100)]
    app.toggle_all_proposals()
    deadline = time.monotonic() + 30
    while app.busy and time.monotonic() < deadline:
        app.window.update()
        time.sleep(0.01)
    assert not app.busy and all(p.approved for p in rows)
    assert len({p.filename for p in rows}) == 100
    assert app.apply_button.cget("text") == "Save selected (100)…"
    assert not (root / "Organized").exists()


def test_select_analyze_and_history_do_not_create_service_files_in_input(app, root, monkeypatch):
    path = root / "a.txt"
    path.write_text("Bolletta Internet", encoding="utf-8")
    before = path.stat()
    monkeypatch.setattr(
        app.ollama,
        "analyze",
        lambda *args: Suggestion(
            "Bolletta Internet", "utenze", None, "Testo", ("Bolletta Internet",), False
        ),
    )
    app.analyze()
    settle(app)
    app.refresh_history()
    assert len(app.proposals) == 1 and not app.errors
    assert list(root.iterdir()) == [path]
    assert path.read_text(encoding="utf-8") == "Bolletta Internet"
    assert path.stat().st_mtime_ns == before.st_mtime_ns


def test_unexpected_worker_and_callback_errors_are_visible_without_freezing(app, monkeypatch):
    messages = []
    monkeypatch.setattr(
        "sortweave.ui.messagebox.showerror", lambda *args, **kwargs: messages.append(args[1])
    )
    secret = "PRIVATE_DOCUMENT_BODY"
    outcomes = []

    def work():
        raise RuntimeError(secret)

    app._run(work, lambda result, error: outcomes.append(error))
    settle(app)
    assert "SW-" in outcomes[0] and secret not in outcomes[0]

    def callback(result, error):
        raise ValueError(secret)

    app._run(lambda: None, callback)
    settle(app)
    assert messages and "SW-" in messages[-1] and secret not in messages[-1]
    assert app._poll_id and not app.busy
    app._run(lambda: 42, lambda result, error: outcomes.append(result))
    settle(app)
    assert outcomes[-1] == 42


def test_busy_commands_do_not_clear_current_review_or_change_folder(app, root, monkeypatch):
    app.busy = True
    before = app.root
    monkeypatch.setattr(app, "_clear", lambda: pytest.fail("Review cleared during active task"))
    try:
        app.analyze()
        app.set_folder(root)
        app.apply_approved()
        assert app.root == before and "already in progress" in app.status.get()
    finally:
        app.busy = False


def test_retry_failure_never_reports_success_and_original_stays_unchanged(app, root, monkeypatch):
    from sortweave.models import SortWeaveError

    path = root / "bad.txt"
    path.write_text("Bolletta Internet")

    def fail(*args):
        raise SortWeaveError("Modello not available: scegli un altro modello.")

    monkeypatch.setattr(app.ollama, "analyze", fail)
    app.analyze()
    settle(app)
    app.table.selection_set("0")
    app.show_detail()
    app.retry()
    settle(app)
    assert "failed" in app.status.get() and "0" in app.errors
    assert path.read_text() == "Bolletta Internet" and not (root / "Organized").exists()


def test_skipped_formats_and_subfolders_are_reported(app, root, monkeypatch):
    (root / "photo.heic").write_bytes(b"unsupported")
    child = root / "nested"
    child.mkdir()
    (child / "not-scanned.txt").write_text("not scanned")
    app.analyze()
    settle(app)
    assert "No supported files" in app.status.get()
    assert "unsupported files" in app.status.get() and "subfolders" in app.status.get()
    assert not app.proposals


def test_corrupt_history_is_an_actionable_warning(app, root):
    from sortweave.storage import workspace_directory

    database = workspace_directory(root) / "operations.sqlite3"
    database.write_bytes(b"corrupt database fixture")
    app.refresh_history()
    assert "journal" in app.history_note.get() and "SW-" in app.history_note.get()
    assert app.undo_button.instate(["disabled"])


@pytest.mark.parametrize("scaling", [1.333333, 1.666667, 2.0, 2.666667])
def test_primary_controls_fit_at_windows_font_scales(root, tk_session, monkeypatch, scaling):
    old = float(tk_session.tk.call("tk", "scaling"))
    tk_session.tk.call("tk", "scaling", scaling)
    monkeypatch.setattr(App, "refresh_models", lambda self: None)
    window = tk.Toplevel(tk_session)
    window.attributes("-alpha", 0)
    app = App(window, folder=root, port=11434)
    try:
        window.geometry("1240x850")
        window.update()
        for widget in (
            app.apply_button,
            app.vision_check_button,
            app.images_checkbox,
            app.model_box,
            app.filename_entry,
            app.category_box,
            app.approve_button,
            *app.mode_controls,
        ):
            assert widget.winfo_ismapped()
            assert (
                widget.winfo_rootx() + widget.winfo_width()
                <= window.winfo_rootx() + window.winfo_width()
            )
            assert (
                widget.winfo_rooty() + widget.winfo_height()
                <= window.winfo_rooty() + window.winfo_height()
            )
        assert app.filename_entry.winfo_width() > 100
        for widget in (app.filename_entry, app.category_box):
            app.reveal_editor(widget)
            window.update()
            assert (
                widget.winfo_rooty() + widget.winfo_height()
                <= app.editor_canvas.winfo_rooty() + app.editor_canvas.winfo_height()
            )
    finally:
        app.close()
        tk_session.tk.call("tk", "scaling", old)


def test_default_copy_and_automatic_names_preserve_all_originals_and_existing_target(
    app, root, monkeypatch
):
    assert app.operation_mode.get() == "copy"
    originals = {"first.txt": "Bolletta Internet prima", "second.txt": "Bolletta Internet seconda"}
    for name, text in originals.items():
        (root / name).write_text(text)
    base = root / "Organized/Home/Utilities/Bolletta_Internet.txt"
    base.parent.mkdir(parents=True)
    base.write_bytes(b"Existing file must survive")
    monkeypatch.setattr(
        app.ollama,
        "analyze",
        lambda *a: Suggestion(
            "Bolletta Internet", "utenze", None, "Stesso titolo", ("Bolletta Internet",), False
        ),
    )
    plans = []
    monkeypatch.setattr(
        "sortweave.ui.confirm_plan",
        lambda parent, title, lines: plans.append((title, lines)) or True,
    )
    app.analyze()
    settle(app)
    assert {p.filename for p in app.proposals.values()} == {
        "Bolletta_Internet_1.txt",
        "Bolletta_Internet_2.txt",
    }
    for key in app.proposals:
        app.table.selection_set(key)
        app.show_detail()
        app.approve()
    app.apply_approved()
    settle(app)
    assert "copies" in plans[0][0] and "COPY" in plans[0][1][0]
    assert base.read_bytes() == b"Existing file must survive"
    assert all((root / name).read_text() == text for name, text in originals.items())
    assert len(app.finished) == 2 and all(
        row["state"] == "copied" for row in app.history_rows.values()
    )
    app.history_table.selection_set(app.history_table.get_children()[0])
    app.undo_selected()
    settle(app)
    assert "Remove only the created copy" in plans[-1][1][0]
    assert all((root / name).read_text() == text for name, text in originals.items())
    assert len(list(base.parent.glob("Bolletta_Internet_*.txt"))) == 1


def test_manual_duplicate_gets_visible_suffix_on_approval_and_mode_change_revokes_approval(
    app, root, monkeypatch
):
    for name in ("a.txt", "b.txt"):
        (root / name).write_text("Bolletta Internet")
    monkeypatch.setattr(
        app.ollama,
        "analyze",
        lambda *a: Suggestion(
            "Bolletta Internet", "utenze", None, "Stesso titolo", ("Bolletta Internet",), False
        ),
    )
    app.analyze()
    settle(app)
    app.table.selection_set("1")
    app.show_detail()
    app.filename.set(app.proposals["0"].filename)
    app.approve()
    assert app.proposals["1"].filename == "Bolletta_Internet_1.txt"
    assert app.filename.get() == "Bolletta_Internet_1.txt" and app.proposals["1"].approved
    app.operation_mode.set("move")
    assert not any(p.approved for p in app.proposals.values())
    assert (
        app.apply_button.instate(["disabled"])
        and "Operation mode changed" in app.review_feedback.get()
    )


def test_reanalysis_does_not_mark_unapproved_rows_finished_from_past_copies(app, root, monkeypatch):
    (root / "a.txt").write_text("Bolletta Internet")
    monkeypatch.setattr(
        app.ollama,
        "analyze",
        lambda *a: Suggestion(
            "Bolletta Internet", "utenze", None, "Titolo", ("Bolletta Internet",), False
        ),
    )
    monkeypatch.setattr("sortweave.ui.confirm_plan", lambda *args: True)
    app.analyze()
    settle(app)
    app.table.selection_set("0")
    app.show_detail()
    app.approve()
    app.apply_approved()
    settle(app)
    (root / "b.txt").write_text("Bolletta Internet altra")
    monkeypatch.setattr("sortweave.ui.messagebox.askyesno", lambda *args, **kwargs: True)
    app.analyze()
    settle(app)
    app.table.selection_set("1")
    app.show_detail()
    app.approve()
    app.apply_approved()
    settle(app)
    assert app.finished == {"1"}


def test_review_edit_approve_explicit_apply_and_undo(app, root, monkeypatch):
    app.operation_mode.set("move")
    path = root / "one.txt"
    path.write_text("Bolletta Internet")
    monkeypatch.setattr(
        app.ollama,
        "analyze",
        lambda *a: Suggestion(
            "Bolletta Internet", "utenze", None, "Testo esplicito", ("Bolletta Internet",), False
        ),
    )
    confirmations = []
    monkeypatch.setattr("sortweave.ui.confirm_plan", lambda *a: confirmations.append(a[1]) or True)
    app.analyze()
    settle(app)
    assert path.exists() and len(app.proposals) == 1
    app.table.selection_set("0")
    app.show_detail()
    app.approve()
    assert app.proposals["0"].approved
    app.filename.set("Bolletta_corretta.txt")
    assert app.proposals["0"].filename == "Bolletta_corretta.txt"
    assert not app.proposals["0"].approved
    app.approve()
    app.apply_approved()
    settle(app)
    dest = root / "Organized" / "Home" / "Utilities" / "Bolletta_corretta.txt"
    assert dest.exists() and not path.exists() and len(confirmations) == 1
    app.history_table.selection_set(app.history_table.get_children()[0])
    app.undo_selected()
    settle(app)
    assert path.exists() and not dest.exists() and len(confirmations) == 2


def test_final_confirmation_cancel_preserves_files(app, root, monkeypatch):
    path = root / "one.txt"
    path.write_text("Bolletta Internet")
    monkeypatch.setattr(
        app.ollama,
        "analyze",
        lambda *a: Suggestion(
            "Bolletta Internet", "utenze", None, "Testo esplicito", ("Bolletta Internet",), False
        ),
    )
    monkeypatch.setattr("sortweave.ui.confirm_plan", lambda *a: False)
    app.analyze()
    settle(app)
    app.table.selection_set("0")
    app.show_detail()
    app.approve()
    app.apply_approved()
    assert path.exists() and not (root / "Organized").exists()


def test_exclusion_never_applies(app, root, monkeypatch):
    path = root / "one.txt"
    path.write_text("Bolletta Internet")
    monkeypatch.setattr(
        app.ollama,
        "analyze",
        lambda *a: Suggestion(
            "Bolletta Internet", "utenze", None, "Testo esplicito", ("Bolletta Internet",), False
        ),
    )
    app.analyze()
    settle(app)
    app.table.selection_set("0")
    app.show_detail()
    app.approve()
    app.exclude()
    assert app.proposals["0"].excluded and not app.proposals["0"].approved
    assert path.exists()


def test_invalid_response_can_be_corrected_manually(app, root, monkeypatch):
    from sortweave.models import SortWeaveError

    path = root / "one.txt"
    path.write_text("Bolletta Internet")

    def invalid(*args):
        raise SortWeaveError("Risposta non valida")

    monkeypatch.setattr(app.ollama, "analyze", invalid)
    app.analyze()
    settle(app)
    assert len(app.proposals) == 1 and "0" in app.errors
    app.table.selection_set("0")
    app.show_detail()
    assert "Bolletta Internet" in app.detail.get("1.0", "end")
    app.filename.set("Bolletta_Internet.txt")
    app.category.set("Home/Utilities")
    app.approve()
    assert app.proposals["0"].approved and app.proposals["0"].category_id == "utenze"
    assert path.exists()


def test_typing_immediately_revokes_approval(app, root, monkeypatch):
    path = root / "one.txt"
    path.write_text("Bolletta Internet")
    monkeypatch.setattr(
        app.ollama,
        "analyze",
        lambda *a: Suggestion(
            "Bolletta Internet", "utenze", None, "Testo esplicito", ("Bolletta Internet",), False
        ),
    )
    app.analyze()
    settle(app)
    app.table.selection_set("0")
    app.show_detail()
    app.approve()
    assert app.proposals["0"].approved
    app.filename.set("Correzione_non_salvata.txt")
    assert not app.proposals["0"].approved


def test_manual_entry_excluded_row_is_still_validated(app, root, monkeypatch):
    path = root / "one.txt"
    path.write_text("Bolletta Internet")
    monkeypatch.setattr(
        app.ollama,
        "analyze",
        lambda *a: Suggestion(
            "Bolletta Internet", "utenze", None, "Testo esplicito", ("Bolletta Internet",), False
        ),
    )
    monkeypatch.setattr("sortweave.ui.messagebox.showerror", lambda *a, **k: None)
    app.analyze()
    settle(app)
    app.table.selection_set("0")
    app.show_detail()
    app.exclude()
    app.filename.set("../escape.txt")
    assert "0" in app.invalid_forms
    assert "Needs correction" in app.review_feedback.get()
    assert app.proposals["0"].excluded and not app.proposals["0"].approved


def test_autosave_updates_preview_and_approval_still_gates_apply(app, root, monkeypatch):
    path = root / "one.txt"
    path.write_text("Bolletta Internet")
    original = path.read_bytes()
    monkeypatch.setattr(
        app.ollama,
        "analyze",
        lambda *a: Suggestion(
            "Bolletta Internet", "utenze", None, "Testo esplicito", ("Bolletta Internet",), False
        ),
    )
    assert not hasattr(app, "save_button")
    assert app.approve_button.instate(["disabled"])
    assert app.apply_button.instate(["disabled"])
    app.analyze()
    settle(app)
    app.table.selection_set("0")
    app.show_detail()
    assert app.approve_button.instate(["!disabled"])
    app.filename.set("Bolletta_corretta.txt")
    assert app.proposals["0"].filename == "Bolletta_corretta.txt"
    assert "automatically" in app.review_feedback.get()
    assert not app.proposals["0"].approved
    app.approve_button.invoke()
    assert app.proposals["0"].approved
    assert "Proposal approved" in app.review_feedback.get()
    assert "Correzione salvata" not in app.review_feedback.get()
    assert app.approve_button.instate(["disabled"])
    assert app.apply_button.instate(["!disabled"])
    assert "Approved" in app.table.item("0", "values")
    assert path.read_bytes() == original and not (root / "Organized").exists()
    app.filename.set("Altra_correzione.txt")
    assert not app.proposals["0"].approved
    assert app.apply_button.instate(["disabled"])


def test_unreadable_row_cannot_be_edited_or_approved(app, root):
    path = root / "empty.txt"
    path.touch()
    app.analyze()
    settle(app)
    app.table.selection_set("0")
    app.show_detail()
    assert app.approve_button.instate(["disabled"])
    assert app.filename_entry.instate(["disabled"])
    assert app.category_box.instate(["disabled"])
    assert app.retry_button.instate(["!disabled"])
    app.approve_button.invoke()
    assert not app.proposals and path.exists()


def test_custom_category_autosaves_then_applies_and_undoes_safely(app, root, monkeypatch):
    app.operation_mode.set("move")
    path = root / "one.txt"
    path.write_text("Bolletta Internet")
    monkeypatch.setattr(
        app.ollama,
        "analyze",
        lambda *a: Suggestion(
            "Bolletta Internet", "utenze", None, "Testo esplicito", ("Bolletta Internet",), False
        ),
    )
    monkeypatch.setattr("sortweave.ui.confirm_plan", lambda *a: True)
    app.analyze()
    settle(app)
    app.table.selection_set("0")
    app.show_detail()
    assert app.category_box.instate(["!readonly", "!disabled"])
    for category in ("P", "Insurance", "Polizze/", "Insurance/Home"):
        app.category.set(category)
    proposal = app.proposals["0"]
    assert proposal.category_path == "Insurance/Home" and not proposal.approved
    assert "Insurance/Home" in app.category_box.cget("values")
    assert not (root / "Organized").exists()
    app.approve_button.invoke()
    app.apply_button.invoke()
    settle(app)
    destination = root / "Organized" / "Insurance" / "Home" / "Bolletta_Internet.txt"
    assert destination.exists() and not path.exists()
    app.history_table.selection_set(app.history_table.get_children()[0])
    app.undo_selected()
    settle(app)
    assert path.exists() and not destination.exists()


def test_pending_invalid_edit_survives_row_switch_and_cannot_be_approved(app, root, monkeypatch):
    for name in ("first.txt", "second.txt"):
        (root / name).write_text("Bolletta Internet")
    monkeypatch.setattr(
        app.ollama,
        "analyze",
        lambda *a: Suggestion(
            "Bolletta Internet", "utenze", None, "Testo esplicito", ("Bolletta Internet",), False
        ),
    )
    app.analyze()
    settle(app)
    app.table.selection_set("0")
    app.show_detail()
    app.approve()
    app.filename.set("Bolletta_senza_extension")
    assert "0" in app.invalid_forms
    assert not app.proposals["0"].approved
    assert app.approve_button.instate(["disabled"])
    app.table.selection_set("1")
    app.show_detail()
    app.table.selection_set("0")
    app.show_detail()
    assert app.filename.get() == "Bolletta_senza_extension"
    app.filename.set("Bolletta_corretta.txt")
    assert "0" not in app.invalid_forms
    assert app.proposals["0"].filename == "Bolletta_corretta.txt"
    assert app.approve_button.instate(["!disabled"])
    assert (root / "first.txt").exists()


@pytest.mark.parametrize(
    "category",
    ["../fuori", "C:/Windows", "/assoluta", "Casa/../../fuori", "Casa/CON", "Casa\\Utenze"],
)
def test_unsafe_manual_category_is_never_approved(app, root, monkeypatch, category):
    path = root / "one.txt"
    path.write_text("Bolletta Internet")
    monkeypatch.setattr(
        app.ollama,
        "analyze",
        lambda *a: Suggestion(
            "Bolletta Internet", "utenze", None, "Testo esplicito", ("Bolletta Internet",), False
        ),
    )
    app.analyze()
    settle(app)
    app.table.selection_set("0")
    app.show_detail()
    app.approve()
    app.category.set(category)
    assert "0" in app.invalid_forms
    assert not app.proposals["0"].approved
    assert app.approve_button.instate(["disabled"])
    assert app.apply_button.instate(["disabled"])
    assert path.exists() and not (root / "Organized").exists()


@pytest.mark.parametrize("width,height", [(900, 640), (1240, 850)])
def test_final_apply_and_editor_fit_inside_window(app, width, height):
    window = app.window
    window.attributes("-alpha", 0)
    window.geometry(f"{width}x{height}")
    window.deiconify()
    app.status.set(
        "Your changes were saved automatically in the preview. Approve the proposal to include it."
    )
    app.vision_feedback.set(
        "Il modello gemma4:latest advertises vision support but did not read the test image correctly. Select another installed model and use Retry analysis. No personal image was sent during the test."
    )
    window.update()
    for widget in (
        app.apply_button,
        app.approve_button,
        app.filename_entry,
        app.category_box,
        app.cancel_button,
        app.images_checkbox,
        app.vision_check_button,
        *app.mode_controls,
    ):
        assert widget.winfo_ismapped()
        assert widget.winfo_rootx() >= window.winfo_rootx()
        assert widget.winfo_rooty() >= window.winfo_rooty()
        assert (
            widget.winfo_rootx() + widget.winfo_width()
            <= window.winfo_rootx() + window.winfo_width()
        )
        assert (
            widget.winfo_rooty() + widget.winfo_height()
            <= window.winfo_rooty() + window.winfo_height()
        )
    for widget in (app.approve_button, app.filename_entry, app.category_box):
        assert (
            widget.winfo_rooty() + widget.winfo_height()
            <= app.notebook.winfo_rooty() + app.notebook.winfo_height()
        )
    assert app.detail.winfo_height() > 0


def wait_until(app, predicate, timeout=5):
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        app.window.update()
        time.sleep(0.01)
    assert predicate()


def test_progress_counts_completed_files_including_unreadable_ones(app, root, monkeypatch):
    (root / "00-empty.txt").touch()
    (root / "01-first.txt").write_text("Bolletta Internet")
    (root / "02-second.txt").write_text("Bolletta Internet")
    release = threading.Event()
    entered = threading.Event()

    def analyze(*args):
        entered.set()
        assert release.wait(5)
        return Suggestion(
            "Bolletta Internet", "utenze", None, "Testo esplicito", ("Bolletta Internet",), False
        )

    monkeypatch.setattr(app.ollama, "analyze", analyze)
    app.analyze()
    try:
        wait_until(app, lambda: entered.is_set() and app.progress_completed == 1)
        assert app.progress_total == 3
        assert app.progress_value.get() == pytest.approx(100 / 3)
        assert app.progress_count.get() == "1 / 3 files"
        assert "01-first.txt" in app.activity_detail.get()
        assert str(app.progress_bar.cget("mode")) == "determinate"
        assert "0" in app.errors
    finally:
        release.set()
        settle(app)
    assert app.progress_completed == 3 and app.progress_value.get() == 100
    assert not app.progress_frame.winfo_manager()
    assert not (root / "Organized").exists()


def test_cancelled_progress_does_not_jump_to_complete(app, root, monkeypatch):
    for name in ("first.txt", "second.txt", "third.txt"):
        (root / name).write_text("Bolletta Internet")
    entered, release = threading.Event(), threading.Event()

    def analyze(*args):
        entered.set()
        assert release.wait(5)
        return Suggestion(
            "Bolletta Internet", "utenze", None, "Testo esplicito", ("Bolletta Internet",), False
        )

    monkeypatch.setattr(app.ollama, "analyze", analyze)
    app.analyze()
    try:
        wait_until(app, lambda: entered.is_set() and app.progress_total == 3)
        app.cancel()
        assert app.progress_value.get() == 0
    finally:
        release.set()
        settle(app)
    assert app.progress_completed == 1
    assert app.progress_value.get() == pytest.approx(100 / 3)
    assert app.activity_title.get() == "Analysis interrupted"
    assert len(app.proposals) == 1


def test_empty_scan_and_inventory_failure_never_claim_full_progress(app, root, monkeypatch):
    from sortweave.models import SortWeaveError

    app.analyze()
    settle(app)
    assert app.progress_total == 0 and app.progress_value.get() == 0
    assert app.activity_title.get() == "No supported files found"

    def fail(*args):
        raise SortWeaveError("Cartella non leggibile")

    monkeypatch.setattr("sortweave.ui.inventory", fail)
    app.analyze()
    settle(app)
    assert app.progress_value.get() == 0
    assert app.activity_title.get() == "Analysis interrupted"
    assert "Cartella non leggibile" in app.status.get()


def test_new_scan_resets_progress_and_selection_starts_on_a_proposal(app, root, monkeypatch):
    (root / "one.txt").write_text("Bolletta Internet")
    monkeypatch.setattr(
        app.ollama,
        "analyze",
        lambda *args: Suggestion(
            "Bolletta Internet", "utenze", None, "Testo esplicito", ("Bolletta Internet",), False
        ),
    )
    monkeypatch.setattr("sortweave.ui.messagebox.askyesno", lambda *args, **kwargs: True)
    app.analyze()
    settle(app)
    assert app.progress_value.get() == 100 and app.table.selection() == ("0",)
    (root / "two.txt").write_text("Bolletta Internet")
    app.analyze()
    assert app.progress_value.get() == 0
    settle(app)
    assert app.progress_total == 2 and app.progress_completed == 2
    assert app.progress_value.get() == 100


def test_pdf_stays_textual_even_when_image_option_is_enabled(app, root, monkeypatch):
    from sortweave.demo import text_pdf

    (root / "one.pdf").write_bytes(text_pdf(["Bolletta Internet"]))
    app.model_capabilities[app.model.get()] = {"vision"}
    app._model_changed()
    app.images_enabled.set(True)
    monkeypatch.setattr(app.ollama, "analyze_image", lambda *a: pytest.fail("PDF routed to vision"))
    monkeypatch.setattr(
        app.ollama,
        "analyze",
        lambda *a: Suggestion(
            "Bolletta Internet", "utenze", None, "Testo", ("Bolletta Internet",), False
        ),
    )
    app.analyze()
    settle(app)
    assert len(app.proposals) == 1 and not app.errors


def test_last_folder_restores_without_automatically_scanning(
    root, tk_session, monkeypatch, tmp_path
):
    from sortweave.preferences import Preferences, PreferenceStore

    store = PreferenceStore(tmp_path / "saved.json")
    store.save(Preferences("preferred-model", str(root), True))
    monkeypatch.setattr(App, "refresh_models", lambda self: None)
    window = tk.Toplevel(tk_session)
    window.withdraw()
    restored = App(window, port=11434, preferences_path=store.path)
    try:
        assert restored.root == root and not restored.proposals and not restored.busy
        assert restored.preferences.model == "preferred-model"
    finally:
        restored.close()


def test_remembered_model_is_selected_and_image_capability_controls_option(
    root, tk_session, monkeypatch, tmp_path
):
    from sortweave.preferences import Preferences, PreferenceStore

    store = PreferenceStore(tmp_path / "saved.json")
    store.save(Preferences("preferred-model", str(root), True))

    class Client:
        def __init__(self, port, **kwargs):
            self.base = f"http://127.0.0.1:{port}"

        def models(self):
            return ["a-first", "preferred-model"]

        def capabilities(self, model):
            return {"completion", "vision"} if model == "preferred-model" else {"completion"}

    monkeypatch.setattr("sortweave.ui.Ollama", Client)
    window = tk.Toplevel(tk_session)
    window.withdraw()
    app = App(window, port=11434, preferences_path=store.path)
    try:
        window.after_cancel(app._startup_id)
        app.refresh_models()
        settle(app)
        assert app.model.get() == "preferred-model" and app.images_enabled.get()
        assert app.images_checkbox.instate(["!disabled"])
        app.model.set("a-first")
        assert not app.images_enabled.get() and app.images_checkbox.instate(["disabled"])
        assert store.load().model == "a-first"
        app.model.set("preferred-model")
        assert app.images_enabled.get()
    finally:
        app.close()


def test_jpeg_goes_to_vision_and_exif_source_is_shown(app, root, monkeypatch):
    from PIL import Image

    path = root / "image.jpg"
    exif = Image.Exif()
    exif[34665] = {36867: "2024:06:15 12:30:00"}
    with Image.new("RGB", (80, 60), "blue") as image:
        image.save(path, exif=exif)
    app.model_capabilities[app.model.get()] = {"vision"}
    app._model_changed()
    monkeypatch.setattr(
        app.ollama, "analyze", lambda *a: pytest.fail("Image sent to text-only path")
    )
    monkeypatch.setattr(
        app.ollama,
        "analyze_image",
        lambda doc, *a: Suggestion(
            "Immagine blu",
            "immagini",
            doc.date_hint,
            "Verificare la lettura visiva",
            (),
            True,
            doc.date_source,
        ),
    )
    app.analyze()
    settle(app)
    proposal = app.proposals["0"]
    assert proposal.filename == "2024-06-15_Immagine_blu.jpg" and not proposal.approved
    assert "DateTimeOriginal" in app.detail.get("1.0", "end")
    assert path.exists() and not (root / "Organized").exists()


@pytest.mark.parametrize("success", [True, False])
def test_image_verification_button_reports_actual_probe_without_scanning_or_moving(
    app, root, monkeypatch, success
):
    from sortweave.models import SortWeaveError

    warnings = []
    monkeypatch.setattr(
        "sortweave.ui.messagebox.showwarning", lambda *args, **kwargs: warnings.append(args[1])
    )

    app.model_capabilities[app.model.get()] = {"vision"}
    app._model_changed()
    calls = []

    def check(model, *, force):
        calls.append((model, force))
        if not success:
            raise SortWeaveError("Questo modello non legge l'test image: scegline un altro.")

    monkeypatch.setattr(app.ollama, "check_vision", check)
    assert app.vision_check_button.instate(["!disabled"])
    app.vision_check_button.invoke()
    settle(app)
    assert calls == [(app.model.get(), True)]
    assert ("Test passed" if success else "Test failed") in app.vision_feedback.get()
    assert not warnings if success else "non legge" in warnings[0]
    assert not app.proposals and not (root / "Organized").exists()


def test_automatic_startup_loads_models_and_shutdown_owns_runtime(root, monkeypatch, tk_session):
    class Runtime:
        closed = False
        calls = 0

        def ensure_running(self, stop, progress):
            self.calls += 1
            progress("Server locale pronto")
            return 51234

        def close(self):
            self.closed = True

    class Client:
        def __init__(self, port, **kwargs):
            self.base = f"http://127.0.0.1:{port}"

        def models(self):
            assert self.base.endswith(":51234")
            return ["local:installed"]

    runtime = Runtime()
    monkeypatch.setattr("sortweave.ui.LocalRuntime", lambda: runtime)
    monkeypatch.setattr("sortweave.ui.Ollama", Client)
    window = tk.Toplevel(tk_session)
    window.withdraw()
    app = App(window, folder=root)
    try:
        window.after_cancel(app._startup_id)
        app.refresh_models()
        settle(app)
        assert app.model.get() == "local:installed"
        assert "Ollama cloud disabled" in app.connection.get()
        assert runtime.calls == 1 and not runtime.closed
    finally:
        app.close()
    assert runtime.closed


def test_startup_error_is_visible_and_retry_can_succeed(root, monkeypatch, tk_session):
    from sortweave.models import SortWeaveError

    class Runtime:
        calls = 0

        def ensure_running(self, stop, progress):
            self.calls += 1
            if self.calls == 1:
                raise SortWeaveError("Ollama non è installato")
            return 51234

        def close(self):
            pass

    class Client:
        def __init__(self, port, **kwargs):
            self.base = f"http://127.0.0.1:{port}"

        def models(self):
            return ["local:installed"]

    monkeypatch.setattr("sortweave.ui.LocalRuntime", Runtime)
    monkeypatch.setattr("sortweave.ui.Ollama", Client)
    window = tk.Toplevel(tk_session)
    window.withdraw()
    app = App(window, folder=root)
    try:
        window.after_cancel(app._startup_id)
        app.refresh_models()
        settle(app)
        assert "non è installato" in app.connection.get() and app.model.get() == ""
        app.refresh_models()
        settle(app)
        assert app.model.get() == "local:installed"
    finally:
        app.close()


def test_close_during_startup_waits_for_cancellation_then_cleans_up(root, monkeypatch, tk_session):
    from sortweave.models import SortWeaveError

    class Runtime:
        closed = False

        def ensure_running(self, stop, progress):
            stop.wait(2)
            raise SortWeaveError("Avvio interrupted")

        def close(self):
            self.closed = True

    runtime = Runtime()
    monkeypatch.setattr("sortweave.ui.LocalRuntime", lambda: runtime)
    window = tk.Toplevel(tk_session)
    window.withdraw()
    app = App(window, folder=root)
    window.after_cancel(app._startup_id)
    app.refresh_models()
    app.close()
    assert app.close_pending
    deadline = time.monotonic() + 5
    while window.winfo_exists() and time.monotonic() < deadline:
        tk_session.update()
        time.sleep(0.01)
    assert not window.winfo_exists() and runtime.closed
