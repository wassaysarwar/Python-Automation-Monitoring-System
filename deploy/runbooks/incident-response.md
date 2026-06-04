# Incident Response Runbook

Triage steps for common failure modes. Each section answers:
**What does it look like? → Why does it happen? → What do I do?**

---

## 1. CRITICAL alert: `watchdog.heartbeat_stale`

**Looks like:** Telegram emergency channel: `watchdog.heartbeat_stale — heartbeat is Ns old, threshold is 90s`.

**Why:** Engine process is alive (systemd would have restarted it otherwise) but its main loop hasn't ticked. Either it's deadlocked, blocked on a slow downstream (Telegram API, DB lock), or wedged on a long-running task.

**What to do:**

1. SSH in.
2. `systemctl status automation-engine` — confirm process is up.
3. `journalctl -u automation-engine -n 100 --no-pager` — look for the last log line before the heartbeat went stale. The action mentioned there is your suspect.
4. If clearly stuck on an external call: `systemctl restart automation-engine` and watch the next tick. If it recurs, dig into the suspect path.
5. If repeated: file a follow-up, and consider adding a timeout around the offending call.

---

## 2. CRITICAL alert: `watchdog.disk_critical`

**Looks like:** `only 0.05 GB free on /`.

**Why:** Logs + backups + temp files outgrew available space.

**What to do:**

1. `df -h /` — confirm.
2. `du -sh <APP_INSTALL_DIR>/logs/ /home/<APP_USER>/backups/ /tmp/` — find the culprit.
3. If logs: rotate sooner (`logrotate -f /etc/logrotate.d/<APP_NAME>`).
4. If backups: keep only last N (the cron does 30+ days; adjust if needed).
5. If `/tmp`: `find /tmp -mtime +7 -delete` (carefully).

---

## 3. ERROR alert: `alert.send_failed`

**Looks like:** the engine logs an alert failure but keeps running.

**Why:** Telegram API was rate-limited or returned a permanent error (bad token, chat not found).

**What to do:**

1. Check the message body — it says `bad token` or `chat not found` etc.
2. **Bad token:** rotate it (Operations Runbook §"Rotate Telegram bot token").
3. **Chat not found:** verify chat ID; the bot may have been removed from the channel.
4. **Rate-limited:** the alerter will recover on its own. If it recurs, check whether something is generating a flood of alerts (broken loop somewhere) and fix the source.

---

## 4. Engine refuses to start: `ConfigError: required environment variable ... is not set`

**Looks like:** `journalctl -u automation-engine -n 20` shows the error.

**Why:** `/etc/<APP_NAME>/secrets.env` is missing a key referenced in `config.yaml`.

**What to do:**

1. `sudo cat /etc/<APP_NAME>/secrets.env` — confirm which key is missing.
2. Add the key, save, then `systemctl restart automation-engine`.

---

## 5. Engine running but rejecting every action: `[halt] halt flag is set`

**Looks like:** Telegram operations channel goes quiet; audit log shows the halt event repeatedly.

**Why:** Either an automated halt fired (validation gate exceeded a threshold), or an operator set it deliberately.

**What to do:**

1. Inspect the halt: query `system_state` (see Operations Runbook).
2. Resolve the underlying cause if it was automated (memory? disk? error rate?).
3. Clear the halt explicitly — this is a deliberate manual action, never automatic.

---

## 6. Suspicious unauthorised SSH activity

**Looks like:** `fail2ban-client status sshd` shows banned IPs, or `last` shows logins you don't recognise.

**Why:** Public IP scanning, or compromised credentials.

**What to do:**

1. `last -n 50` — confirm unexpected logins.
2. Rotate SSH keys for the affected user.
3. Tighten `/etc/ssh/sshd_config` if not already: `PasswordAuthentication no`, `PermitRootLogin prohibit-password`.
4. Review `journalctl -u sshd --since "7 days ago"` for the timeline.
