"""Tests for src.alerting.alerter."""

from __future__ import annotations

from typing import Optional

import pytest

from src.alerting.alerter import (
    SEVERITY_EMOJI,
    SEVERITY_ROUTING,
    AlertMessage,
    Alerter,
    PermanentAlertError,
    TransientAlertError,
)


class FakeClient:
    """Records calls and can simulate failures."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []
        self.next_error: Optional[Exception] = None
        self.fail_n_times: int = 0
        self._failures_so_far = 0

    def send_message(self, chat_id: str, text: str) -> None:
        if self._failures_so_far < self.fail_n_times:
            self._failures_so_far += 1
            raise TransientAlertError("simulated")
        if self.next_error is not None:
            err = self.next_error
            self.next_error = None
            raise err
        self.sent.append((chat_id, text))


def _alerter(client: FakeClient, *, enabled: bool = True, rate: int = 100) -> Alerter:
    return Alerter(
        client,
        operations_chat_id="ops",
        reports_chat_id="rep",
        emergency_chat_id="emer",
        enabled=enabled,
        rate_limit_per_minute=rate,
        retry_max_attempts=2,
        retry_backoff_seconds=[0.0, 0.0],
        sleep_fn=lambda _: None,
    )


def test_info_routes_to_operations():
    client = FakeClient()
    a = _alerter(client)
    a.info("hello", "world")
    assert len(client.sent) == 1
    chat, text = client.sent[0]
    assert chat == "ops"
    assert "hello" in text


def test_critical_routes_to_emergency():
    client = FakeClient()
    a = _alerter(client)
    a.critical("system down")
    assert client.sent[0][0] == "emer"


def test_report_routes_to_reports_channel():
    client = FakeClient()
    a = _alerter(client)
    a.report("weekly summary")
    assert client.sent[0][0] == "rep"


def test_severity_emoji_present_in_message():
    client = FakeClient()
    a = _alerter(client)
    a.warn("careful")
    text = client.sent[0][1]
    assert SEVERITY_EMOJI["WARN"] in text


def test_disabled_alerter_is_a_no_op():
    client = FakeClient()
    a = _alerter(client, enabled=False)
    a.info("hello")
    assert client.sent == []


def test_retry_on_transient_then_success():
    client = FakeClient()
    client.fail_n_times = 1  # one transient failure then succeed
    a = _alerter(client)
    a.info("hello")
    assert len(client.sent) == 1  # eventually delivered


def test_permanent_error_is_swallowed_not_raised():
    client = FakeClient()
    client.next_error = PermanentAlertError("bad token")
    a = _alerter(client)
    # Should not raise
    a.info("hello")
    assert client.sent == []


def test_long_message_truncated():
    client = FakeClient()
    a = _alerter(client)
    long_body = "x" * 10_000
    a.info("title", long_body)
    text = client.sent[0][1]
    assert len(text) <= 4096
    assert text.endswith("[truncated]")


def test_severity_routing_table_is_complete():
    # Every severity emoji must map to a channel (or be 'REPORT')
    for sev in SEVERITY_EMOJI:
        assert sev in SEVERITY_ROUTING, f"{sev} missing routing"
