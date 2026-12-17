"""Modern dark-mode Tkinter GUI for Discord Game Status & Steam Search."""

from __future__ import annotations

import ctypes
import os
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from catalog import CatalogGame, GameCatalogService
from detector import GameDetector
from launcher import TimedStatusManager
from models import DetectedProcess, GameEntry
from storage import GameLibraryStore
import updater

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
    try:
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        val = ctypes.c_int(1)
        for attr in (20, 19):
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
            btn.configure(bg=btn._hover_bg)  # type: ignore[attr-defined]

    def _on_leave(_e) -> None:
        if btn["state"] != "disabled":
            btn.configure(bg=btn._default_bg)  # type: ignore[attr-defined]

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
        self._add_field(container, "Executable Name (e.g. ddlc.exe)", self.exe_var)

        lbl_m = tk.Label(
            container, text="Method", bg=BG_CARD, fg=TEXT_SECONDARY,
            font=(FONT_FAMILY, 9, "bold"), anchor="w"
        )
        lbl_m.pack(fill="x", padx=14, pady=(10, 3))
        method_row = tk.Frame(container, bg=BG_CARD)
        method_row.pack(fill="x", padx=14)
        for m in ("Exe", "Steam"):
            tk.Radiobutton(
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
            ).pack(side="left", padx=(0, 16))

        self._add_field(container, "Discord App ID (used for Discord status)", self.appid_var)

        btn_row = tk.Frame(container, bg=BG_CARD)
        btn_row.pack(fill="x", padx=14, pady=(16, 14))
        _make_button(
            btn_row, "Cancel", self.destroy, bg=BG_SURFACE, hover_bg=BG_SURFACE_HOVER
        ).pack(side="right")
        _make_button(
            btn_row, "Save Game", self._on_save, bg=ACCENT_INDIGO, hover_bg=ACCENT_INDIGO_HOVER
        ).pack(side="right", padx=(0, 8))

        self.geometry("460x325")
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

    def _on_save(self) -> None:
        name = self.name_var.get().strip()
        executable = self.exe_var.get().strip()
        method = self.method_var.get().strip() or "Exe"
        app_id = self.appid_var.get().strip()

        if not name:
            messagebox.showwarning("Missing Name", "Please enter a Game Name.", parent=self)
            return
        if not app_id:
            messagebox.showwarning(
                "Missing App ID",
                "Please enter a Discord App ID (or use 'Search Steam' to find it automatically).",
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
                exe_path=self.path_var.get().strip(),
            )
        else:
            self.result = GameEntry(
                name=name,
                executable=executable,
                method=method,
                app_id=app_id,
                exe_path=self.path_var.get().strip(),
            )
        self.destroy()


class RunningGamesDialog(tk.Toplevel):
    """Modal dialog showing ONLY running games that have a valid App ID."""

    def __init__(self, parent: tk.Tk, games: list[DetectedProcess]) -> None:
        super().__init__(parent)
        self.title("Running Games (with App ID)")
        self.configure(bg=BG_WINDOW)
        self.transient(parent)
        self.grab_set()
        self.result: DetectedProcess | None = None
        self._games = games

        _enable_windows_dark_titlebar(self)

        card = tk.Frame(self, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        card.pack(fill="both", expand=True, padx=14, pady=14)

        tk.Label(
            card,
            text="Showing only running games with a detected App ID:",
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
        self.tree.column("name", width=220, anchor="w")
        self.tree.column("executable", width=150, anchor="w")
        self.tree.column("method", width=70, anchor="center")
        self.tree.column("app_id", width=155, anchor="w")

        for idx, g in enumerate(games):
            self.tree.insert(
                "", "end", iid=str(idx),
                values=(g.name, g.executable, g.method, g.app_id),
            )
        if games:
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

        self.geometry("660x360")
        self.bind("<Escape>", lambda _e: self.destroy())

    def _on_capture(self) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        self.result = self._games[int(sel[0])]
        self.destroy()


class GameLauncherApp(tk.Tk):
    """Main desktop window for Discord Game Status & Steam Search."""

    def __init__(self) -> None:
        super().__init__()
        self.title(f"Discord Game Status & Detector  v{updater.CURRENT_VERSION}")
        self.configure(bg=BG_WINDOW)
        self.geometry("1200x710")
        self.minsize(1000, 620)

        self.store = GameLibraryStore()
        self.catalog = GameCatalogService()
        self.detector = GameDetector(catalog=self.catalog)
        self.status_manager = TimedStatusManager(catalog=self.catalog)

        self.active_detected: DetectedProcess | None = None
        self.method_filter = "All"
        self.active_tab = "library"  # "library" or "steam_search"
        self.queue_ids: list[str] = []
        self.steam_results: list[CatalogGame] = []

        self.auto_detect_var = tk.BooleanVar(value=True)
        self.search_var = tk.StringVar(value="")
        self.steam_query_var = tk.StringVar(value="")
        self.duration_hours_var = tk.StringVar(value="0")
        self.duration_mins_var = tk.StringVar(value="30")
        self.status_var = tk.StringVar(value="Loading Discord game catalog...")

        self._configure_ttk_styles()
        self._build_ui()
        _enable_windows_dark_titlebar(self)

        self.search_var.trace_add("write", lambda *_: self.refresh_library_table())
        self.refresh_library_table()
        self.refresh_queue_ui()

        # Load Discord detectable catalog in background so UI starts instantly
        threading.Thread(target=self._load_catalog_bg, daemon=True).start()

        # Automatically check GitHub Releases for a newer version shortly after startup
        self.after(1500, lambda: self.check_for_updates(silent=True))

        self.after(3000, self._poll_detector_loop)
        self.after(500, self._tick_timer_loop)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _load_catalog_bg(self) -> None:
        try:
            count = self.catalog.load_or_fetch()
            self.after(0, lambda: self._on_catalog_loaded(count))
        except Exception as exc:
            self.after(
                0,
                lambda: self.status_var.set(
                    f"Ready (offline mode — could not load Discord catalog: {exc})"
                ),
            )

    def _on_catalog_loaded(self, count: int) -> None:
        self.status_var.set(f"Loaded {count:,} Discord games. Ready!")
        self.scan_active_game(silent=True)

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
            text="No running game with an App ID detected. Open a game or use 'Search Steam'.",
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
            right_det, "Running Games...", self.open_running_games_picker
        ).pack(side="left", padx=(0, 6))
        self.capture_btn = _make_button(
            right_det, "+ Capture & Save", self.capture_active_game,
            bg=ACCENT_INDIGO, hover_bg=ACCENT_INDIGO_HOVER,
        )
        self.capture_btn.pack(side="left")

        # ── Main Two-Column Content Area ──────────────────────────────────────
        body = tk.Frame(self, bg=BG_WINDOW)
        body.pack(fill="both", expand=True, padx=14, pady=(0, 8))
        body.columnconfigure(0, weight=21, uniform="cols")
        body.columnconfigure(1, weight=10, uniform="cols")
        body.rowconfigure(0, weight=1)

        # ── Left Card: Library + Search Steam Tabs ────────────────────────────
        lib_card = tk.Frame(body, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        lib_card.grid(row=0, column=0, sticky="nsew", padx=(0, 10))

        # Top tab switcher bar
        tab_bar = tk.Frame(lib_card, bg=BG_CARD)
        tab_bar.pack(fill="x", padx=14, pady=(12, 8))

        self.tab_lib_btn = _make_button(
            tab_bar, "Games Library", lambda: self.switch_left_tab("library"),
            bg=ACCENT_INDIGO, hover_bg=ACCENT_INDIGO_HOVER, padx=14, pady=6,
        )
        self.tab_lib_btn.pack(side="left", padx=(0, 6))

        self.tab_steam_btn = _make_button(
            tab_bar, "Search Steam", lambda: self.switch_left_tab("steam_search"),
            bg=BG_SURFACE, hover_bg=BG_SURFACE_HOVER, padx=14, pady=6,
        )
        self.tab_steam_btn.pack(side="left")

        self.count_lbl = tk.Label(
            tab_bar, text="Showing 0 / 0", bg=BG_CARD, fg=TEXT_MUTED,
            font=(FONT_FAMILY, 9),
        )
        self.count_lbl.pack(side="right")

        # Container for swappable left views
        self.left_views = tk.Frame(lib_card, bg=BG_CARD)
        self.left_views.pack(fill="both", expand=True)

        self._build_library_view(self.left_views)
        self._build_steam_search_view(self.left_views)
        self.switch_left_tab("library")

        # ── Right Column ──────────────────────────────────────────────────────
        right_col = tk.Frame(body, bg=BG_WINDOW)
        right_col.grid(row=0, column=1, sticky="nsew")
        right_col.rowconfigure(0, weight=1)
        right_col.columnconfigure(0, weight=1)

        # Card 1: Status Queue
        queue_card = tk.Frame(right_col, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        queue_card.grid(row=0, column=0, sticky="nsew", pady=(0, 10))

        q_hdr = tk.Frame(queue_card, bg=BG_CARD)
        q_hdr.pack(fill="x", padx=14, pady=(12, 8))
        self.queue_title_lbl = tk.Label(
            q_hdr, text="Status Queue (0)", bg=BG_CARD, fg=TEXT_PRIMARY,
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
            text="Queue is empty.\nSelect games on the left and click + Add,\nor press 'Show on Discord' directly.",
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

        # Card 2: Timed Discord Status Controls
        play_card = tk.Frame(right_col, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        play_card.grid(row=1, column=0, sticky="ew", pady=(0, 10))

        tk.Label(
            play_card, text="Discord Status Timer", bg=BG_CARD, fg=TEXT_PRIMARY,
            font=(FONT_FAMILY, 11, "bold"), anchor="w",
        ).pack(fill="x", padx=14, pady=(12, 6))

        tk.Label(
            play_card, text="Duration (hours & minutes)", bg=BG_CARD, fg=TEXT_SECONDARY,
            font=(FONT_FAMILY, 9), anchor="w",
        ).pack(fill="x", padx=14, pady=(0, 4))

        dur_row = tk.Frame(play_card, bg=BG_CARD)
        dur_row.pack(fill="x", padx=14)

        tk.Entry(
            dur_row, textvariable=self.duration_hours_var, width=4,
            bg=BG_SURFACE, fg=TEXT_PRIMARY, insertbackground=TEXT_PRIMARY,
            relief="flat", font=(FONT_FAMILY, 10, "bold"), justify="center",
            highlightbackground=BORDER, highlightthickness=1, highlightcolor=ACCENT_INDIGO,
        ).pack(side="left", ipady=5)
        tk.Label(dur_row, text="h", bg=BG_CARD, fg=TEXT_MUTED, font=(FONT_FAMILY, 9)).pack(
            side="left", padx=(4, 8)
        )

        tk.Entry(
            dur_row, textvariable=self.duration_mins_var, width=5,
            bg=BG_SURFACE, fg=TEXT_PRIMARY, insertbackground=TEXT_PRIMARY,
            relief="flat", font=(FONT_FAMILY, 10, "bold"), justify="center",
            highlightbackground=BORDER, highlightthickness=1, highlightcolor=ACCENT_INDIGO,
        ).pack(side="left", ipady=5)
        tk.Label(dur_row, text="m", bg=BG_CARD, fg=TEXT_MUTED, font=(FONT_FAMILY, 9)).pack(
            side="left", padx=(4, 8)
        )

        for label, total_m in (("15m", 15), ("30m", 30), ("60m", 60)):
            _make_button(
                dur_row, label, lambda m=total_m: self._set_duration_minutes(m),
                padx=8, pady=5,
            ).pack(side="left", padx=(0, 4))

        self.timer_lbl = tk.Label(
            play_card,
            text="Displays selected game(s) on your Discord status without launching the game.",
            bg=BG_CARD, fg=TEXT_MUTED, font=(FONT_FAMILY, 8), anchor="w", wraplength=320,
            justify="left",
        )
        self.timer_lbl.pack(fill="x", padx=14, pady=(10, 8))

        action_row = tk.Frame(play_card, bg=BG_CARD)
        action_row.pack(fill="x", padx=14, pady=(0, 14))
        self.play_btn = _make_button(
            action_row, "▶  Show on Discord", self.start_discord_status,
            bg=ACCENT_GREEN, hover_bg=ACCENT_GREEN_HOVER, font=(FONT_FAMILY, 10, "bold"),
            pady=8,
        )
        self.play_btn.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self.stop_btn = _make_button(
            action_row, "Stop", self.stop_discord_status,
            bg=BG_SURFACE, hover_bg=BG_SURFACE_HOVER, font=(FONT_FAMILY, 10, "bold"),
            padx=18, pady=8,
        )
        self.stop_btn.pack(side="right")

        # Card 3: Detection & Library Tools
        tools_card = tk.Frame(right_col, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        tools_card.grid(row=2, column=0, sticky="ew")

        tk.Label(
            tools_card, text="Detection & Library Tools", bg=BG_CARD, fg=TEXT_PRIMARY,
            font=(FONT_FAMILY, 10, "bold"), anchor="w",
        ).pack(fill="x", padx=14, pady=(12, 6))

        tk.Checkbutton(
            tools_card,
            text="Auto-detect active game with App ID (every 3s)",
            variable=self.auto_detect_var,
            bg=BG_CARD,
            fg=TEXT_SECONDARY,
            selectcolor=BG_SURFACE,
            activebackground=BG_CARD,
            activeforeground=TEXT_PRIMARY,
            font=(FONT_FAMILY, 9),
        ).pack(anchor="w", padx=12, pady=(0, 8))

        _make_button(
            tools_card, "Import Installed Steam Games", self.import_steam_games,
            bg=BG_SURFACE, hover_bg=BG_SURFACE_HOVER, pady=6,
        ).pack(fill="x", padx=14, pady=(0, 6))

        _make_button(
            tools_card,
            f"Check for Updates (v{updater.CURRENT_VERSION})",
            lambda: self.check_for_updates(silent=False),
            bg=BG_SURFACE,
            hover_bg=BG_SURFACE_HOVER,
            pady=6,
        ).pack(fill="x", padx=14, pady=(0, 12))

        # ── Bottom Status Bar ─────────────────────────────────────────────────
        tk.Label(
            self, textvariable=self.status_var, bg=BG_WINDOW, fg=TEXT_MUTED,
            font=(FONT_FAMILY, 8), anchor="w",
        ).pack(fill="x", padx=16, pady=(0, 8))

    def _build_library_view(self, parent: tk.Widget) -> None:
        self.library_frame = tk.Frame(parent, bg=BG_CARD)

        # Search + Filter pills
        toolbar = tk.Frame(self.library_frame, bg=BG_CARD)
        toolbar.pack(fill="x", padx=14, pady=(0, 10))

        search_box = tk.Frame(
            toolbar, bg=BG_SURFACE, highlightbackground=BORDER, highlightthickness=1
        )
        search_box.pack(side="left", fill="x", expand=True, padx=(0, 10))
        tk.Entry(
            search_box,
            textvariable=self.search_var,
            bg=BG_SURFACE,
            fg=TEXT_PRIMARY,
            insertbackground=TEXT_PRIMARY,
            relief="flat",
            font=(FONT_FAMILY, 10),
        ).pack(side="left", fill="x", expand=True, padx=8, ipady=5)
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
        table_wrap = tk.Frame(self.library_frame, bg=BG_CARD)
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
        self.tree.column("executable", width=165, minwidth=100, anchor="w")
        self.tree.column("method", width=72, minwidth=64, stretch=False, anchor="center")
        self.tree.column("app_id", width=155, minwidth=110, anchor="w")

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

        self.table_menu = tk.Menu(
            self, tearoff=0, bg=BG_SURFACE, fg=TEXT_PRIMARY,
            activebackground=ACCENT_INDIGO, activeforeground=TEXT_PRIMARY, bd=0,
        )
        self.table_menu.add_command(label="Add to Status Queue", command=self.add_selected_to_queue)
        self.table_menu.add_command(label="Edit Game...", command=self.edit_selected_game)
        self.table_menu.add_separator()
        self.table_menu.add_command(label="Delete Selected", command=self.delete_selected_games)

        lib_footer = tk.Frame(self.library_frame, bg=BG_CARD)
        lib_footer.pack(fill="x", padx=14, pady=(8, 12))
        tk.Label(
            lib_footer,
            text="Tip: Double-click or press Enter to add games to the Status Queue",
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

    def _build_steam_search_view(self, parent: tk.Widget) -> None:
        self.steam_frame = tk.Frame(parent, bg=BG_CARD)

        search_row = tk.Frame(self.steam_frame, bg=BG_CARD)
        search_row.pack(fill="x", padx=14, pady=(0, 10))

        box = tk.Frame(search_row, bg=BG_SURFACE, highlightbackground=BORDER, highlightthickness=1)
        box.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.steam_entry = tk.Entry(
            box,
            textvariable=self.steam_query_var,
            bg=BG_SURFACE,
            fg=TEXT_PRIMARY,
            insertbackground=TEXT_PRIMARY,
            relief="flat",
            font=(FONT_FAMILY, 10),
        )
        self.steam_entry.pack(side="left", fill="x", expand=True, padx=8, ipady=5)
        self.steam_entry.bind("<Return>", lambda _e: self.run_steam_search())
        tk.Button(
            box, text="×", command=lambda: self.steam_query_var.set(""),
            bg=BG_SURFACE, fg=TEXT_MUTED, activebackground=BG_SURFACE,
            activeforeground=TEXT_PRIMARY, relief="flat", bd=0, cursor="hand2",
            font=(FONT_FAMILY, 11), padx=6,
        ).pack(side="right")

        self.steam_search_btn = _make_button(
            search_row, "Search Steam", self.run_steam_search,
            bg=ACCENT_INDIGO, hover_bg=ACCENT_INDIGO_HOVER, padx=14, pady=6,
        )
        self.steam_search_btn.pack(side="left")

        table_wrap = tk.Frame(self.steam_frame, bg=BG_CARD)
        table_wrap.pack(fill="both", expand=True, padx=14)

        cols = ("idx", "name", "executable", "method", "app_id")
        self.steam_tree = ttk.Treeview(
            table_wrap, columns=cols, show="headings", selectmode="extended"
        )
        self.steam_tree.heading("idx", text="#")
        self.steam_tree.heading("name", text="GAME NAME")
        self.steam_tree.heading("executable", text="EXECUTABLE")
        self.steam_tree.heading("method", text="METHOD")
        self.steam_tree.heading("app_id", text="DISCORD APP ID")

        self.steam_tree.column("idx", width=40, minwidth=34, stretch=False, anchor="w")
        self.steam_tree.column("name", width=240, minwidth=140, anchor="w")
        self.steam_tree.column("executable", width=155, minwidth=100, anchor="w")
        self.steam_tree.column("method", width=72, minwidth=64, stretch=False, anchor="center")
        self.steam_tree.column("app_id", width=160, minwidth=110, anchor="w")

        scroll = ttk.Scrollbar(
            table_wrap, orient="vertical", command=self.steam_tree.yview,
            style="Dark.Vertical.TScrollbar",
        )
        self.steam_tree.configure(yscrollcommand=scroll.set)
        self.steam_tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        self.steam_tree.bind("<Double-1>", lambda _e: self.save_steam_selection(and_queue=True))

        footer = tk.Frame(self.steam_frame, bg=BG_CARD)
        footer.pack(fill="x", padx=14, pady=(8, 12))
        tk.Label(
            footer,
            text="Shows closest Steam & Discord matches. Double-click to save & add to Queue.",
            bg=BG_CARD, fg=TEXT_MUTED, font=(FONT_FAMILY, 8),
        ).pack(side="left")

        _make_button(
            footer, "+ Save & Queue", lambda: self.save_steam_selection(and_queue=True),
            bg=ACCENT_INDIGO, hover_bg=ACCENT_INDIGO_HOVER, padx=10, pady=4,
        ).pack(side="right")
        _make_button(
            footer, "+ Save to Library", lambda: self.save_steam_selection(and_queue=False),
            padx=10, pady=4,
        ).pack(side="right", padx=(0, 6))

    def switch_left_tab(self, tab: str) -> None:
        self.active_tab = tab
        if tab == "library":
            self.steam_frame.pack_forget()
            self.library_frame.pack(fill="both", expand=True)
            self._set_btn_colors(self.tab_lib_btn, ACCENT_INDIGO, ACCENT_INDIGO_HOVER)
            self._set_btn_colors(self.tab_steam_btn, BG_SURFACE, BG_SURFACE_HOVER)
            self.refresh_library_table()
        else:
            self.library_frame.pack_forget()
            self.steam_frame.pack(fill="both", expand=True)
            self._set_btn_colors(self.tab_steam_btn, ACCENT_INDIGO, ACCENT_INDIGO_HOVER)
            self._set_btn_colors(self.tab_lib_btn, BG_SURFACE, BG_SURFACE_HOVER)
            self.count_lbl.configure(text=f"{len(self.steam_results)} search result(s)")
            self.steam_entry.focus_set()

    def _set_btn_colors(self, btn: tk.Button, bg: str, hover: str) -> None:
        btn.configure(bg=bg, activebackground=hover)
        btn._default_bg = bg  # type: ignore[attr-defined]
        btn._hover_bg = hover  # type: ignore[attr-defined]

    # ── Steam Search ──────────────────────────────────────────────────────────

    def run_steam_search(self) -> None:
        query = self.steam_query_var.get().strip()
        if not query:
            self.status_var.set("Type a game name to search Steam.")
            return
        self.status_var.set(f"Searching Steam & Discord catalog for '{query}'...")
        self.steam_search_btn.configure(state="disabled")

        def _worker() -> None:
            results = self.catalog.search_steam(query, limit=40)
            self.after(0, lambda: self._populate_steam_results(query, results))

        threading.Thread(target=_worker, daemon=True).start()

    def _populate_steam_results(self, query: str, results: list[CatalogGame]) -> None:
        self.steam_search_btn.configure(state="normal")
        self.steam_results = results
        self.steam_tree.delete(*self.steam_tree.get_children())

        for idx, cg in enumerate(results, start=1):
            app_display = cg.discord_app_id or (f"Steam:{cg.steam_app_id}" if cg.steam_app_id else "—")
            self.steam_tree.insert(
                "", "end", iid=str(idx - 1),
                values=(idx, cg.name, cg.executable or "—", cg.method, app_display),
            )

        if self.active_tab == "steam_search":
            self.count_lbl.configure(text=f"{len(results)} search result(s)")
        self.status_var.set(f"Found {len(results)} close match(es) for '{query}'.")

    def save_steam_selection(self, and_queue: bool = False) -> None:
        sel = self.steam_tree.selection()
        if not sel:
            self.status_var.set("Select a game from the Steam search results first.")
            return
        saved_ids: list[str] = []
        for iid in sel:
            idx = int(iid)
            if 0 <= idx < len(self.steam_results):
                cg = self.steam_results[idx]
                entry, _ = self.store.add_or_update(cg.to_game_entry())
                saved_ids.append(entry.id)
                if and_queue and entry.id not in self.queue_ids:
                    self.queue_ids.append(entry.id)

        self.refresh_library_table()
        self.refresh_queue_ui()
        action = "Saved and added to queue" if and_queue else "Saved to library"
        self.status_var.set(f"{action}: {len(saved_ids)} game(s).")

    # ── Filter & Library Table ────────────────────────────────────────────────

    def set_method_filter(self, method: str) -> None:
        self.method_filter = method
        self._update_filter_styles()
        self.refresh_library_table()

    def _update_filter_styles(self) -> None:
        for label, btn in self.filter_btns.items():
            if label == self.method_filter:
                self._set_btn_colors(btn, ACCENT_INDIGO, ACCENT_INDIGO_HOVER)
            else:
                self._set_btn_colors(btn, BG_SURFACE, BG_SURFACE_HOVER)

    def refresh_library_table(self) -> None:
        selected = set(self.tree.selection())
        self.tree.delete(*self.tree.get_children())

        filtered = self.store.filter_games(self.search_var.get(), self.method_filter)
        total = len(self.store.games)
        if self.active_tab == "library":
            self.count_lbl.configure(text=f"Showing {len(filtered):,} / {total:,}")

        for idx, game in enumerate(filtered, start=1):
            self.tree.insert(
                "",
                "end",
                iid=game.id,
                values=(idx, game.name, game.executable or "—", game.method, game.app_id or "—"),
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

    # ── Game Detection (strictly games with App ID only) ──────────────────────

    def scan_active_game(self, silent: bool = False) -> None:
        detected = self.detector.detect_active_game()
        self.active_detected = detected

        if detected:
            self.det_dot.configure(fg=ACCENT_GREEN)
            badge_fg = BADGE_STEAM_FG if detected.method == "Steam" else BADGE_EXE_FG
            self.det_badge.configure(text=detected.method, fg=badge_fg)
            self.det_info_lbl.configure(
                text=(
                    f"{detected.name}   •   Exe: {detected.executable}   •   "
                    f"Method: {detected.method}   •   App ID: {detected.app_id}"
                ),
                fg=TEXT_PRIMARY,
            )
            if not silent:
                self.status_var.set(
                    f"Detected game: {detected.name} (App ID: {detected.app_id})"
                )
        else:
            self.det_dot.configure(fg=TEXT_MUTED)
            self.det_badge.configure(text="Idle", fg=TEXT_MUTED)
            self.det_info_lbl.configure(
                text="No running game with an App ID detected. Open a game or use 'Search Steam'.",
                fg=TEXT_SECONDARY,
            )
            if not silent:
                self.status_var.set("No running games with an App ID detected.")

    def _poll_detector_loop(self) -> None:
        if self.auto_detect_var.get():
            self.scan_active_game(silent=True)
        self.after(3000, self._poll_detector_loop)

    def capture_active_game(self) -> None:
        if not self.active_detected:
            self.scan_active_game(silent=True)
        if not self.active_detected:
            self.open_running_games_picker()
            return
        entry, added = self.store.add_or_update(self.active_detected.to_game_entry())
        self.switch_left_tab("library")
        if self.tree.exists(entry.id):
            self.tree.selection_set(entry.id)
            self.tree.see(entry.id)
        verb = "Captured and saved" if added else "Updated existing entry"
        self.status_var.set(f"{verb}: {entry.name} (App ID: {entry.app_id})")

    def open_running_games_picker(self) -> None:
        games = self.detector.detect_running_games()
        if not games:
            messagebox.showinfo(
                "No Running Games Detected",
                "No currently running games with an App ID were found.\n"
                "(Non-game apps like Spotify and browsers are hidden.)\n\n"
                "Tip: You can also find any game using the 'Search Steam' tab!",
                parent=self,
            )
            return
        dlg = RunningGamesDialog(self, games)
        self.wait_window(dlg)
        if dlg.result:
            entry, added = self.store.add_or_update(dlg.result.to_game_entry())
            self.switch_left_tab("library")
            if self.tree.exists(entry.id):
                self.tree.selection_set(entry.id)
                self.tree.see(entry.id)
            verb = "Captured" if added else "Updated"
            self.status_var.set(f"{verb}: {entry.name} (App ID: {entry.app_id})")

    def import_steam_games(self) -> None:
        self.detector.refresh_catalog()
        found = self.detector.steam_catalog.scan_installed_games(catalog=self.catalog)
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

    # ── Status Queue Management ───────────────────────────────────────────────

    def add_selected_to_queue(self) -> None:
        if self.active_tab == "steam_search":
            self.save_steam_selection(and_queue=True)
            return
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
            self.status_var.set(f"Added {added} game(s) to Status Queue.")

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
        valid_ids = [gid for gid in self.queue_ids if self.store.get_by_id(gid) is not None]
        self.queue_ids = valid_ids
        self.queue_title_lbl.configure(text=f"Status Queue ({len(valid_ids)})")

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

    # ── Timed Discord Status Controls ─────────────────────────────────────────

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

    def _resolve_target_games(self) -> list[GameEntry]:
        if self.queue_ids:
            return [g for gid in self.queue_ids if (g := self.store.get_by_id(gid))]
        if self.active_tab == "steam_search":
            sel = self.steam_tree.selection()
            entries: list[GameEntry] = []
            for iid in sel:
                idx = int(iid)
                if 0 <= idx < len(self.steam_results):
                    entries.append(self.steam_results[idx].to_game_entry())
            return entries
        return [g for gid in self.tree.selection() if (g := self.store.get_by_id(gid))]

    def start_discord_status(self) -> None:
        games = self._resolve_target_games()
        if not games:
            messagebox.showinfo(
                "No Game Selected",
                "Select a game in Games Library / Search Steam, or add games to the Status Queue.",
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

        session, errors = self.status_manager.start_session(games, duration_sec)
        if errors:
            messagebox.showwarning("Discord Status Warning", "\n\n".join(errors), parent=self)

        if session.active:
            names = ", ".join(item.game.name for item in session.presences)
            self._set_btn_colors(self.stop_btn, ACCENT_RED, ACCENT_RED_HOVER)
            self.status_var.set(f"Showing on Discord: {names}")
            self._update_timer_display()

    def stop_discord_status(self, auto_expired: bool = False) -> None:
        if not self.status_manager.is_running:
            return
        self.status_manager.stop_session()
        self._set_btn_colors(self.stop_btn, BG_SURFACE, BG_SURFACE_HOVER)
        self.timer_lbl.configure(
            text="Displays selected game(s) on your Discord status without launching the game.",
            fg=TEXT_MUTED,
        )
        if auto_expired:
            self.status_var.set("Timer finished — cleared Discord status.")
        else:
            self.status_var.set("Stopped — cleared Discord status.")

    def _update_timer_display(self) -> None:
        session = self.status_manager.session
        if not session or not session.active:
            return
        rem = session.remaining_seconds
        hrs, rem_m = divmod(rem, 3600)
        mins, secs = divmod(rem_m, 60)
        names = ", ".join(item.game.name for item in session.presences)
        self.timer_lbl.configure(
            text=f"Showing on Discord ({hrs:02d}:{mins:02d}:{secs:02d} left): {names}",
            fg=ACCENT_GREEN,
        )

    def _tick_timer_loop(self) -> None:
        if self.status_manager.is_running and self.status_manager.session:
            if self.status_manager.session.remaining_seconds <= 0:
                self.stop_discord_status(auto_expired=True)
            else:
                self._update_timer_display()
        self.after(500, self._tick_timer_loop)

    def _on_close(self) -> None:
        if self.status_manager.is_running:
            self.status_manager.stop_session()
        self.destroy()

    # ── GitHub Auto-Updater ───────────────────────────────────────────────────

    def check_for_updates(self, silent: bool = False) -> None:
        if not silent:
            self.status_var.set("Checking GitHub for updates...")

        def _worker() -> None:
            try:
                info = updater.check_for_update()
                self.after(0, lambda: self._handle_update_result(info, silent))
            except Exception as exc:
                if not silent:
                    self.after(
                        0,
                        lambda: self.status_var.set(f"Update check failed: {exc}"),
                    )

        threading.Thread(target=_worker, daemon=True).start()

    def _handle_update_result(
        self, info: updater.UpdateInfo | None, silent: bool
    ) -> None:
        if not info:
            if not silent:
                self.status_var.set(
                    f"You are already on the latest version (v{updater.CURRENT_VERSION})."
                )
                messagebox.showinfo(
                    "Up to Date",
                    f"You already have the latest version (v{updater.CURRENT_VERSION}).",
                    parent=self,
                )
            return

        notes_preview = f"\n\nRelease notes:\n{info.notes[:400]}" if info.notes else ""
        if not updater.is_frozen_exe():
            if not silent:
                messagebox.showinfo(
                    "Update Available",
                    f"Version {info.tag_name} is available on GitHub!\n"
                    f"Download it at:\n{info.release_url}{notes_preview}",
                    parent=self,
                )
            return

        proceed = messagebox.askyesno(
            "Update Available",
            f"A new version ({info.tag_name}) is available! "
            f"(You have v{updater.CURRENT_VERSION}.)"
            f"{notes_preview}\n\n"
            f"Download and restart automatically now?",
            parent=self,
        )
        if not proceed:
            self.status_var.set(f"Update {info.tag_name} available on GitHub.")
            return

        self.status_var.set(f"Downloading {info.tag_name}...")

        def _download_worker() -> None:
            try:
                updater.download_and_launch_updater(
                    info.download_url,
                    on_progress=lambda pct: self.after(
                        0, lambda p=pct: self.status_var.set(f"Downloading {info.tag_name}... {p}%")
                    ),
                )
                self.after(0, self._finish_update_and_exit)
            except Exception as exc:
                self.after(
                    0,
                    lambda: messagebox.showerror(
                        "Update Failed",
                        f"Could not install update {info.tag_name}:\n{exc}",
                        parent=self,
                    ),
                )

        threading.Thread(target=_download_worker, daemon=True).start()

    def _finish_update_and_exit(self) -> None:
        if self.status_manager.is_running:
            self.status_manager.stop_session()
        self.destroy()
