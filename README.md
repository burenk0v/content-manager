# Content Manager — Telegram Edition

Standalone Python Telegram bot. No web UI, HTTP API, Docker, PostgreSQL, or external database.

## Capabilities
- Publish a forwarded/source Telegram message by replying to it with `/publish`.
- Manage generation topics in Telegram.
- Generate channel posts using an OpenAI-compatible API.
- Configure Base URL, API token, model, and System/Developer Message in Telegram chat.
- Access restrictions are managed in BotFather using **Restrict bot usage** and **Allowed users**. The bot itself accepts commands and callbacks only in private chats.
- TinyDB JSON persistence.

## Install
On Debian/Ubuntu with systemd:
```bash
sudo bash scripts/deploy.sh install
```
The installer asks only for `BOT_TOKEN`. Configure allowed users in BotFather before using the bot. The LLM connection is configured in the bot itself.

## Commands
`/start`, `/settings`, `/set_base_url`, `/set_api_key`, `/set_model`, `/set_system_message`, `/set_channel`, `/topic_add`, `/topics`, `/topic_delete ID`, `/generate`, `/publish`, `/cancel`.

Setting commands ask for the value in the next message. System Message is the model's system/developer instruction. To publish a message, reply to it with `/publish`. The bot must be an administrator in the destination channel.

## Operations
```bash
sudo systemctl status content-manager
sudo systemctl restart content-manager
sudo journalctl -u content-manager -f
sudo bash scripts/deploy.sh update
# Recreate the virtual environment and/or install updated dependencies:
sudo bash scripts/deploy.sh deps
```

`update` synchronizes application code and restarts the service without touching the virtual environment or installing dependencies. Run `deps` explicitly when `requirements.txt` changes or the environment needs to be recreated. A fresh `install` performs dependency setup automatically.

## Uninstall
`sudo bash scripts/deploy.sh uninstall` removes the service and application but preserves configuration and database.
`sudo bash scripts/deploy.sh uninstall --purge` additionally deletes token/configuration, TinyDB, and service user after typing `PURGE`.

## Paths
App: `/opt/content-manager`; env: `/etc/content-manager/content-manager.env`; database: `/var/lib/content-manager/db.json`.
