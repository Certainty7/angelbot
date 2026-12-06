<div align="center">

# Angel

**An Arabic-first Discord bot for community servers.**

[**Website**](https://angel.aetherisnode.cloud/en/) · [العربية](README.ar.md)

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/) [![discord.py](https://img.shields.io/badge/discord.py-2.7.1-5865F2?logo=discord&logoColor=white)](https://discordpy.readthedocs.io/) [![SQLite](https://img.shields.io/badge/SQLite-FTS5-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org/fts5.html) [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE) [![Release](https://img.shields.io/badge/release-v1.1.0-E9A9B6)](https://github.com/Certainty7/angelbot/releases/tag/v1.1.0) [![CI](https://github.com/Certainty7/angelbot/actions/workflows/checks.yml/badge.svg?branch=master)](https://github.com/Certainty7/angelbot/actions/workflows/checks.yml)

[Overview](#overview) · [Features](#features) · [Comparison](#comparison) · [Architecture](#architecture) · [Quick start](#quick-start) · [Configuration](#configuration) · [Commands](#commands) · [Deployment](#deployment) · [Testing](#testing) · [Security](#security) · [Contributing](#contributing)

</div>

---

## Overview

Angel is an Arabic-first Discord bot for community servers, designed to stay lightweight on a single host: one Python process, one SQLite database with FTS5 full-text search, explicit member memory instead of hidden user profiling, and a typed confirmation gate in front of irreversible moderation actions.

For AI replies, Angel uses a free-tier Gemini model chain (`gemini-3-flash-preview`, `gemini-3.1-flash-lite`, `gemini-3.5-flash-lite`, then `gemini-4-hydrogen`) with a daily USD spend ceiling and a per-day `429` cooldown until midnight Pacific. There is no external cache, queue broker, or database server.

Irreversible moderation actions (message purge, ban, warning erasure) never execute on a single click or model suggestion. They queue for 60 seconds until the member who triggered them types `تأكيد` in the same channel, and permissions plus target hierarchy are re-checked before execution. Reversible single-target actions such as timeout or kick run immediately after permission and hierarchy checks.

<p align="center"><a href="https://angel.aetherisnode.cloud/en/"><img src="docs/screenshots/website-home.png" alt="Angel website home page" width="880"></a></p>

## Features

- **Arabic-first conversation.** Replies default to natural Arabic dialects or MSA per server, backed by configurable persona modes and explicit member notes.
- **Scoped archive recall.** Guild messages the bot can read are indexed in SQLite FTS5. Search results are filtered to channels the caller can read, and direct messages stay out of the guild archive.
- **Explicit memory only.** Angel builds no user dossiers and infers nothing silently from chat. Members pin notes with `/memory pin`, remove entries with `/memory forget`, and erase all personal records with `/data delete`.
- **Guarded moderation.** Kick, ban, timeout, purge, warnings, channel locks, slowmode, role management, and announcements with modlog output and an anti-spam guard. Irreversible actions require in-channel confirmation within 60 seconds.
- **Social media extraction.** Resolves TikTok and X links via public endpoints (with `yt-dlp` fallback), expands Instagram posts and carousels into attachments or embeds, and rewrites Reddit links to clean embeds. Downloads run in bounded subprocesses and clean up temp files after delivery.
- **Community utilities.** XP and rank cards, reputation, giveaways, tickets, polls, AFK tracking, snipe/editsnipe, auto-replies, sticky messages, and autorole.
- **Music.** `/play`, `/skip`, `/queue`, and `/playlist` over Discord voice with DAVE encryption awareness, SoundCloud search first, and optional YouTube support.
- **Optional autonomy.** Rate-limited self-started messages respecting quiet hours, hourly/daily caps, minimum active speaker counts, and per-channel cooldowns.
- **Operational tooling.** Hardened systemd units, read-only Docker Compose healthchecks, unified `Makefile` checks, an offline startup gate, a metrics snapshot utility, and an integrity-checked SQLite backup script.

## Comparison

How AngelBot differs from general modular frameworks and hosted multi-purpose bots:

| Capability | AngelBot | Red-DiscordBot | Hosted bots (ProBot / YAGPDB) |
|---|---|---|---|
| **Runtime & storage** | Single Python process, WAL SQLite + FTS5 | Self-hosted modular cogs (JSON / drivers) | Managed multi-tenant cloud SaaS |
| **Arabic NL & recall** | Built-in Arabic/dialect routing + channel-scoped search | Community third-party cogs | Prefix/slash/dashboard driven |
| **Moderation gate** | 60s in-channel confirmation, frozen target IDs, permission re-check | Per-cog prompts or immediate run | Instant or UI modal confirm |
| **Member memory & privacy** | Explicit `/memory` pins only, SQL-enforced `/data delete` | Local storage, per-cog settings | Hosted on vendor infrastructure |
| **Infrastructure footprint** | Zero Redis/queue broker; `systemd` + read-only Docker Compose | Self-hosted Python runtime | Managed externally |

## Architecture

```mermaid
flowchart LR
  subgraph inbound["Inbound"]
    bot["bot.py<br/>gateway events"]
    cogs["cogs/<br/>slash commands"]
  end
  subgraph decision["Decision"]
    router["angel/router/<br/>natural-language router"]
    client["angel/client.py<br/>conversation"]
    brain["angel/brain.py<br/>model chain"]
    authz["angel/authz.py<br/>permission + hierarchy"]
  end
  subgraph state["State"]
    queue["angel/work_queue.py<br/>bounded writes"]
    db[("angel/db/<br/>SQLite WAL + FTS5")]
    media["angel/media_pipeline/<br/>social link resolvers"]
  end
  subgraph outbound["Outbound"]
    confirm["angel/confirmations.py<br/>confirmation gate"]
    filter["angel/output_filter.py<br/>outgoing filter"]
    net["angel/net.py<br/>SSRF-safe HTTP"]
  end
  bot --> router
  bot --> client
  bot --> queue --> db
  bot --> media --> net
  cogs --> authz
  router --> authz
  router --> confirm --> authz
  client --> db
  client --> brain --> net
  client --> filter
```

Gateway events enter through `bot.py`, pass to `angel/client.py`, and route through the `angel/router/` package behind `angel/nl_router.py`. Natural-language requests and slash commands share the same permission, hierarchy, and confirmation primitives in `angel/authz.py` and `angel/confirmations.py`.

### Message pipeline

```mermaid
flowchart TD
  msg(["Discord message"]) --> silent{"Channel silenced<br/>by the owner?"}
  silent -- yes --> stop(["No reply"])
  silent -- no --> archive[("Archive write<br/>work_queue → angel/db/<br/>skipped after /data delete")]
  archive --> trig{"Custom phrase<br/>trigger?"}
  trig -- yes --> act["Run bound action<br/>angel/router/triggers.py"]
  trig -- no --> links{"Social link?"}
  links -- yes --> media["Resolve and attach media<br/>angel/media_pipeline/"]
  links -- no --> addressed{"Addressed to Angel?"}
  addressed -- no --> stop
  addressed -- yes --> nl{"Natural-language command?<br/>angel/router/commands.py"}
  nl -- "reversible, e.g. timeout" --> run["Execute after permission<br/>and hierarchy check"]
  nl -- "irreversible, e.g. ban, purge" --> gate{"Same member confirms<br/>in channel within 60 s?"}
  gate -- yes --> run
  gate -- no --> drop(["Expired, nothing runs"])
  nl -- no --> chat["Recall archive + pinned notes<br/>model chain angel/brain.py"]
  chat --> out["Outgoing filter<br/>angel/output_filter.py"] --> reply(["Reply"])
```

All durable state lives in one WAL-mode SQLite file managed through the modular `angel/db/` package (`schema`, `archive`, `memory`, `community`) behind `angel/database.py`, while social-link resolvers live in `angel/media_pipeline/` behind `angel/media.py`. Domain terms are standardized in [`GLOSSARY.md`](GLOSSARY.md), architectural records live under [`docs/adr/`](docs/adr/), and schemas/retention rules are listed in [`docs/DATA_MODEL.md`](docs/DATA_MODEL.md).

### Repository layout

| Path | Contents |
|---|---|
| `bot.py` | Entry point, event bindings, and database CLI utilities (`--checkpoint-db`, `--verify-db`, `--cleanup`). |
| `angel/` | Core runtime: `router/`, `db/`, `media_pipeline/`, Gemini client, voice engine, SSRF-safe HTTP, confirmations. |
| `cogs/` | Discord slash commands and context menus grouped by domain. |
| `tests/` | `pytest` unit/regression suite and `tests/website/` Playwright tests. |
| `tools/` | Offline startup gate (`selftest.py`), security/recall probes, and website catalogue generator. |
| `deploy/` | Hardened systemd units and backup/persona timers. |
| `docs/` | Command reference, data model, ADRs (`docs/adr/`), design decisions, and operations guides. |
| `GLOSSARY.md` | Shared domain vocabulary across code, database, and documentation. |
| `Makefile` | Unified automation targets (`make check`, `lint`, `test`, `gate`, `probes`, `website-data`). |
| `website/` | Static Astro website published on Cloudflare Pages. |

## Quick start

### Requirements

- Python 3.12
- `git` and `ffmpeg`
- A Discord application with the Message Content intent enabled
- A Gemini API key
- Optional: the Server Members intent for `/autorole` and join logs; Deno 2.9+ and `yt-dlp-ejs` for YouTube; a `cookies.txt` file if YouTube asks for one

### Install

```bash
git clone https://github.com/Certainty7/angelbot.git
cd angelbot
python3.12 -m venv venv
source venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Keep the exact pins in `requirements.txt`. `discord.py[voice]` asks for `PyNaCl<1.6`, whereas DAVE voice encryption requires `PyNaCl==1.6.2`.

### Configure

```bash
cp .env.example .env
$EDITOR .env
```

Set at least `DISCORD_TOKEN`, `ANGEL_OWNER_ID`, and `GEMINI_API_KEY`. The bot refuses to boot if `ANGEL_OWNER_ID` is missing or non-numeric so owner gates can never fail silently.

### Verify

```bash
python tools/selftest.py
```

The offline self-test verifies imports, schema initialization, FTS5 triggers, memory/archive isolation, command counts, and outgoing filters without touching Discord or Gemini, and finishes with `50/50 checks passed`.

### Run

```bash
python bot.py
```

First startup creates `chat_history.db` and runs schema initialization. For 24/7 Linux hosting, use [`deploy/angelbot.service`](deploy/angelbot.service).

### Invite

In the Discord Developer Portal under **OAuth2 -> URL Generator**:

- Scopes: `bot`, `applications.commands`
- Permissions: Manage Roles, Manage Channels, Kick Members, Ban Members, Moderate Members, Manage Messages, Read Message History, Send Messages, Embed Links, Attach Files, Add Reactions, Connect, Speak

In **Bot -> Privileged Gateway Intents**, enable **Message Content**. Enable **Server Members** only when using autorole or join logging, and set `ENABLE_MEMBERS_INTENT=1`.

### First checks

- `/ping` responds with latency.
- `/help` shows the command index.
- `/angel` opens the control center.
- `/set_modlog` configures the moderation log channel.
- `/diagnostics` confirms provider and database health.

## Configuration

Runtime configuration lives in `.env`. See [`.env.example`](.env.example) for the complete list of options.

| Variable | Required | Description |
|---|---|---|
| `DISCORD_TOKEN` | yes | Bot token from the Discord Developer Portal. |
| `ANGEL_OWNER_ID` | yes | Numeric Discord user ID of the bot owner. |
| `GEMINI_API_KEY` | yes | Google AI Studio key. |
| `GEMINI_API_KEY_2` | no | Optional secondary Gemini key tried first before falling back to `GEMINI_API_KEY`. |
| `GEMINI_MODEL` | no | Override primary model ID. Blank uses the default free-tier fallback chain. |
| `ANGEL_TIMEZONE` | no | IANA timezone for quiet hours, greetings, and daily budget reset (default `UTC`). |
| `MISTRESS_USER_ID` | no | Legacy alias for `ANGEL_OWNER_ID` when `ANGEL_OWNER_ID` is unset. |
| `ENABLE_MEMBERS_INTENT` | no | Set to `1` after enabling Server Members in the portal. |
| `ANGEL_DB_PATH` | no | SQLite file path (default `chat_history.db` in the project root). |
| `FFMPEG_PATH` | no | Explicit path to the `ffmpeg` binary. |
| `YOUTUBE_COOKIES_FILE` | no | Path to `cookies.txt` for `yt-dlp`. |
| `MUSIC_ENABLED` | no | Set to `0` to disable the music cog. |
| `MUSIC_YOUTUBE` | no | Set to `0` to restrict music search to SoundCloud only. |
| `ANGEL_DAILY_COST_LIMIT_USD` | no | Daily AI spend ceiling in USD. |

## Commands

Angel registers 71 commands total: 68 slash commands and 3 message context menus (67 registered eagerly at startup, plus 4 music commands loaded when `MUSIC_ENABLED` is active). See [docs/COMMANDS.md](docs/COMMANDS.md) for full parameters and permission gates, or search them on the [website catalogue](https://angel.aetherisnode.cloud/en/commands/).

<p align="center"><a href="https://angel.aetherisnode.cloud/en/commands/"><img src="docs/screenshots/website-commands.png" alt="Command catalogue on the Angel website" width="880"></a></p>

| Group | Count | Examples |
|---|---|---|
| Moderation | 17 | `/ban`, `/timeout`, `/purge`, `/warn` |
| Community | 11 | `/snipe`, `/poll`, `/giveaway`, `/ticket_panel` |
| Memory | 7 | `/memory`, `/rules`, `/budget`, `/mood` |
| Chat | 4 | `/chat`, `/translate`, `/imagine`, `/summarize_channel` |
| Media | 2 | `/fix`, `/cleanup` |
| Fun and XP | 4 | `/gif`, `/lore`, `/rank`, `/leaderboard` |
| Control | 3 | `/silence`, `/autonomy`, `/help` |
| Owner | 6 | `/sovereign`, `/harem`, `/dm_send`, `/whisper`, `/dm_logs`, `/custom_action` |
| Flagship | 6 | `/angel`, `/knowledge`, `/pulse`, `/guard`, `/diagnostics`, `/rep` |
| Productivity | 2 | `/sticky`, `/autorole` |
| Setup | 2 | `/setup`, `/catchup` |
| Context menus | 3 | تلخيص الرسالة، ترجمة وتحليل، اقتراح رد ومهام |
| Music (lazy) | 4 | `/play`, `/skip`, `/queue`, `/playlist` |

## Deployment

### systemd

The unit runs `bot.py --checkpoint-db` and `tools/selftest.py` via `ExecStartPre`, aborting startup cleanly if the gate fails.

```bash
sudo cp deploy/angelbot.service /etc/systemd/system/angelbot.service
# adjust User, Group, WorkingDirectory, and EnvironmentFile if needed
sudo systemctl daemon-reload
sudo systemctl enable --now angelbot.service
journalctl -u angelbot -n 30 --no-pager
```

`ProtectSystem=strict` keeps the repository read-only while pointing `ANGEL_DB_PATH=/opt/angelbot/data/angel.db` at the writable data directory. Restarts are bounded (`StartLimitBurst=5`).

### Docker

```bash
cp .env.example .env      # set DISCORD_TOKEN, ANGEL_OWNER_ID, GEMINI_API_KEY
docker compose up -d --build
docker compose logs -f angelbot
```

The container runs as non-root user `angel` with a read-only root filesystem and persists SQLite inside `/app/data`.

### Windows

```powershell
powershell -ExecutionPolicy Bypass -File scripts/run_windows.ps1
```

Creates `.venv`, installs pinned dependencies, initializes `.env` from `.env.example` on first run, checkpoints SQLite, and starts the bot. Install FFmpeg with `winget install Gyan.FFmpeg`.

The deploy gate runs 50 offline checks before the service starts. Real output, trimmed:

```text
$ python tools/selftest.py
[PASS] imports          19 modules
[PASS] commands         67 commands
[PASS] memory           upsert/recall/prune ok
[PASS] romance-gate     romantic actions refused offline
[PASS] archive-scope    ticket/other-guild rows never reach a member's recall
[PASS] forget-memory    clear + forget remove profile facts and member file
[PASS] exec-confirm     BAN queued for تأكيد; confirmed path executes
…
50/50 checks passed
```

### Timers and backups

Maintenance timers ship in [`deploy/`](deploy): `angelbot-backup.timer` (nightly verified SQLite snapshot with 14-day local retention) and `angelbot-persona.timer` (weekly persona-culture refresh). Provision the backup directory before enabling the timers:

```bash
sudo cp deploy/angelbot-backup.{service,timer} deploy/angelbot-persona.{service,timer} /etc/systemd/system/
sudo install -d -o angel -g angel -m 700 /opt/angelbot/backups
sudo systemctl daemon-reload
sudo systemctl enable --now angelbot-backup.timer angelbot-persona.timer
```

Run a manual backup or view metrics:

```bash
ANGEL_DB_PATH=/opt/angelbot/data/angel.db ANGEL_BACKUP_DIR=/opt/angelbot/backups \
  scripts/backup_db.sh
python tools/metrics.py
```

To restore, stop the service, copy the latest `angel_*.db` over the database path, start the service, and confirm `python bot.py --verify-db` exits 0.

### Update

```bash
git pull --ff-only
python tools/selftest.py
sudo systemctl restart angelbot
journalctl -u angelbot -n 30 --no-pager
```

## Testing

| Tool | Purpose |
|---|---|
| `tools/selftest.py` | Offline startup gate covering imports, schema, FTS triggers, memory, archive scope, command census, and filters. |
| `pytest -q` | Full unit and regression suite covering security, caches, media, database, deployment, and documentation sync. |
| `tools/security_probe.py` | Verifies authorization and confirmation boundaries against prompt-injection attempts. |
| `tools/recall_probe.py` | Runs representative Arabic recall queries on a temporary database. |
| `tools/gate_checks.py` | Static AST and runtime checks imported by the startup gate. |
| `npx playwright test` (in `website/`) | End-to-end browser tests across pages, commands, layout, themes, and privacy. |

The recall probe stores ten synthetic facts in a temporary SQLite copy and asks for each one with a paraphrased Arabic question. Real output, trimmed:

```text
$ python tools/recall_probe.py
[HIT ] city    'مدينة الشمال'                 q='وين ساكن الحين؟'          n=8
[HIT ] job     'مهندس أنظمة'                  q='وش شغلك بالضبط؟'          n=8
[HIT ] pet     'قطة اسمها رملة'               q='عندك حيوان في البيت؟'     n=8
…
recall: 10/10 = 100%
```

## Quality gates

`tools/selftest.py` runs on every service start, or locally via `make check`. All checks below also run on every push and pull request in `.github/workflows/checks.yml`:

| Gate | Command | What it guards |
|---|---|---|
| Offline self-test | `python tools/selftest.py` | Imports, schema, FTS triggers, command census, core gates |
| Test suite | `python -m pytest -q` | Behavioural regressions across bot, media, database, and ops |
| Secret scan | `python scripts/scan_secrets.py` | Secret patterns across the working tree and git history |
| Release consistency | `pytest tests/test_release_consistency.py` | Version agreement across code, changelog, READMEs, and site data |
| Docs assets | `pytest tests/test_docs_assets.py` | Diagrams name only existing modules; every screenshot exists and is used |

## Security

- Owner checks validate immutable Discord user IDs, never display names.
- `PURGE`, `BAN`, and `CLEAR_WARNINGS` queue across slash commands, natural language, triggers, and model output until the requester confirms with `تأكيد` in the same channel within 60 seconds; permissions and target hierarchy are re-checked at execution. Reversible single-target actions (`KICK`, `TIMEOUT`, `LOCK`, role updates, `WARN`, `UNBAN`) execute directly after permission and hierarchy checks.
- Archive search is restricted to channels the caller can read; direct messages are excluded from the guild archive.
- Outbound HTTP uses `SafeAsyncResolver` to block private, loopback, link-local, and metadata IP ranges across redirects and media streams.
- Untrusted chat transcripts and media metadata are sanitized and delimited before entering prompts; image fallbacks pass magic-byte validation.
- Direct messages sent to the bot are logged in `dm_logs` for 30 days and forwarded to the owner; inform server members before they message the bot directly.
- Outgoing messages pass through `angel/output_filter.py` to strip mass mentions, secret-shaped strings, leftover control tags, and unconfirmed moderation claims.
- Runtime subprocesses use `argv` lists only (never `shell=True`).
- Report vulnerabilities privately via GitHub Security Advisories or as described in [SECURITY.md](SECURITY.md).

## Known limitations

See [`KNOWN_ISSUES.md`](KNOWN_ISSUES.md) for details:

- Live Discord voice encryption (DAVE) needs a human listener in a real voice channel to verify audio playback end to end.
- YouTube extraction requires Deno 2.9+ and may require `cookies.txt`; SoundCloud works without either.
- Nightly SQLite backups stay on the host under `ANGEL_BACKUP_DIR` (`14`-day rotation).
- Pinned memory is scoped per user across servers, whereas the message archive is scoped per guild.
- The Gemini chain relies on Google AI Studio free-tier quotas (daily `429` cools that model until midnight Pacific).

## Documentation

- [docs/README.md](docs/README.md): complete documentation index.
- [GLOSSARY.md](GLOSSARY.md): ubiquitous domain vocabulary used across modules and docs.
- [ARCHITECTURE.md](ARCHITECTURE.md): Python package layout, command registration, and offline gates.
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): system components, static site pipeline, and trust boundaries.
- [docs/COMMANDS.md](docs/COMMANDS.md): command parameters and permission gates.
- [docs/DATA_MODEL.md](docs/DATA_MODEL.md): SQLite schema, retention, and `/data delete` coverage.
- [docs/MEMORY.md](docs/MEMORY.md): stored member data and erasure rules.
- [docs/DECISIONS.md](docs/DECISIONS.md) & [docs/adr/](docs/adr/): architectural decision records and tradeoffs.
- [docs/GALLERY.md](docs/GALLERY.md): social-media extraction behavior per platform.

## Status

AngelBot **v1.1.0** runs on Python 3.12 with an Astro static documentation site. Bug reports and pull requests are welcome.

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md) and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) before opening a pull request. `CONTRIBUTING.md` lists the required local checks and commit format.

## License

MIT — see [LICENSE](LICENSE).

## Maintainer

Maintained by [Certainty7](https://github.com/Certainty7).

## Acknowledgements

Built with [discord.py](https://github.com/Rapptz/discord.py), [SQLite FTS5](https://www.sqlite.org/fts5.html), [yt-dlp](https://github.com/yt-dlp/yt-dlp), [FFmpeg](https://ffmpeg.org/), and the [Gemini API](https://ai.google.dev/).
