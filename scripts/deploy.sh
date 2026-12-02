#!/usr/bin/env bash
set -Eeuo pipefail
APP=/opt/content-manager; CONF=/etc/content-manager; DATA=/var/lib/content-manager
ENV="$CONF/content-manager.env"; USER=contentmgr; SERVICE=content-manager
MODE="${1:-}"; PURGE=false
[[ "${2:-}" == "--purge" ]] && PURGE=true
[[ $# -le 2 ]] || { echo "Usage: $0 {install|update|deps|uninstall [--purge]}"; exit 2; }
[[ $EUID -eq 0 ]] || exec sudo bash "$0" "$@"
SRC="$(cd "$(dirname "$0")/.." && pwd)"
preserve_prompt_presets() {
 local source_dir="$1"
 [[ -d "$source_dir" ]] || return 0
 install -d -o "$USER" -g "$USER" -m 750 "$DATA/prompts"
 rsync -a --ignore-existing "$source_dir/" "$DATA/prompts/"
 chown -R "$USER:$USER" "$DATA/prompts"
}

install_deps() {
 apt-get update
 DEBIAN_FRONTEND=noninteractive apt-get install -y python3 python3-venv rsync sudo
 python3 -m venv --upgrade "$APP/.venv"
 "$APP/.venv/bin/python" -m pip install --upgrade pip
 "$APP/.venv/bin/python" -m pip install --upgrade --no-cache-dir -r "$APP/requirements.txt"
}

install_app() {
 [[ -f "$SRC/bot.py" && -f "$SRC/requirements.txt" ]] || { echo "Run from repository checkout"; exit 1; }
 if [[ ! -f "$ENV" ]]; then
  install -d -m 700 "$CONF"
  read -r -s -p "Telegram bot token: " token; echo
  [[ -n "$token" ]] || { echo "Bot token cannot be empty"; exit 1; }
  umask 077; printf 'BOT_TOKEN=%s\nDATA_DIR=%s\n' "$token" "$DATA" > "$ENV"; unset token
 fi
 id "$USER" >/dev/null 2>&1 || useradd --system --home "$DATA" --create-home --shell /usr/sbin/nologin "$USER"
 install -d -o "$USER" -g "$USER" -m 750 "$DATA" "$APP"
 systemctl stop "$SERVICE" 2>/dev/null || true
 preserve_prompt_presets "$APP/prompts"
 [[ "$SRC" == "$APP" ]] || rsync -a --delete --exclude=.git --exclude=.venv "$SRC/" "$APP/"
 preserve_prompt_presets "$SRC/prompts"
 install_deps
 chown -R root:root "$APP"
 chmod 755 "$APP"
 write_sudoers
 write_service
 systemctl daemon-reload; systemctl enable "$SERVICE"; systemctl restart "$SERVICE"
 systemctl --no-pager --full status "$SERVICE" || true
 echo "Logs: journalctl -u $SERVICE -f"
}

write_sudoers() {
 local sudoers_file="/etc/sudoers.d/content-manager-restart"
 printf '%s ALL=(root) NOPASSWD: /usr/bin/systemctl --no-block restart content-manager.service\n' "$USER" > "$sudoers_file"
 chmod 0440 "$sudoers_file"
 if ! visudo -cf "$sudoers_file"; then
  rm -f "$sudoers_file"
  echo "Invalid sudoers rule; service restart permission was not installed." >&2
  exit 1
 fi
}

write_service() {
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
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=$DATA
[Install]
WantedBy=multi-user.target
EOF
}

update_app() {
 [[ -f "$APP/.venv/bin/python" && -f "$APP/bot.py" ]] || {
  echo "Application or virtual environment is missing. Run install first, or run deps to recreate the environment."
  exit 1
 }
 [[ -f "$SRC/bot.py" && -f "$SRC/requirements.txt" ]] || { echo "Run from repository checkout"; exit 1; }
 systemctl stop "$SERVICE" 2>/dev/null || true
 preserve_prompt_presets "$APP/prompts"
 [[ "$SRC" == "$APP" ]] || rsync -a --delete --exclude=.git --exclude=.venv "$SRC/" "$APP/"
 preserve_prompt_presets "$SRC/prompts"
 chown -R root:root "$APP"
 chmod 755 "$APP"
 write_sudoers
 write_service
 systemctl daemon-reload
 systemctl restart "$SERVICE"
 systemctl --no-pager --full status "$SERVICE" || true
 echo "Code updated. Dependencies and virtual environment were left unchanged."
 echo "If requirements.txt changed, run: sudo $APP/scripts/deploy.sh deps"
 echo "Logs: journalctl -u $SERVICE -f"
}

case "$MODE" in
 install)
  install_app
  ;;
 update)
  update_app
  ;;
 deps)
  [[ -f "$APP/requirements.txt" ]] || { echo "Application not found at $APP. Run install first."; exit 1; }
  install_deps
  chown -R root:root "$APP"
  chmod 755 "$APP"
  write_sudoers
  write_service
  systemctl daemon-reload
  systemctl restart "$SERVICE" 2>/dev/null || true
  echo "Virtual environment and dependencies installed/updated."
  ;;
 uninstall)
  systemctl disable --now "$SERVICE" 2>/dev/null || true
  rm -f "/etc/systemd/system/$SERVICE.service" /etc/sudoers.d/content-manager-restart; systemctl daemon-reload; rm -rf "$APP"
  if [[ "$PURGE" == true ]]; then
   read -r -p "Permanently delete Telegram token, TinyDB data and service account? Type PURGE: " answer
   [[ "$answer" == PURGE ]] || { echo "Purge cancelled; config/data retained."; exit 0; }
   rm -rf "$CONF" "$DATA"; userdel "$USER" 2>/dev/null || true
   echo "Application, service, config, database and service user removed."
  else echo "Application/service removed; config and TinyDB retained. Use uninstall --purge to remove all data."
  fi
  ;;
 *) echo "Usage: sudo bash scripts/deploy.sh {install|update|deps|uninstall [--purge]}"; exit 2;;
esac
