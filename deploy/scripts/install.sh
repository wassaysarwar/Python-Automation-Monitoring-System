#!/usr/bin/env bash
# install.sh — VPS provisioning for the automation framework.
#
# Run as root on a fresh Ubuntu 22.04 / 24.04 LTS server.
# Idempotent: safe to re-run if a step fails.
#
# What this does:
#   [1/6] System packages (Python 3.11, sqlite, chrony, logrotate, fail2ban, ufw)
#   [2/6] Create application user (<APP_USER>)
#   [3/6] Provision repo (expects tarball at /tmp/app.tgz)
#   [4/6] Python venv + pip install requirements
#   [5/6] systemd units, logrotate, daily DB backup cron
#   [6/6] UFW + fail2ban
#
# What this does NOT do (still manual after this script):
#   - Populate /etc/<APP_NAME>/secrets.env (your tokens / chat IDs / API keys)
#   - Copy config.yaml
#   - Start the services

set -euo pipefail

[[ $EUID -eq 0 ]] || { echo "Must run as root"; exit 1; }

APP_NAME="<APP_NAME>"
APP_USER="<APP_USER>"
INSTALL_DIR="/home/${APP_USER}/${APP_NAME}"
SECRETS_DIR="/etc/${APP_NAME}"

step() { echo; echo "═══ $1 ═══"; }

# ============================================================
step "[1/6] System packages"
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y \
  python3.11 python3.11-venv python3-pip \
  git sqlite3 \
  chrony logrotate cron \
  ufw fail2ban \
  htop curl ca-certificates

systemctl enable --now chrony 2>/dev/null || systemctl enable --now chronyd 2>/dev/null || true
timedatectl set-timezone UTC

# ============================================================
step "[2/6] ${APP_USER} user"
if ! id "$APP_USER" >/dev/null 2>&1; then
  useradd -m -s /bin/bash "$APP_USER"
  mkdir -p "/home/${APP_USER}/.ssh"
  cp /root/.ssh/authorized_keys "/home/${APP_USER}/.ssh/authorized_keys"
  chown -R "${APP_USER}:${APP_USER}" "/home/${APP_USER}/.ssh"
  chmod 700 "/home/${APP_USER}/.ssh"
  chmod 600 "/home/${APP_USER}/.ssh/authorized_keys"
fi

# ============================================================
step "[3/6] Repo provisioning"
if [ -f /tmp/app.tgz ]; then
  sudo -u "$APP_USER" mkdir -p "$INSTALL_DIR"
  sudo -u "$APP_USER" tar -xzf /tmp/app.tgz -C "$INSTALL_DIR"
elif [ -d "${INSTALL_DIR}/.git" ]; then
  echo "  repo already present"
else
  echo "ERROR: no /tmp/app.tgz and no existing repo at $INSTALL_DIR"
  echo "  From your dev machine: git archive --format=tar.gz HEAD | ssh root@<VPS_IP> 'cat > /tmp/app.tgz'"
  exit 1
fi
sudo -u "$APP_USER" mkdir -p "${INSTALL_DIR}/data" "${INSTALL_DIR}/logs"
chmod 700 "${INSTALL_DIR}/data"

# ============================================================
step "[4/6] Python venv + deps"
sudo -u "$APP_USER" -H bash <<EOF
  set -e
  cd "$INSTALL_DIR"
  if [ ! -d .venv ]; then
    python3.11 -m venv .venv
  fi
  source .venv/bin/activate
  pip install --upgrade pip --quiet
  pip install -r requirements.txt --quiet
EOF

# ============================================================
step "[5/6] systemd, logrotate, cron"
for unit in automation-engine.service automation-watchdog.service; do
  cp -v "${INSTALL_DIR}/deploy/systemd/$unit" "/etc/systemd/system/$unit"
done
systemctl daemon-reload

cat > /etc/logrotate.d/${APP_NAME} <<LOGROTATE
${INSTALL_DIR}/logs/*.log {
  daily
  missingok
  rotate 30
  compress
  delaycompress
  notifempty
  create 0644 ${APP_USER} ${APP_USER}
}
LOGROTATE

mkdir -p "/home/${APP_USER}/backups"
chown "${APP_USER}:${APP_USER}" "/home/${APP_USER}/backups"
cat > /etc/cron.daily/backup-${APP_NAME}-db <<CRON
#!/bin/bash
DB=${INSTALL_DIR}/data/app.db
BACKUP_DIR=/home/${APP_USER}/backups
DATE=\$(date +%Y%m%d)
if [ -f "\$DB" ]; then
  sudo -u ${APP_USER} sqlite3 "\$DB" ".backup \$BACKUP_DIR/app_\$DATE.db"
  find "\$BACKUP_DIR" -name "app_*.db" -mtime +30 -delete
fi
CRON
chmod +x /etc/cron.daily/backup-${APP_NAME}-db

mkdir -p "$SECRETS_DIR"
chmod 700 "$SECRETS_DIR"

# ============================================================
step "[6/6] UFW + fail2ban"
if ! ufw status | grep -q "Status: active"; then
  ufw default deny incoming
  ufw default allow outgoing
  ufw allow 22/tcp
  ufw --force enable
fi
systemctl enable --now fail2ban

# ============================================================
echo
echo "═══ ✅ install.sh COMPLETE ═══"
echo
echo "Manual steps remaining:"
echo "  1. nano ${SECRETS_DIR}/secrets.env  (paste TELEGRAM_BOT_TOKEN, chat IDs, etc.)"
echo "     chmod 640 ${SECRETS_DIR}/secrets.env"
echo "     chown root:${APP_USER} ${SECRETS_DIR}/secrets.env"
echo "  2. scp config.yaml from your dev machine to ${INSTALL_DIR}/config.yaml"
echo "  3. systemctl enable --now automation-engine automation-watchdog"
echo "  4. Verify Telegram alert reaches your phone"
