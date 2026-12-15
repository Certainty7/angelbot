<div align="center">

# Angel

**An Arabic-first Discord bot for community servers.**

[**Website**](https://angel.aetherisnode.cloud/en/) · [العربية](README.ar.md)

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/) [![discord.py](https://img.shields.io/badge/discord.py-2.7.1-5865F2?logo=discord&logoColor=white)](https://discordpy.readthedocs.io/) [![SQLite](https://img.shields.io/badge/SQLite-FTS5-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org/fts5.html) [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE) [![Release](https://img.shields.io/badge/release-v1.1.2-E9A9B6)](https://github.com/Certainty7/angelbot/releases/tag/v1.1.2) [![CI](https://github.com/Certainty7/angelbot/actions/workflows/checks.yml/badge.svg?branch=master)](https://github.com/Certainty7/angelbot/actions/workflows/checks.yml)

[Features](#features) · [Quick start](#quick-start) · [Configuration](#configuration) · [Updating](#updating) · [Documentation](#documentation)

</div>

---

## Overview

Angel is a lightweight, self-hosted Discord bot that speaks Arabic first. It runs as one Python process with one SQLite database, keeps only the member memory people explicitly pin, and asks for typed in-channel confirmation before irreversible moderation actions.

<p align="center"><a href="https://angel.aetherisnode.cloud/en/"><img src="docs/screenshots/website-home.png" alt="Angel website home page" width="880"></a></p>

## Features

- **Arabic-first chat** — replies in natural Arabic with per-server dialect and persona settings.
- **Scoped archive recall** — SQLite FTS5 search over guild messages, limited to channels the caller can read.
- **Explicit memory** — members pin and forget notes with `/memory`; no hidden profiling or dossiers.
- **Guarded moderation** — kick, ban, timeout, purge, warnings, locks, roles, and modlog, with a 60-second typed confirmation for irreversible actions.
- **Social media tools** — TikTok, X, Instagram, and Reddit extraction with safe downloads and temp-file cleanup.
- **Community utilities** — XP, rank cards, reputation, giveaways, tickets, polls, AFK, auto-replies, sticky messages, and autorole.
- **Optional music** — `/play`, `/skip`, `/queue`, and `/playlist` over Discord voice.
- **Operational tooling** — hardened systemd units, a read-only Docker image, an offline startup gate, and verified backups.

## Quick start

**Requirements:** Python 3.12, `git`, `ffmpeg`, a Discord application with the **Message Content** intent enabled, and a Gemini API key.

### Docker Compose (3 steps)

```bash
cp .env.example .env      # set DISCORD_TOKEN, ANGEL_OWNER_ID, GEMINI_API_KEY
docker compose up -d --build
docker compose logs -f angelbot
```

### Local Python (4 steps)

```bash
git clone https://github.com/Certainty7/angelbot.git && cd angelbot
python3.12 -m venv venv && source venv/bin/activate && pip install -r requirements.txt
cp .env.example .env      # set the three required values above
python tools/selftest.py && python bot.py
```

The offline self-test ends with `49/49 checks passed`. The first boot creates `chat_history.db`; enable **Server Members** only if you use autorole or join logs (`ENABLE_MEMBERS_INTENT=1`). For 24/7 Linux hosting, use [`deploy/angelbot.service`](deploy/angelbot.service).

## Configuration

Configuration lives in `.env`. See [`.env.example`](.env.example) for every option.

| Variable | Required | Description |
|---|---|---|
| `DISCORD_TOKEN` | yes | Bot token from the Discord Developer Portal. |
| `ANGEL_OWNER_ID` | yes | Numeric Discord user ID of the owner; the bot refuses to start without it. |
| `GEMINI_API_KEY` | yes | Google AI Studio API key. |
| `ANGEL_DB_PATH` | no | SQLite file path (default `chat_history.db`). |
| `ANGEL_TIMEZONE` | no | IANA timezone for quiet hours and daily resets (default `UTC`). |
| `ENABLE_MEMBERS_INTENT` | no | Set to `1` after enabling Server Members in the portal. |
| `MUSIC_ENABLED` | no | Set to `0` to disable the music cog. |
| `ANGEL_DAILY_COST_LIMIT_USD` | no | Daily AI spend ceiling in USD. |

## Updating

```bash
git pull --ff-only
source venv/bin/activate
pip install -r requirements.txt
python tools/selftest.py
sudo systemctl restart angelbot
journalctl -u angelbot -n 30 --no-pager
```

Always run `pip install -r requirements.txt` before `tools/selftest.py` and the service restart so dependency bumps never cause an outage.

## Deployment

Install the systemd unit and optional maintenance timers:

```bash
sudo cp deploy/angelbot.service /etc/systemd/system/angelbot.service
sudo cp deploy/angelbot-backup.{service,timer} deploy/angelbot-persona.{service,timer} /etc/systemd/system/
sudo install -d -o angel -g angel -m 700 /opt/angelbot/backups
sudo systemctl daemon-reload
sudo systemctl enable --now angelbot.service angelbot-backup.timer angelbot-persona.timer
```

Run a verified backup manually with [`scripts/backup_db.sh`](scripts/backup_db.sh). On Windows, run `powershell -ExecutionPolicy Bypass -File scripts/run_windows.ps1`. See [`KNOWN_ISSUES.md`](KNOWN_ISSUES.md) for current limitations.

## Architecture

```mermaid
flowchart LR
  subgraph inbound["Inbound"]
    direction TB
    bot["bot.py<br/>gateway events"]
    cogs["cogs/<br/>slash commands"]
  end
  subgraph decision["Decision"]
    direction TB
    router["angel/router/<br/>natural-language router"]
    client["angel/client.py<br/>conversation"]
    brain["angel/brain.py<br/>model chain"]
  end
  subgraph guards["Guards"]
    direction TB
    authz["angel/authz.py<br/>permission + hierarchy"]
    confirm["angel/confirmations.py<br/>60 s confirmation gate"]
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
  route -- "phrase trigger" --> act["Bound action<br/>angel/router/triggers.py"]
  route -- "social link" --> media["Fetch media<br/>angel/media_pipeline/"]
  route -- "addressed to Angel" --> nl{"Command?<br/>angel/router/commands.py"}
  nl -- "reversible" --> run["Execute after<br/>permission check"]
  nl -- "irreversible" --> gate{"Confirmed in<br/>channel within 60 s?"}
  gate -- "yes" --> run
  gate -- "no" --> drop(["Expires, nothing runs"])
  nl -- "conversation" --> chat["Recall + model chain<br/>angel/brain.py"]
  chat --> out["Outgoing filter<br/>angel/output_filter.py"] --> reply(["Reply"])
```

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — system components, request path, and trust boundaries.
- [docs/COMMANDS.md](docs/COMMANDS.md) — command parameters and permission gates (also on the [website catalogue](https://angel.aetherisnode.cloud/en/commands/)).
- [SECURITY.md](SECURITY.md) — security policy and data-handling model.
- [KNOWN_ISSUES.md](KNOWN_ISSUES.md) — known limitations and platform notes.
- [CONTRIBUTING.md](CONTRIBUTING.md) — local checks, style, and commit conventions.
- [docs/README.md](docs/README.md) — full documentation index, including data model, memory, gallery, and ADRs.

<p align="center"><a href="https://angel.aetherisnode.cloud/en/commands/"><img src="docs/screenshots/website-commands.png" alt="Command catalogue on the Angel website" width="880"></a></p>

## Testing

```bash
python tools/selftest.py
python tools/security_probe.py
python tools/website-data-generator/generate.py --check
pytest -q
```

The offline startup gate runs `49/49 checks passed` and guards imports, schema, FTS triggers, memory isolation, command census, and filters.

## License

MIT — see [LICENSE](LICENSE). Maintained by [Certainty7](https://github.com/Certainty7).
