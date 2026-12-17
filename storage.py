"""JSON persistence for the local Games Library."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Iterable

from models import GameEntry

if getattr(sys, "frozen", False):
    APP_DIR = Path(sys.executable).resolve().parent
else:
    APP_DIR = Path(__file__).resolve().parent

DEFAULT_LIBRARY_PATH = APP_DIR / "games_library.json"


class GameLibraryStore:
    """Loads, saves, and manages GameEntry records in a local JSON file."""

    def __init__(self, path: Path | str = DEFAULT_LIBRARY_PATH) -> None:
        self.path = Path(path)
        self.games: list[GameEntry] = []
        self.load()

    def load(self) -> list[GameEntry]:
        if not self.path.is_file():
            self.games = []
            return self.games
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                self.games = [GameEntry.from_dict(item) for item in raw if isinstance(item, dict)]
            elif isinstance(raw, dict) and isinstance(raw.get("games"), list):
                self.games = [
                    GameEntry.from_dict(item) for item in raw["games"] if isinstance(item, dict)
                ]
            else:
                self.games = []
        except (OSError, json.JSONDecodeError):
            self.games = []
        return self.games

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"games": [g.to_dict() for g in self.games]}
        tmp_path = self.path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp_path.replace(self.path)

    def get_by_id(self, game_id: str) -> GameEntry | None:
        for g in self.games:
            if g.id == game_id:
                return g
        return None

    def find_duplicate(self, entry: GameEntry) -> GameEntry | None:
        """Return an existing entry matching app_id, exe_path, or (name + executable)."""
        for existing in self.games:
            if entry.app_id and existing.app_id and entry.app_id == existing.app_id:
                return existing
            if (
                entry.exe_path
                and existing.exe_path
                and entry.exe_path.lower() == existing.exe_path.lower()
            ):
                return existing
            if (
                entry.name.lower() == existing.name.lower()
                and entry.executable.lower() == existing.executable.lower()
            ):
                return existing
        return None

    def add_or_update(self, entry: GameEntry) -> tuple[GameEntry, bool]:
        """Add entry or update existing duplicate. Returns (entry, was_added)."""
        dup = self.find_duplicate(entry)
        if dup is not None:
            dup.name = entry.name
            dup.executable = entry.executable or dup.executable
            dup.method = entry.method or dup.method
            dup.app_id = entry.app_id or dup.app_id
            dup.exe_path = entry.exe_path or dup.exe_path
            self.save()
            return dup, False
        self.games.append(entry)
        self.save()
        return entry, True

    def add_many(self, entries: Iterable[GameEntry]) -> tuple[int, int]:
        """Bulk add entries without duplicating. Returns (added_count, updated_count)."""
        added = 0
        updated = 0
        for entry in entries:
            dup = self.find_duplicate(entry)
            if dup is not None:
                dup.name = entry.name or dup.name
                dup.executable = entry.executable or dup.executable
                dup.method = entry.method or dup.method
                dup.app_id = entry.app_id or dup.app_id
                dup.exe_path = entry.exe_path or dup.exe_path
                updated += 1
            else:
                self.games.append(entry)
                added += 1
        if added or updated:
            self.save()
        return added, updated

    def update(self, game_id: str, **fields: str) -> GameEntry | None:
        game = self.get_by_id(game_id)
        if not game:
            return None
        for key in ("name", "executable", "method", "app_id", "exe_path"):
            if key in fields:
                setattr(game, key, fields[key])
        self.save()
        return game

    def delete(self, game_ids: Iterable[str]) -> int:
        id_set = set(game_ids)
        before = len(self.games)
        self.games = [g for g in self.games if g.id not in id_set]
        removed = before - len(self.games)
        if removed:
            self.save()
        return removed

    def filter_games(self, query: str = "", method_filter: str = "All") -> list[GameEntry]:
        q = query.strip().lower()
        results: list[GameEntry] = []
        for g in self.games:
            if method_filter != "All" and g.method.lower() != method_filter.lower():
                continue
            if q:
                haystack = f"{g.name} {g.executable} {g.method} {g.app_id}".lower()
                if q not in haystack:
                    continue
            results.append(g)
        return results
