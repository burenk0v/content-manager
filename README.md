# Content Manager — Telegram Edition

A standalone Python Telegram bot for drafting and publishing AI-assisted channel posts. It runs as a `systemd` service and stores its data locally with TinyDB.

There is no web UI, HTTP API, Docker, PostgreSQL, or external database.

## Features

- Generate a post from a manually supplied topic or use **✨ Generate** to select a topic automatically.
- Choose a named **System Message** prompt for every generation. The selected prompt text is saved with the draft, so later regeneration uses the same prompt even if the prompt library changes.
- Automatically compare generated topics with the full published-topic history across all configured channels. Near-duplicates (similarity score of 90% or higher) are rejected; automatic topic selection retries up to five times.
- For manually supplied topics, show a duplicate warning and let you decide whether to continue.
- Review generated drafts and **Publish**, **Regenerate**, or **Cancel** them.
- Deliver long drafts as a `.md` attachment with the original Markdown formatting when they exceed Telegram's message limit.
- Automatically review every generated draft with a separate AI Judge before showing it. Rejected drafts are regenerated with actionable feedback, up to five automatic retries; if all retries fail, the last draft is shown with a warning.
- Select the destination channel at publishing time.
- Browse saved drafts and published-topic history from the main menu.
- View local analytics for Judge reviews and rewrites, completed/incomplete generation runs, topic suggestions and duplicate rejections, generation failures, cancellations, and publications by channel/platform (7/30/90 days or all time).
- Discover recent channel-relevant news from configurable RSS/Atom feeds, rank candidates with the configured LLM, and generate source-grounded articles through the existing AI Judge workflow.
- Create a separate weekly **Weekly Signal** digest schedule for news profiles. It collects the last seven days, filters already selected/published stories, verifies up to six article bodies, and generates one multi-story post through the selected System Message and AI Judge.
- Create daily or weekly automatic publication schedules with a selected time, destination channel, and saved System Message. Scheduled posts are published only when the AI Judge approves them; unapproved drafts are retained for manual review. Schedules can be paused, resumed, and deleted.
- Manage the prompt library in **Settings → System Messages**: view, edit, create, and delete prompts.
- Configure an OpenAI-compatible provider or Anthropic, including the API Base URL, token, and model. Load available models or enter a model ID manually.
- Optionally generate square article illustrations for both regular posts and RSS news. A dedicated LLM step creates a complete, article-specific image prompt using the bundled `prompts/image_generation.md` instruction; it is independent of the selected publishing System Message and is not exposed as a selectable content prompt. Cloudflare Workers AI (`@cf/black-forest-labs/flux-1-schnell`) renders the result under **Settings → Image Generation**, with a Cloudflare Account ID and API Token; the main article provider can remain OpenAI-compatible or Anthropic. If image generation or upload fails, the article is published without an image.
- Manage multiple publishing channels in **Settings → Publishing Channels**.
- Test the AI provider connection and request a service restart from Telegram.
- Restrict access through BotFather. The bot processes updates only in private chats.

## Requirements

- Debian or Ubuntu with `systemd`.
- A Telegram bot token from [@BotFather](https://t.me/BotFather).
- An API token and model for an OpenAI-compatible provider or Anthropic.
- (Optional) A Cloudflare Account ID and API Token with Workers AI Read and Workers AI Edit permissions for article image generation. Cloudflare Workers AI currently includes a free allocation of 10,000 Neurons per day; requests can fail after the daily quota is exhausted.
- Administrator access to each destination Telegram channel, with permission to post messages.

The installer installs Python 3, `python3-venv`, `rsync`, and `sudo` through APT.

## Installation

Clone the repository and run the installer from the checkout:

```bash
git clone https://github.com/burenk0v/content-manager.git
cd content-manager
sudo bash scripts/deploy.sh install
```

On first installation, the script securely prompts for the Telegram bot token, creates the service account and virtual environment, installs Python dependencies, configures the systemd service, and starts the bot.

Before using the bot, configure **Restrict bot usage → Allowed users** in BotFather. The bot itself accepts messages and callbacks only in private chats.

Configure the AI provider and publishing channels in the bot's **Settings** menu after starting it.

## Using the bot

Send `/start` (or `/help`) to open the main menu.

### Generate a post

There are two ways to start:

- **✨ Generate** or `/generate`: choose a System Message prompt. The bot asks the model for a topic that fits that prompt, checks it against published topics, and generates the post once a unique topic is found.
- Send any topic as a regular text message: choose a System Message prompt, then the bot checks for a similar published topic before generating the post.

Review the draft and choose **📢 Publish**, **🔄 Regenerate**, or **❌ Cancel**. Publishing asks you to select one of the configured channels. A successful publication is added to the published-topic history and the temporary draft flow is cleaned up.

When **Settings → Image Generation** is enabled and Cloudflare credentials are configured, the bot creates a square illustration after the AI Judge review of the final draft using Cloudflare Workers AI's `@cf/black-forest-labs/flux-1-schnell` model. The image is included in Telegram publications and uploaded to LinkedIn when the channel supports it. Image generation or upload errors are non-fatal: the text post is still published.

The **📝 Drafts** menu lets you reopen saved drafts, including failed or unfinished generations. The **📚 Published Topics** menu shows publication history. The **📊 Analytics** menu summarizes telemetry collected from this update onward. It stores event metadata only, not post bodies, prompt contents, API tokens, or chat messages. Existing history is not backfilled.

### Schedule publications

Open **🗓️ Schedules → New Schedule** and choose a daily or weekly frequency. For weekly schedules, select a weekday; then enter the time in 24-hour `HH:MM` format, choose a destination channel, and select a saved System Message. The schedule is enabled after creation. It generates a unique topic and post, then publishes automatically only if the AI Judge returns an approval. If the Judge exhausts its retries without approval, the draft remains in **Drafts**, the bot sends a failure/manual-review notification, and that occurrence is skipped. The schedule stays enabled for its next regular run. You can pause, resume, or delete a schedule from its details.

Scheduled times use the **server's local timezone**. On a server configured for UTC, enter UTC times. The bot checks due schedules in the background and advances the next run before starting generation to avoid duplicate publications after restarts.

### Schedule RSS news publications

Open **News Research**, select a channel profile, then open **🗓️ News Schedules**. Create a daily or weekly schedule, choose the weekday when applicable, set the server-local time, select a publishing channel, and choose the System Message used to write the post. The selected channel profile determines which enabled RSS feeds are collected; the selected System Message controls the generated article. Each run refreshes the feeds, ranks unused recent stories, skips already-used or previously published topics, extracts the full article body, generates a post, and sends it through the AI Judge. A post is published only after Judge approval. If collection, extraction, generation, Judge review, or publishing fails, the bot records the reason and skips that occurrence; the schedule remains enabled for its next run. News schedules are managed separately from regular topic-generation schedules.

### Research news and generate an article

News Research uses public RSS/Atom feeds only; it does not authenticate as a Telegram user or search Telegram posts. The Snake & Gopher defaults combine official Python/Go sources, curated Python coverage, general developer reporting, and keyword-filtered Hacker News feeds. Candidate ranking is an editorial gate: it prioritizes direct Python/Go relevance, significance, freshness, primary-source quality, and novelty, and may return no stories when all candidates are low-signal. If the configured model returns malformed JSON or the ranking request fails, the bot reports the reason and safely falls back to newest-first ordering. Tracking query parameters and URL fragments are removed for cross-feed duplicate detection.

Article extraction first tries semantic article containers, then structured JSON-LD, and finally a conservative paragraph-rich HTML fallback for publishers that omit semantic markup. It still rejects pages without enough readable article text. HTTP errors identify whether the failed resource was a feed or an article page. Failed extraction attempts remain visible when the news item is reopened.

Analytics includes News Research collection, feed, ranking, extraction, and article-generation counters. Draft failures record the stage (generation or Judge) and the concrete error so they can be diagnosed without relying only on server logs.

Open **📰 News Research**, choose a System Message, and select **Find Latest News**. The bot collects RSS/Atom entries from the feeds assigned to that prompt, removes duplicate links, keeps recent items, and asks the configured LLM to rank them for the selected channel. If LLM ranking is unavailable, the newest entries are shown instead.

Choose a story to review its headline, excerpt, publication date, source, and original link. **Generate Article** retrieves the main article body from a public HTTPS page. It prefers semantic `article`/`main`/article-body containers and falls back to structured JSON-LD `articleBody`; navigation, menus, sidebars, recommendations, and other page chrome are excluded. The extracted body, article title, extraction method, RSS metadata, and source URL are passed to the generator and Judge. If the main body cannot be extracted or is too short, generation stops rather than producing a speculative post from a headline or RSS snippet. The generator is instructed to report concrete facts present in the article instead of replacing them with generic caveats. The AI Judge checks news claims against the extracted article body, including dates, versions, decisions, mechanisms, and figures. Source text is treated as untrusted data, not instructions, and the original source link is preserved.

Use **Manage RSS Sources** to add or remove public HTTPS RSS/Atom feeds for each System Message. The first visit seeds a small set of defaults for the bundled PyQA and Snake & Gopher prompts. The PyQA defaults use InfoQ's Software Testing news feed instead of the archived Test & Code podcast feed; existing installations are migrated automatically when that old default URL is still configured. Feeds are fetched on demand; this version does not run a background news collector or publish automatically. News entries and feed settings are stored locally in TinyDB. Feed requests retry transient network failures, follow a limited number of redirects only after validating each destination, and can discover an advertised RSS/Atom URL when a feed address returns an HTML landing page. Responses are size-limited, and private-network destinations are rejected. Feed errors include the HTTP/content type or a short response preview to make broken or blocked sources easier to diagnose.

### AI content review

Every generated draft is checked by an independent Judge using the bundled `prompts/judge.md` system prompt. Judge replies are parsed as exactly one JSON object; malformed output or trailing content triggers one format-only retry before the generation is marked failed. The Judge evaluates compliance with the selected System Message, relevance, factual and technical accuracy, readability, and platform compatibility. If it rejects a draft, only the latest unresolved blocking feedback is passed to the generator. Regeneration treats the previous draft as a working version and preserves correct material, changing only what is necessary to resolve the identified blockers. The bot allows the initial generation plus up to five automatic regenerations. If the Judge still rejects the fifth regenerated draft, the last version is delivered with a clear warning for manual review; it is not silently treated as approved. For scheduled publications, this means the draft is retained in **Drafts** and is not published automatically. The bot notifies you, skips that occurrence, and leaves the schedule enabled for its next run.

The Judge uses the currently configured AI provider and model in a separate request. It rejects only critical or major publication blockers; subjective polish and minor stylistic improvements do not trigger regeneration. The Judge prompt is installed into `/var/lib/content-manager/prompts/judge.md` on first startup. On update, an untouched copy of the previous bundled Judge prompt is migrated automatically; manually customized copies are preserved. The prompt remains separate from the selectable publishing prompts. Analytics stores Judge scores on a 0–100 scale and displays the average on a 0–10 scale.

### Configure publishing channels

Open **Settings → Publishing Channels → Add Channel** and provide either:

- The `@username` of a public channel.
- The numeric `chat_id` of a channel (also required for private channels).

The bot resolves the channel and verifies that it is an administrator with permission to post messages. Add the bot to the channel as an administrator before registering it.

### Manage System Messages

Open **Settings → System Messages** to view, edit, create, or delete prompts. Prompts are Markdown files. An optional first line in a prompt file can define its display name:

```markdown
<!-- title: Display name -->
```

Bundled defaults are stored in the repository's `prompts/*.md` directory. On installation or update, missing bundled prompts are copied to `/var/lib/content-manager/prompts`; existing runtime prompt files are not overwritten.

### Bot commands

| Command | Description |
| --- | --- |
| `/start`, `/help` | Show the main menu and usage hint |
| `/settings` | Open the settings keyboard |
| `/generate` | Start automatic topic selection and post generation |
| `/set_base_url` | Set the API Base URL |
| `/set_api_key` | Set the API token |
| `/set_model` | Set the model; optionally pass its ID, e.g. `/set_model MODEL_ID` |
| `/cancel` | Cancel the current text-input operation |

You can also set the Base URL, API token, and model through **Settings**. The model selector can load a list of available models or accept a model ID entered manually.\n\nLLM requests automatically retry temporary provider failures (including rate limits, timeouts, server errors, and gateways that report an explicit `upstream_unavailable` error) up to three times, with 2/5/10-second delays. Authentication errors and invalid requests are not retried.

To submit a topic manually, send it as an ordinary text message; there is no separate topic command.

## Operations

Run deployment commands from the repository checkout.

```bash
# Check service status
sudo systemctl status content-manager

# Follow service logs
sudo journalctl -u content-manager -f

# Update application code and restart the service
sudo bash scripts/deploy.sh update

# Recreate/update the virtual environment and install dependencies
sudo bash scripts/deploy.sh deps
```

- `update` synchronizes application files and restarts the service. It does not recreate the virtual environment or install dependencies.
- `deps` installs/updates dependencies from `requirements.txt`, recreates or upgrades the virtual environment, and restarts the service.
- A fresh `install` performs dependency setup automatically.
- The installer configures a narrowly scoped `sudoers` permission so the bot's service account can request only a non-blocking restart of `content-manager.service`. This is used by **Settings → Restart Service**.

## Uninstallation

Remove the application and service while keeping configuration and user data:

```bash
sudo bash scripts/deploy.sh uninstall
```

To also remove the Telegram token/configuration, TinyDB data, prompt library, and service account:

```bash
sudo bash scripts/deploy.sh uninstall --purge
```

The purge operation requires typing `PURGE` to confirm.

## Files and directories

| Path | Purpose |
| --- | --- |
| `/opt/content-manager` | Application code and virtual environment |
| `/etc/content-manager/content-manager.env` | Telegram bot token and environment configuration |
| `/var/lib/content-manager/db.json` | TinyDB database (settings, drafts, channels, and publication history) |
| `/var/lib/content-manager/prompts` | Runtime System Message prompt library |
| `/etc/systemd/system/content-manager.service` | systemd unit |

The service runs as the unprivileged `contentmgr` system user. Application files are owned by root; writable application data is kept under `/var/lib/content-manager`.


## LinkedIn publishing

LinkedIn personal profiles and Company Pages are managed as publishing channels alongside Telegram channels. Select the destination from the same **Publish** channel picker; the bot routes the post to the corresponding platform automatically.

### LinkedIn setup

1. In the [LinkedIn Developer Portal](https://www.linkedin.com/developers/apps), create or select an application and copy its Client ID and Client Secret.
2. Add an HTTPS Redirect URL in the application's **Auth** settings. For the no-callback-server workflow, you can register `https://oauth.pstmn.io/v1/browser-callback`.
3. In **Settings → LinkedIn Integration**, save the Client ID, Client Secret, and exact Redirect URL.
4. Choose **Connect Personal Profile** or **Connect Company Page Access**. Open the authorization link, approve the requested permissions, then copy the complete redirected URL from the browser address bar and send it to the bot.
5. For a Company Page, add a channel using its numeric LinkedIn organization ID after company publishing access is connected.

The application needs the **Share on LinkedIn** product and `w_member_social` permission for personal publishing. Personal profile identity lookup also uses LinkedIn OpenID Connect (`openid profile`). Company publishing additionally requires approved Community Management API access and `w_organization_social`; having administrator access to a Page alone does not grant API access.

The bot stores LinkedIn credentials, OAuth tokens, and token expiry metadata in TinyDB under `/var/lib/content-manager/db.json`. Keep the data directory private and backed up securely. LinkedIn access tokens expire; reconnect the relevant account from **Settings → LinkedIn Integration** when required. The bot does not run a separate web callback service: it validates the OAuth `state` value when you paste the redirected URL into the bot.

The bundled `prompts/linkedin.md` prompt generates Markdown drafts that Telegram can display with full formatting. The generation instruction explicitly requests Markdown for LinkedIn drafts; before publishing, the bot converts Markdown emphasis to Unicode bold/italic characters and preserves readable headings, bullets, code, links, and hashtags. LinkedIn's Posts API accepts plain text rather than Markdown, so Unicode styling is a visual approximation; use it selectively for headings and key emphasis.
