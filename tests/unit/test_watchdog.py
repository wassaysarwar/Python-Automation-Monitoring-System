"""Tests for src.monitoring.watchdog."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

import pytest

from src.monitoring.heartbeat import Heartbeat
from src.monitoring.watchdog import Watchdog, WatchdogConfig


class _RecordingAlerter:
    """Records alerts so tests can assert on them."""

    def __init__(self) -> None:
        self.alerts: list[tuple[str, str, str]] = []

    def __call__(self, severity: str, title: str, body: str) -> None:
        self.alerts.append((severity, title, body))


def _make(tmp_path: Path, *, heartbeat_stale=2, poll=0.01) -> tuple[Watchdog, _RecordingAlerter, Path]:
    hb_path = tmp_path / "hb.json"
    alerter = _RecordingAlerter()
    config = WatchdogConfig(
        heartbeat_path=hb_path,
        disk_path=tmp_path,  # use a path that definitely has space
        heartbeat_stale_seconds=heartbeat_stale,
        poll_interval_seconds=poll,
    )
    wd = Watchdog(config, alerter, sleep_fn=lambda _: None)
    return wd, alerter, hb_path


def test_alerts_when_heartbeat_missing(tmp_path):
    wd, alerter, _ = _make(tmp_path)
    wd.poll_once()
    titles = [t for _, t, _ in alerter.alerts]
    assert "watchdog.heartbeat_stale" in titles


def test_no_alert_when_heartbeat_fresh(tmp_path):
    wd, alerter, hb_path = _make(tmp_path)
    Heartbeat(hb_path).update(action="tick")
    wd.poll_once()
    titles = [t for _, t, _ in alerter.alerts]
    assert "watchdog.heartbeat_stale" not in titles


def test_dedupe_stale_heartbeat_alerts_only_once(tmp_path):
    wd, alerter, _ = _make(tmp_path)
    wd.poll_once()
    wd.poll_once()
    wd.poll_once()
    stale_count = sum(1 for s, t, _ in alerter.alerts if t == "watchdog.heartbeat_stale")
    assert stale_count == 1


def test_recovery_alert_after_heartbeat_returns(tmp_path):
    wd, alerter, hb_path = _make(tmp_path)
    wd.poll_once()  # alert stale
    Heartbeat(hb_path).update()
    wd.poll_once()  # should emit recovery
    titles = [t for _, t, _ in alerter.alerts]
    assert "watchdog.heartbeat_recovered" in titles


def test_disk_check_does_not_alert_on_healthy(tmp_path):
    wd, alerter, hb_path = _make(tmp_path)
    Heartbeat(hb_path).update()
    wd.poll_once()
    titles = [t for _, t, _ in alerter.alerts]
    assert "watchdog.disk_critical" not in titles
    assert "watchdog.disk_low" not in titles
