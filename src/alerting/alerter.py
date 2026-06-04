"""Alerter — severity-routed Telegram notifications.

Sends formatted messages to one of three Telegram chats:

  - operations channel  — routine notifications (events, status changes)
  - reports channel     — scheduled summaries (daily, weekly, monthly)
  - emergency channel   — critical alerts (failures, halts, action-required)

Features:

  - Rate limiting: max-N messages per minute (configurable).
  - Retry on transient failures with explicit backoff schedule.
  - Severity-based emoji prefixes for visual scanning.
  - Protocol-based client interface (FakeTelegramClient for tests).
  - Graceful degradation: if Telegram is unreachable, log the failure
    and continue. Alerts are advisory; never block the engine.
  - Disabled mode: when `enabled=False`, every send becomes a no-op.

Threading model:

  - The Alerter is thread-safe (rate-limit window protected by a lock).
  - Sends are synchronous from the caller's perspective. We deliberately
    do NOT spawn background threads — this keeps reasoning about ordering
    simple and predictable. If a send takes 3+ seconds (rare), it briefly
    delays the calling thread; the engine should call the alerter from
    non-critical code paths only.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable, Optional, Protocol

from src.utils.exceptions import AlertDeliveryError, AutomationError


# Severity → emoji prefix
SEVERITY_EMOJI = {
    "INFO": "ℹ️",
    "SUCCESS": "✅",
    "WARN": "⚠️",
    "ERROR": "❌",
    "CRITICAL": "🚨",
    "REPORT": "📊",
}


# Severity → channel routing
SEVERITY_ROUTING = {
    "INFO": "operations",
    "SUCCESS": "operations",
    "WARN": "operations",
    "ERROR": "emergency",
    "CRITICAL": "emergency",
    "REPORT": "reports",
}


# Telegram hard limit on message text length
MAX_MESSAGE_LENGTH = 4096
TRUNCATION_MARKER = "\n... [truncated]"


@dataclass(frozen=True)
class AlertMessage:
    """A single alert to send."""

    severity: str  # INFO | SUCCESS | WARN | ERROR | CRITICAL | REPORT
    title: str
    body: str
    override_chat: Optional[str] = None


class TelegramClient(Protocol):
    """Interface for the Telegram API client.

    Real implementation lives in `alerting.client`. The test suite swaps in
    `FakeTelegramClient` to record calls and simulate failures.
    """

    def send_message(self, chat_id: str, text: str) -> None:
        """Send a message. Raises on transient failure."""
        ...


class TransientAlertError(AutomationError):
    """An alert send failed but should be retried."""


class PermanentAlertError(AutomationError):
    """An alert send failed and should NOT be retried.

    Examples: bad token, chat not found, message too long.
    """


class Alerter:
    """Coordinates Telegram message sending with rate limit and retry.

    By default, the Alerter does NOT raise on Telegram failures — failures
    are swallowed (and recorded via `audit_log_fn` if provided). Alerts are
    advisory; the engine must continue working even if Telegram is broken.
    """

    def __init__(
        self,
        client: TelegramClient,
        operations_chat_id: str,
        reports_chat_id: str,
        emergency_chat_id: str,
        *,
        enabled: bool = True,
        rate_limit_per_minute: int = 20,
        retry_max_attempts: int = 3,
        retry_backoff_seconds: Optional[list[float]] = None,
        audit_log_fn: Optional[Callable[[str, str, str, str], None]] = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        time_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client = client
        self._channels = {
            "operations": operations_chat_id,
            "reports": reports_chat_id,
            "emergency": emergency_chat_id,
        }
        self._enabled = enabled
        self._rate_limit = rate_limit_per_minute
        self._retry_max = retry_max_attempts
        self._retry_backoff = retry_backoff_seconds or [1.0, 4.0, 16.0]
        self._audit_log = audit_log_fn
        self._sleep = sleep_fn
        self._time = time_fn

        self._lock = threading.Lock()
        self._send_window: deque[float] = deque()  # timestamps of recent sends

    # ---------- Public convenience methods (severity-keyed) ----------

    def info(self, title: str, body: str = "") -> None:
        self.send(AlertMessage("INFO", title, body))

    def success(self, title: str, body: str = "") -> None:
        self.send(AlertMessage("SUCCESS", title, body))

    def warn(self, title: str, body: str = "") -> None:
        self.send(AlertMessage("WARN", title, body))

    def error(self, title: str, body: str = "") -> None:
        self.send(AlertMessage("ERROR", title, body))

    def critical(self, title: str, body: str = "") -> None:
        self.send(AlertMessage("CRITICAL", title, body))

    def report(self, title: str, body: str = "") -> None:
        self.send(AlertMessage("REPORT", title, body))

    # ---------- Core send path ----------

    def send(self, msg: AlertMessage) -> None:
        """Send an alert. Best-effort: failures are logged, not re-raised."""
        if not self._enabled:
            return

        chat_id = self._resolve_chat(msg)
        if not chat_id:
            self._audit("ERROR", "alert.routing_failed", msg.title,
                        f"no chat configured for severity {msg.severity}")
            return

        text = self._format(msg)
        self._wait_for_rate_limit()

        try:
            self._send_with_retry(chat_id, text)
        except (TransientAlertError, PermanentAlertError) as e:
            self._audit("ERROR", "alert.send_failed", msg.title, str(e))

    def _resolve_chat(self, msg: AlertMessage) -> str:
        if msg.override_chat:
            return self._channels.get(msg.override_chat, "")
        channel = SEVERITY_ROUTING.get(msg.severity, "operations")
        return self._channels.get(channel, "")

    def _format(self, msg: AlertMessage) -> str:
        prefix = SEVERITY_EMOJI.get(msg.severity, "")
        head = f"{prefix} {msg.title}".strip()
        text = f"{head}\n\n{msg.body}" if msg.body else head
        if len(text) <= MAX_MESSAGE_LENGTH:
            return text
        keep = MAX_MESSAGE_LENGTH - len(TRUNCATION_MARKER)
        return text[:keep] + TRUNCATION_MARKER

    def _wait_for_rate_limit(self) -> None:
        """Block briefly if we're at the per-minute send limit."""
        with self._lock:
            now = self._time()
            cutoff = now - 60.0
            while self._send_window and self._send_window[0] < cutoff:
                self._send_window.popleft()
            if len(self._send_window) >= self._rate_limit:
                wait = 60.0 - (now - self._send_window[0])
                if wait > 0:
                    self._sleep(wait)
            self._send_window.append(self._time())

    def _send_with_retry(self, chat_id: str, text: str) -> None:
        attempts = 0
        while True:
            try:
                self._client.send_message(chat_id, text)
                return
            except PermanentAlertError:
                raise
            except (TransientAlertError, Exception) as e:  # noqa: BLE001
                attempts += 1
                if attempts > self._retry_max:
                    raise TransientAlertError(
                        f"giving up after {attempts} attempts: {e}",
                    ) from e
                backoff = self._retry_backoff[
                    min(attempts - 1, len(self._retry_backoff) - 1)
                ]
                self._sleep(backoff)

    def _audit(self, severity: str, event: str, title: str, body: str) -> None:
        if self._audit_log:
            try:
                self._audit_log(severity, event, title, body)
            except Exception:  # noqa: BLE001 — audit must never crash sender
                pass


def assert_severity(s: str) -> str:
    if s not in SEVERITY_EMOJI:
        raise AlertDeliveryError(f"unknown severity: {s!r}")
    return s
