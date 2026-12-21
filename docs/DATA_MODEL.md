# Data model

Every table lives in one SQLite file (`ANGEL_DB_PATH`, default `<repo>/chat_history.db`) in WAL
mode. `angel/db/` owns the schema; `angel/db/schema.py` applies non-destructive migrations,
retention, and incremental auto-vacuum. `tests/test_docs_sync.py` fails when a table appears in
the fresh schema but not in this document.

## Core v2 tables

Fresh databases create only these lean active tables. Dead Phase-2/3 feature tables are not
created.

| Table | Key | Holds | Deleted by `/data delete` |
|---|---|---|---|
| `server_messages` | `id` | durable channel archive (365-day retention) | yes |
| `messages` | `id` | rolling prompt window per `(channel_id, user_id)` (60 lines) | yes |
| `user_memory` | `id` | unified member memory: summaries, preferences, profile facts, legacy dossiers, member index, and staff admin notes | personal kinds yes; admin notes no |
| `warnings` | `id` | moderation evidence (member + moderator ids) | no (server-owned) |
| `guild_settings` | `guild_id` | modlog, welcome, autorole, guard mode, dialect, legacy daily AI cap (unused, retained) | no |
| `guild_daily_usage` | `(guild_id, day_utc)` | legacy per-guild AI counter (no longer blocks requests) | no |
| `silent_channels` | `(guild_id, channel_id)` | channels where Angel observes without replying | no |
| `saved_playlists` | `id` | named playlist tracks per guild | no |
| `server_knowledge` | `id` | staff-authored notes about the server | no |
| `rules` | `id` | indexed rule text per guild | no |
| `llm_usage` | `day` | per-day calls, tokens, USD and blocked-call counter | no |
| `state` | `key` | small key/value bot state, migration markers, retention date, and member opt-out markers | opt-out markers survive |

`user_memory` rows use `kind` (`summary`, `preference`, `profile`, `dossier`, `index`, `admin`) with
scope columns `guild_id`, `channel_id`, `user_id`, and `key`. Per-member rows are erased by
`/data delete`; the member's opt-out marker is kept in `state` so nothing is re-learned.

## Full-text indexes

| Index | Content | Sync |
|---|---|---|
| `server_messages_fts` | `server_messages.content` and `display_name`, `unicode61 remove_diacritics 2` | `server_messages_ai/ad/au` triggers |
| `rules_fts` | `rules.rule_key` and `content` | `rules_ai/ad/au` triggers |

The `*_config`, `*_data`, `*_docsize` and `*_idx` tables are FTS5 shadow tables. Do not query or
migrate them directly. The obsolete `user_memory_fts` table and its triggers are dropped by
migration; member memory reads use `user_memory` directly.

## Legacy v1.1.3 migration

`initialize()` never drops legacy tables. On the first run against a v1.1.3 database, rows from
legacy memory tables (`user_summaries`, `user_preferences`, `user_profile`, `user_dossier`,
`user_index`, `admin_memory`) are copied idempotently into `user_memory`; legacy dead feature
tables (`harem_members`, `user_xp`, `afk_users`, `giveaways`, `sticky_messages`,
`auto_triggers`, `custom_action_triggers`, `gif_pool`, `ambient_log`, `persona_culture`,
`dm_logs`, `bot_flags`) are left untouched. Equality keys make repeated runs a no-op, and the
completed pass is recorded in `state` as `db_v2_migrated = 1`. Legacy `saved_playlists` tables
without a surrogate id are copied into the v2 table and the old copy is retained as
`saved_playlists_legacy` rather than dropped.

Post-bake-in cleanup is explicit opt-in only: call `angel.db.cleanup_legacy_tables(db_path)` to
drop those legacy tables after the rollback window has passed.

## Retention

Once per UTC day (on startup and during the periodic `cleanup_and_vacuum` pass),
`_apply_retention()` removes:

- `server_messages` older than 365 days;
- `messages` beyond the 60 newest per `(channel_id, user_id)` (the shared
  `MESSAGES_RETAINED_PER_USER` constant, also used by the periodic `cleanup_and_vacuum` pass
  so the two paths can never disagree);
- `llm_usage` and legacy `guild_daily_usage` rows older than 90 UTC days.

`cleanup_and_vacuum(deep=True)` checkpoints WAL and runs incremental auto-vacuum on the
incremental-vacuum-enabled database.
