"""Watchdog — last line of defence against silent engine stalls.

Runs as a SEPARATE systemd service from the engine process. If the engine
deadlocks or crashes without emitting an alert, the watchdog will notice
because the heartbeat file stops being refreshed.

The watchdog deliberately reads-only — it cannot modify engine state. Its
job is to *observe and alert*, not to fix things. (Restarts are systemd's
job, via `Restart=on-failure` on the engine unit.)

Checks (every N seconds):

  1. **Heartbeat freshness** — heartbeat > threshold seconds old → alert.
  2. **Stuck action** — engine's last_action hasn't changed in 5 minutes → alert.
  3. **Disk space** — < 1 GB free → WARN, < 100 MB → CRITICAL.
  4. **Memory** — > 90% used → WARN.

Deduplication: each condition fires *one* alert; resets when the condition
clears. Otherwise the watchdog would spam every poll.

This module is intentionally minimal. Its job is to be the last line of
defence, not to grow into a parallel engine.
"""

from __future__ import annotations

import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import psutil

from src.monitoring.heartbeat import Heartbeat
from src.utils.exceptions import HeartbeatStaleError


# Defaults — operator can override via WatchdogConfig
DEFAULT_HEARTBEAT_STALE_SECONDS = 90
DEFAULT_STUCK_ACTION_SECONDS = 300
DEFAULT_DISK_WARN_GB = 1.0
DEFAULT_DISK_CRITICAL_GB = 0.1
DEFAULT_MEMORY_WARN_PCT = 90.0


# Alerter callable signature: (severity, title, body) -> None
AlerterFn = Callable[[str, str, str], None]


@dataclass
class WatchdogConfig:
    heartbeat_path: Path
    disk_path: Path = Path("/")
    poll_interval_seconds: int = 30
    heartbeat_stale_seconds: int = DEFAULT_HEARTBEAT_STALE_SECONDS
    stuck_action_seconds: int = DEFAULT_STUCK_ACTION_SECONDS
    disk_warn_gb: float = DEFAULT_DISK_WARN_GB
    disk_critical_gb: float = DEFAULT_DISK_CRITICAL_GB
    memory_warn_pct: float = DEFAULT_MEMORY_WARN_PCT


@dataclass
class WatchdogState:
    """De-dupe state — one flag per condition."""

    stale_heartbeat_alerted: bool = False
    last_seen_action: Optional[str] = None
    action_first_seen_at_mono: float = 0.0
    stuck_action_alerted_for: Optional[str] = None
    disk_alerted: bool = False
    memory_alerted: bool = False


class Watchdog:
    """The watchdog poll loop."""

    def __init__(
        self,
        config: WatchdogConfig,
        alerter: AlerterFn,
        *,
        sleep_fn: Callable[[float], None] = time.sleep,
        mono_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self.config = config
        self.alerter = alerter
        self._sleep = sleep_fn
        self._mono = mono_fn
        self._heartbeat = Heartbeat(config.heartbeat_path)
        self.state = WatchdogState()
        self._stopping = False

    def run_forever(self) -> None:
        while not self._stopping:
            self.poll_once()
            self._sleep(self.config.poll_interval_seconds)

    def stop(self) -> None:
        self._stopping = True

    def poll_once(self) -> None:
        """One iteration of all checks. Each check is independent."""
        self._check_heartbeat()
        self._check_stuck_action()
        self._check_disk()
        self._check_memory()

    # ---------- Individual checks ----------

    def _check_heartbeat(self) -> None:
        try:
            self._heartbeat.assert_fresh(self.config.heartbeat_stale_seconds)
            # Fresh — clear any previous alert state
            if self.state.stale_heartbeat_alerted:
                self.alerter("INFO", "watchdog.heartbeat_recovered",
                             "heartbeat is fresh again")
                self.state.stale_heartbeat_alerted = False
        except HeartbeatStaleError as e:
            if not self.state.stale_heartbeat_alerted:
                self.alerter("CRITICAL", "watchdog.heartbeat_stale", str(e))
                self.state.stale_heartbeat_alerted = True

    def _check_stuck_action(self) -> None:
        try:
            _, action = self._heartbeat.read()
        except HeartbeatStaleError:
            return  # _check_heartbeat will have already fired

        now_mono = self._mono()
        if self.state.last_seen_action != action:
            self.state.last_seen_action = action
            self.state.action_first_seen_at_mono = now_mono
            if self.state.stuck_action_alerted_for == action:
                # action changed away then back — keep stuck flag
                pass
            else:
                self.state.stuck_action_alerted_for = None
            return

        elapsed = now_mono - self.state.action_first_seen_at_mono
        if elapsed > self.config.stuck_action_seconds:
            if self.state.stuck_action_alerted_for != action:
                self.alerter(
                    "WARN", "watchdog.action_stuck",
                    f"action {action!r} unchanged for {elapsed:.0f}s",
                )
                self.state.stuck_action_alerted_for = action

    def _check_disk(self) -> None:
        usage = shutil.disk_usage(self.config.disk_path)
        free_gb = usage.free / (1024 ** 3)

        if free_gb < self.config.disk_critical_gb:
            if not self.state.disk_alerted:
                self.alerter(
                    "CRITICAL", "watchdog.disk_critical",
                    f"only {free_gb:.2f} GB free on {self.config.disk_path}",
                )
                self.state.disk_alerted = True
            return
        if free_gb < self.config.disk_warn_gb:
            if not self.state.disk_alerted:
                self.alerter(
                    "WARN", "watchdog.disk_low",
                    f"only {free_gb:.2f} GB free on {self.config.disk_path}",
                )
                self.state.disk_alerted = True
            return
        if self.state.disk_alerted:
            self.alerter("INFO", "watchdog.disk_recovered",
                         f"{free_gb:.2f} GB free")
            self.state.disk_alerted = False

    def _check_memory(self) -> None:
        pct = psutil.virtual_memory().percent
        if pct > self.config.memory_warn_pct:
            if not self.state.memory_alerted:
                self.alerter(
                    "WARN", "watchdog.memory_high",
                    f"memory at {pct:.0f}%",
                )
                self.state.memory_alerted = True
        elif self.state.memory_alerted:
            self.alerter("INFO", "watchdog.memory_recovered",
                         f"memory at {pct:.0f}%")
            self.state.memory_alerted = False
