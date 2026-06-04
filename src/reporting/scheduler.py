"""Scheduled reporting — daily / weekly / monthly summaries.

The reporting scheduler does not execute reports itself; it computes which
report (if any) is due *now* and hands the rendered payload to the alerter.
This separation means report rendering can be unit-tested without any I/O,
and the cadence configuration is one place to look.

The actual report content (what metrics, what aggregations) lives in
domain-specific renderers and is intentionally omitted from this showcase.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from src.alerting.alerter import Alerter
from src.config.loader import ReportingConfig
from src.utils.time_utils import in_tz, now_utc

ReportRenderer = Callable[[datetime], str]


@dataclass(frozen=True)
class ReportSpec:
    """A scheduled report — its name, cadence, and how to render it."""

    name: str
    cadence: str  # "daily" | "weekly" | "monthly"
    render: ReportRenderer


class ReportingScheduler:
    """Decides what report (if any) to emit on each tick.

    The engine calls `tick()` once per main-loop iteration. The scheduler
    keeps internal state of the last time each report was emitted, so a
    multi-second tick interval still only emits each report once per period.
    """

    def __init__(
        self,
        config: ReportingConfig,
        alerter: Alerter,
        tz_name: str = "UTC",
    ) -> None:
        self._config = config
        self._alerter = alerter
        self._tz = tz_name
        self._reports: list[ReportSpec] = []
        self._last_emitted: dict[str, datetime] = {}

    def register(self, report: ReportSpec) -> None:
        self._reports.append(report)

    def tick(self) -> None:
        """Emit any reports that are due now."""
        now = now_utc()
        local = in_tz(now, self._tz)
        for report in self._reports:
            if self._is_due(report, local):
                self._emit(report, now)

    def _is_due(self, report: ReportSpec, local_now: datetime) -> bool:
        last = self._last_emitted.get(report.name)
        if report.cadence == "daily":
            hh, mm = _parse_hhmm(self._config.daily_at)
            target_today = local_now.replace(hour=hh, minute=mm, second=0, microsecond=0)
            return local_now >= target_today and (
                last is None or last.date() != local_now.date()
            )
        if report.cadence == "weekly":
            target_weekday = _weekday_index(self._config.weekly_on)
            hh, mm = _parse_hhmm(self._config.weekly_at)
            target_today = local_now.replace(hour=hh, minute=mm, second=0, microsecond=0)
            return (
                local_now.weekday() == target_weekday
                and local_now >= target_today
                and (last is None or last.isocalendar().week != local_now.isocalendar().week)
            )
        if report.cadence == "monthly":
            hh, mm = _parse_hhmm(self._config.monthly_at)
            target_today = local_now.replace(hour=hh, minute=mm, second=0, microsecond=0)
            return (
                local_now.day == self._config.monthly_on
                and local_now >= target_today
                and (last is None or last.month != local_now.month)
            )
        return False

    def _emit(self, report: ReportSpec, now_utc_dt: datetime) -> None:
        try:
            body = report.render(now_utc_dt)
        except Exception as e:  # noqa: BLE001
            self._alerter.error(
                f"report.{report.name}.render_failed",
                f"{type(e).__name__}: {e}",
            )
            return
        self._alerter.report(report.name, body)
        self._last_emitted[report.name] = in_tz(now_utc_dt, self._tz)


def _parse_hhmm(s: str) -> tuple[int, int]:
    h, m = s.split(":", 1)
    return int(h), int(m)


def _weekday_index(name: str) -> int:
    days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    try:
        return days.index(name)
    except ValueError as e:
        raise ValueError(f"unknown weekday: {name!r}") from e
