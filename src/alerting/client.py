"""Telegram client — synchronous HTTPS calls to the Bot API.

The Alerter (alerter.py) uses a Protocol-based client. This module is the
real implementation. We deliberately use `requests` rather than the
python-telegram-bot async library — synchronous HTTP is sufficient for our
throughput (~20 messages/minute peak) and keeps the threading model simple.

Errors are mapped to the alerter's contract:

  HTTP 5xx, timeouts, connection errors   -> TransientAlertError (retry)
  HTTP 429 (rate limit)                   -> TransientAlertError (retry)
                                              (the alerter respects its own
                                              rate limit so 429 is rare)
  HTTP 4xx (bad token, chat not found)    -> PermanentAlertError (drop)

Plain-text only by default — no inline Markdown that breaks if an event
message happens to contain an asterisk or underscore.
"""

from __future__ import annotations

from typing import Optional

import requests

from src.alerting.alerter import (
    PermanentAlertError,
    TelegramClient,
    TransientAlertError,
)


TELEGRAM_API_BASE = "https://api.telegram.org/bot"


class RealTelegramClient(TelegramClient):
    """Synchronous Telegram Bot API client used by Alerter in production.

    Uses one shared `requests.Session` for connection reuse.
    """

    def __init__(
        self,
        token: str,
        timeout_seconds: float = 10.0,
        parse_mode: Optional[str] = None,
    ) -> None:
        if not token:
            raise ValueError("RealTelegramClient: token must not be empty")
        self._token = token
        self._timeout = timeout_seconds
        self._parse_mode = parse_mode  # None = plain text (safest)
        self._session = requests.Session()

    def send_message(self, chat_id: str, text: str) -> None:
        """Send a message. Raises TransientAlertError / PermanentAlertError."""
        url = f"{TELEGRAM_API_BASE}{self._token}/sendMessage"
        payload: dict = {"chat_id": chat_id, "text": text}
        if self._parse_mode:
            payload["parse_mode"] = self._parse_mode
        try:
            resp = self._session.post(url, json=payload, timeout=self._timeout)
        except requests.Timeout as e:
            raise TransientAlertError(f"Telegram timeout: {e}") from e
        except requests.ConnectionError as e:
            raise TransientAlertError(f"Telegram connection error: {e}") from e
        except requests.RequestException as e:
            raise PermanentAlertError(f"Telegram request error: {e}") from e

        if 200 <= resp.status_code < 300:
            return
        if resp.status_code == 429:
            raise TransientAlertError(f"Telegram rate-limited: {resp.text}")
        if 500 <= resp.status_code < 600:
            raise TransientAlertError(
                f"Telegram server error {resp.status_code}: {resp.text}",
            )
        # 4xx (bad token, chat not found, etc.) — don't retry
        raise PermanentAlertError(
            f"Telegram permanent error {resp.status_code}: {resp.text}",
        )

    def close(self) -> None:
        try:
            self._session.close()
        except Exception:  # noqa: BLE001 — best-effort cleanup
            pass
