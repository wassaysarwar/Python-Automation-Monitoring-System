"""Tests for src.validation.gate."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from src.validation.gate import (
    GateDecision,
    HaltLevel,
    ValidationGate,
    disk_check,
    halt_flag_check,
    memory_check,
    runtime_error_rate_check,
)


@dataclass
class _FakeState:
    halt: HaltLevel = HaltLevel.NONE
    errors_hr: int = 0
    mem_pct: float = 0.0
    disk_pct: float = 0.0

    def halt_level(self) -> HaltLevel:
        return self.halt

    def runtime_errors_last_hour(self) -> int:
        return self.errors_hr

    def memory_percent(self) -> float:
        return self.mem_pct

    def disk_percent(self) -> float:
        return self.disk_pct


def test_empty_gate_allows():
    state = _FakeState()
    gate = ValidationGate(state)
    assert gate.evaluate().allowed


def test_halt_flag_denies_when_set():
    state = _FakeState(halt=HaltLevel.HALT_EVERYTHING)
    gate = ValidationGate(state)
    gate.register("halt", halt_flag_check)
    decision = gate.evaluate()
    assert not decision.allowed
    assert "HALT_EVERYTHING" in decision.reason


def test_halt_flag_allows_when_clear():
    state = _FakeState(halt=HaltLevel.NONE)
    gate = ValidationGate(state)
    gate.register("halt", halt_flag_check)
    assert gate.evaluate().allowed


def test_first_denial_wins_short_circuits():
    state = _FakeState(halt=HaltLevel.HALT_EVERYTHING, mem_pct=99.0)
    gate = ValidationGate(state)
    gate.register("halt", halt_flag_check)
    gate.register("memory", memory_check(80))
    decision = gate.evaluate()
    assert not decision.allowed
    assert decision.reason.startswith("[halt]")


def test_runtime_error_rate_check():
    state = _FakeState(errors_hr=15)
    gate = ValidationGate(state)
    gate.register("err_rate", runtime_error_rate_check(10))
    decision = gate.evaluate()
    assert not decision.allowed
    assert "15/hr" in decision.reason


def test_memory_check_above_threshold():
    state = _FakeState(mem_pct=92.0)
    gate = ValidationGate(state)
    gate.register("mem", memory_check(85))
    decision = gate.evaluate()
    assert not decision.allowed
    assert "92%" in decision.reason


def test_disk_check_above_threshold():
    state = _FakeState(disk_pct=95.0)
    gate = ValidationGate(state)
    gate.register("disk", disk_check(90))
    decision = gate.evaluate()
    assert not decision.allowed


def test_gate_decision_allow_classmethod():
    d = GateDecision.allow()
    assert d.allowed
    assert d.reason == ""


def test_gate_decision_deny_classmethod():
    d = GateDecision.deny("nope")
    assert not d.allowed
    assert d.reason == "nope"
