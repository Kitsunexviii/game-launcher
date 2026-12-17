"""Windows game process detector and Steam metadata resolver (zero external deps)."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
import re
from pathlib import Path
import winreg

from models import DetectedProcess, GameEntry

# Win32 constants
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TH32CS_SNAPPROCESS = 0x00000002
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

# Common non-game Windows/system/utility executables to exclude from auto-detection
IGNORED_EXECUTABLES = {
    "explorer.exe",
    "dwm.exe",
    "searchhost.exe",
    "searchapp.exe",
    "startmenuexperiencehost.exe",
    "shellexperiencehost.exe",
    "textinputhost.exe",
    "applicationframehost.exe",
    "systemsettings.exe",
    "taskmgr.exe",
    "conhost.exe",
    "cmd.exe",
    "powershell.exe",
    "pwsh.exe",
    "windowsterminal.exe",
    "python.exe",
    "pythonw.exe",
    "code.exe",
    "chrome.exe",
    "msedge.exe",
    "firefox.exe",
    "brave.exe",
    "opera.exe",
    "discord.exe",
    "discordptb.exe",
    "discordcanary.exe",
    "steam.exe",
    "steamwebhelper.exe",
    "epicgameslauncher.exe",
    "epicwebhelper.exe",
    "battle.net.exe",
    "riotclientservices.exe",
    "riotclientux.exe",
    "galaxyclient.exe",
    "ubisoftconnect.exe",
    "eadesktop.exe",
    "spotify.exe",
    "obs64.exe",
    "obs32.exe",
    "nvidia overlay.exe",
    "nvcontainer.exe",
    "lockapp.exe",
    "widgets.exe",
    "phoneexperiencehost.exe",
    "notepad.exe",
    "mspaint.exe",
    "calc.exe",
    "calculatorapp.exe",
    "snippingtool.exe",
    "screenclippinghost.exe",
    "mmc.exe",
    "regedit.exe",
    "svchost.exe",
    "runtimebroker.exe",
    "dllhost.exe",
    "sihost.exe",
    "ctfmon.exe",
}

GAME_PATH_HINTS = (
    "\\steamapps\\common\\",
    "\\epic games\\",
    "\\riot games\\",
    "\\gog games\\",
    "\\xboxgames\\",
    "\\ubisoft game launcher\\games\\",
    "\\ea games\\",
    "\\origin games\\",
    "\\games\\",
)

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


def get_process_exe_path(pid: int) -> str:
    """Return full executable path for a PID, or empty string if inaccessible."""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        buf_len = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(buf_len.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(buf_len)):
            return buf.value
        return ""
    finally:
        kernel32.CloseHandle(handle)


def list_all_processes() -> list[tuple[int, str, str]]:
    """Return list of (pid, exe_name, exe_path) for running processes."""
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snapshot == INVALID_HANDLE_VALUE:
        return []
    results: list[tuple[int, str, str]] = []
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        if not kernel32.Process32FirstW(snapshot, ctypes.byref(entry)):
            return []
        while True:
            pid = entry.th32ProcessID
            exe_name = entry.szExeFile
            exe_path = get_process_exe_path(pid)
            results.append((pid, exe_name, exe_path))
            if not kernel32.Process32NextW(snapshot, ctypes.byref(entry)):
                break
    finally:
        kernel32.CloseHandle(snapshot)
    return results


def get_visible_window_processes() -> dict[int, tuple[str, bool]]:
    """Return {pid: (window_title, is_foreground)} for visible top-level windows."""
    fg_hwnd = user32.GetForegroundWindow()
    fg_pid = wintypes.DWORD(0)
    if fg_hwnd:
        user32.GetWindowThreadProcessId(fg_hwnd, ctypes.byref(fg_pid))

    windows: dict[int, tuple[str, bool]] = {}

    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def enum_cb(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if not title:
            return True
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        pid_val = pid.value
        is_fg = pid_val == fg_pid.value
        # Keep foreground or longest non-empty title per PID
        if pid_val not in windows or is_fg or len(title) > len(windows[pid_val][0]):
            windows[pid_val] = (title, is_fg)
        return True

    user32.EnumWindows(WNDENUMPROC(enum_cb), 0)
    return windows


def _read_registry_value(root: int, subkey: str, value_name: str) -> str:
    try:
        with winreg.OpenKey(root, subkey) as key:
            val, _ = winreg.QueryValueEx(key, value_name)
            return str(val)
    except OSError:
        return ""


def get_steam_running_appid() -> str:
    """Return Steam's currently active RunningAppID from Windows Registry (or '')."""
    val = _read_registry_value(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "RunningAppID")
    if val and val.isdigit() and int(val) > 0:
        return val
    return ""


def get_steam_root() -> Path | None:
    """Locate Steam's installation directory from Windows Registry or common paths."""
    candidates = [
        _read_registry_value(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
        _read_registry_value(
            winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"
        ),
        _read_registry_value(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
        r"C:\Program Files (x86)\Steam",
        r"C:\Program Files\Steam",
    ]
    for path_str in candidates:
        if path_str:
            p = Path(path_str)
            if p.is_dir():
                return p
    return None


def _parse_steam_library_folders(steam_root: Path) -> list[Path]:
    """Parse Steam's libraryfolders.vdf to discover all steamapps directories."""
    libraries: list[Path] = []
    main_apps = steam_root / "steamapps"
    if main_apps.is_dir():
        libraries.append(main_apps)

    vdf_path = main_apps / "libraryfolders.vdf"
    if not vdf_path.is_file():
        return libraries

    try:
        text = vdf_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return libraries

    for match in re.finditer(r'"path"\s+"([^"]+)"', text, re.IGNORECASE):
        raw = match.group(1).replace("\\\\", "\\")
        apps_dir = Path(raw) / "steamapps"
        if apps_dir.is_dir() and apps_dir not in libraries:
            libraries.append(apps_dir)

    return libraries


def _parse_acf_field(text: str, field_name: str) -> str:
    match = re.search(rf'"{re.escape(field_name)}"\s+"([^"]*)"', text, re.IGNORECASE)
    return match.group(1).strip() if match else ""


class SteamCatalog:
    """Indexes installed Steam games from local appmanifest_*.acf files."""

    def __init__(self) -> None:
        self.by_install_path: dict[str, tuple[str, str]] = {}  # lower path -> (appid, name)
        self.by_appid: dict[str, tuple[str, Path]] = {}  # appid -> (name, install_dir)
        self.refresh()

    def refresh(self) -> None:
        self.by_install_path.clear()
        self.by_appid.clear()
        steam_root = get_steam_root()
        if not steam_root:
            return

        for apps_dir in _parse_steam_library_folders(steam_root):
            for acf in apps_dir.glob("appmanifest_*.acf"):
                try:
                    text = acf.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                appid = _parse_acf_field(text, "appid")
                name = _parse_acf_field(text, "name")
                installdir = _parse_acf_field(text, "installdir")
                if not appid or not name or not installdir:
                    continue
                full_dir = apps_dir / "common" / installdir
                norm = os.path.normcase(os.path.abspath(str(full_dir)))
                self.by_install_path[norm] = (appid, name)
                self.by_appid[appid] = (name, full_dir)

    def match_exe_path(self, exe_path: str) -> tuple[str, str] | None:
        """If exe_path belongs to an installed Steam game, return (appid, name)."""
        if not exe_path:
            return None
        norm_exe = os.path.normcase(os.path.abspath(exe_path))
        for install_norm, info in self.by_install_path.items():
            prefix = install_norm.rstrip("\\") + "\\"
            if norm_exe.startswith(prefix):
                return info
        return None

    def scan_installed_games(self) -> list[GameEntry]:
        """Return GameEntry list for all installed Steam games with a detected main .exe."""
        entries: list[GameEntry] = []
        for appid, (name, install_dir) in sorted(
            self.by_appid.items(), key=lambda kv: kv[1][0].lower()
        ):
            if name.lower().startswith("steamworks common redistributables"):
                continue
            exe_file = _guess_main_executable(install_dir, name)
            entries.append(
                GameEntry(
                    name=name,
                    executable=exe_file.name if exe_file else "",
                    method="Steam",
                    app_id=appid,
                    exe_path=str(exe_file) if exe_file else "",
                )
            )
        return entries


def _guess_main_executable(install_dir: Path, game_name: str) -> Path | None:
    """Best-effort heuristic to find the main .exe inside a game's install folder."""
    if not install_dir.is_dir():
        return None
    skip_words = ("unins", "crash", "redist", "setup", "vcredist", "dxsetup", "updater", "helper")
    candidates: list[Path] = []
    try:
        # Check root and up to 2 levels deep
        for pattern in ("*.exe", "*/*.exe", "*/*/*.exe"):
            for p in install_dir.glob(pattern):
                low = p.name.lower()
                if any(w in low for w in skip_words):
                    continue
                candidates.append(p)
            if candidates:
                break
    except OSError:
        return None

    if not candidates:
        return None

    clean_game = re.sub(r"[^a-z0-9]", "", game_name.lower())

    def rank(p: Path) -> tuple[int, int]:
        stem = re.sub(r"[^a-z0-9]", "", p.stem.lower())
        name_match = 1 if (clean_game and (stem in clean_game or clean_game in stem)) else 0
        try:
            size = p.stat().st_size
        except OSError:
            size = 0
        return (name_match, size)

    candidates.sort(key=rank, reverse=True)
    return candidates[0]


def _find_steam_appid_txt(exe_path: str) -> str:
    """Check for steam_appid.txt next to the executable or one directory above."""
    if not exe_path:
        return ""
    exe_dir = Path(exe_path).parent
    for folder in (exe_dir, exe_dir.parent):
        candidate = folder / "steam_appid.txt"
        if candidate.is_file():
            try:
                content = candidate.read_text(encoding="utf-8", errors="ignore").strip()
                if content.isdigit():
                    return content
            except OSError:
                pass
    return ""


def _clean_game_name(window_title: str, exe_name: str) -> str:
    if window_title:
        # Strip trailing version/FPS tags if overly noisy, keep readable title
        cleaned = window_title.strip()
        if cleaned:
            return cleaned
    stem = Path(exe_name).stem
    return stem.replace("_", " ").replace("-", " ").strip() or exe_name


class GameDetector:
    """Detects currently running games and windowed applications on Windows."""

    def __init__(self) -> None:
        self.steam_catalog = SteamCatalog()
        self.own_pid = os.getpid()

    def refresh_catalog(self) -> None:
        self.steam_catalog.refresh()

    def detect_running_apps(self, include_all_windowed: bool = False) -> list[DetectedProcess]:
        """Return ranked list of detected running games (or all windowed apps)."""
        visible_windows = get_visible_window_processes()
        running_steam_appid = get_steam_running_appid()
        detected: list[DetectedProcess] = []
        seen_paths: set[str] = set()

        for pid, (title, is_fg) in visible_windows.items():
            if pid == self.own_pid:
                continue
            exe_path = get_process_exe_path(pid)
            if not exe_path:
                continue

            exe_name = os.path.basename(exe_path)
            exe_lower = exe_name.lower()
            path_lower = exe_path.lower()

            if not include_all_windowed:
                if exe_lower in IGNORED_EXECUTABLES:
                    continue
                if path_lower.startswith((r"c:\windows\\", r"c:\windows\system32\\")):
                    continue

            norm_key = os.path.normcase(exe_path)
            if norm_key in seen_paths:
                continue
            seen_paths.add(norm_key)

            score = 0
            method = "Exe"
            app_id = ""
            game_name = _clean_game_name(title, exe_name)

            # 1. Check Steam catalog match
            steam_match = self.steam_catalog.match_exe_path(exe_path)
            if steam_match:
                app_id, game_name = steam_match
                method = "Steam"
                score += 100

            # 2. Check steam_appid.txt next to executable
            if not app_id:
                txt_appid = _find_steam_appid_txt(exe_path)
                if txt_appid:
                    app_id = txt_appid
                    method = "Steam"
                    score += 80

            # 3. Check Steam's active RunningAppID in registry
            if running_steam_appid:
                if app_id == running_steam_appid:
                    score += 50
                elif not app_id and "\\steamapps\\common\\" in path_lower:
                    app_id = running_steam_appid
                    method = "Steam"
                    score += 90

            # 4. Path heuristics for non-Steam games
            if any(hint in path_lower for hint in GAME_PATH_HINTS):
                score += 40

            # 5. Foreground window bonus
            if is_fg:
                score += 15

            detected.append(
                DetectedProcess(
                    pid=pid,
                    name=game_name,
                    executable=exe_name,
                    exe_path=exe_path,
                    method=method,
                    app_id=app_id,
                    window_title=title,
                    score=score,
                    is_foreground=is_fg,
                )
            )

        detected.sort(key=lambda d: (d.score, d.is_foreground, d.name.lower()), reverse=True)
        return detected

    def detect_active_game(self) -> DetectedProcess | None:
        """Return the highest-confidence currently running game, if any."""
        apps = self.detect_running_apps(include_all_windowed=False)
        if not apps:
            return None
        return apps[0]
