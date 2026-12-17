"""Built-in GitHub Releases auto-updater for GameLauncher.exe."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import urllib.request

CURRENT_VERSION = "1.2.0"
GITHUB_REPO = "Kitsunexviii/game-launcher"
LATEST_RELEASE_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
ASSET_NAME = "GameLauncher.exe"

CREATE_NO_WINDOW = 0x08000000


@dataclass
class UpdateInfo:
    version: str
    tag_name: str
    download_url: str
    release_url: str
    notes: str = ""


def parse_version(ver: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", ver or "")
    return tuple(int(n) for n in nums) if nums else (0,)


def is_newer_version(latest: str, current: str = CURRENT_VERSION) -> bool:
    return parse_version(latest) > parse_version(current)


def is_frozen_exe() -> bool:
    return bool(getattr(sys, "frozen", False))


def check_for_update(timeout: int = 8) -> UpdateInfo | None:
    """Return UpdateInfo if a newer GitHub release with GameLauncher.exe exists, else None."""
    req = urllib.request.Request(
        LATEST_RELEASE_API,
        headers={
            "User-Agent": f"GameLauncher/{CURRENT_VERSION}",
            "Accept": "application/vnd.github+json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))

    tag_name = str(data.get("tag_name") or "").strip()
    if not tag_name or not is_newer_version(tag_name, CURRENT_VERSION):
        return None

    download_url = ""
    for asset in data.get("assets") or []:
        if isinstance(asset, dict):
            name = str(asset.get("name") or "")
            if name.lower() == ASSET_NAME.lower() or name.lower().endswith(".exe"):
                download_url = str(asset.get("browser_download_url") or "")
                break

    if not download_url:
        return None

    return UpdateInfo(
        version=tag_name.lstrip("vV"),
        tag_name=tag_name,
        download_url=download_url,
        release_url=str(data.get("html_url") or f"https://github.com/{GITHUB_REPO}/releases"),
        notes=str(data.get("body") or "").strip(),
    )


def download_and_launch_updater(download_url: str, on_progress=None) -> Path:
    """Download the new .exe next to the current .exe and start the swapper script."""
    if not is_frozen_exe():
        raise RuntimeError(
            "Auto-replacing only runs when launched from GameLauncher.exe (not Python source)."
        )

    current_exe = Path(sys.executable).resolve()
    staged_exe = current_exe.with_name(current_exe.name + ".new")

    req = urllib.request.Request(
        download_url,
        headers={"User-Agent": f"GameLauncher/{CURRENT_VERSION}"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        downloaded = 0
        with staged_exe.open("wb") as out:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                out.write(chunk)
                downloaded += len(chunk)
                if on_progress and total > 0:
                    on_progress(min(100, int(downloaded * 100 / total)))

    # Validate PE executable magic bytes ('MZ')
    with staged_exe.open("rb") as chk:
        magic = chk.read(2)
    if magic != b"MZ":
        staged_exe.unlink(missing_ok=True)
        raise RuntimeError("Downloaded update file was not a valid Windows executable.")

    # Write a small self-deleting batch script to replace the exe after we exit
    pid = os.getpid()
    bat_path = Path(tempfile.gettempdir()) / f"gamelauncher_update_{pid}.bat"
    bat_content = (
        "@echo off\n"
        "setlocal\n"
        f'set "TARGET={current_exe}"\n'
        f'set "STAGED={staged_exe}"\n'
        "for /L %%i in (1,1,20) do (\n"
        '  move /Y "%STAGED%" "%TARGET%" >nul 2>&1\n'
        "  if not errorlevel 1 goto :launch\n"
        "  ping -n 2 127.0.0.1 >nul\n"
        ")\n"
        ":launch\n"
        'start "" "%TARGET%"\n'
        'del "%~f0" >nul 2>&1\n'
    )
    bat_path.write_text(bat_content, encoding="utf-8")

    subprocess.Popen(
        ["cmd.exe", "/c", str(bat_path)],
        creationflags=CREATE_NO_WINDOW,
        close_fds=True,
    )
    return staged_exe
