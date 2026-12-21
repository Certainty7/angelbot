<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/brand/mark.svg" />
  <source media="(prefers-color-scheme: light)" srcset="docs/brand/mark-light.svg" />
  <img src="docs/brand/mark-light.svg" alt="Angel mark" width="56" height="56" />
</picture>

# Angel

Arabic-first, self-hosted Discord bot for moderation, conversation, memory, and media — with deliberate guardrails before anything destructive happens.

[Website](https://angel.aetherisnode.cloud/) · [العربية](README.ar.md) · [Docs](docs/README.md) · [Commands](docs/COMMANDS.md) · [Security](SECURITY.md)

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/) [![discord.py](https://img.shields.io/badge/discord.py-2.x-5865F2?logo=discord&logoColor=white)](https://discordpy.readthedocs.io/) [![Release](https://img.shields.io/github/v/release/Certainty7/angelbot?color=E58EA6&label=release)](https://github.com/Certainty7/angelbot/releases/latest) [![MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE) [![CI](https://github.com/Certainty7/angelbot/actions/workflows/checks.yml/badge.svg?branch=master)](https://github.com/Certainty7/angelbot/actions/workflows/checks.yml)

</div>

<p align="center">
  <a href="https://angel.aetherisnode.cloud/">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/website-home-dark.png" />
      <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/website-home-light.png" />
      <img src="docs/screenshots/website-home-light.png" alt="Angel project home page" width="840">
    </picture>
  </a>
</p>

Angel runs as one Python 3.12 process with a local SQLite database, so a small server can host it without external infrastructure. It is built around explicit permissions, reversible operations where possible, and a clear boundary between what members ask for and what actually runs. The public showcase lives at [angel.aetherisnode.cloud](https://angel.aetherisnode.cloud/) and [angel.aetherisnode.cloud/ar/](https://angel.aetherisnode.cloud/ar/); the bot itself never depends on that site.

## Highlights

- **500-message smart purge** — `/purge` accepts 1–500 messages, keeps pinned messages by default, supports a member filter, and batch-deletes within Discord rate limits.
- **Arabic and English natural-language moderation** — deterministic routes share the same permissions as slash commands. Destructive actions wait behind a 60-second author-only **Confirm** button or typed `تأكيد`; reversible timeout and channel actions offer a 60-second **Undo** (`تراجع`) button. Model output never triggers a command.
- **Unthrottled AI conversations** — no daily quota ceilings block chat, summaries, or moderation routing.
- **Gemini 4 Helium model chain** — `gemini-4-helium` by default with configurable thinking level and fallback models.
- **Mobile-first `/help`** — a clickable category dashboard with permission-aware entries and a dedicated chat-commands view.
- **47 commands in 8 categories** — 40 eager slash commands, 3 context menus, and 4 lazy music commands.

Per-version notes live in [CHANGELOG.md](CHANGELOG.md) and [GitHub Releases](https://github.com/Certainty7/angelbot/releases).

## Features

- **Arabic-first chat** — natural Arabic replies with per-server dialect and persona settings, backed by Gemini 4 Helium.
- **Deterministic chat commands** — Arabic and English phrases for routine moderation, summaries, timeouts, locking, and purges, with button confirmation and undo where it makes sense.
- **Guarded moderation** — kick, ban, timeout, purge, warnings, locks, roles, and modlog use explicit Discord permission and role-hierarchy checks. Irreversible actions require a 60-second confirmation.
- **SQLite archive and memory** — 12 core tables plus 2 FTS5 indexes in one WAL-mode database. Archive recall uses full-text search over messages, scoped to channels the caller can read. Members pin and forget their own notes through `/memory` and can erase their data with `/data delete`; Angel does not build hidden profiles.
- **Four-platform media pipeline** — TikTok, X, Instagram, and Reddit links are resolved with safe outbound HTTP checks, byte caps, temp-file cleanup, and no shell invocation.
- **Optional voice music** — the lazy music cog adds `/play`, `/skip`, `/queue`, and `/playlist` over public APIs with a DAVE E2EE readiness check and a `MUSIC_ENABLED=0` kill switch.
- **Zero-admin invite** — Angel requests 16 granular Discord permissions (including `manage_roles` for moderation) and never Administrator.
- **Server utilities** — serverinfo, userinfo, avatar, ping, guard modes, server knowledge, diagnostics, and a mobile-first `/help` dashboard.

## Quick Start

Requires Python 3.12, `git`, `ffmpeg`, a Discord application with the **Message Content** intent, and a Gemini API key.

### Docker Compose

```bash
cp .env.example .env      # set DISCORD_TOKEN, ANGEL_OWNER_ID, GEMINI_API_KEY
docker compose up -d --build
docker compose logs -f angelbot
```

### Local Python

```bash
git clone https://github.com/Certainty7/angelbot.git && cd angelbot
python3.12 -m venv venv && source venv/bin/activate && pip install -r requirements.txt
cp .env.example .env      # set the three required values below
python -m pytest -q && python bot.py
```

| Variable | Required | Description |
|---|---|---|
| `DISCORD_TOKEN` | yes | Bot token from the Discord Developer Portal. |
| `ANGEL_OWNER_ID` | yes | Numeric Discord user ID of the owner; startup fails without it. |
| `GEMINI_API_KEY` | yes | Google AI Studio API key. |
| `ANGEL_DB_PATH` | no | SQLite archive path; defaults to `chat_history.db`. |
| `ANGEL_TIMEZONE` | no | IANA timezone (e.g. `Asia/Riyadh`); defaults to `UTC`. |
| `GEMINI_MODEL` | no | Overrides the primary model; defaults to `gemini-4-helium`. |
| `GEMINI_THINKING_LEVEL` | no | Thinking level for Helium models; defaults to `MINIMAL`. |

All options, including the fallback chain, thinking budget, music switches, and archive tuning: [`.env.example`](.env.example). Linux systemd units and production notes: [`deploy/`](deploy/).

<details>
<summary>Linux systemd deployment</summary>

```bash
sudo cp deploy/angelbot.service /etc/systemd/system/angelbot.service
sudo cp deploy/angelbot-backup.{service,timer} /etc/systemd/system/
sudo install -d -o angel -g angel -m 700 /opt/angelbot/backups
sudo systemctl daemon-reload
sudo systemctl enable --now angelbot.service angelbot-backup.timer
```

</details>

## Architecture

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/architecture-dark.svg">
  <img src="docs/architecture.svg" alt="AngelBot architecture: Discord interactions flow through the bot gateway, router, and guards to cogs, SQLite storage, and external APIs" width="100%">
</picture>

How Discord interactions, routing and guards, cogs, SQLite, and external APIs fit together. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for components and trust boundaries, and [docs/DATA_MODEL.md](docs/DATA_MODEL.md) for the schema.

## Commands & Docs

<p align="center">
  <a href="https://angel.aetherisnode.cloud/commands/">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/website-commands-dark.png" />
      <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/website-commands-light.png" />
      <img src="docs/screenshots/website-commands-light.png" alt="Angel command catalogue" width="840">
    </picture>
  </a>
</p>

- [docs/COMMANDS.md](docs/COMMANDS.md) — all 47 commands, parameters, permissions, and the natural-language confirmation flow.
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — components, request path, data model, and trust boundaries.
- [docs/MEMORY.md](docs/MEMORY.md) — what Angel stores, what it refuses to infer, and member erasure controls.
- [SECURITY.md](SECURITY.md) — security policy and data-handling model.
- [docs/README.md](docs/README.md) — full documentation index.

<details>
<summary>Architecture & request pipeline (Mermaid)</summary>

```mermaid
flowchart LR
  subgraph inbound["Inbound"]
    direction TB
    bot["bot.py<br/>gateway events"]
    cogs["cogs/<br/>slash commands"]
  end
  subgraph decision["Decision"]
    direction TB
    router["angel/nl_router.py<br/>safe member intents"]
    client["angel/client.py<br/>conversation"]
    brain["angel/brain.py<br/>model chain"]
  end
  subgraph guards["Guards"]
    direction TB
    authz["angel/config.py<br/>permission + hierarchy"]
    confirm["angel/slash_confirm.py<br/>60 s confirmation gate"]
    filter["angel/output_filter.py<br/>outgoing filter"]
  end
  subgraph state["State and I/O"]
    direction TB
    queue["angel/work_queue.py<br/>bounded writes"]
    db[("angel/db/<br/>SQLite WAL + FTS5")]
    media["angel/media_pipeline/<br/>social link resolvers"]
    net["angel/net.py<br/>SSRF-safe HTTP"]
  end
  inbound --> decision
  decision --> guards
  inbound -- "archive writes" --> state
  decision -- "recall, media, model calls" --> state
```

```mermaid
flowchart LR
  msg(["Discord message"]) --> archive[("Archive<br/>angel/db/")]
  archive --> route{"Route"}
  route -- "social link" --> media["Fetch media<br/>angel/media_pipeline/"]
  route -- "addressed to Angel" --> nl{"Safe intent?<br/>angel/nl_router.py"}
  nl -- "reversible" --> run["Execute after<br/>permission check"]
  nl -- "irreversible" --> gate{"Confirmed in<br/>channel within 60 s?"}
  gate -- "yes" --> run
  gate -- "no" --> drop(["Expires, nothing runs"])
  nl -- "conversation" --> chat["Recall + model chain<br/>angel/brain.py"]
  chat --> out["Outgoing filter<br/>angel/output_filter.py"] --> reply(["Reply"])
```

</details>

## Tests

```bash
ruff check .
python -m compileall -q bot.py angel cogs scripts tests
python scripts/scan_secrets.py
pytest -q
```

`make check` runs the same gates locally. `pytest -q` includes the offline quality gates, security probes, and documentation checks; run the full set before opening a PR.

## License

MIT — [LICENSE](LICENSE).
