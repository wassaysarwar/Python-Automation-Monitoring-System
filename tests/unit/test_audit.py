"""Tests for src.storage.audit."""

from __future__ import annotations

import json
import sqlite3

import pytest

from src.storage.audit import AuditLog


def test_db_record_writes_row(tmp_path):
    log = AuditLog(db_path=tmp_path / "audit.db")
    log.record("INFO", "engine", "tick", "first tick")
    with log.cursor() as cur:
        rows = list(cur.execute("SELECT * FROM audit_log"))
    assert len(rows) == 1
    assert rows[0]["severity"] == "INFO"
    assert rows[0]["module"] == "engine"
    assert rows[0]["event_type"] == "tick"
    assert rows[0]["message"] == "first tick"


def test_file_record_appends_jsonl(tmp_path):
    file_path = tmp_path / "audit.log"
    log = AuditLog(file_path=file_path)
    log.record("WARN", "watchdog", "stale_heartbeat", "120s old")
    log.record("INFO", "engine", "recovered", "back to normal")
    lines = file_path.read_text().strip().splitlines()
    assert len(lines) == 2
    first = json.loads(lines[0])
    assert first["severity"] == "WARN"
    assert first["event_type"] == "stale_heartbeat"


def test_both_backends_record_simultaneously(tmp_path):
    log = AuditLog(
        db_path=tmp_path / "audit.db",
        file_path=tmp_path / "audit.log",
    )
    log.record("ERROR", "alerter", "send_failed", "boom")
    # File
    lines = (tmp_path / "audit.log").read_text().strip().splitlines()
    assert len(lines) == 1
    # DB
    with log.cursor() as cur:
        rows = list(cur.execute("SELECT * FROM audit_log"))
    assert len(rows) == 1


def test_requires_at_least_one_backend():
    with pytest.raises(ValueError):
        AuditLog()


def test_db_index_exists(tmp_path):
    log = AuditLog(db_path=tmp_path / "audit.db")
    log.record("INFO", "m", "e", "msg")
    with sqlite3.connect(tmp_path / "audit.db") as conn:
        names = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'index'",
        )}
    assert "idx_audit_time" in names
