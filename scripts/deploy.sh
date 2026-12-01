#!/usr/bin/env bash
set -Eeuo pipefail
APP=/opt/content-manager; CONF=/etc/content-manager; DATA=/var/lib/content-manager
ENV="$CONF/content-manager.env"; USER=contentmgr; SERVICE=content-manager
MODE="${1:-}"; PURGE=false
[[ "${2:-}" == "--purge" ]] && PURGE=true
[[ $# -le 2 ]] || { echo "Usage: $0 {install|update|uninstall [--purge]}"; exit 2; }
[[ $EUID -eq 0 ]] || exec sudo bash "$0" "$@"
SRC="$(cd "$(dirname "$0")/.." && pwd)"
case "$MODE" in
 install|update)
  [[ -f "$SRC/bot.py" && -f "$SRC/requirements.txt" ]] || { echo "Run from repository checkout"; exit 1; }
  apt-get update; DEBIAN_FRONTEND=noninteractive apt-get install -y python3 python3-venv rsync
  if [[ ! -f "$ENV" ]]; then
   install -d -m 700 "$CONF"
   read -r -s -p "Telegram bot token: " token; echo
   read -r -p "Allowed Telegram user IDs (comma-separated): " ids
   [[ -n "$token" && "$ids" =~ ^[0-9]+(,[0-9]+)*$ ]] || { echo "Invalid token or allowlist"; exit 1; }
   umask 077; printf 'BOT_TOKEN=%s\nALLOWED_USER_IDS=%s\nDATA_DIR=%s\n' "$token" "$ids" "$DATA" > "$ENV"; unset token
  fi
  id "$USER" >/dev/null 2>&1 || useradd --system --home "$DATA" --create-home --shell /usr/sbin/nologin "$USER"
  install -d -o "$USER" -g "$USER" -m 750 "$DATA" "$APP"
  systemctl stop "$SERVICE" 2>/dev/null || true
  [[ "$SRC" == "$APP" ]] || rsync -a --delete --exclude=.git "$SRC/" "$APP/"
  python3 -m venv "$APP/.venv"; "$APP/.venv/bin/pip" install --no-cache-dir -r "$APP/requirements.txt"
  chown -R root:root "$APP"
  cat > "/etc/systemd/system/$SERVICE.service" <<EOF
[Unit]
Description=Content Manager Telegram Bot
After=network-online.target
Wants=network-online.target
[Service]
User=$USER
Group=$USER
WorkingDirectory=$APP
EnvironmentFile=$ENV
Environment=PYTHONUNBUFFERED=1
ExecStart=$APP/.venv/bin/python $APP/bot.py
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=$DATA
[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload; systemctl enable "$SERVICE"; systemctl restart "$SERVICE"
  systemctl --no-pager --full status "$SERVICE" || true
  echo "Logs: journalctl -u $SERVICE -f"
  ;;
 uninstall)
  systemctl disable --now "$SERVICE" 2>/dev/null || true
  rm -f "/etc/systemd/system/$SERVICE.service"; systemctl daemon-reload; rm -rf "$APP"
  if [[ "$PURGE" == true ]]; then
   read -r -p "Permanently delete Telegram token, TinyDB data and service account? Type PURGE: " answer
   [[ "$answer" == PURGE ]] || { echo "Purge cancelled; config/data retained."; exit 0; }
   rm -rf "$CONF" "$DATA"; userdel "$USER" 2>/dev/null || true
   echo "Application, service, config, database and service user removed."
  else echo "Application/service removed; config and TinyDB retained. Use uninstall --purge to remove all data."
  fi
  ;;
 *) echo "Usage: sudo bash scripts/deploy.sh {install|update|uninstall [--purge]}"; exit 2;;
esac
