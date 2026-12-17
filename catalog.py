"""Discord detectable games catalog & Steam Store fuzzy search."""

from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
import json
import os
from pathlib import Path
import re
import sys
import time
import urllib.parse
import urllib.request

from models import GameEntry

if getattr(sys, "frozen", False):
    _APP_DIR = Path(sys.executable).resolve().parent
else:
    _APP_DIR = Path(__file__).resolve().parent

DISCORD_CACHE_PATH = _APP_DIR / "discord_catalog_cache.json"
DISCORD_DETECTABLE_URL = "https://discord.com/api/v9/applications/detectable"
STEAM_SEARCH_URL = "https://store.steampowered.com/api/storesearch/"
CACHE_TTL_SECONDS = 24 * 3600


def _norm_name(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _similarity(query_norm: str, target_norm: str) -> float:
    if not query_norm or not target_norm:
        return 0.0
    if query_norm == target_norm:
        return 1.0
    if target_norm.startswith(query_norm):
        return 0.94
    if query_norm in target_norm:
        return 0.85
    # Token overlap + SequenceMatcher ratio
    q_tokens = set(query_norm.split())
    t_tokens = set(target_norm.split())
    token_overlap = (len(q_tokens & t_tokens) / max(1, len(q_tokens))) * 0.8
    seq = SequenceMatcher(None, query_norm, target_norm).ratio()
    return max(token_overlap, seq)


@dataclass
class CatalogGame:
    discord_app_id: str
    name: str
    executable: str
    method: str  # "Exe" or "Steam"
    steam_app_id: str = ""
    aliases: tuple[str, ...] = ()

    def to_game_entry(self) -> GameEntry:
        return GameEntry(
            name=self.name,
            executable=self.executable,
            method=self.method,
            app_id=self.discord_app_id or self.steam_app_id,
            exe_path="",
        )


class GameCatalogService:
    """Caches Discord detectable games and searches Steam Store + Discord catalog."""

    def __init__(self, cache_path: Path = DISCORD_CACHE_PATH) -> None:
        self.cache_path = cache_path
        self.games: list[CatalogGame] = []
        self.by_exe: dict[str, CatalogGame] = {}
        self.by_name_norm: dict[str, CatalogGame] = {}
        self.loaded = False

    def load_or_fetch(self, force_refresh: bool = False) -> int:
        """Load cached Discord detectable catalog or download from Discord API."""
        raw_apps: list[dict] = []

        if not force_refresh and self.cache_path.is_file():
            try:
                age = time.time() - self.cache_path.stat().st_mtime
                if age < CACHE_TTL_SECONDS:
                    raw_apps = json.loads(self.cache_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                raw_apps = []

        if not raw_apps:
            req = urllib.request.Request(
                DISCORD_DETECTABLE_URL,
                headers={"User-Agent": "Mozilla/5.0"},
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw_apps = json.loads(resp.read().decode("utf-8", errors="replace"))
            try:
                self.cache_path.write_text(
                    json.dumps(raw_apps, ensure_ascii=False), encoding="utf-8"
                )
            except OSError:
                pass

        self._index_raw_apps(raw_apps)
        self.loaded = True
        return len(self.games)

    def _index_raw_apps(self, raw_apps: list[dict]) -> None:
        self.games.clear()
        self.by_exe.clear()
        self.by_name_norm.clear()

        for item in raw_apps:
            if not isinstance(item, dict):
                continue
            app_id = str(item.get("id") or "").strip()
            name = str(item.get("name") or "").strip()
            if not app_id or not name:
                continue

            win_exes: list[str] = []
            for exe_obj in item.get("executables") or []:
                if isinstance(exe_obj, dict) and exe_obj.get("os") == "win32":
                    exe_raw = str(exe_obj.get("name") or "").strip()
                    if exe_raw:
                        win_exes.append(os.path.basename(exe_raw.replace("/", "\\")))

            primary_exe = win_exes[0] if win_exes else ""
            method = "Exe" if primary_exe else "Steam"
            aliases = tuple(
                str(a).strip() for a in (item.get("aliases") or []) if isinstance(a, str) and a.strip()
            )
            cg = CatalogGame(
                discord_app_id=app_id,
                name=name,
                executable=primary_exe,
                method=method,
                aliases=aliases,
            )
            self.games.append(cg)

            norm = _norm_name(name)
            if norm and norm not in self.by_name_norm:
                self.by_name_norm[norm] = cg
            for alias in aliases:
                anorm = _norm_name(alias)
                if anorm and anorm not in self.by_name_norm:
                    self.by_name_norm[anorm] = cg

            for exe in win_exes:
                key = exe.lower()
                if key not in self.by_exe:
                    self.by_exe[key] = cg

    def match_by_executable(self, exe_name: str) -> CatalogGame | None:
        if not exe_name:
            return None
        return self.by_exe.get(os.path.basename(exe_name).lower())

    def match_by_name(self, game_name: str) -> CatalogGame | None:
        norm = _norm_name(game_name)
        if not norm:
            return None
        exact = self.by_name_norm.get(norm)
        if exact:
            return exact
        # Best close match above high threshold
        best: CatalogGame | None = None
        best_score = 0.0
        for cg in self.games:
            score = _similarity(norm, _norm_name(cg.name))
            if score > best_score:
                best_score = score
                best = cg
        return best if best_score >= 0.86 else None

    def search_steam(self, query: str, limit: int = 35) -> list[CatalogGame]:
        """Search Steam Store for games close to query, enriched with Discord App IDs."""
        q = query.strip()
        if not q:
            return []
        q_norm = _norm_name(q)

        results_map: dict[str, tuple[float, CatalogGame]] = {}

        # 1. Query Steam Store Search API
        try:
            params = urllib.parse.urlencode({"term": q, "l": "english", "cc": "US"})
            req = urllib.request.Request(
                f"{STEAM_SEARCH_URL}?{params}",
                headers={"User-Agent": "Mozilla/5.0"},
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            for item in data.get("items") or []:
                steam_id = str(item.get("id") or "").strip()
                name = str(item.get("name") or "").strip()
                if not name:
                    continue
                discord_match = self.match_by_name(name) if self.loaded else None
                cg = CatalogGame(
                    discord_app_id=discord_match.discord_app_id if discord_match else "",
                    name=name,
                    executable=discord_match.executable if discord_match else "",
                    method="Steam",
                    steam_app_id=steam_id,
                )
                score = _similarity(q_norm, _norm_name(name)) + 0.12  # boost Steam matches
                key = _norm_name(name)
                if key not in results_map or score > results_map[key][0]:
                    results_map[key] = (score, cg)
        except Exception:
            pass

        # 2. Also include close fuzzy matches from Discord detectable catalog
        if self.loaded:
            for cg in self.games:
                name_norm = _norm_name(cg.name)
                if not name_norm:
                    continue
                # Fast pre-filter for speed across 25k entries
                score = 0.0
                if q_norm in name_norm:
                    score = 0.95 if name_norm.startswith(q_norm) else 0.85
                else:
                    # Check token or fuzzy closeness
                    first_tok = q_norm.split()[0]
                    if first_tok and first_tok[:3] in name_norm:
                        score = _similarity(q_norm, name_norm)
                if score >= 0.62:
                    key = name_norm
                    if key not in results_map:
                        results_map[key] = (score, cg)
                    else:
                        prev_score, prev_cg = results_map[key]
                        if not prev_cg.discord_app_id:
                            prev_cg.discord_app_id = cg.discord_app_id
                            prev_cg.executable = prev_cg.executable or cg.executable
                        if score > prev_score:
                            results_map[key] = (score, prev_cg)

        ranked = sorted(
            results_map.values(),
            key=lambda pair: (
                1 if pair[1].discord_app_id else 0,
                round(pair[0], 3),
                -len(pair[1].name),
            ),
            reverse=True,
        )
        return [cg for _score, cg in ranked[:limit]]
