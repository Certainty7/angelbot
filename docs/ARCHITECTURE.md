# Architecture

Overview of the Discord bot, SQLite database, optional backup job, and CI. For Python module
layout and offline gates, see [../ARCHITECTURE.md](../ARCHITECTURE.md).

## 1. Components

| Component | Where it runs | What it is |
|---|---|---|
| Discord bot `Angel` | deployment host, `angelbot.service` | Python 3 process (`bot.py` + `angel/` + `cogs/`), discord.py, SQLite |
| Bot database | same host, `ANGEL_DB_PATH` | one SQLite file: archive, FTS5 indexes, memory, playlists, usage and state |
| Backup job | same host, `angelbot-backup.timer` (optional) | nightly verified SQLite snapshot with 14-day rotation |
| CI | GitHub Actions | `checks` (secret scan, compile, lint, pytest) and scheduled `dependency-audit` |

The bot is the only long-running process; periodic retention and vacuum run inside it. The backup
timer is the only optional systemd timer. There is no inbound HTTP server, application backend, or
static-host build in this repository. The public website at <https://angel.aetherisnode.cloud/> is
an external showcase that links here; it has no path back into the bot or its database.

## 2. Request path

```
Discord gateway ⇄ angelbot.service (deployment host) → ANGEL_DB_PATH
                                     ├→ model provider over HTTPS (outbound only)
                                     └→ media / GIF providers over HTTPS (outbound only)
```

The deployment host serves no web traffic and exposes no database to the internet.

## 3. Source of truth

| Artefact | Canonical location | Published copy |
|---|---|---|
| Bot code | `Certainty7/angelbot` `master` | `<deploy-dir>` on the deployment host, same commit |
| Runtime units | `deploy/angelbot.service`, `deploy/angelbot-backup.{service,timer}` | copied to `/etc/systemd/system/` by the operator |
| Documentation | `README.md`, `README.ar.md`, `docs/` | this repository |
| Drift gates | `tests/` (`pytest -q`) | CI `checks` job on every push and pull request |

## 4. Data model (bot)

Fresh databases create **12 core SQLite tables plus 2 FTS5 indexes**. Full columns, migration
notes, and retention rules live in [DATA_MODEL.md](DATA_MODEL.md).

| Table | Purpose | Retention |
|---|---|---|
| `server_messages` + `server_messages_fts` | messages the bot can see, searchable | 365 days, pruned daily |
| `messages` | last 60 turns per member per channel | rolling, erased by `/memory clear` or `/data` |
| `user_memory` | unified member memory: summaries, preferences, profile facts, dossiers, member index, admin notes | personal kinds erased by `/data` |
| `warnings` | moderation evidence | until cleared |
| `guild_settings`, `guild_daily_usage` | per-guild configuration and legacy usage counter | retained |
| `silent_channels` | channels where Angel observes without replying | until changed |
| `saved_playlists` | named playlist tracks per guild | until removed |
| `server_knowledge`, `rules` + `rules_fts` | staff notes and indexed server rules | until removed |
| `llm_usage` | per-day calls, tokens, USD and blocked-call counts | 90 days |
| `state` | small key/value bot state, migration markers, opt-out markers | opt-out markers survive `/data` |

Encryption at rest: **none**. The database is a plain SQLite file, mode `600`, on a single host.
This is a documented limitation, not a control.

## 5. Trust boundaries

1. Discord → bot: untrusted user content, including prompt-injection attempts; mitigated by
   deterministic NL routing (`angel/nl_router.py`), permission checks in `angel/authz.py` and
   `angel/config.py`, the confirmation gate in `angel/slash_confirm.py`, and outgoing filtering in
   `angel/output_filter.py`.
2. Bot → model and media providers: message snippets and URLs leave the host over TLS; providers
   are external data processors outside the owner's control. `angel/net.py` enforces SSRF-safe
   resolution and hop-by-hop redirect checks.
3. CI → repository: workflows use `permissions: contents: read`, pinned action SHAs, and no deploy
   token; untrusted pull-request code runs only in isolated GitHub-hosted runners.
4. Operator access: restricted to the deployment owner and host credentials held outside git.

## 6. Known limitations

- The bot keeps the privileged `members` intent for member-name matching and voice channel
  matching; that caps the application at 100 guilds without Discord verification.
- SQLite is a single-host datastore with no off-host replication; backups remain local unless the
  operator copies them elsewhere.
- The outgoing filter is heuristic and does not replace Discord permission boundaries.
