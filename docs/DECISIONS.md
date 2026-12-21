# Decisions

Architectural choices behind AngelBot and the tradeoffs accepted for a single-host deployment.
Individual Architecture Decision Records live in [`docs/adr/`](adr/):

- [ADR 0001](adr/0001-single-sqlite-wal-database.md) — Single SQLite WAL database behind domain mixins.
- [ADR 0002](adr/0002-typed-confirmation-gate.md) — In-channel confirmation gate for irreversible actions.
- [ADR 0003](adr/0003-explicit-memory-no-profiling.md) — Explicit member memory without passive profiling.
- [ADR 0005](adr/0005-public-api-music-stack.md) — Lazy public-API music stack with DAVE E2EE gate.
- [ADR 0006](adr/0006-hostname-checks-not-substrings.md) — URL decisions use parsed hostnames, never substrings.
- [ADR 0007](adr/0007-audio-host-allowlist.md) — Direct audio URLs are limited to trusted media hosts.
- [ADR 0008](adr/0008-public-bot-repo-boundaries.md) — Public bot repo boundaries, clean v2.1.0 baseline, and evergreen docs.

## Modular SQLite package behind a single package entry point

All durable state stays in one WAL-mode SQLite file (`chat_history.db`) with FTS5 full-text
search. The data layer is organized into focused mixins under `angel/db/` (`helpers`, `schema`,
`archive`, `memory`, `guild`, `playlists`) and re-exported through `angel.db`.

## Public-API music stack

The music module (`cogs/music.py`, `angel/audio_source.py`, `angel/voice_engine.py`) is built
around four focused commands (`/play`, `/skip`, `/queue`, `/playlist`) over `yt-dlp` and `discord.py`
voice with explicit DAVE E2EE readiness checks and a `MUSIC_ENABLED=0` kill switch. Queue state is
held in pure dataclasses (`GuildQueue`) rather than monkey-patching `discord.py` voice internals,
making queue behavior testable offline and resilient to library updates.

## Confirmation boundary for moderation

Destructive actions (`/purge`, `/ban`, `/clear_warnings`, and destructive natural-language,
custom trigger, or slash-invoked actions) queue behind a 60-second in-channel gate tied to guild,
author, and channel. The requester confirms with an author-only Discord **تأكيد** button or by
typing `تأكيد` in the same channel; caller permissions, role hierarchy, and frozen target IDs are
re-checked at execution time. Reversible single-target moderation (`/timeout`, `/untimeout`,
`/kick`, `/lock`, `/unlock`, `/slowmode`, `/add_role`, `/remove_role`, `/warn`, `/unban`) executes
immediately after permission and hierarchy checks; immediate timeout and channel actions also show
an author-only 60-second **تراجع** undo button that re-validates permissions before reverting.

## Explicit member memory only

Angel never mines chat logs to assemble user profiles or trait summaries. Durable personal notes
are strictly opt-in via `/memory pin`, removable via `/memory forget`, and erasable with
fail-closed SQL opt-out via `/data delete`. Conversation summaries, pinned facts, legacy profile
rows, member index entries, and staff admin notes share the unified `user_memory` table; profiling
tables from older versions are copied into it during migration and left without active prompt
readers.

## Reddit links via embed rewrites

Angel rewrites Reddit links to `rxddit.com` rather than scraping Reddit JSON directly. Reddit
endpoints reject unauthenticated datacenter requests, whereas embed links let Discord render
galleries without OAuth credentials or brittle scrapers.

## Pinned CI workflows

GitHub Actions workflows declare minimal `permissions: contents: read` and pin third-party actions
to immutable 40-character commit SHAs rather than floating major tags.

## Public repo boundaries and evergreen documentation

The public repository contains only the pure-Python MIT bot, its tests, operational units, and
documentation; the static showcase site is maintained separately. The public changelog starts at
the `v2.1.0` baseline because earlier tags do not exist in the fresh repository and referenced
removed features. README release badges point at GitHub's live latest-release endpoint, while
per-version notes live in `CHANGELOG.md` and `CHANGELOG.ar.md`.
