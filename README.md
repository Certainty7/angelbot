<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="website/src/assets/brand/mark.svg" />
  <source media="(prefers-color-scheme: light)" srcset="website/src/assets/brand/mark-light.svg" />
  <img src="website/src/assets/brand/mark-light.svg" alt="Angel mark" width="56" height="56" />
</picture>

# Angel

Arabic-first, self-hosted Discord bot with typed confirmation before irreversible actions.

[Website](https://angel.aetherisnode.cloud/) · [العربية](README.ar.md) · [Docs](docs/README.md)

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/) [![discord.py](https://img.shields.io/badge/discord.py-2.7.1-5865F2?logo=discord&logoColor=white)](https://discordpy.readthedocs.io/) [![Release](https://img.shields.io/badge/release-v2.0.0-E58EA6)](https://github.com/Certainty7/angelbot/releases/tag/v2.0.0) [![MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE) [![CI](https://github.com/Certainty7/angelbot/actions/workflows/checks.yml/badge.svg?branch=master)](https://github.com/Certainty7/angelbot/actions/workflows/checks.yml)

</div>

<p align="center"><a href="https://angel.aetherisnode.cloud/"><img src="docs/screenshots/website-home.png" alt="Angel website home page" width="840"></a></p>

## Features

- **Arabic-first chat** — natural Arabic replies with per-server dialect and persona settings.
- **SQLite FTS5 archive** — full-text recall over guild messages, scoped to channels the caller can read.
- **Explicit `/memory`** — members pin and forget notes themselves; no hidden profiling.
- **Guarded moderation** — kick, ban, timeout, purge, warnings, locks, roles, modlog; 60-second typed confirmation for irreversible actions.
- **Media links** — TikTok, X, Instagram, and Reddit extraction with safe downloads and temp-file cleanup.
- **Server utilities & music** — serverinfo, userinfo, avatar, ping, guard modes, server knowledge, diagnostics, and optional music (`/play`, `/skip`, `/queue`, `/playlist`).

## Quick Start

Requires Python 3.12, `git`, `ffmpeg`, a Discord app with the **Message Content** intent, and a Gemini API key.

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

All options: [`.env.example`](.env.example). Linux systemd units and production notes: [`deploy/`](deploy/).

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
  <img src="docs/architecture.svg" alt="AngelBot architecture: Discord interactions flow through the bot and guards to cogs, SQLite, and external APIs, with the static website and CI track below" width="100%">
</picture>

How Discord interactions, routing and guards, cogs, SQLite, and external APIs fit together, alongside the static website and CI track.

## Commands & Docs

<p align="center"><a href="https://angel.aetherisnode.cloud/commands/"><img src="docs/screenshots/website-commands.png" alt="Command catalogue on the Angel website" width="840"></a></p>

- [docs/COMMANDS.md](docs/COMMANDS.md) — slash-command reference, parameters, and permission gates.
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — components, request path, and trust boundaries.
- [SECURITY.md](SECURITY.md) — security policy and data-handling model.
- [website/README.md](website/README.md) — static Astro site structure and build commands.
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
python scripts/scan_secrets.py
python tools/website-data-generator/generate.py --check
pytest -q
```

`pytest -q` includes the offline quality gates and security probes; run the full set before opening a PR.

## License

MIT — [LICENSE](LICENSE).
