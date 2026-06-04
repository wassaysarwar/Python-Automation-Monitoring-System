# Python Automation & Monitoring System

A modular, production-grade automation framework built in Python — designed to run
reliably and unattended on a Linux VPS, with first-class monitoring, alerting,
scheduled reporting, automated testing, and a repeatable deployment process.

This repository is a curated showcase of the system's architecture and engineering
practices. It demonstrates how I take an automated workload from idea to something
that runs reliably in production: monitored, tested, documented, and deployable.

## Why this exists

Most automation scripts work on a laptop and break in production. This project was
built the opposite way — assuming it must run continuously on a remote server,
recover from failure, surface problems immediately, and be safe to operate by hand
when needed.

## Key capabilities

- **Modular architecture** — clean separation between configuration, core logic,
  validation, monitoring, alerting, and reporting.
- **Configuration management** — environment-based config with safe defaults and
  template files; no secrets in code.
- **Validation / safety gate** — input and state validation with guardrails and
  explicit halt/resume controls.
- **Watchdog & heartbeat monitoring** — continuous health checks; the system knows
  when it has stalled and can react.
- **Alerting** — real-time notifications (Telegram) for events, errors, and status
  changes, with structured, readable messages.
- **Scheduled reporting** — automated daily / weekly / monthly summary reports.
- **Audit logging** — structured logs for traceability and post-incident review.
- **Automated tests** — a test suite covering core utilities and infrastructure.
- **Deployment** — systemd services, setup scripts, runbooks, and incident-response
  documentation for clean VPS deployment.

## Architecture

```
┌─────────────────┐     ┌──────────────────┐     ┌─────────────────┐
│  Configuration  │────▶│   Core Engine    │────▶│   Validation    │
│   Management    │     │ (orchestration)  │     │  / Safety Gate  │
└─────────────────┘     └──────────────────┘     └─────────────────┘
                                  │
              ┌───────────────────┼───────────────────┐
              ▼                   ▼                   ▼
       ┌──────────────┐    ┌──────────────┐    ┌──────────────┐
       │  Monitoring  │    │   Alerting   │    │  Reporting   │
       │  (watchdog/  │    │  (Telegram)  │    │ (daily/weekly│
       │  heartbeat)  │    │              │    │  /monthly)   │
       └──────────────┘    └──────────────┘    └──────────────┘
              │                   │                   │
              └───────────────────┼───────────────────┘
                                  ▼
                         ┌──────────────┐
                         │ Audit Logging │
                         └──────────────┘
```

## Tech stack

- **Language:** Python 3.11
- **Runtime:** Linux VPS (Ubuntu), managed via `systemd`
- **Alerting:** Telegram Bot API
- **Tooling:** Git, automated test suite, CI workflow
- **Ops:** systemd services, deployment scripts, runbooks

## Project structure

```
.
├── src/
│   ├── config/        # Configuration management
│   ├── core/          # Core orchestration
│   ├── validation/    # Safety gate & guardrails
│   ├── monitoring/    # Watchdog & heartbeat
│   ├── alerting/      # Telegram notifications
│   ├── reporting/     # Scheduled reports
│   ├── storage/       # Persistence + audit log
│   └── utils/         # Time, exceptions, helpers
├── tests/             # Automated test suite
├── deploy/            # systemd units, setup scripts, runbooks
├── config.example.yaml  # Template config (no real values)
└── .env.example       # Template environment variables
```

## Engineering practices

- Environment-based configuration; **no secrets committed** to the repository.
- Defensive design: validation gates, halt/resume controls, health checks.
- Observability built in from the start — monitoring, alerting, and audit logs.
- Repeatable deployment via scripts and documented runbooks.
- Automated tests and CI to catch regressions.

## Running the test suite

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
pytest tests/ -v
```

## Note

This is a sanitized showcase of the system's structure and engineering approach.
Application-specific business logic has been omitted intentionally; the focus here
is the production engineering pattern — reliability, observability, and operability.
