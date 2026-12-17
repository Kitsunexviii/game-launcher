"""Data models for the Game Detector & Timed Launcher."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import uuid


@dataclass
class GameEntry:
    """Represents a saved game in the local library."""

    name: str
    executable: str
    method: str = "Exe"  # "Exe" or "Steam"
    app_id: str = ""
    exe_path: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    def to_dict(self) -> dict[str, str]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> GameEntry:
        return cls(
            id=str(data.get("id") or uuid.uuid4().hex[:12]),
            name=str(data.get("name") or "Unknown Game"),
            executable=str(data.get("executable") or ""),
            method=str(data.get("method") or "Exe"),
            app_id=str(data.get("app_id") or ""),
            exe_path=str(data.get("exe_path") or ""),
        )


@dataclass
class DetectedProcess:
    """Represents a running process detected on the system."""

    pid: int
    name: str
    executable: str
    exe_path: str
    method: str  # "Steam" or "Exe"
    app_id: str
    window_title: str = ""
    score: int = 0
    is_foreground: bool = False

    def to_game_entry(self) -> GameEntry:
        return GameEntry(
            name=self.name,
            executable=self.executable,
            method=self.method,
            app_id=self.app_id,
            exe_path=self.exe_path,
        )
