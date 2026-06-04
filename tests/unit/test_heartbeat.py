"""Tests for src.monitoring.heartbeat."""

from __future__ import annotations

import time

import pytest

from src.monitoring.heartbeat import Heartbeat
from src.utils.exceptions import HeartbeatStaleError


def test_update_writes_file(tmp_path):
    hb = Heartbeat(tmp_path / "hb.json")
    hb.update(action="tick")
    assert (tmp_path / "hb.json").exists()


def test_age_is_small_right_after_update(tmp_path):
    hb = Heartbeat(tmp_path / "hb.json")
    hb.update(action="tick")
    assert hb.age() < 1.0


def test_read_returns_last_action(tmp_path):
    hb = Heartbeat(tmp_path / "hb.json")
    hb.update(action="specific_action")
    _, action = hb.read()
    assert action == "specific_action"


def test_assert_fresh_passes_when_recent(tmp_path):
    hb = Heartbeat(tmp_path / "hb.json")
    hb.update()
    hb.assert_fresh(max_age_seconds=10)


def test_assert_fresh_raises_when_no_file(tmp_path):
    hb = Heartbeat(tmp_path / "missing.json")
    with pytest.raises(HeartbeatStaleError):
        hb.assert_fresh(max_age_seconds=10)


def test_update_is_atomic(tmp_path):
    """The .tmp file should never be left behind after a normal update."""
    hb = Heartbeat(tmp_path / "hb.json")
    hb.update()
    assert not (tmp_path / "hb.json.tmp").exists()
