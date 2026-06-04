"""Tests for src.utils.time_utils."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from freezegun import freeze_time

from src.utils.time_utils import (
    UTC,
    age_seconds,
    from_iso_utc,
    in_tz,
    next_occurrence,
    now_utc,
    to_iso_utc,
)


def test_now_utc_returns_aware_datetime():
    n = now_utc()
    assert n.tzinfo is not None
    assert n.tzinfo == UTC


def test_iso_roundtrip():
    original = datetime(2026, 5, 18, 12, 0, 0, tzinfo=UTC)
    serialised = to_iso_utc(original)
    parsed = from_iso_utc(serialised)
    assert parsed == original


def test_to_iso_utc_assumes_naive_is_utc():
    naive = datetime(2026, 5, 18, 12, 0, 0)
    s = to_iso_utc(naive)
    assert s.endswith("+00:00")


def test_in_tz_converts_correctly():
    utc_noon = datetime(2026, 5, 18, 12, 0, 0, tzinfo=UTC)
    # Use a fixed-offset zone so DST doesn't shift the expected hour.
    # UTC+5 → noon UTC = 17:00 local.
    tokyo = in_tz(utc_noon, "Asia/Tokyo")
    assert tokyo.hour == 21  # Tokyo is UTC+9


def test_age_seconds_is_positive_in_the_past():
    past = now_utc() - timedelta(seconds=42)
    assert age_seconds(past) >= 41.5
    assert age_seconds(past) <= 42.5


def test_age_seconds_handles_naive_input():
    past = (now_utc() - timedelta(seconds=10)).replace(tzinfo=None)
    assert age_seconds(past) >= 9.5


@freeze_time("2026-05-18 00:00:00", tz_offset=0)
def test_next_occurrence_daily():
    # Now is Monday 00:00 UTC. Daily 12:00 UTC → today 12:00.
    nxt = next_occurrence(weekday=None, hour=12, minute=0, tz_name="UTC")
    assert nxt == datetime(2026, 5, 18, 12, 0, tzinfo=UTC)


@freeze_time("2026-05-18 18:00:00", tz_offset=0)
def test_next_occurrence_daily_rolls_over():
    # Now is 18:00 UTC. Daily 12:00 UTC → tomorrow 12:00.
    nxt = next_occurrence(weekday=None, hour=12, minute=0, tz_name="UTC")
    assert nxt == datetime(2026, 5, 19, 12, 0, tzinfo=UTC)


@freeze_time("2026-05-18 00:00:00", tz_offset=0)
def test_next_occurrence_weekly_today():
    # Now is Monday 00:00. Weekly Monday 02:00 → today 02:00.
    nxt = next_occurrence(weekday=0, hour=2, minute=0, tz_name="UTC")
    assert nxt == datetime(2026, 5, 18, 2, 0, tzinfo=UTC)


@freeze_time("2026-05-18 03:00:00", tz_offset=0)
def test_next_occurrence_weekly_next_week():
    # Now is Monday 03:00. Weekly Monday 02:00 → next Monday 02:00.
    nxt = next_occurrence(weekday=0, hour=2, minute=0, tz_name="UTC")
    assert nxt == datetime(2026, 5, 25, 2, 0, tzinfo=UTC)
