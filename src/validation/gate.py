"""Validation gate — guardrails on inputs and runtime state.

The gate is the single chokepoint through which actions pass before they
take effect. Each check is independent, composable, and side-effect-free
(except for emitting audit events on rejection). The gate is what the
operator's halt-flag flips off — when set, every action is rejected with
a clear reason.

Design notes:

- **Composition over conditionals.** Checks are registered as callables
  returning a `GateDecision`. Adding a new check means appending to the
  registry; existing call sites don't change.
- **Reason strings, not booleans.** A rejection always carries a human-
  readable reason. This is what shows up in operations alerts and audit
  logs, so "why did the engine reject this?" is always answerable.
- **Halt is explicit.** The engine has three halt levels (NONE,
  HALT_NEW_TASKS, HALT_EVERYTHING). Existing in-flight work is preserved
  unless HALT_EVERYTHING is set.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable, Protocol


class HaltLevel(str, Enum):
    NONE = "NONE"
    HALT_NEW_TASKS = "HALT_NEW_TASKS"
    HALT_EVERYTHING = "HALT_EVERYTHING"


@dataclass(frozen=True)
class GateDecision:
    """Outcome of a single gate check."""

    allowed: bool
    reason: str

    @classmethod
    def allow(cls) -> "GateDecision":
        return cls(allowed=True, reason="")

    @classmethod
    def deny(cls, reason: str) -> "GateDecision":
        return cls(allowed=False, reason=reason)


class StateProvider(Protocol):
    """Anything that can answer 'what is the current halt state?'"""

    def halt_level(self) -> HaltLevel: ...

    def runtime_errors_last_hour(self) -> int: ...

    def memory_percent(self) -> float: ...

    def disk_percent(self) -> float: ...


GateCheck = Callable[[StateProvider], GateDecision]


class ValidationGate:
    """A composable validation gate with a registry of checks."""

    def __init__(self, state: StateProvider) -> None:
        self._state = state
        self._checks: list[tuple[str, GateCheck]] = []

    def register(self, name: str, check: GateCheck) -> None:
        """Register a named check. Order of registration is order of evaluation."""
        self._checks.append((name, check))

    def evaluate(self) -> GateDecision:
        """Run all checks; first denial wins. Empty registry = allow."""
        for name, check in self._checks:
            decision = check(self._state)
            if not decision.allowed:
                return GateDecision.deny(f"[{name}] {decision.reason}")
        return GateDecision.allow()


# ---------- Built-in checks ----------


def halt_flag_check(state: StateProvider) -> GateDecision:
    """Deny if the operator has set a halt flag."""
    level = state.halt_level()
    if level == HaltLevel.NONE:
        return GateDecision.allow()
    return GateDecision.deny(f"halt flag is set: {level.value}")


def runtime_error_rate_check(
    max_per_hour: int,
) -> GateCheck:
    """Deny if the runtime-error rate is above threshold."""

    def _check(state: StateProvider) -> GateDecision:
        rate = state.runtime_errors_last_hour()
        if rate > max_per_hour:
            return GateDecision.deny(
                f"runtime error rate {rate}/hr exceeds threshold {max_per_hour}/hr",
            )
        return GateDecision.allow()

    return _check


def memory_check(max_pct: int) -> GateCheck:
    """Deny if memory usage is above threshold."""

    def _check(state: StateProvider) -> GateDecision:
        pct = state.memory_percent()
        if pct > max_pct:
            return GateDecision.deny(f"memory at {pct:.0f}% (threshold {max_pct}%)")
        return GateDecision.allow()

    return _check


def disk_check(max_pct: int) -> GateCheck:
    """Deny if disk usage is above threshold."""

    def _check(state: StateProvider) -> GateDecision:
        pct = state.disk_percent()
        if pct > max_pct:
            return GateDecision.deny(f"disk at {pct:.0f}% (threshold {max_pct}%)")
        return GateDecision.allow()

    return _check
