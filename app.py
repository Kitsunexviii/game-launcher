"""Modern dark-mode Tkinter GUI for the Game Detector & Timed Launcher."""

from __future__ import annotations

import ctypes
import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from detector import GameDetector
from launcher import TimedGameLauncher
from models import DetectedProcess, GameEntry
from storage import GameLibraryStore

# Color palette inspired by the reference UI
BG_WINDOW = "#0f111a"
BG_CARD = "#161925"
BG_SURFACE = "#1d2133"
BG_SURFACE_HOVER = "#252a40"
BG_SELECTION = "#2e3566"
BORDER = "#262b3f"

TEXT_PRIMARY = "#eef0f8"
TEXT_SECONDARY = "#9aa2bc"
TEXT_MUTED = "#646c87"

ACCENT_INDIGO = "#5865f2"
ACCENT_INDIGO_HOVER = "#6b77ff"
ACCENT_GREEN = "#23a55a"
ACCENT_GREEN_HOVER = "#2bc069"
ACCENT_RED = "#da373c"
ACCENT_RED_HOVER = "#ea494e"
BADGE_STEAM_FG = "#67e8f9"
BADGE_EXE_FG = "#c4b5fd"

FONT_FAMILY = "Segoe UI"


def _enable_windows_dark_titlebar(window: tk.Tk | tk.Toplevel) -> None:
    """Apply native Windows 10/11 dark titlebar styling when available."""
    try:
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        val = ctypes.c_int(1)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, attr, ctypes.byref(val), ctypes.sizeof(val)
            )
    except Exception:
        pass


def _make_button(
    parent: tk.Widget,
    text: str,
    command,
    bg: str = BG_SURFACE,
    hover_bg: str = BG_SURFACE_HOVER,
    fg: str = TEXT_PRIMARY,
    font: tuple = (FONT_FAMILY, 9, "bold"),
    padx: int = 12,
    pady: int = 6,
    width: int | None = None,
) -> tk.Button:
    btn = tk.Button(
        parent,
        text=text,
        command=command,
        bg=bg,
        fg=fg,
        activebackground=hover_bg,
        activeforeground=fg,
        relief="flat",
        bd=0,
        cursor="hand2",
        font=font,
        padx=padx,
        pady=pady,
        highlightthickness=0,
    )
    if width is not None:
        btn.configure(width=width)

    def _on_enter(_e) -> None:
        if btn["state"] != "disabled":
            btn.configure(bg=hover_bg)

    def _on_leave(_e) -> None:
        if btn["state"] != "disabled":
            btn.configure(bg=bg)

    btn.bind("<Enter>", _on_enter)
    btn.bind("<Leave>", _on_leave)
    btn._default_bg = bg  # type: ignore[attr-defined]
    btn._hover_bg = hover_bg  # type: ignore[attr-defined]
    return btn


class GameEditorDialog(tk.Toplevel):
    """Modal dialog for manually adding or editing a GameEntry."""

    def __init__(self, parent: tk.Tk, title: str, initial: GameEntry | None = None) -> None:
        super().__init__(parent)
        self.title(title)
        self.configure(bg=BG_WINDOW)
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.result: GameEntry | None = None
        self._initial = initial

        _enable_windows_dark_titlebar(self)

        container = tk.Frame(self, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        container.pack(fill="both", expand=True, padx=14, pady=14)

        self.name_var = tk.StringVar(value=initial.name if initial else "")
        self.exe_var = tk.StringVar(value=initial.executable if initial else "")
        self.path_var = tk.StringVar(value=initial.exe_path if initial else "")
        self.method_var = tk.StringVar(value=initial.method if initial else "Exe")
        self.appid_var = tk.StringVar(value=initial.app_id if initial else "")

        self._add_field(container, "Game Name", self.name_var)

        # Full executable path with Browse button
        lbl = tk.Label(
            container, text="Executable Path (.exe)", bg=BG_CARD, fg=TEXT_SECONDARY,
            font=(FONT_FAMILY, 9, "bold"), anchor="w"
        )
        lbl.pack(fill="x", padx=14, pady=(10, 3))
        path_row = tk.Frame(container, bg=BG_CARD)
        path_row.pack(fill="x", padx=14)
        path_entry = tk.Entry(
            path_row, textvariable=self.path_var, bg=BG_SURFACE, fg=TEXT_PRIMARY,
            insertbackground=TEXT_PRIMARY, relief="flat", font=(FONT_FAMILY, 10),
            highlightbackground=BORDER, highlightthickness=1, highlightcolor=ACCENT_INDIGO,
        )
        path_entry.pack(side="left", fill="x", expand=True, ipady=6)
        _make_button(
            path_row, "Browse...", self._browse_exe, padx=10, pady=5
        ).pack(side="left", padx=(8, 0))

        self._add_field(container, "Executable Name (e.g. game.exe)", self.exe_var)

        # Method selector
        lbl_m = tk.Label(
            container, text="Launch Method", bg=BG_CARD, fg=TEXT_SECONDARY,
            font=(FONT_FAMILY, 9, "bold"), anchor="w"
        )
        lbl_m.pack(fill="x", padx=14, pady=(10, 3))
        method_row = tk.Frame(container, bg=BG_CARD)
        method_row.pack(fill="x", padx=14)
        for m in ("Exe", "Steam"):
            rb = tk.Radiobutton(
                method_row,
                text=m,
                value=m,
                variable=self.method_var,
                bg=BG_CARD,
                fg=TEXT_PRIMARY,
                selectcolor=BG_SURFACE,
                activebackground=BG_CARD,
                activeforeground=TEXT_PRIMARY,
                font=(FONT_FAMILY, 10),
            )
            rb.pack(side="left", padx=(0, 16))

        self._add_field(container, "App ID (Steam App ID or Platform ID)", self.appid_var)

        # Action buttons
        btn_row = tk.Frame(container, bg=BG_CARD)
        btn_row.pack(fill="x", padx=14, pady=(16, 14))
        _make_button(
            btn_row, "Cancel", self.destroy, bg=BG_SURFACE, hover_bg=BG_SURFACE_HOVER
        ).pack(side="right")
        _make_button(
            btn_row, "Save Game", self._on_save, bg=ACCENT_INDIGO, hover_bg=ACCENT_INDIGO_HOVER
        ).pack(side="right", padx=(0, 8))

        self.geometry("470x375")
        self.bind("<Return>", lambda _e: self._on_save())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.wait_visibility()
        self.focus_set()

    def _add_field(self, parent: tk.Widget, label: str, var: tk.StringVar) -> tk.Entry:
        tk.Label(
            parent, text=label, bg=BG_CARD, fg=TEXT_SECONDARY,
            font=(FONT_FAMILY, 9, "bold"), anchor="w"
        ).pack(fill="x", padx=14, pady=(10, 3))
        entry = tk.Entry(
            parent, textvariable=var, bg=BG_SURFACE, fg=TEXT_PRIMARY,
            insertbackground=TEXT_PRIMARY, relief="flat", font=(FONT_FAMILY, 10),
            highlightbackground=BORDER, highlightthickness=1, highlightcolor=ACCENT_INDIGO,
        )
        entry.pack(fill="x", padx=14, ipady=6)
        return entry

    def _browse_exe(self) -> None:
        chosen = filedialog.askopenfilename(
            parent=self,
            title="Select Game Executable",
            filetypes=[("Executables", "*.exe"), ("All files", "*.*")],
        )
        if chosen:
            self.path_var.set(chosen)
            exe_name = os.path.basename(chosen)
            self.exe_var.set(exe_name)
            if not self.name_var.get().strip():
                stem = os.path.splitext(exe_name)[0].replace("_", " ").replace("-", " ")
                self.name_var.set(stem.strip())

    def _on_save(self) -> None:
        name = self.name_var.get().strip()
        exe_path = self.path_var.get().strip()
        executable = self.exe_var.get().strip() or (os.path.basename(exe_path) if exe_path else "")
        method = self.method_var.get().strip() or "Exe"
        app_id = self.appid_var.get().strip()

        if not name:
            messagebox.showwarning("Missing Name", "Please enter a Game Name.", parent=self)
            return
        if not executable and not app_id:
            messagebox.showwarning(
                "Missing Details",
                "Please provide an Executable / Path or an App ID.",
                parent=self,
            )
            return

        if self._initial:
            self.result = GameEntry(
                id=self._initial.id,
                name=name,
                executable=executable,
                method=method,
                app_id=app_id,
                exe_path=exe_path,
            )
        else:
            self.result = GameEntry(
                name=name,
                executable=executable,
                method=method,
                app_id=app_id,
                exe_path=exe_path,
            )
        self.destroy()


class RunningAppsDialog(tk.Toplevel):
    """Modal dialog showing all visible running applications to capture as a game."""

    def __init__(self, parent: tk.Tk, apps: list[DetectedProcess]) -> None:
        super().__init__(parent)
        self.title("Pick Running Application")
        self.configure(bg=BG_WINDOW)
        self.transient(parent)
        self.grab_set()
        self.result: DetectedProcess | None = None
        self._apps = apps

        _enable_windows_dark_titlebar(self)

        card = tk.Frame(self, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        card.pack(fill="both", expand=True, padx=14, pady=14)

        tk.Label(
            card,
            text="Select a running app to capture its Game Name, Executable, Method, and App ID:",
            bg=BG_CARD,
            fg=TEXT_SECONDARY,
            font=(FONT_FAMILY, 9),
            anchor="w",
        ).pack(fill="x", padx=12, pady=(12, 8))

        cols = ("name", "executable", "method", "app_id")
        self.tree = ttk.Treeview(card, columns=cols, show="headings", selectmode="browse")
        self.tree.heading("name", text="GAME NAME")
        self.tree.heading("executable", text="EXECUTABLE")
        self.tree.heading("method", text="METHOD")
        self.tree.heading("app_id", text="APP ID")
        self.tree.column("name", width=230, anchor="w")
        self.tree.column("executable", width=160, anchor="w")
        self.tree.column("method", width=70, anchor="center")
        self.tree.column("app_id", width=110, anchor="w")

        for idx, app in enumerate(apps):
            self.tree.insert(
                "", "end", iid=str(idx),
                values=(app.name, app.executable, app.method, app.app_id or "—"),
            )
        if apps:
            self.tree.selection_set("0")

        self.tree.pack(fill="both", expand=True, padx=12, pady=(0, 10))
        self.tree.bind("<Double-1>", lambda _e: self._on_capture())

        btns = tk.Frame(card, bg=BG_CARD)
        btns.pack(fill="x", padx=12, pady=(0, 12))
        _make_button(btns, "Cancel", self.destroy).pack(side="right")
        _make_button(
            btns, "Capture Selected", self._on_capture,
            bg=ACCENT_INDIGO, hover_bg=ACCENT_INDIGO_HOVER,
        ).pack(side="right", padx=(0, 8))

        self.geometry("640x380")
        self.bind("<Escape>", lambda _e: self.destroy())

    def _on_capture(self) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        idx = int(sel[0])
        self.result = self._apps[idx]
        self.destroy()


class GameLauncherApp(tk.Tk):
    """Main desktop window for Game Detector & Timed Launcher."""

    def __init__(self) -> None:
        super().__init__()
        self.title("Game Detector & Timed Launcher")
        self.configure(bg=BG_WINDOW)
        self.geometry("1180x690")
        self.minsize(980, 600)

        self.store = GameLibraryStore()
        self.detector = GameDetector()
        self.launcher = TimedGameLauncher()

        self.active_detected: DetectedProcess | None = None
        self.method_filter = "All"
        self.queue_ids: list[str] = []
        self.auto_detect_var = tk.BooleanVar(value=True)
        self.search_var = tk.StringVar(value="")
        self.duration_hours_var = tk.StringVar(value="0")
        self.duration_mins_var = tk.StringVar(value="30")
        self.status_var = tk.StringVar(value="Ready.")

        self._configure_ttk_styles()
        self._build_ui()
        _enable_windows_dark_titlebar(self)

        self.search_var.trace_add("write", lambda *_: self.refresh_library_table())
        self.refresh_library_table()
        self.refresh_queue_ui()
        self.scan_active_game(silent=True)

        self.after(3000, self._poll_detector_loop)
        self.after(500, self._tick_timer_loop)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _configure_ttk_styles(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")

        style.configure(
            "Treeview",
            background=BG_CARD,
            foreground=TEXT_PRIMARY,
            fieldbackground=BG_CARD,
            borderwidth=0,
            rowheight=32,
            font=(FONT_FAMILY, 9),
        )
        style.map(
            "Treeview",
            background=[("selected", BG_SELECTION)],
            foreground=[("selected", TEXT_PRIMARY)],
        )
        style.configure(
            "Treeview.Heading",
            background=BG_CARD,
            foreground=TEXT_MUTED,
            relief="flat",
            borderwidth=0,
            font=(FONT_FAMILY, 8, "bold"),
            padding=(8, 8),
        )
        style.map("Treeview.Heading", background=[("active", BG_SURFACE)])

        style.configure(
            "Dark.Vertical.TScrollbar",
            gripcount=0,
            background=BG_SURFACE,
            darkcolor=BG_SURFACE,
            lightcolor=BG_SURFACE,
            troughcolor=BG_CARD,
            bordercolor=BG_CARD,
            arrowcolor=TEXT_MUTED,
        )

    def _build_ui(self) -> None:
        # ── Top Active Game Detector Bar ──────────────────────────────────────
        top_card = tk.Frame(self, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        top_card.pack(fill="x", padx=14, pady=(14, 10))

        left_det = tk.Frame(top_card, bg=BG_CARD)
        left_det.pack(side="left", fill="x", expand=True, padx=14, pady=10)

        det_header = tk.Frame(left_det, bg=BG_CARD)
        det_header.pack(fill="x")
        self.det_dot = tk.Label(
            det_header, text="●", bg=BG_CARD, fg=TEXT_MUTED, font=(FONT_FAMILY, 10)
        )
        self.det_dot.pack(side="left", padx=(0, 6))
        tk.Label(
            det_header, text="Active Game Detector", bg=BG_CARD, fg=TEXT_PRIMARY,
            font=(FONT_FAMILY, 10, "bold"),
        ).pack(side="left")
        self.det_badge = tk.Label(
            det_header, text="Idle", bg=BG_SURFACE, fg=TEXT_MUTED,
            font=(FONT_FAMILY, 8, "bold"), padx=8, pady=1,
        )
        self.det_badge.pack(side="left", padx=(10, 0))

        self.det_info_lbl = tk.Label(
            left_det,
            text="No active game detected yet. Launch a game or click 'Pick Running App...'.",
            bg=BG_CARD,
            fg=TEXT_SECONDARY,
            font=(FONT_FAMILY, 9),
            anchor="w",
        )
        self.det_info_lbl.pack(fill="x", pady=(4, 0))

        right_det = tk.Frame(top_card, bg=BG_CARD)
        right_det.pack(side="right", padx=14, pady=10)

        _make_button(right_det, "Scan Now", self.scan_active_game).pack(side="left", padx=(0, 6))
        _make_button(
            right_det, "Pick Running App...", self.open_running_apps_picker
        ).pack(side="left", padx=(0, 6))
        self.capture_btn = _make_button(
            right_det, "+ Capture & Save", self.capture_active_game,
            bg=ACCENT_INDIGO, hover_bg=ACCENT_INDIGO_HOVER,
        )
        self.capture_btn.pack(side="left")

        # ── Main Two-Column Content Area ──────────────────────────────────────
        body = tk.Frame(self, bg=BG_WINDOW)
        body.pack(fill="both", expand=True, padx=14, pady=(0, 8))
        body.columnconfigure(0, weight=20, uniform="cols")
        body.columnconfigure(1, weight=10, uniform="cols")
        body.rowconfigure(0, weight=1)

        # ── Left Card: Games Library ──────────────────────────────────────────
        lib_card = tk.Frame(body, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        lib_card.grid(row=0, column=0, sticky="nsew", padx=(0, 10))

        # Library header
        lib_hdr = tk.Frame(lib_card, bg=BG_CARD)
        lib_hdr.pack(fill="x", padx=14, pady=(12, 8))
        tk.Label(
            lib_hdr, text="Games Library", bg=BG_CARD, fg=TEXT_PRIMARY,
            font=(FONT_FAMILY, 12, "bold"),
        ).pack(side="left")
        self.count_lbl = tk.Label(
            lib_hdr, text="Showing 0 / 0", bg=BG_CARD, fg=TEXT_MUTED,
            font=(FONT_FAMILY, 9),
        )
        self.count_lbl.pack(side="right")

        # Search + Filter pills
        toolbar = tk.Frame(lib_card, bg=BG_CARD)
        toolbar.pack(fill="x", padx=14, pady=(0, 10))

        search_box = tk.Frame(
            toolbar, bg=BG_SURFACE, highlightbackground=BORDER, highlightthickness=1
        )
        search_box.pack(side="left", fill="x", expand=True, padx=(0, 10))
        search_entry = tk.Entry(
            search_box,
            textvariable=self.search_var,
            bg=BG_SURFACE,
            fg=TEXT_PRIMARY,
            insertbackground=TEXT_PRIMARY,
            relief="flat",
            font=(FONT_FAMILY, 10),
        )
        search_entry.pack(side="left", fill="x", expand=True, padx=8, ipady=5)
        tk.Button(
            search_box, text="×", command=lambda: self.search_var.set(""),
            bg=BG_SURFACE, fg=TEXT_MUTED, activebackground=BG_SURFACE,
            activeforeground=TEXT_PRIMARY, relief="flat", bd=0, cursor="hand2",
            font=(FONT_FAMILY, 11), padx=6,
        ).pack(side="right")

        self.filter_btns: dict[str, tk.Button] = {}
        for label in ("All", "Exe", "Steam"):
            btn = _make_button(
                toolbar, label, lambda m=label: self.set_method_filter(m),
                padx=12, pady=5,
            )
            btn.pack(side="left", padx=(0, 4))
            self.filter_btns[label] = btn
        self._update_filter_styles()

        # Table
        table_wrap = tk.Frame(lib_card, bg=BG_CARD)
        table_wrap.pack(fill="both", expand=True, padx=14)

        cols = ("idx", "name", "executable", "method", "app_id")
        self.tree = ttk.Treeview(
            table_wrap, columns=cols, show="headings", selectmode="extended"
        )
        self.tree.heading("idx", text="#")
        self.tree.heading("name", text="GAME NAME")
        self.tree.heading("executable", text="EXECUTABLE")
        self.tree.heading("method", text="METHOD")
        self.tree.heading("app_id", text="APP ID")

        self.tree.column("idx", width=44, minwidth=36, stretch=False, anchor="w")
        self.tree.column("name", width=230, minwidth=140, anchor="w")
        self.tree.column("executable", width=175, minwidth=110, anchor="w")
        self.tree.column("method", width=76, minwidth=64, stretch=False, anchor="center")
        self.tree.column("app_id", width=130, minwidth=90, anchor="w")

        self.tree.tag_configure("steam_row", foreground=TEXT_PRIMARY)
        self.tree.tag_configure("exe_row", foreground=TEXT_PRIMARY)

        scroll = ttk.Scrollbar(
            table_wrap, orient="vertical", command=self.tree.yview,
            style="Dark.Vertical.TScrollbar",
        )
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        self.tree.bind("<Double-1>", lambda _e: self.add_selected_to_queue())
        self.tree.bind("<Return>", lambda _e: self.add_selected_to_queue())
        self.tree.bind("<Delete>", lambda _e: self.delete_selected_games())
        self.tree.bind("<Button-3>", self._show_table_context_menu)

        # Context menu
        self.table_menu = tk.Menu(
            self, tearoff=0, bg=BG_SURFACE, fg=TEXT_PRIMARY,
            activebackground=ACCENT_INDIGO, activeforeground=TEXT_PRIMARY, bd=0,
        )
        self.table_menu.add_command(label="Add to Play Queue", command=self.add_selected_to_queue)
        self.table_menu.add_command(label="Edit Game...", command=self.edit_selected_game)
        self.table_menu.add_separator()
        self.table_menu.add_command(label="Delete Selected", command=self.delete_selected_games)

        # Library footer actions + tip
        lib_footer = tk.Frame(lib_card, bg=BG_CARD)
        lib_footer.pack(fill="x", padx=14, pady=(8, 12))
        tk.Label(
            lib_footer,
            text="Tip: Double-click or press Enter to add games to the Play Queue (multi-select supported)",
            bg=BG_CARD, fg=TEXT_MUTED, font=(FONT_FAMILY, 8),
        ).pack(side="left")

        _make_button(lib_footer, "Delete", self.delete_selected_games, padx=9, pady=4).pack(
            side="right"
        )
        _make_button(lib_footer, "Edit", self.edit_selected_game, padx=9, pady=4).pack(
            side="right", padx=(0, 6)
        )
        _make_button(lib_footer, "+ Manual Add", self.add_manual_game, padx=9, pady=4).pack(
            side="right", padx=(0, 6)
        )

        # ── Right Column ──────────────────────────────────────────────────────
        right_col = tk.Frame(body, bg=BG_WINDOW)
        right_col.grid(row=0, column=1, sticky="nsew")
        right_col.rowconfigure(0, weight=1)
        right_col.columnconfigure(0, weight=1)

        # Card 1: Play Queue
        queue_card = tk.Frame(right_col, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        queue_card.grid(row=0, column=0, sticky="nsew", pady=(0, 10))

        q_hdr = tk.Frame(queue_card, bg=BG_CARD)
        q_hdr.pack(fill="x", padx=14, pady=(12, 8))
        self.queue_title_lbl = tk.Label(
            q_hdr, text="Play Queue (0)", bg=BG_CARD, fg=TEXT_PRIMARY,
            font=(FONT_FAMILY, 11, "bold"),
        )
        self.queue_title_lbl.pack(side="left")

        _make_button(q_hdr, "Clear", self.clear_queue, bg=BG_CARD, padx=8, pady=4).pack(side="right")
        _make_button(q_hdr, "Remove", self.remove_from_queue, padx=9, pady=4).pack(
            side="right", padx=(0, 5)
        )
        _make_button(
            q_hdr, "+ Add", self.add_selected_to_queue,
            bg=ACCENT_INDIGO, hover_bg=ACCENT_INDIGO_HOVER, padx=10, pady=4,
        ).pack(side="right", padx=(0, 5))

        self.queue_body = tk.Frame(queue_card, bg=BG_CARD)
        self.queue_body.pack(fill="both", expand=True, padx=14, pady=(0, 12))

        self.queue_empty_lbl = tk.Label(
            self.queue_body,
            text="Queue is empty.\nSelect games on the left and click + Add,\nor launch directly from selection.",
            bg=BG_CARD, fg=TEXT_MUTED, font=(FONT_FAMILY, 9), justify="center",
        )
        self.queue_listbox = tk.Listbox(
            self.queue_body,
            bg=BG_SURFACE,
            fg=TEXT_PRIMARY,
            selectbackground=BG_SELECTION,
            selectforeground=TEXT_PRIMARY,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER,
            font=(FONT_FAMILY, 9),
            activestyle="none",
        )

        # Card 2: Timed Play Controls
        play_card = tk.Frame(right_col, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        play_card.grid(row=1, column=0, sticky="ew", pady=(0, 10))

        tk.Label(
            play_card, text="Timed Play Controls", bg=BG_CARD, fg=TEXT_PRIMARY,
            font=(FONT_FAMILY, 11, "bold"), anchor="w",
        ).pack(fill="x", padx=14, pady=(12, 8))

        tk.Label(
            play_card, text="Duration (hours & minutes)", bg=BG_CARD, fg=TEXT_SECONDARY,
            font=(FONT_FAMILY, 9), anchor="w",
        ).pack(fill="x", padx=14, pady=(0, 4))

        dur_row = tk.Frame(play_card, bg=BG_CARD)
        dur_row.pack(fill="x", padx=14)

        hrs_entry = tk.Entry(
            dur_row, textvariable=self.duration_hours_var, width=4,
            bg=BG_SURFACE, fg=TEXT_PRIMARY, insertbackground=TEXT_PRIMARY,
            relief="flat", font=(FONT_FAMILY, 10, "bold"), justify="center",
            highlightbackground=BORDER, highlightthickness=1, highlightcolor=ACCENT_INDIGO,
        )
        hrs_entry.pack(side="left", ipady=5)
        tk.Label(dur_row, text="h", bg=BG_CARD, fg=TEXT_MUTED, font=(FONT_FAMILY, 9)).pack(
            side="left", padx=(4, 8)
        )

        mins_entry = tk.Entry(
            dur_row, textvariable=self.duration_mins_var, width=5,
            bg=BG_SURFACE, fg=TEXT_PRIMARY, insertbackground=TEXT_PRIMARY,
            relief="flat", font=(FONT_FAMILY, 10, "bold"), justify="center",
            highlightbackground=BORDER, highlightthickness=1, highlightcolor=ACCENT_INDIGO,
        )
        mins_entry.pack(side="left", ipady=5)
        tk.Label(dur_row, text="m", bg=BG_CARD, fg=TEXT_MUTED, font=(FONT_FAMILY, 9)).pack(
            side="left", padx=(4, 8)
        )

        for label, total_m in (("15m", 15), ("30m", 30), ("60m", 60)):
            _make_button(
                dur_row, label, lambda m=total_m: self._set_duration_minutes(m),
                padx=8, pady=5,
            ).pack(side="left", padx=(0, 4))

        # Live timer display
        self.timer_lbl = tk.Label(
            play_card,
            text="Runs queued or selected games and stops them when time expires.",
            bg=BG_CARD, fg=TEXT_MUTED, font=(FONT_FAMILY, 8), anchor="w", wraplength=320,
            justify="left",
        )
        self.timer_lbl.pack(fill="x", padx=14, pady=(10, 8))

        action_row = tk.Frame(play_card, bg=BG_CARD)
        action_row.pack(fill="x", padx=14, pady=(0, 14))
        self.play_btn = _make_button(
            action_row, "▶  Play Game(s)", self.start_timed_play,
            bg=ACCENT_GREEN, hover_bg=ACCENT_GREEN_HOVER, font=(FONT_FAMILY, 10, "bold"),
            pady=8,
        )
        self.play_btn.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self.stop_btn = _make_button(
            action_row, "Stop", self.stop_timed_play,
            bg=BG_SURFACE, hover_bg=BG_SURFACE_HOVER, font=(FONT_FAMILY, 10, "bold"),
            padx=18, pady=8,
        )
        self.stop_btn.pack(side="right")

        # Card 3: Quick Tools & Auto-Detection
        tools_card = tk.Frame(right_col, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        tools_card.grid(row=2, column=0, sticky="ew")

        tk.Label(
            tools_card, text="Detection & Library Tools", bg=BG_CARD, fg=TEXT_PRIMARY,
            font=(FONT_FAMILY, 10, "bold"), anchor="w",
        ).pack(fill="x", padx=14, pady=(12, 6))

        auto_chk = tk.Checkbutton(
            tools_card,
            text="Auto-detect currently playing game (every 3s)",
            variable=self.auto_detect_var,
            bg=BG_CARD,
            fg=TEXT_SECONDARY,
            selectcolor=BG_SURFACE,
            activebackground=BG_CARD,
            activeforeground=TEXT_PRIMARY,
            font=(FONT_FAMILY, 9),
        )
        auto_chk.pack(anchor="w", padx=12, pady=(0, 8))

        _make_button(
            tools_card, "Import Installed Steam Games", self.import_steam_games,
            bg=BG_SURFACE, hover_bg=BG_SURFACE_HOVER, pady=6,
        ).pack(fill="x", padx=14, pady=(0, 12))

        # ── Bottom Status Bar ─────────────────────────────────────────────────
        status_bar = tk.Label(
            self, textvariable=self.status_var, bg=BG_WINDOW, fg=TEXT_MUTED,
            font=(FONT_FAMILY, 8), anchor="w",
        )
        status_bar.pack(fill="x", padx=16, pady=(0, 8))

    # ── Filter & Library Table ────────────────────────────────────────────────

    def set_method_filter(self, method: str) -> None:
        self.method_filter = method
        self._update_filter_styles()
        self.refresh_library_table()

    def _update_filter_styles(self) -> None:
        for label, btn in self.filter_btns.items():
            if label == self.method_filter:
                btn.configure(bg=ACCENT_INDIGO, activebackground=ACCENT_INDIGO_HOVER)
                btn._default_bg = ACCENT_INDIGO  # type: ignore[attr-defined]
                btn._hover_bg = ACCENT_INDIGO_HOVER  # type: ignore[attr-defined]
            else:
                btn.configure(bg=BG_SURFACE, activebackground=BG_SURFACE_HOVER)
                btn._default_bg = BG_SURFACE  # type: ignore[attr-defined]
                btn._hover_bg = BG_SURFACE_HOVER  # type: ignore[attr-defined]

    def refresh_library_table(self) -> None:
        selected = set(self.tree.selection())
        self.tree.delete(*self.tree.get_children())

        filtered = self.store.filter_games(self.search_var.get(), self.method_filter)
        total = len(self.store.games)
        self.count_lbl.configure(text=f"Showing {len(filtered):,} / {total:,}")

        for idx, game in enumerate(filtered, start=1):
            tag = "steam_row" if game.method.lower() == "steam" else "exe_row"
            self.tree.insert(
                "",
                "end",
                iid=game.id,
                values=(idx, game.name, game.executable or "—", game.method, game.app_id or "—"),
                tags=(tag,),
            )

        restorable = [gid for gid in selected if self.tree.exists(gid)]
        if restorable:
            self.tree.selection_set(restorable)

    def _show_table_context_menu(self, event: tk.Event) -> None:
        row = self.tree.identify_row(event.y)
        if row and row not in self.tree.selection():
            self.tree.selection_set(row)
        if self.tree.selection():
            self.table_menu.tk_popup(event.x_root, event.y_root)

    # ── Game Detection & Capture ──────────────────────────────────────────────

    def scan_active_game(self, silent: bool = False) -> None:
        detected = self.detector.detect_active_game()
        self.active_detected = detected

        if detected:
            self.det_dot.configure(fg=ACCENT_GREEN)
            badge_fg = BADGE_STEAM_FG if detected.method == "Steam" else BADGE_EXE_FG
            self.det_badge.configure(text=detected.method, fg=badge_fg)
            app_id_text = detected.app_id if detected.app_id else "N/A"
            self.det_info_lbl.configure(
                text=(
                    f"{detected.name}   •   Exe: {detected.executable}   •   "
                    f"Method: {detected.method}   •   App ID: {app_id_text}"
                ),
                fg=TEXT_PRIMARY,
            )
            if not silent:
                self.status_var.set(f"Detected active game: {detected.name} ({detected.executable})")
        else:
            self.det_dot.configure(fg=TEXT_MUTED)
            self.det_badge.configure(text="Idle", fg=TEXT_MUTED)
            self.det_info_lbl.configure(
                text="No active game detected. Launch a game or click 'Pick Running App...'.",
                fg=TEXT_SECONDARY,
            )
            if not silent:
                self.status_var.set("No active game detected.")

    def _poll_detector_loop(self) -> None:
        if self.auto_detect_var.get():
            self.scan_active_game(silent=True)
        self.after(3000, self._poll_detector_loop)

    def capture_active_game(self) -> None:
        if not self.active_detected:
            self.scan_active_game(silent=True)
        if not self.active_detected:
            self.open_running_apps_picker()
            return
        entry, added = self.store.add_or_update(self.active_detected.to_game_entry())
        self.refresh_library_table()
        if self.tree.exists(entry.id):
            self.tree.selection_set(entry.id)
            self.tree.see(entry.id)
        verb = "Captured and saved" if added else "Updated existing entry"
        self.status_var.set(f"{verb}: {entry.name} ({entry.method}, App ID: {entry.app_id or 'N/A'})")

    def open_running_apps_picker(self) -> None:
        apps = self.detector.detect_running_apps(include_all_windowed=True)
        if not apps:
            messagebox.showinfo(
                "No Running Apps",
                "No visible running applications were found to capture.",
                parent=self,
            )
            return
        dlg = RunningAppsDialog(self, apps)
        self.wait_window(dlg)
        if dlg.result:
            entry, added = self.store.add_or_update(dlg.result.to_game_entry())
            self.refresh_library_table()
            if self.tree.exists(entry.id):
                self.tree.selection_set(entry.id)
                self.tree.see(entry.id)
            verb = "Captured" if added else "Updated"
            self.status_var.set(f"{verb}: {entry.name} ({entry.executable})")

    def import_steam_games(self) -> None:
        self.detector.refresh_catalog()
        found = self.detector.steam_catalog.scan_installed_games()
        if not found:
            messagebox.showinfo(
                "Steam Import",
                "No installed Steam games were found on this PC.",
                parent=self,
            )
            return
        added, updated = self.store.add_many(found)
        self.refresh_library_table()
        self.status_var.set(
            f"Steam import complete: {added} added, {updated} updated ({len(found)} found)."
        )

    # ── Manual Add / Edit / Delete ────────────────────────────────────────────

    def add_manual_game(self) -> None:
        dlg = GameEditorDialog(self, "Add Game Manually")
        self.wait_window(dlg)
        if dlg.result:
            entry, _ = self.store.add_or_update(dlg.result)
            self.refresh_library_table()
            if self.tree.exists(entry.id):
                self.tree.selection_set(entry.id)
                self.tree.see(entry.id)
            self.status_var.set(f"Saved game: {entry.name}")

    def edit_selected_game(self) -> None:
        sel = self.tree.selection()
        if not sel:
            self.status_var.set("Select a game in the library to edit.")
            return
        game = self.store.get_by_id(sel[0])
        if not game:
            return
        dlg = GameEditorDialog(self, f"Edit — {game.name}", initial=game)
        self.wait_window(dlg)
        if dlg.result:
            self.store.update(
                game.id,
                name=dlg.result.name,
                executable=dlg.result.executable,
                method=dlg.result.method,
                app_id=dlg.result.app_id,
                exe_path=dlg.result.exe_path,
            )
            self.refresh_library_table()
            self.refresh_queue_ui()
            self.status_var.set(f"Updated game: {dlg.result.name}")

    def delete_selected_games(self) -> None:
        sel = list(self.tree.selection())
        if not sel:
            return
        if not messagebox.askyesno(
            "Delete Game(s)",
            f"Remove {len(sel)} selected game(s) from your library?",
            parent=self,
        ):
            return
        removed = self.store.delete(sel)
        self.queue_ids = [qid for qid in self.queue_ids if qid not in sel]
        self.refresh_library_table()
        self.refresh_queue_ui()
        self.status_var.set(f"Removed {removed} game(s) from library.")

    # ── Play Queue Management ─────────────────────────────────────────────────

    def add_selected_to_queue(self) -> None:
        sel = list(self.tree.selection())
        if not sel:
            self.status_var.set("Select one or more games on the left first.")
            return
        added = 0
        for gid in sel:
            if gid not in self.queue_ids:
                self.queue_ids.append(gid)
                added += 1
        self.refresh_queue_ui()
        if added:
            self.status_var.set(f"Added {added} game(s) to Play Queue.")

    def remove_from_queue(self) -> None:
        indices = list(self.queue_listbox.curselection())
        if not indices:
            return
        for idx in reversed(indices):
            if 0 <= idx < len(self.queue_ids):
                self.queue_ids.pop(idx)
        self.refresh_queue_ui()

    def clear_queue(self) -> None:
        self.queue_ids.clear()
        self.refresh_queue_ui()

    def refresh_queue_ui(self) -> None:
        # Prune any deleted games
        valid_ids = [gid for gid in self.queue_ids if self.store.get_by_id(gid) is not None]
        self.queue_ids = valid_ids
        self.queue_title_lbl.configure(text=f"Play Queue ({len(valid_ids)})")

        self.queue_listbox.delete(0, "end")
        if not valid_ids:
            self.queue_listbox.pack_forget()
            self.queue_empty_lbl.pack(expand=True, pady=24)
        else:
            self.queue_empty_lbl.pack_forget()
            for gid in valid_ids:
                g = self.store.get_by_id(gid)
                if g:
                    self.queue_listbox.insert("end", f"  {g.name}  [{g.method}]")
            self.queue_listbox.pack(fill="both", expand=True)

    # ── Timed Play Controls ───────────────────────────────────────────────────

    def _set_duration_minutes(self, total_minutes: int) -> None:
        hours, mins = divmod(total_minutes, 60)
        self.duration_hours_var.set(str(hours))
        self.duration_mins_var.set(str(mins))

    def _get_duration_seconds(self) -> int | None:
        try:
            hours = int(self.duration_hours_var.get().strip() or "0")
            mins = int(self.duration_mins_var.get().strip() or "0")
        except ValueError:
            return None
        if hours < 0 or mins < 0 or (hours == 0 and mins == 0):
            return None
        return (hours * 3600) + (mins * 60)

    def _resolve_games_to_play(self) -> list[GameEntry]:
        target_ids = self.queue_ids if self.queue_ids else list(self.tree.selection())
        games: list[GameEntry] = []
        for gid in target_ids:
            g = self.store.get_by_id(gid)
            if g:
                games.append(g)
        return games

    def start_timed_play(self) -> None:
        games = self._resolve_games_to_play()
        if not games:
            messagebox.showinfo(
                "No Game Selected",
                "Select one or more games in the Games Library or add them to the Play Queue.",
                parent=self,
            )
            return

        duration_sec = self._get_duration_seconds()
        if duration_sec is None:
            messagebox.showwarning(
                "Invalid Duration",
                "Please enter a valid duration greater than 0 minutes.",
                parent=self,
            )
            return

        session, errors = self.launcher.start_session(games, duration_sec)
        if errors:
            messagebox.showwarning(
                "Launch Warning",
                "\n".join(errors),
                parent=self,
            )

        if session.active:
            names = ", ".join(item.game.name for item in session.launched)
            self.stop_btn.configure(bg=ACCENT_RED, activebackground=ACCENT_RED_HOVER)
            self.stop_btn._default_bg = ACCENT_RED  # type: ignore[attr-defined]
            self.stop_btn._hover_bg = ACCENT_RED_HOVER  # type: ignore[attr-defined]
            self.status_var.set(f"Launched: {names}")
            self._update_timer_display()

    def stop_timed_play(self, auto_expired: bool = False) -> None:
        if not self.launcher.is_running:
            return
        closed = self.launcher.stop_session()
        self.stop_btn.configure(bg=BG_SURFACE, activebackground=BG_SURFACE_HOVER)
        self.stop_btn._default_bg = BG_SURFACE  # type: ignore[attr-defined]
        self.stop_btn._hover_bg = BG_SURFACE_HOVER  # type: ignore[attr-defined]
        self.timer_lbl.configure(
            text="Runs queued or selected games and stops them when time expires.",
            fg=TEXT_MUTED,
        )
        if auto_expired:
            self.status_var.set(f"Timer finished — stopped active game session ({closed} process(es)).")
        else:
            self.status_var.set(f"Stopped active game session ({closed} process(es)).")

    def _update_timer_display(self) -> None:
        session = self.launcher.session
        if not session or not session.active:
            return
        rem = session.remaining_seconds
        hrs, rem_m = divmod(rem, 3600)
        mins, secs = divmod(rem_m, 60)
        names = ", ".join(item.game.name for item in session.launched)
        self.timer_lbl.configure(
            text=f"Running ({hrs:02d}:{mins:02d}:{secs:02d} remaining): {names}",
            fg=ACCENT_GREEN,
        )

    def _tick_timer_loop(self) -> None:
        if self.launcher.is_running and self.launcher.session:
            if self.launcher.session.remaining_seconds <= 0:
                self.stop_timed_play(auto_expired=True)
            else:
                self._update_timer_display()
        self.after(500, self._tick_timer_loop)

    def _on_close(self) -> None:
        if self.launcher.is_running:
            if messagebox.askyesno(
                "Active Session",
                "A timed game session is currently running. Stop the game(s) before closing?",
                parent=self,
            ):
                self.launcher.stop_session()
        self.destroy()
