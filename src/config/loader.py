"""Configuration loader.

Loads a YAML file, resolves environment-variable references, validates the
result against a small schema, and returns a typed `AppConfig` dataclass.

Design choices worth flagging for a code reviewer:

- **Env-first secrets.** Secret values (API tokens, chat IDs) are never read
  from the YAML file. The YAML references an env-var name and the loader
  resolves it at load time. This keeps `config.yaml` checkable-into-git while
  the real `.env` stays out.
- **Fail fast.** Missing required keys, missing env vars, or bad types raise
  `ConfigError` at load time, not at runtime. The engine refuses to start with
  an incomplete config.
- **Frozen dataclasses.** Config objects are immutable after load — no
  accidental mutation in a hot path.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from src.utils.exceptions import ConfigError


@dataclass(frozen=True)
class ValidationConfig:
    enabled: bool
    fail_fast: bool
    max_runtime_errors_per_hour: int
    max_memory_pct: int
    max_disk_pct: int


@dataclass(frozen=True)
class MonitoringConfig:
    heartbeat_max_age_seconds: int
    watchdog_poll_interval_seconds: int
    restart_on_stall: bool


@dataclass(frozen=True)
class AlertChannel:
    name: str
    chat_id: str
    severity_min: str


@dataclass(frozen=True)
class AlertingConfig:
    enabled: bool
    bot_token: str
    channels: tuple[AlertChannel, ...]


@dataclass(frozen=True)
class ReportingConfig:
    daily_at: str
    weekly_on: str
    weekly_at: str
    monthly_on: int
    monthly_at: str
    retention_days: int


@dataclass(frozen=True)
class AuditConfig:
    enabled: bool
    retention_days: int
    log_to_db: bool
    log_to_file: bool
    file_path: str


@dataclass(frozen=True)
class AppConfig:
    name: str
    version: str
    timezone: str
    tick_interval_seconds: int
    max_concurrent_tasks: int
    validation: ValidationConfig
    monitoring: MonitoringConfig
    alerting: AlertingConfig
    reporting: ReportingConfig
    audit: AuditConfig
    raw: dict[str, Any] = field(default_factory=dict, compare=False, repr=False)


SEVERITY_LEVELS = {"DEBUG", "INFO", "WARN", "ERROR", "CRITICAL"}


def load_config(path: str | Path) -> AppConfig:
    """Load and validate a config file, resolving env-var references.

    Raises:
        ConfigError: if the file is missing, malformed, or fails validation.
    """
    path = Path(path)
    if not path.exists():
        raise ConfigError(f"config file not found: {path}")

    try:
        with path.open() as fh:
            raw = yaml.safe_load(fh)
    except yaml.YAMLError as e:
        raise ConfigError(f"invalid YAML in {path}: {e}") from e

    if not isinstance(raw, dict):
        raise ConfigError(f"top-level config must be a mapping, got {type(raw).__name__}")

    try:
        return _build(raw)
    except KeyError as e:
        raise ConfigError(f"missing required config key: {e}") from e
    except (TypeError, ValueError) as e:
        raise ConfigError(f"invalid config value: {e}") from e


def _build(raw: dict[str, Any]) -> AppConfig:
    app = raw["application"]
    sched = raw["scheduler"]
    val = raw["validation"]
    val_thresh = val["thresholds"]
    mon = raw["monitoring"]
    alt = raw["alerting"]
    rep = raw["reporting"]
    aud = raw["audit"]

    bot_token = _require_env("TELEGRAM_BOT_TOKEN") if alt.get("enabled", True) else ""

    channels = []
    for name, cfg in alt.get("channels", {}).items():
        env_var = cfg["env_var"]
        chat_id = _require_env(env_var) if alt.get("enabled", True) else ""
        sev = cfg.get("severity_min", "INFO").upper()
        if sev not in SEVERITY_LEVELS:
            raise ConfigError(f"invalid severity_min for channel {name!r}: {sev}")
        channels.append(AlertChannel(name=name, chat_id=chat_id, severity_min=sev))

    return AppConfig(
        name=app["name"],
        version=str(app["version"]),
        timezone=app.get("timezone", "UTC"),
        tick_interval_seconds=int(sched["tick_interval_seconds"]),
        max_concurrent_tasks=int(sched["max_concurrent_tasks"]),
        validation=ValidationConfig(
            enabled=bool(val.get("enabled", True)),
            fail_fast=bool(val.get("fail_fast", True)),
            max_runtime_errors_per_hour=int(val_thresh["max_runtime_errors_per_hour"]),
            max_memory_pct=int(val_thresh["max_memory_pct"]),
            max_disk_pct=int(val_thresh["max_disk_pct"]),
        ),
        monitoring=MonitoringConfig(
            heartbeat_max_age_seconds=int(mon["heartbeat_max_age_seconds"]),
            watchdog_poll_interval_seconds=int(mon["watchdog_poll_interval_seconds"]),
            restart_on_stall=bool(mon.get("restart_on_stall", True)),
        ),
        alerting=AlertingConfig(
            enabled=bool(alt.get("enabled", True)),
            bot_token=bot_token,
            channels=tuple(channels),
        ),
        reporting=ReportingConfig(
            daily_at=str(rep["daily_at"]),
            weekly_on=str(rep["weekly_on"]),
            weekly_at=str(rep["weekly_at"]),
            monthly_on=int(rep["monthly_on"]),
            monthly_at=str(rep["monthly_at"]),
            retention_days=int(rep["retention_days"]),
        ),
        audit=AuditConfig(
            enabled=bool(aud.get("enabled", True)),
            retention_days=int(aud["retention_days"]),
            log_to_db=bool(aud.get("log_to_db", True)),
            log_to_file=bool(aud.get("log_to_file", True)),
            file_path=str(aud.get("file_path", "./logs/audit.log")),
        ),
        raw=raw,
    )


def _require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise ConfigError(f"required environment variable {name!r} is not set")
    return value
