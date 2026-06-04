# Deployment

Materials for deploying the automation framework to a Linux VPS.

| Path | Purpose |
|---|---|
| `scripts/install.sh` | One-shot provisioning. Run as root on a fresh Ubuntu 22.04/24.04 host. |
| `systemd/automation-engine.service` | systemd unit for the main engine process. |
| `systemd/automation-watchdog.service` | systemd unit for the watchdog process. |
| `runbooks/operations.md` | Day-to-day care, periodic reviews, common ops. |
| `runbooks/incident-response.md` | Triage for common failure modes. |

## Placeholders to replace

Every file in this directory uses placeholders. Replace these before deploying:

| Placeholder | Meaning | Example |
|---|---|---|
| `<APP_NAME>` | Short name used in paths and unit names | `automation` |
| `<APP_USER>` | Linux user the engine runs as | `automation` |
| `<APP_INSTALL_DIR>` | Where the repo is checked out | `/home/automation/app` |
| `<VPS_IP>` | Public IP of the VPS | `203.0.113.42` |

A simple `sed` pass works:

```bash
sed -i 's|<APP_NAME>|automation|g; s|<APP_USER>|automation|g; \
        s|<APP_INSTALL_DIR>|/home/automation/app|g' \
    systemd/*.service scripts/install.sh runbooks/*.md
```

## Order of operations

1. Bring up a fresh Ubuntu 22.04/24.04 VPS.
2. Copy `/tmp/app.tgz` to the VPS (from `git archive --format=tar.gz HEAD`).
3. Run `install.sh` as root.
4. Populate `/etc/<APP_NAME>/secrets.env`.
5. Copy `config.yaml`.
6. `systemctl enable --now automation-engine automation-watchdog`.
7. Verify a test alert reaches the operations Telegram channel.

See `runbooks/operations.md` for ongoing operation.
