"""Timed Discord Rich Presence status manager (does NOT launch actual games)."""

from __future__ import annotations

from dataclasses import dataclass, field
import time

from catalog import GameCatalogService
from discord_rpc import DiscordIPCError, DiscordRPCClient, current_unix_ts
from models import GameEntry


@dataclass
class ActivePresence:
    game: GameEntry
    client: DiscordRPCClient
    discord_app_id: str


@dataclass
class StatusSession:
    """Tracks an active timed Discord status session without launching games."""

    games: list[GameEntry]
    duration_seconds: int
    started_at: float = field(default_factory=time.monotonic)
    presences: list[ActivePresence] = field(default_factory=list)
    active: bool = True

    @property
    def remaining_seconds(self) -> int:
        if not self.active:
            return 0
        elapsed = time.monotonic() - self.started_at
        return max(0, int(round(self.duration_seconds - elapsed)))


class TimedStatusManager:
    """Displays selected/queued games on Discord status for a chosen duration."""

    def __init__(self, catalog: GameCatalogService | None = None) -> None:
        self.catalog = catalog
        self.session: StatusSession | None = None

    @property
    def is_running(self) -> bool:
        return self.session is not None and self.session.active

    def _resolve_discord_app_id(self, game: GameEntry) -> str:
        raw_id = game.app_id.strip()
        # Discord snowflake IDs are 17-20 digits; Steam App IDs are shorter (usually <= 10 digits)
        if raw_id.isdigit() and len(raw_id) >= 16:
            return raw_id

        # Try resolving a Discord App ID from the catalog by executable or game name
        if self.catalog and self.catalog.loaded:
            if game.executable:
                match = self.catalog.match_by_executable(game.executable)
                if match and match.discord_app_id:
                    return match.discord_app_id
            match = self.catalog.match_by_name(game.name)
            if match and match.discord_app_id:
                return match.discord_app_id

        return ""

    def start_session(
        self, games: list[GameEntry], duration_seconds: int
    ) -> tuple[StatusSession, list[str]]:
        """Connect to Discord Rich Presence IPC for each game without launching any game."""
        if self.is_running:
            self.stop_session()

        duration = max(1, duration_seconds)
        session = StatusSession(games=list(games), duration_seconds=duration)
        errors: list[str] = []

        start_ts = current_unix_ts()
        end_ts = start_ts + duration

        for game in games:
            discord_id = self._resolve_discord_app_id(game)
            if not discord_id:
                errors.append(
                    f"{game.name}: No Discord App ID found. "
                    f"(Its ID '{game.app_id or 'none'}' is not a Discord App ID — "
                    f"try searching for the game in 'Search Steam' to grab its Discord App ID.)"
                )
                continue

            client = DiscordRPCClient(discord_id)
            try:
                client.connect()
                client.set_activity(start_timestamp=start_ts, end_timestamp=end_ts)
                session.presences.append(
                    ActivePresence(game=game, client=client, discord_app_id=discord_id)
                )
            except DiscordIPCError as exc:
                client.close()
                errors.append(f"{game.name}: {exc}")

        if not session.presences:
            session.active = False
            self.session = None
            return session, errors

        self.session = session
        return session, errors

    def stop_session(self) -> int:
        """Clear Discord status and close all IPC connections."""
        if not self.session:
            return 0
        count = 0
        for item in self.session.presences:
            try:
                item.client.close()
                count += 1
            except Exception:
                pass
        self.session.active = False
        self.session = None
        return count
