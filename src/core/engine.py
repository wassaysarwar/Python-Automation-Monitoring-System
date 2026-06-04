"""Core engine — the orchestration skeleton.

This module shows the *shape* of the main loop. Application-specific work
(the actual task that gets scheduled and run) is deliberately omitted from
this showcase repo; in the production codebase, the `_execute_due_tasks`
method dispatches to a domain-specific scheduler.

The pattern demonstrated here:

  1. Load config once at startup; fail fast on missing keys / env vars.
  2. Acquire dependencies (heartbeat, alerter, validation gate, audit log).
  3. Tick loop:
       a. Update heartbeat                  — observability
       b. Ask the validation gate           — guardrails
       c. If allowed: execute due tasks     — work
       d. Audit-log each meaningful action  — traceability
       e. Sleep until next tick             — pacing
  4. On shutdown signal: flush state, emit final audit event, exit cleanly.
"""

from __future__ import annotations

import logging
import signal
import time
from typing import Protocol

from src.alerting.alerter import Alerter
from src.config.loader import AppConfig
from src.monitoring.heartbeat import Heartbeat
from src.utils.exceptions import HaltedError
from src.utils.time_utils import now_utc
from src.validation.gate import GateDecision, ValidationGate

logger = logging.getLogger(__name__)


class TaskScheduler(Protocol):
    """A scheduler decides which tasks are due and how to execute them.

    Application-specific. This Protocol is the seam — the engine talks to
    *any* implementation of this interface, so plugging in a different
    workload doesn't require touching the engine.
    """

    def due_tasks(self, now) -> list[str]:
        """Return identifiers of tasks ready to run at `now`."""
        ...

    def execute(self, task_id: str) -> None:
        """Run the task identified by `task_id`."""
        ...


class Engine:
    """Main orchestration loop."""

    def __init__(
        self,
        config: AppConfig,
        heartbeat: Heartbeat,
        alerter: Alerter,
        gate: ValidationGate,
        scheduler: TaskScheduler,
    ) -> None:
        self.config = config
        self.heartbeat = heartbeat
        self.alerter = alerter
        self.gate = gate
        self.scheduler = scheduler
        self._stopping = False

    def install_signal_handlers(self) -> None:
        """Translate SIGTERM/SIGINT into a clean shutdown of the tick loop."""
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, self._on_signal)

    def _on_signal(self, signum, _frame) -> None:
        logger.info("signal %s received — shutting down", signum)
        self._stopping = True

    def run(self) -> None:
        """Tick loop. Returns when a shutdown signal is received."""
        self.alerter.info("engine.started", f"{self.config.name} v{self.config.version}")
        try:
            while not self._stopping:
                self._tick()
                time.sleep(self.config.tick_interval_seconds)
        finally:
            self.alerter.info("engine.stopped", "clean shutdown")

    def _tick(self) -> None:
        """Single iteration of the main loop."""
        self.heartbeat.update(action="tick")

        decision: GateDecision = self.gate.evaluate()
        if not decision.allowed:
            # Halted / failing validation — skip execution this tick.
            # The engine stays alive so the operator can resume without
            # restarting the process.
            return

        try:
            for task_id in self.scheduler.due_tasks(now_utc()):
                self.scheduler.execute(task_id)
        except HaltedError as e:
            self.alerter.warn("engine.halted", str(e))
        except Exception as e:  # noqa: BLE001 — top-level safety net
            logger.exception("unhandled error in tick")
            self.alerter.error("engine.tick_error", f"{type(e).__name__}: {e}")
