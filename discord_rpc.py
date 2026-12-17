"""Pure-Python Windows Discord Rich Presence IPC client (zero external deps)."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import os
import struct
import time
import uuid

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
OPEN_EXISTING = 3
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

OP_HANDSHAKE = 0
OP_FRAME = 1
OP_CLOSE = 2

kernel32 = ctypes.windll.kernel32
kernel32.CreateFileW.restype = wintypes.HANDLE
kernel32.CreateFileW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.LPVOID,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.HANDLE,
]


class DiscordIPCError(RuntimeError):
    """Raised when connecting to or communicating with local Discord IPC fails."""


class DiscordRPCClient:
    """Connects to Discord's official local IPC named pipe to set Rich Presence status."""

    def __init__(self, client_id: str) -> None:
        self.client_id = client_id.strip()
        self._handle: int | None = None

    @property
    def is_connected(self) -> bool:
        return self._handle is not None

    def connect(self) -> None:
        if not self.client_id or not self.client_id.isdigit():
            raise DiscordIPCError(f"Invalid Discord App ID: '{self.client_id}'")

        for idx in range(10):
            pipe_path = rf"\\.\pipe\discord-ipc-{idx}"
            handle = kernel32.CreateFileW(
                pipe_path,
                GENERIC_READ | GENERIC_WRITE,
                0,
                None,
                OPEN_EXISTING,
                0,
                None,
            )
            if handle != INVALID_HANDLE_VALUE and handle != 0:
                self._handle = handle
                try:
                    self._send(OP_HANDSHAKE, {"v": 1, "client_id": self.client_id})
                    op, resp = self._recv()
                    if op == OP_CLOSE or resp.get("evt") == "ERROR":
                        msg = resp.get("message") or resp.get("data", {}).get("message") or "Handshake rejected"
                        self.close()
                        raise DiscordIPCError(f"Discord rejected App ID {self.client_id}: {msg}")
                    return
                except DiscordIPCError:
                    raise
                except Exception as exc:
                    self.close()
                    raise DiscordIPCError(f"Failed Discord handshake: {exc}") from exc

        raise DiscordIPCError(
            "Could not connect to Discord. Make sure the Discord desktop app is open and running."
        )

    def set_activity(
        self,
        start_timestamp: int | None = None,
        end_timestamp: int | None = None,
        details: str | None = None,
        state: str | None = None,
    ) -> None:
        if not self.is_connected:
            raise DiscordIPCError("Not connected to Discord IPC.")

        activity: dict = {}
        timestamps: dict[str, int] = {}
        if start_timestamp is not None:
            timestamps["start"] = int(start_timestamp)
        if end_timestamp is not None:
            timestamps["end"] = int(end_timestamp)
        if timestamps:
            activity["timestamps"] = timestamps
        if details:
            activity["details"] = details
        if state:
            activity["state"] = state

        payload = {
            "cmd": "SET_ACTIVITY",
            "args": {
                "pid": os.getpid(),
                "activity": activity if activity else {},
            },
            "nonce": str(uuid.uuid4()),
        }
        self._send(OP_FRAME, payload)
        # Read response so pipe buffer stays clean
        try:
            self._recv()
        except Exception:
            pass

    def clear_activity(self) -> None:
        if not self.is_connected:
            return
        payload = {
            "cmd": "SET_ACTIVITY",
            "args": {
                "pid": os.getpid(),
                "activity": None,
            },
            "nonce": str(uuid.uuid4()),
        }
        try:
            self._send(OP_FRAME, payload)
        except Exception:
            pass

    def close(self) -> None:
        if self._handle is not None:
            try:
                self.clear_activity()
            except Exception:
                pass
            try:
                kernel32.CloseHandle(self._handle)
            except Exception:
                pass
            self._handle = None

    def _send(self, opcode: int, data: dict) -> None:
        if self._handle is None:
            raise DiscordIPCError("Discord pipe is closed.")
        body = json.dumps(data).encode("utf-8")
        packet = struct.pack("<II", opcode, len(body)) + body
        written = wintypes.DWORD(0)
        ok = kernel32.WriteFile(
            self._handle,
            packet,
            len(packet),
            ctypes.byref(written),
            None,
        )
        if not ok:
            raise DiscordIPCError("Failed writing to Discord IPC pipe.")

    def _read_exact(self, size: int) -> bytes:
        if self._handle is None:
            raise DiscordIPCError("Discord pipe is closed.")
        chunks = bytearray()
        while len(chunks) < size:
            remaining = size - len(chunks)
            buf = ctypes.create_string_buffer(remaining)
            read = wintypes.DWORD(0)
            ok = kernel32.ReadFile(
                self._handle,
                buf,
                remaining,
                ctypes.byref(read),
                None,
            )
            if not ok or read.value == 0:
                raise DiscordIPCError("Discord IPC pipe closed unexpectedly.")
            chunks.extend(buf.raw[: read.value])
        return bytes(chunks)

    def _recv(self) -> tuple[int, dict]:
        header = self._read_exact(8)
        opcode, length = struct.unpack("<II", header)
        raw = self._read_exact(length)
        try:
            data = json.loads(raw.decode("utf-8", errors="replace"))
        except json.JSONDecodeError:
            data = {}
        return opcode, data


def current_unix_ts() -> int:
    return int(time.time())
