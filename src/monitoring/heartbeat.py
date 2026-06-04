"""Heartbeat — a single source of truth for 'when did the engine last tick?'

The engine writes a fresh heartbeat record on every tick of its main loop.
The watchdog reads the latest heartbeat to decide whether the engine is alive.

This is a deliberately tiny module — small enough to read in one sitting,
small enough that the watchdog can depend on it without dragging in the
whole engine.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path

from src.utils.exceptions import HeartbeatStaleError
from src.utils.time_utils import age_seconds, from_iso_utc, now_utc, to_iso_utc


class Heartbeat:
    """File-backed heartbeat record.

    Uses an atomic write (write-temp-then-rename) so a partial write
    cannot leave the file unreadable if the engine dies mid-update.
    """

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._lock = threading.Lock()
        self._path.parent.mkdir(parents=True, exist_ok=True)

    def update(self, action: str = "tick") -> None:
        """Write a fresh heartbeat record with the current UTC time."""
        record = {
            "last_heartbeat_at": to_iso_utc(now_utc()),
            "last_action": action,
        }
        with self._lock:
            tmp = self._path.with_suffix(self._path.suffix + ".tmp")
            tmp.write_text(json.dumps(record))
            tmp.replace(self._path)

    def read(self) -> tuple[datetime, str]:
        """Return (last_heartbeat_at, last_action). Raises if missing/unreadable."""
        if not self._path.exists():
            raise HeartbeatStaleError(f"no heartbeat file at {self._path}")
        record = json.loads(self._path.read_text())
        return from_iso_utc(record["last_heartbeat_at"]), record["last_action"]

    def age(self) -> float:
        """Seconds since the last heartbeat update."""
        last, _ = self.read()
        return age_seconds(last)

    def assert_fresh(self, max_age_seconds: float) -> None:
        """Raise HeartbeatStaleError if the heartbeat is older than threshold."""
        a = self.age()
        if a > max_age_seconds:
            raise HeartbeatStaleError(
                f"heartbeat is {a:.1f}s old, threshold is {max_age_seconds:.1f}s",
            )
