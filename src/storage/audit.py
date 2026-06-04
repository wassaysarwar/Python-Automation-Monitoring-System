"""Audit log — structured event recording for traceability and post-incident review.

Every meaningful action the engine takes flows through `AuditLog.record()`.
The audit log is intentionally append-only — it's the trail you reach for
when something goes wrong at 4 AM and you need to know what happened.

Backing stores:

  - SQLite: queryable, indexed, what you grep when triaging.
  - File (newline-delimited JSON): tail-friendly, survives DB corruption,
    cheap to ship to a log aggregator.

Both can be enabled simultaneously (the default), or independently.

Failure mode: audit-log failures are logged to stderr and swallowed. The
engine MUST NOT stop because the audit log is broken — that would let a
disk-full condition cascade into a missed report deadline.
"""

from __future__ import annotations

import json
import sqlite3
import sys
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Optional

from src.utils.time_utils import now_utc, to_iso_utc


SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp_utc   TEXT NOT NULL,
    severity        TEXT NOT NULL,
    module          TEXT NOT NULL,
    event_type      TEXT NOT NULL,
    message         TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_audit_time ON audit_log(timestamp_utc DESC);
CREATE INDEX IF NOT EXISTS idx_audit_severity ON audit_log(severity);
CREATE INDEX IF NOT EXISTS idx_audit_module ON audit_log(module);
"""


@dataclass(frozen=True)
class AuditEntry:
    """One row of the audit log."""

    timestamp_utc: str
    severity: str  # INFO | WARN | ERROR | CRITICAL
    module: str
    event_type: str
    message: str


class AuditLog:
    """Append-only event log backed by SQLite and/or a JSONL file."""

    def __init__(
        self,
        *,
        db_path: Optional[Path] = None,
        file_path: Optional[Path] = None,
    ) -> None:
        if db_path is None and file_path is None:
            raise ValueError("AuditLog needs at least one of db_path / file_path")
        self._db_path = Path(db_path) if db_path else None
        self._file_path = Path(file_path) if file_path else None
        self._lock = threading.Lock()

        if self._db_path is not None:
            self._db_path.parent.mkdir(parents=True, exist_ok=True)
            self._ensure_schema()
        if self._file_path is not None:
            self._file_path.parent.mkdir(parents=True, exist_ok=True)

    def _ensure_schema(self) -> None:
        assert self._db_path is not None
        with sqlite3.connect(self._db_path) as conn:
            conn.executescript(SCHEMA)

    def record(
        self,
        severity: str,
        module: str,
        event_type: str,
        message: str,
    ) -> None:
        """Record an event. Best-effort — failures are logged to stderr, not raised."""
        entry = AuditEntry(
            timestamp_utc=to_iso_utc(now_utc()),
            severity=severity,
            module=module,
            event_type=event_type,
            message=message,
        )
        with self._lock:
            if self._db_path is not None:
                self._safe_write_db(entry)
            if self._file_path is not None:
                self._safe_write_file(entry)

    def _safe_write_db(self, entry: AuditEntry) -> None:
        try:
            with sqlite3.connect(self._db_path) as conn:
                conn.execute(
                    "INSERT INTO audit_log "
                    "(timestamp_utc, severity, module, event_type, message) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (
                        entry.timestamp_utc,
                        entry.severity,
                        entry.module,
                        entry.event_type,
                        entry.message,
                    ),
                )
        except sqlite3.Error as e:
            print(f"audit: sqlite write failed: {e}", file=sys.stderr)

    def _safe_write_file(self, entry: AuditEntry) -> None:
        try:
            with self._file_path.open("a") as fh:  # type: ignore[union-attr]
                fh.write(json.dumps(entry.__dict__) + "\n")
        except OSError as e:
            print(f"audit: file write failed: {e}", file=sys.stderr)

    @contextmanager
    def cursor(self) -> Iterator[sqlite3.Cursor]:
        """Read-only cursor for ad-hoc queries (CLI, reports)."""
        if self._db_path is None:
            raise RuntimeError("audit DB backend not configured")
        conn = sqlite3.connect(f"file:{self._db_path}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        try:
            yield conn.cursor()
        finally:
            conn.close()
