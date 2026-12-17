<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="website/src/assets/brand/mark.svg" />
  <source media="(prefers-color-scheme: light)" srcset="website/src/assets/brand/mark-light.svg" />
  <img src="website/src/assets/brand/mark-light.svg" alt="Angel mark" width="56" height="56" />
</picture>

# Angel

Arabic-first, self-hosted Discord bot with typed confirmation before irreversible actions.

[Website](https://angel.aetherisnode.cloud/) · [العربية](README.ar.md) · [Docs](docs/README.md)

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/) [![discord.py](https://img.shields.io/badge/discord.py-2.7.1-5865F2?logo=discord&logoColor=white)](https://discordpy.readthedocs.io/) [![MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE) [![CI](https://github.com/Certainty7/angelbot/actions/workflows/checks.yml/badge.svg?branch=master)](https://github.com/Certainty7/angelbot/actions/workflows/checks.yml)

</div>

<p align="center"><a href="https://angel.aetherisnode.cloud/"><img src="docs/screenshots/website-home.png" alt="Angel website home page" width="840"></a></p>

## Features

- **Arabic-first chat** — natural Arabic replies with per-server dialect and persona settings.
- **SQLite FTS5 archive** — full-text recall over guild messages, scoped to channels the caller can read.
- **Explicit `/memory`** — members pin and forget notes themselves; no hidden profiling.
- **Guarded moderation** — kick, ban, timeout, purge, warnings, locks, roles, modlog; 60-second typed confirmation for irreversible actions.
- **Media links** — TikTok, X, Instagram, and Reddit extraction with safe downloads and temp-file cleanup.
- **Community tools** — XP, ranks, reputation, giveaways, tickets, polls, AFK, auto-replies, sticky messages, autorole, and optional music (`/play`, `/skip`, `/queue`, `/playlist`).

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
python tools/selftest.py && python bot.py
```

| Variable | Required | Description |
|---|---|---|
| `DISCORD_TOKEN` | yes | Bot token from the Discord Developer Portal. |
| `ANGEL_OWNER_ID` | yes | Numeric Discord user ID of the owner; startup fails without it. |
| `GEMINI_API_KEY` | yes | Google AI Studio API key. |

All options: [`.env.example`](.env.example). Linux systemd units and production notes: [`deploy/`](deploy/).

## Commands & Docs

<p align="center"><a href="https://angel.aetherisnode.cloud/commands/"><img src="docs/screenshots/website-commands.png" alt="Command catalogue on the Angel website" width="840"></a></p>

- [docs/COMMANDS.md](docs/COMMANDS.md) — slash-command reference, parameters, and permission gates.
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — components, request path, and trust boundaries.
- [SECURITY.md](SECURITY.md) — security policy and data-handling model.
- [website/README.md](website/README.md) — static Astro site structure and build commands.
- [docs/README.md](docs/README.md) — full documentation index.

## Tests

```bash
python tools/selftest.py
python tools/website-data-generator/generate.py --check
pytest -q
```

## License

MIT — [LICENSE](LICENSE).
