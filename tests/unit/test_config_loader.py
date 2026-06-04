"""Tests for src.config.loader."""

from __future__ import annotations

import os

import pytest

from src.config.loader import load_config
from src.utils.exceptions import ConfigError


SAMPLE_YAML = """
application:
  name: app
  version: "1.0.0"
  timezone: UTC

scheduler:
  tick_interval_seconds: 1
  max_concurrent_tasks: 4

validation:
  enabled: true
  fail_fast: true
  thresholds:
    max_runtime_errors_per_hour: 10
    max_memory_pct: 85
    max_disk_pct: 90

monitoring:
  heartbeat_max_age_seconds: 30
  watchdog_poll_interval_seconds: 15
  restart_on_stall: true

alerting:
  enabled: true
  channels:
    operations:
      env_var: TELEGRAM_CHAT_ID_OPERATIONS
      severity_min: INFO
    reports:
      env_var: TELEGRAM_CHAT_ID_REPORTS
      severity_min: INFO
    emergency:
      env_var: TELEGRAM_CHAT_ID_EMERGENCY
      severity_min: CRITICAL

reporting:
  daily_at: "22:00"
  weekly_on: Sunday
  weekly_at: "23:00"
  monthly_on: 1
  monthly_at: "23:30"
  retention_days: 90

audit:
  enabled: true
  retention_days: 365
  log_to_db: true
  log_to_file: true
  file_path: ./logs/audit.log
"""


def _env(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID_OPERATIONS", "ops-chat")
    monkeypatch.setenv("TELEGRAM_CHAT_ID_REPORTS", "rep-chat")
    monkeypatch.setenv("TELEGRAM_CHAT_ID_EMERGENCY", "emer-chat")


def test_load_ok(tmp_path, monkeypatch):
    _env(monkeypatch)
    path = tmp_path / "config.yaml"
    path.write_text(SAMPLE_YAML)
    cfg = load_config(path)
    assert cfg.name == "app"
    assert cfg.timezone == "UTC"
    assert cfg.tick_interval_seconds == 1
    assert cfg.alerting.bot_token == "test-token"
    assert len(cfg.alerting.channels) == 3


def test_missing_file_raises():
    with pytest.raises(ConfigError):
        load_config("/no/such/file.yaml")


def test_invalid_yaml_raises(tmp_path):
    path = tmp_path / "bad.yaml"
    path.write_text("not: valid: yaml: ::")
    with pytest.raises(ConfigError):
        load_config(path)


def test_missing_env_var_raises(tmp_path, monkeypatch):
    # Set only bot token but omit a chat id env var
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID_OPERATIONS", "ops-chat")
    monkeypatch.setenv("TELEGRAM_CHAT_ID_REPORTS", "rep-chat")
    monkeypatch.delenv("TELEGRAM_CHAT_ID_EMERGENCY", raising=False)
    path = tmp_path / "config.yaml"
    path.write_text(SAMPLE_YAML)
    with pytest.raises(ConfigError):
        load_config(path)


def test_invalid_severity_min_rejected(tmp_path, monkeypatch):
    _env(monkeypatch)
    bad = SAMPLE_YAML.replace("severity_min: INFO", "severity_min: VERBOSE", 1)
    path = tmp_path / "bad.yaml"
    path.write_text(bad)
    with pytest.raises(ConfigError):
        load_config(path)


def test_config_is_frozen(tmp_path, monkeypatch):
    _env(monkeypatch)
    path = tmp_path / "config.yaml"
    path.write_text(SAMPLE_YAML)
    cfg = load_config(path)
    with pytest.raises(Exception):  # FrozenInstanceError
        cfg.name = "changed"
