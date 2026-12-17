"""Timed game launcher and Windows process terminator."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
import subprocess
import time
from dataclasses import dataclass, field

from detector import list_all_processes
from models import GameEntry

PROCESS_TERMINATE = 0x0001
WM_CLOSE = 0x0010

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32


def _send_wm_close_to_pid(target_pid: int) -> None:
    """Send WM_CLOSE to all top-level windows belonging to target_pid."""
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def enum_cb(hwnd: int, _lparam: int) -> bool:
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == target_pid:
            user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        return True

    user32.EnumWindows(WNDENUMPROC(enum_cb), 0)


def _terminate_pid(pid: int) -> bool:
    handle = kernel32.OpenProcess(PROCESS_TERMINATE, False, pid)
    if not handle:
        return False
    try:
        return bool(kernel32.TerminateProcess(handle, 0))
    finally:
        kernel32.CloseHandle(handle)


def _find_matching_pids(game: GameEntry) -> list[int]:
    """Find currently running PIDs matching a game's exe_path or executable name."""
    target_path = os.path.normcase(os.path.abspath(game.exe_path)) if game.exe_path else ""
    target_exe = game.executable.lower().strip()
    if not target_path and not target_exe:
        return []

    own_pid = os.getpid()
    pids: list[int] = []
    for pid, exe_name, exe_path in list_all_processes():
        if pid == own_pid:
            continue
        if target_path and exe_path:
            if os.path.normcase(os.path.abspath(exe_path)) == target_path:
                pids.append(pid)
                continue
        if target_exe and exe_name.lower() == target_exe:
            pids.append(pid)
    return pids


@dataclass
class LaunchedGame:
    game: GameEntry
    popen: subprocess.Popen | None = None
    launch_note: str = ""


@dataclass
class PlaySession:
    """Tracks an active timed play session across one or more games."""

    games: list[GameEntry]
    duration_seconds: int
    started_at: float = field(default_factory=time.monotonic)
    launched: list[LaunchedGame] = field(default_factory=list)
    active: bool = True

    @property
    def remaining_seconds(self) -> int:
        if not self.active:
            return 0
        elapsed = time.monotonic() - self.started_at
        return max(0, int(round(self.duration_seconds - elapsed)))


class TimedGameLauncher:
    """Launches selected/queued games and stops them when the timer ends."""

    def __init__(self) -> None:
        self.session: PlaySession | None = None

    @property
    def is_running(self) -> bool:
        return self.session is not None and self.session.active

    def start_session(
        self, games: list[GameEntry], duration_seconds: int
    ) -> tuple[PlaySession, list[str]]:
        """Launch all given games and start a timed session. Returns (session, errors)."""
        if self.is_running:
            self.stop_session()

        session = PlaySession(games=list(games), duration_seconds=max(1, duration_seconds))
        errors: list[str] = []

        for game in games:
            launched, err = self._launch_single(game)
            if err:
                errors.append(f"{game.name}: {err}")
            if launched:
                session.launched.append(launched)

        if not session.launched:
            session.active = False
            self.session = None
            return session, errors

        self.session = session
        return session, errors

    def _launch_single(self, game: GameEntry) -> tuple[LaunchedGame | None, str]:
        method = (game.method or "Exe").strip().lower()

        # Steam launch via steam://rungameid/<appid>
        if method == "steam" and game.app_id.strip().isdigit():
            uri = f"steam://rungameid/{game.app_id.strip()}"
            try:
                os.startfile(uri)
                return LaunchedGame(game=game, popen=None, launch_note=uri), ""
            except OSError as exc:
                # Fall back to direct executable if available
                if not (game.exe_path and os.path.isfile(game.exe_path)):
                    return None, f"Failed to open {uri} ({exc})"

        # Direct executable launch
        exe_target = game.exe_path.strip()
        if exe_target and os.path.isfile(exe_target):
            try:
                cwd = os.path.dirname(exe_target) or None
                proc = subprocess.Popen([exe_target], cwd=cwd)
                return LaunchedGame(game=game, popen=proc, launch_note=exe_target), ""
            except OSError as exc:
                return None, f"Failed to launch {exe_target} ({exc})"

        # Fallback: try executable name on PATH
        if game.executable.strip():
            try:
                proc = subprocess.Popen([game.executable.strip()])
                return LaunchedGame(game=game, popen=proc, launch_note=game.executable), ""
            except OSError as exc:
                return (
                    None,
                    f"Executable path not set or not found ('{game.executable}'). "
                    f"Edit the game entry to set its full .exe path or Steam App ID. ({exc})",
                )

        return None, "No valid executable path or Steam App ID configured."

    def stop_session(self) -> int:
        """Stop all games in the active session. Returns number of processes closed."""
        if not self.session:
            return 0

        closed_count = 0
        pids_to_close: set[int] = set()

        for item in self.session.launched:
            if item.popen is not None and item.popen.poll() is None:
                pids_to_close.add(item.popen.pid)
            for pid in _find_matching_pids(item.game):
                pids_to_close.add(pid)

        # First attempt graceful close via WM_CLOSE
        for pid in pids_to_close:
            _send_wm_close_to_pid(pid)

        if pids_to_close:
            time.sleep(0.4)

        # Force terminate any remaining tracked processes
        for item in self.session.launched:
            if item.popen is not None and item.popen.poll() is None:
                try:
                    item.popen.terminate()
                    closed_count += 1
                except OSError:
                    pass
            for pid in _find_matching_pids(item.game):
                if _terminate_pid(pid):
                    closed_count += 1

        self.session.active = False
        self.session = None
        return closed_count
