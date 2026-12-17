# Game Detector & Timed Launcher

A lightweight, dark-mode Windows desktop tool for automatically detecting currently playing PC games, saving them to a local library, and launching them with a custom countdown timer.

## Features

- **Automatic Game Detection:** Detects currently running games on Windows and extracts **Game Name**, **Executable**, **Method** (`Steam` / `Exe`), and **App ID** (via Steam manifests, `steam_appid.txt`, and Steam's `RunningAppID`).
- **One-Click Capture & Steam Import:** Capture your active game, pick from any running app, or bulk-import your installed Steam library.
- **Games Library & Play Queue:** Search, filter (`All` / `Exe` / `Steam`), multi-select, edit, delete, and queue games with automatic local persistence (`games_library.json`).
- **Timed Play Controls:** Set a custom play duration (hours & minutes, or quick `15m` / `30m` / `60m` presets), launch selected or queued games, view a live countdown timer, and automatically stop them when time expires.

## Running from Source

Requires Python 3.10+ on Windows (zero external dependencies):

```bash
python main.py
```

Or double-click `run.bat`.
