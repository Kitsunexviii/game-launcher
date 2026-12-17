# Discord Game Status & Detector

A lightweight, dark-mode Windows desktop tool for detecting games you're playing, searching Steam games, and displaying them on your **Discord status** for a chosen duration — **without launching the actual game**.

## Features

- **Discord Status Without Launching Games:** Uses Discord's local Rich Presence IPC so your selected game shows as "Playing ..." on your Discord profile for your chosen duration (hours & minutes or `15m` / `30m` / `60m` presets), then clears automatically when the timer ends.
- **Built-In Steam Search:** Search for games on Steam right inside the app with fuzzy matching close to your text, automatically enriched with Discord App IDs and executables.
- **App-ID-Only Game Detection:** Automatically detects running games that have a real Discord/Steam App ID (filtering out non-game apps like Spotify, browsers, and utilities).
- **Games Library & Status Queue:** Save captured or searched games locally in `games_library.json`, filter by `All` / `Exe` / `Steam`, and queue games to display on Discord.
- **Built-In GitHub Auto-Updater:** Automatically checks GitHub Releases on launch (and via **Check for Updates**) to download, replace `GameLauncher.exe`, and relaunch seamlessly.

## Running from Source

Requires Python 3.10+ on Windows (zero external dependencies):

```bash
python main.py
```

Or download `GameLauncher.exe` from the **Releases** page.
