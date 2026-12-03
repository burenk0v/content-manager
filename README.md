# Content Manager — Telegram Edition

Standalone Python Telegram bot. No web UI, HTTP API, Docker, PostgreSQL, or external database.

## Capabilities
- Publish a forwarded/source Telegram message by replying to it with `/publish`.
- Manage generation topics in Telegram.
- Generate channel posts using an OpenAI-compatible API or Anthropic.
- Automatically select a topic from the chosen channel prompt, reject topics that duplicate or closely resemble any published topic, and generate the post in one flow from the **Generate** button or `/generate`.
- Configure Base URL, API token, and model in Telegram chat.
- Manage named System Message prompts in Settings: view, edit (including the name), create, or delete them. Choose a prompt for each generation before generation; the selected prompt is saved with the draft and reused for regeneration. Use **Generate** or `/generate` to automatically choose a unique topic and write a post. Automatic topic selection checks the full published-topic history and retries up to five times without sending the full history to the model.
- Bundled prompts are loaded from the repository's `prompts/` directory into `/var/lib/content-manager/prompts`. Runtime prompt files are preserved across application updates.
- Browse the history of published topics from the main menu.
- Browse saved drafts from the main menu, reopen them with publishing/regeneration/cancel controls, and retry failed generations.
- Automatically remove the draft, channel picker, and original topic message after successful publication.
- Restart the systemd service from the Telegram Settings menu.
- Access restrictions are managed in BotFather using **Restrict bot usage** and **Allowed users**. The bot itself accepts commands and callbacks only in private chats.
- TinyDB JSON persistence.

## Install
On Debian/Ubuntu with systemd:
```bash
sudo bash scripts/deploy.sh install
```
The installer asks only for `BOT_TOKEN`. Configure allowed users in BotFather before using the bot. The LLM connection is configured in the bot itself.

## Commands
`/start`, `/settings`, `/set_base_url`, `/set_api_key`, `/set_model`, `/set_channel`, `/topic_add`, `/topics`, `/topic_delete ID`, `/generate`, `/publish`, `/cancel`.

Setting commands ask for the value in the next message. In **Settings → System Messages**, manage the prompt library: view, edit the name and text, create, and delete prompts. Prompt files use Markdown; an optional first line `<!-- title: Display name -->` sets the menu label. The repository's `prompts/*.md` files are bundled defaults; user-managed copies live in `/var/lib/content-manager/prompts` and are preserved across updates. To publish a message, reply to it with `/publish`. The bot must be an administrator in the destination channel.

## Operations
```bash
sudo systemctl status content-manager
sudo systemctl restart content-manager
sudo journalctl -u content-manager -f
sudo bash scripts/deploy.sh update
# Recreate the virtual environment and/or install updated dependencies:
sudo bash scripts/deploy.sh deps
```

`update` synchronizes application code and restarts the service without touching the virtual environment or installing dependencies. Run `deps` explicitly when `requirements.txt` changes or the environment needs to be recreated. A fresh `install` performs dependency setup automatically. The installer configures a narrowly scoped `sudoers` rule so the bot's service account can request only `systemctl --no-block restart content-manager.service`; the Settings restart button uses this permission. The rule is removed by `uninstall`.

## Uninstall
`sudo bash scripts/deploy.sh uninstall` removes the service and application but preserves configuration and database.
`sudo bash scripts/deploy.sh uninstall --purge` additionally deletes token/configuration, TinyDB, and service user after typing `PURGE`.

## Paths
App: `/opt/content-manager`; env: `/etc/content-manager/content-manager.env`; database: `/var/lib/content-manager/db.json`.
