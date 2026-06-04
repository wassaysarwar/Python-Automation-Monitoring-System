"""Time helpers — UTC-first, timezone-aware.

Rule of thumb in this codebase: all stored timestamps are UTC. Local-time
representations are computed at the display boundary only.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

UTC = timezone.utc


def now_utc() -> datetime:
    """Return the current UTC time as a timezone-aware datetime."""
    return datetime.now(UTC)


def to_iso_utc(dt: datetime) -> str:
    """Serialise a datetime to ISO-8601 in UTC.

    Naive datetimes are assumed to already be UTC.
    """
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).isoformat()


def from_iso_utc(s: str) -> datetime:
    """Parse an ISO-8601 string into a UTC datetime."""
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def in_tz(dt: datetime, tz_name: str) -> datetime:
    """Convert a UTC datetime to the named IANA timezone (e.g. 'Europe/Berlin')."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(ZoneInfo(tz_name))


def age_seconds(dt: datetime, *, reference: datetime | None = None) -> float:
    """Seconds elapsed between `dt` and now (or `reference` if provided)."""
    ref = reference or now_utc()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=UTC)
    return (ref - dt).total_seconds()


def next_occurrence(
    *,
    weekday: int | None,
    hour: int,
    minute: int,
    tz_name: str,
    reference: datetime | None = None,
) -> datetime:
    """Compute the next time the clock will read hh:mm on the given weekday.

    `weekday` follows ISO numbering (0=Monday, 6=Sunday). Pass None for
    daily occurrences.
    Returns a UTC datetime.
    """
    ref = reference or now_utc()
    tz = ZoneInfo(tz_name)
    local_now = ref.astimezone(tz)
    target = local_now.replace(hour=hour, minute=minute, second=0, microsecond=0)

    if weekday is None:
        if target <= local_now:
            target += timedelta(days=1)
    else:
        days_ahead = (weekday - target.weekday()) % 7
        target += timedelta(days=days_ahead)
        if target <= local_now:
            target += timedelta(days=7)

    return target.astimezone(UTC)
