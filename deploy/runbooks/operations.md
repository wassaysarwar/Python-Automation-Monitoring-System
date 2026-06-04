# Operations Runbook

Day-to-day care and feeding of the automation framework in production.

## Quick state check

```bash
ssh <APP_USER>@<VPS_IP>
systemctl status automation-engine automation-watchdog --no-pager
tail -f <APP_INSTALL_DIR>/logs/audit.log
```

## Common operations

### Stop the engine cleanly

```bash
systemctl stop automation-engine
```

The watchdog will alert on the stopped heartbeat after the threshold expires.
Stop the watchdog too if the downtime is planned:

```bash
systemctl stop automation-watchdog
```

### Restart after config change

```bash
sudo nano <APP_INSTALL_DIR>/config.yaml
systemctl restart automation-engine
journalctl -u automation-engine -f          # watch startup
```

### Rotate Telegram bot token

1. Generate a new token at @BotFather.
2. `sudo nano /etc/<APP_NAME>/secrets.env` — update `TELEGRAM_BOT_TOKEN=`.
3. `systemctl restart automation-engine automation-watchdog`.
4. Verify with `python -m src.entrypoints.test_alert --channel operations`.

### Inspect audit log

```bash
sqlite3 <APP_INSTALL_DIR>/data/app.db \
  "SELECT timestamp_utc, severity, module, event_type, substr(message, 1, 80)
   FROM audit_log
   ORDER BY id DESC
   LIMIT 50;"
```

### Disk maintenance

The daily backup cron keeps 30 days of SQLite snapshots in
`/home/<APP_USER>/backups/`. To reclaim disk:

```bash
ls -lh /home/<APP_USER>/backups/
# Delete older-than-N if you want, otherwise the cron handles 30+ day pruning
```

## Periodic reviews

| Cadence | Action |
|---|---|
| Daily   | Glance at Telegram operations channel for the daily summary report. |
| Weekly  | Open the weekly summary in Telegram; spot-check the audit log for new ERROR/CRITICAL events. |
| Monthly | Rotate any credentials due. Review `journalctl -u automation-engine -p err --since "30 days ago"`. |
| Yearly  | Rotate any third-party API credentials regardless of compromise suspicion. |

## Where things live

| Thing | Location |
|---|---|
| Application repo | `<APP_INSTALL_DIR>/` |
| Configuration | `<APP_INSTALL_DIR>/config.yaml` |
| Secrets | `/etc/<APP_NAME>/secrets.env` (root:`<APP_USER>` 640) |
| Audit DB | `<APP_INSTALL_DIR>/data/app.db` |
| Logs | `<APP_INSTALL_DIR>/logs/` |
| systemd units | `/etc/systemd/system/automation-*.service` |
| Daily backups | `/home/<APP_USER>/backups/` |
