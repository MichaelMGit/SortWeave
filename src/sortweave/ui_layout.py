"""Tk widgets and styling; review decisions live in review.py."""

import tkinter as tk
from tkinter import ttk

from .icons import apply_icon
from .icons import logo as icon_logo
from .models import FileMode

BG = "#f6f3f7"


INK = "#2e2035"


ACCENT = "#5b214e"


MUTED = "#706373"


BORDER = "#e3dbe6"


def confirm_plan(parent: tk.Tk, title: str, lines: list[str]) -> bool:
    window = tk.Toplevel(parent)
    window.title(title)
    window.geometry("850x440")
    window.minsize(620, 300)
    window.transient(parent)
    window.columnconfigure(0, weight=1)
    window.rowconfigure(1, weight=1)
    ttk.Label(window, text=title, style="Section.TLabel", padding=16).grid(sticky="w")
    body = ttk.Frame(window, padding=(16, 0, 16, 8))
    body.grid(row=1, column=0, sticky="nsew")
    body.columnconfigure(0, weight=1)
    body.rowconfigure(0, weight=1)
    text = tk.Text(body, wrap="word", font=("Segoe UI", 10), padx=12, pady=12, relief="flat")
    text.grid(row=0, column=0, sticky="nsew")
    scroll = ttk.Scrollbar(body, command=text.yview)
    scroll.grid(row=0, column=1, sticky="ns")
    text.configure(yscrollcommand=scroll.set)
    text.insert("1.0", "\n\n".join(lines))
    text.configure(state="disabled")
    result = [False]

    def accept():
        result[0] = True
        window.destroy()

    buttons = ttk.Frame(window, padding=16)
    buttons.grid(row=2, sticky="e")
    ttk.Button(buttons, text="Back to review", command=window.destroy).pack(side="left", padx=8)
    ttk.Button(buttons, text="Confirm operation", style="Accent.TButton", command=accept).pack(
        side="left"
    )
    window.bind("<Escape>", lambda e: window.destroy())
    window.grab_set()
    parent.wait_window(window)
    return result[0]


class LayoutMixin:
    def _checkbox_images(self):
        """Draw small native-scale icons without font-dependent Unicode glyphs."""
        size = max(16, round(float(self.window.tk.call("tk", "scaling")) * 12))
        edge = max(2, size // 9)
        images = {}
        for state in ("unchecked", "checked", "mixed", "disabled"):
            icon = tk.PhotoImage(master=self.window, width=size, height=size)
            border = "#cbd5e1" if state == "disabled" else MUTED
            fill = ACCENT if state in {"checked", "mixed"} else "white"
            icon.put(border, to=(1, 1, size - 1, size - 1))
            icon.put(fill, to=(1 + edge, 1 + edge, size - 1 - edge, size - 1 - edge))
            if state == "mixed":
                icon.put("white", to=(size // 4, size // 2 - 1, size * 3 // 4, size // 2 + 2))
            elif state == "checked":
                for start, end in (((0.23, 0.5), (0.43, 0.7)), ((0.43, 0.7), (0.78, 0.3))):
                    steps = size
                    for step in range(steps + 1):
                        x = round((start[0] + (end[0] - start[0]) * step / steps) * size)
                        y = round((start[1] + (end[1] - start[1]) * step / steps) * size)
                        icon.put("white", to=(x, y, x + edge, y + edge))
            images[state] = icon
        return images

    def _button(self, parent, text, command, **kwargs):
        button = ttk.Button(parent, text=text, command=command, **kwargs)
        self.controls.append(button)
        return button

    def _build(self):
        w = self.window
        apply_icon(w)
        w.title("SortWeave — Organize with confidence")
        w.geometry(
            f"{min(1240, max(900, w.winfo_screenwidth() - 80))}x{min(850, max(640, w.winfo_screenheight() - 140))}"
        )
        w.minsize(900, 640)
        w.configure(bg=BG)
        style = ttk.Style(w)
        style.theme_use("clam")
        style.configure(".", font=("Segoe UI", 10), background=BG, foreground=INK)
        style.configure(
            "TButton",
            padding=(12, 6),
            background="white",
            bordercolor=BORDER,
            lightcolor=BORDER,
            darkcolor=BORDER,
        )
        style.map(
            "TButton", background=[("active", "#eaf0fb")], foreground=[("disabled", "#94a3b8")]
        )
        style.configure("Accent.TButton", background=ACCENT, foreground="white")
        style.map(
            "Accent.TButton",
            background=[("active", "#753063"), ("disabled", "#cbd5e1")],
            foreground=[("disabled", "#64748b")],
        )
        style.configure("Title.TLabel", font=("Segoe UI Semibold", 24))
        style.configure("Section.TLabel", font=("Segoe UI Semibold", 12))
        style.configure("Muted.TLabel", foreground=MUTED)
        style.configure(
            "Card.TFrame",
            background="white",
            bordercolor=BORDER,
            lightcolor=BORDER,
            darkcolor=BORDER,
            relief="solid",
            borderwidth=1,
        )
        style.configure("CardBody.TFrame", background="white")
        style.configure("Card.TLabel", background="white")
        style.configure("CardMuted.TLabel", background="white", foreground=MUTED)
        style.configure("CardTitle.TLabel", background="white", font=("Segoe UI Semibold", 10))
        style.configure(
            "Local.TLabel",
            background="#e5f5ee",
            foreground="#166548",
            padding=(10, 5),
            font=("Segoe UI Semibold", 9),
        )
        style.configure(
            "TEntry",
            padding=(7, 3),
            fieldbackground="white",
            bordercolor=BORDER,
            lightcolor=BORDER,
            darkcolor=BORDER,
        )
        style.configure(
            "TCombobox",
            padding=(7, 3),
            fieldbackground="white",
            bordercolor=BORDER,
            lightcolor=BORDER,
            darkcolor=BORDER,
            arrowsize=12,
        )
        style.map("TEntry", bordercolor=[("focus", ACCENT)])
        style.map(
            "TCombobox", fieldbackground=[("readonly", "white")], bordercolor=[("focus", ACCENT)]
        )
        style.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(0, 0, 0, 0))
        style.configure("TNotebook.Tab", padding=(15, 6), background="#e7edf6", foreground=MUTED)
        style.map(
            "TNotebook.Tab", background=[("selected", "white")], foreground=[("selected", INK)]
        )
        style.configure(
            "SortWeave.Horizontal.TProgressbar",
            troughcolor="#e8edf5",
            background=ACCENT,
            lightcolor=ACCENT,
            darkcolor=ACCENT,
            borderwidth=0,
            thickness=7,
        )
        style.configure("Treeview", rowheight=32, background="white", fieldbackground="white")
        style.configure(
            "Treeview.Heading",
            font=("Segoe UI Semibold", 9),
            padding=(8, 7),
            background="#edf2f9",
            foreground=MUTED,
            relief="flat",
        )
        style.map("Treeview", background=[("selected", ACCENT)], foreground=[("selected", "white")])
        outer = ttk.Frame(w, padding=(20, 10))
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(4, weight=1)
        header = ttk.Frame(outer)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        logo = tk.Canvas(header, width=44, height=44, background=BG, highlightthickness=0)
        logo.pack(side="left", padx=(0, 12))
        self._brand_icon = icon_logo(w)
        logo.create_image(22, 22, image=self._brand_icon)
        brand = ttk.Frame(header)
        brand.pack(side="left")
        ttk.Label(brand, text="SortWeave", style="Title.TLabel").pack(anchor="w")
        ttk.Label(brand, text="Your documents, where they belong.", style="Muted.TLabel").pack(
            anchor="w"
        )
        self._button(header, "Help", self.show_help).pack(side="right", padx=(8, 0))
        ttk.Label(header, text="LOCAL PROCESSING", style="Local.TLabel").pack(side="right")
        self.images_enabled = tk.BooleanVar(value=False)
        self.image_option_label = tk.StringVar(value="Read images")
        self.images_checkbox = ttk.Checkbutton(
            header, textvariable=self.image_option_label, variable=self.images_enabled
        )
        self.images_checkbox.pack(side="right", padx=12)
        setup = ttk.Frame(outer, padding=10, style="Card.TFrame")
        setup.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        source = ttk.Frame(setup, style="CardBody.TFrame")
        source.pack(fill="x", pady=(0, 8))
        self.folder_label = tk.StringVar(value="1  Select a document folder")
        self._button(source, "Choose folder…", self.choose_folder).pack(side="left")
        ttk.Label(source, textvariable=self.folder_label, style="CardMuted.TLabel").pack(
            side="left", padx=14
        )
        tools = ttk.Frame(setup, style="CardBody.TFrame")
        tools.pack(fill="x")
        ttk.Label(tools, text="Local model", style="CardTitle.TLabel").pack(
            side="left", padx=(0, 10)
        )
        self.model = tk.StringVar()
        self.model_box = ttk.Combobox(tools, textvariable=self.model, state="readonly", width=34)
        self.model_box.pack(side="left")
        self._button(tools, "Refresh models", self.refresh_models).pack(side="left", padx=8)
        self._button(tools, "Analyze documents", self.analyze, style="Accent.TButton").pack(
            side="right"
        )
        self.connection = tk.StringVar(value="Checking local Ollama…")
        connection_label = ttk.Label(
            setup, textvariable=self.connection, style="CardMuted.TLabel", wraplength=820
        )
        connection_label.pack(fill="x", pady=(6, 0))
        image_tools = ttk.Frame(setup, style="CardBody.TFrame")
        image_tools.pack(fill="x", pady=(6, 0))
        self.vision_check_button = self._button(
            image_tools, "Test image reading", self.verify_images
        )
        self.vision_check_button.pack(side="left")
        self.vision_feedback = tk.StringVar(value="Test the model before analyzing images.")
        ttk.Label(
            image_tools, textvariable=self.vision_feedback, style="CardMuted.TLabel", wraplength=630
        ).pack(side="left", padx=(12, 0))
        self.progress_frame = ttk.Frame(outer, padding=(10, 8), style="Card.TFrame")
        self.progress_frame.grid(row=3, column=0, sticky="ew", pady=(0, 8))
        self.progress_frame.columnconfigure(0, weight=1)
        self.activity_title = tk.StringVar(value="Document analysis")
        self.activity_detail = tk.StringVar(value="")
        self.progress_count = tk.StringVar(value="")
        self.progress_value = tk.DoubleVar(value=0)
        ttk.Label(
            self.progress_frame, textvariable=self.activity_title, style="CardTitle.TLabel"
        ).grid(row=0, column=0, sticky="w")
        ttk.Label(
            self.progress_frame, textvariable=self.progress_count, style="CardMuted.TLabel"
        ).grid(row=0, column=1, sticky="e", padx=(12, 0))
        self.progress_bar = ttk.Progressbar(
            self.progress_frame,
            variable=self.progress_value,
            maximum=100,
            style="SortWeave.Horizontal.TProgressbar",
        )
        self.progress_bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(6, 4))
        ttk.Label(
            self.progress_frame, textvariable=self.activity_detail, style="CardMuted.TLabel"
        ).grid(row=2, column=0, columnspan=2, sticky="w")
        self.progress_frame.grid_remove()
        self.notebook = ttk.Notebook(outer)
        self.notebook.grid(row=4, column=0, sticky="nsew")
        review = ttk.Frame(self.notebook, padding=10)
        hist = ttk.Frame(self.notebook, padding=14)
        self.notebook.add(review, text="  Preview  ")
        self.notebook.add(hist, text="  History  ")
        review.columnconfigure(0, weight=1)
        self.review_page = review
        review.rowconfigure(0, weight=3, minsize=70)
        review.rowconfigure(1, weight=2, minsize=60)
        self.table = self._tree(
            review,
            ("original", "proposed", "category", "state"),
            ("Original name", "Proposed name", "Destination in Organized", "Status"),
            (230, 330, 260, 150),
            height=5,
            row=0,
        )
        self.check_images = self._checkbox_images()
        self.table.configure(show="tree headings", style="Proposals.Treeview")
        style.configure(
            "Proposals.Treeview",
            indent=0,
            rowheight=max(32, self.check_images["checked"].height() + 8),
        )
        check_width = max(84, round(float(w.tk.call("tk", "scaling")) * 64))
        self.table.column(
            "#0", width=check_width, minwidth=check_width, stretch=False, anchor="center"
        )
        self.table.heading(
            "#0",
            text="All",
            image=self.check_images["unchecked"],
            command=self.toggle_all_proposals,
        )
        self.table.bind("<Button-1>", self._checkbox_click)
        self.table.bind("<space>", self._checkbox_key)
        self.table.bind("<Control-a>", self._check_all_key)
        self.table.bind("<Control-A>", self._check_all_key)
        self.table.bind("<<TreeviewSelect>>", lambda e: self.show_detail())
        self.table.tag_configure("even", background="white")
        self.table.tag_configure("odd", background="#f7f9fd")
        self.table.tag_configure("error", foreground="#a33b32", background="#fff2f1")
        self.table.tag_configure("approved", foreground="#166548", background="#eaf7f0")
        self.table.tag_configure("warning", foreground="#8a580c", background="#fff8e8")
        self.table.tag_configure("excluded", foreground="#8490a2", background="#f1f3f7")
        self.editor_container = ttk.Frame(review)
        self.editor_container.grid(row=1, column=0, sticky="nsew", pady=(6, 4))
        self.editor_container.columnconfigure(0, weight=1)
        self.editor_container.rowconfigure(0, weight=1)
        self.editor_canvas = tk.Canvas(
            self.editor_container, height=110, background=BG, highlightthickness=0
        )
        self.editor_canvas.grid(row=0, column=0, sticky="nsew")
        editor_scroll = ttk.Scrollbar(self.editor_container, command=self.editor_canvas.yview)
        editor_scroll.grid(row=0, column=1, sticky="ns")
        self.editor_canvas.configure(yscrollcommand=editor_scroll.set)
        self.editor_body = ttk.Frame(self.editor_canvas)
        self.editor_body.columnconfigure(0, weight=1)
        self.editor_body.rowconfigure(2, weight=1)
        editor_id = self.editor_canvas.create_window((0, 0), window=self.editor_body, anchor="nw")

        def resize_editor(event=None):
            width = self.editor_canvas.winfo_width()
            height = max(self.editor_canvas.winfo_height(), self.editor_body.winfo_reqheight())
            self.editor_canvas.itemconfigure(editor_id, width=width, height=height)
            self.editor_canvas.configure(scrollregion=(0, 0, width, height))

        self.editor_canvas.bind("<Configure>", resize_editor)
        self.editor_body.bind("<Configure>", resize_editor)
        detail = ttk.Frame(self.editor_body)
        detail.grid(row=0, column=0, sticky="ew")
        ttk.Label(detail, text="Filename").grid(row=0, column=0, sticky="w")
        ttk.Label(detail, text="Category / subfolder (editable)").grid(
            row=0, column=1, sticky="w", padx=(12, 0)
        )
        detail.columnconfigure(0, weight=3)
        detail.columnconfigure(1, weight=2)
        self.filename = tk.StringVar()
        self.filename_entry = ttk.Entry(detail, textvariable=self.filename)
        self.filename_entry.grid(row=1, column=0, sticky="ew", pady=(5, 8))
        self.category = tk.StringVar()
        self.category_box = ttk.Combobox(
            detail, textvariable=self.category, state="normal", values=self.category_values()
        )
        self.category_box.grid(row=1, column=1, sticky="ew", padx=(12, 0), pady=(5, 8))
        for entry in (self.filename_entry, self.category_box):
            entry.bind("<FocusIn>", lambda event: self.reveal_editor(event.widget))
        actions = ttk.Frame(review)
        self.row_actions_frame = actions
        actions.grid(row=2, column=0, sticky="ew", pady=(0, 4))
        for attribute, label, command in (
            ("approve_button", "Approve proposal", self.approve),
            ("exclude_button", "Exclude / include", self.exclude),
            ("retry_button", "Retry analysis", self.retry),
        ):
            button = self._button(actions, label, command)
            button.pack(side="left", padx=(0, 8))
            setattr(self, attribute, button)
        self.review_feedback = tk.StringVar(value="Select a row to edit, approve or exclude it.")
        feedback_label = ttk.Label(
            self.editor_body,
            textvariable=self.review_feedback,
            style="Muted.TLabel",
            wraplength=820,
        )
        feedback_label.grid(row=1, column=0, sticky="ew", pady=(0, 4))
        excerpts = ttk.Frame(self.editor_body)
        excerpts.grid(row=2, column=0, sticky="nsew")
        excerpts.columnconfigure(0, weight=1)
        excerpts.rowconfigure(0, weight=1)
        self.detail = tk.Text(
            excerpts,
            height=3,
            wrap="word",
            font=("Segoe UI", 10),
            relief="flat",
            bg="white",
            fg=INK,
            highlightthickness=1,
            highlightbackground=BORDER,
            padx=12,
            pady=8,
        )
        self.detail.grid(row=0, column=0, sticky="nsew")
        excerpt_scroll = ttk.Scrollbar(excerpts, command=self.detail.yview)
        excerpt_scroll.grid(row=0, column=1, sticky="ns")
        self.detail.configure(yscrollcommand=excerpt_scroll.set)
        self._set_detail(
            "Proposals will appear here. Analysis leaves the original documents in place."
        )
        bottom = ttk.Frame(outer, style="Card.TFrame", padding=(10, 8))
        bottom.grid(row=5, column=0, sticky="ew", pady=(6, 0))
        mode_bar = ttk.Frame(bottom, style="CardBody.TFrame")
        mode_bar.pack(fill="x", pady=(0, 2))
        ttk.Label(mode_bar, text="Operation:", style="CardTitle.TLabel").pack(
            side="left", padx=(0, 10)
        )
        self.operation_mode = tk.StringVar(value=FileMode.COPY)
        self.mode_controls = []
        for label, value in (
            ("Copy (keep originals)", FileMode.COPY),
            ("Move originals", FileMode.MOVE),
        ):
            button = ttk.Radiobutton(
                mode_bar, text=label, variable=self.operation_mode, value=value
            )
            button.pack(side="left", padx=(0, 16))
            self.mode_controls.append(button)
        actions_bar = ttk.Frame(bottom, style="CardBody.TFrame")
        actions_bar.pack(fill="x")
        self.counts = tk.StringVar(value="No proposals")
        ttk.Label(actions_bar, textvariable=self.counts, style="CardMuted.TLabel").pack(side="left")
        self.apply_button = self._button(
            actions_bar,
            "Save selected (0)…",
            self.apply_approved,
            style="Accent.TButton",
        )
        self.apply_button.pack(side="right")
        hist.columnconfigure(0, weight=1)
        hist.rowconfigure(1, weight=1)
        ttk.Label(hist, text="Operations recorded on this computer", style="Section.TLabel").grid(
            row=0, column=0, sticky="w", pady=(0, 10)
        )
        self.history_table = self._tree(
            hist,
            ("id", "when", "state", "original", "destination"),
            ("ID", "Date (UTC)", "Status", "Original", "Destination"),
            (45, 155, 110, 240, 420),
            height=8,
            row=1,
        )
        self.history_table.bind("<<TreeviewSelect>>", lambda e: self.show_history_detail())
        self.history_note = tk.StringVar(value="Select a folder to view its history.")
        ttk.Label(hist, textvariable=self.history_note, style="Muted.TLabel", wraplength=820).grid(
            row=2, column=0, sticky="ew", pady=8
        )
        bar = ttk.Frame(hist)
        bar.grid(row=3, column=0, sticky="ew")
        self._button(bar, "Refresh history", self.refresh_history).pack(side="left")
        self.undo_button = self._button(bar, "Undo selected operation…", self.undo_selected)
        self.undo_button.pack(side="right")
        footer = ttk.Frame(outer)
        footer.grid(row=6, column=0, sticky="ew", pady=(8, 0))
        self.status = tk.StringVar(value="Ready. Choose one folder to analyze.")
        status_label = ttk.Label(
            footer, textvariable=self.status, style="Muted.TLabel", wraplength=700
        )
        status_label.pack(side="left", fill="x", expand=True)
        self.cancel_button = ttk.Button(
            footer, text="Stop analysis", command=self.cancel, state="disabled"
        )
        self.cancel_button.pack(side="right")
        outer.bind(
            "<Configure>",
            lambda event: (
                connection_label.configure(wraplength=max(300, event.width - 24)),
                feedback_label.configure(wraplength=max(300, event.width - 28)),
                status_label.configure(wraplength=max(300, event.width - 200)),
            ),
        )

    def _tree(self, parent, columns, titles, widths, height, *, row):
        frame = ttk.Frame(parent)
        frame.grid(row=row, column=0, sticky="nsew")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        tree = ttk.Treeview(
            frame, columns=columns, show="headings", selectmode="browse", height=height
        )
        for column, title, width in zip(columns, titles, widths):
            tree.heading(column, text=title)
            tree.column(column, width=width, minwidth=45)
        tree.grid(row=0, column=0, sticky="nsew")
        vertical = ttk.Scrollbar(frame, command=tree.yview)
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
        horizontal.grid(row=1, column=0, sticky="ew")
        tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        return tree
