# Decisions

Architectural choices behind AngelBot and the tradeoffs accepted for a single-host deployment. Individual Architecture Decision Records live in [`docs/adr/`](adr/):

- [ADR 0001](adr/0001-single-sqlite-wal-database.md) — Single SQLite WAL database behind domain mixins.
- [ADR 0002](adr/0002-typed-confirmation-gate.md) — Typed in-channel confirmation gate for irreversible actions.
- [ADR 0003](adr/0003-explicit-memory-no-profiling.md) — Explicit member memory without passive profiling.
- [ADR 0004](adr/0004-static-site-ast-catalog.md) — Static website driven by build-time AST catalog generation.
- [ADR 0005](adr/0005-public-api-music-stack.md) — Lazy public-API music stack with DAVE E2EE gate.
- [ADR 0006](adr/0006-hostname-checks-not-substrings.md) — URL decisions use parsed hostnames, never substrings.

## Modular SQLite package behind a single facade

All durable state stays in one WAL-mode SQLite file (`chat_history.db`) with FTS5 full-text
search. The data layer is organized into focused mixins under `angel/db/` (`helpers`,
`schema`, `archive`, `memory`, `community`) and re-exported through the `angel/database.py` facade.

## Public-API music stack

The music module (`cogs/music.py`, `angel/audio_source.py`, `angel/voice_engine.py`) is built
around four focused commands (`/play`, `/skip`, `/queue`, `/playlist`) over `yt-dlp` and `discord.py`
voice with explicit DAVE E2EE readiness checks and a `MUSIC_ENABLED=0` kill switch. Queue state is
held in pure dataclasses (`GuildQueue`) rather than monkey-patching `discord.py` voice internals,
making queue behavior testable offline and resilient to library updates.

## Confirmation boundary for moderation

Irreversible actions (`/purge`, `/ban`, `/clear_warnings`, and destructive natural-language, custom
trigger, or model-proposed `[EXEC: ...]` actions) queue behind an explicit 60-second in-channel
`تأكيد` prompt that re-checks caller permissions and target identity at execution time. Single-target
reversible moderation (`/timeout`, `/untimeout`, `/kick`, `/lock`, `/unlock`, `/slowmode`,
`/add_role`, `/remove_role`, `/warn`, `/unban`) executes immediately after permission and role
hierarchy checks so routine moderation stays responsive.

## Explicit member memory only

Angel never mines chat logs to assemble user profiles or trait summaries. Durable memory is strictly
opt-in via `/memory pin`, removable via `/memory forget`, and erasable with fail-closed SQL
opt-out via `/data delete`. Legacy profiling tables (`user_profile`, `user_dossier`) are emptied
by database migrations and retain their schema with no active runtime writer or prompt reader.

## Reddit links via embed rewrites

Angel rewrites Reddit links to `rxddit.com` rather than scraping Reddit JSON directly. Reddit
endpoints reject unauthenticated datacenter requests, whereas embed links let Discord render
galleries without OAuth credentials or brittle scrapers.

## Static website with build-time catalogue generation

The bilingual site under `website/` is a static Astro build with zero backend API, database, or
runtime tracking. `tools/website-data-generator/generate.py` parses `bot.py`, `cogs/*.py`,
`CHANGELOG.md`, and `CHANGELOG.ar.md` via Python's AST at build time (`bash website/scripts/build.sh`)
so published command counts, permissions, and version metadata match the code automatically.

## Pinned CI workflows

GitHub Actions workflows declare minimal `permissions: contents: read` and pin third-party actions
to immutable 40-character commit SHAs rather than floating major tags.
