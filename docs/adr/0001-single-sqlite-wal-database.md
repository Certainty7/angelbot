# 0001: Single SQLite WAL Database Behind Domain Mixins

AngelBot persists all durable state (message archive, explicit **Pinned Memory**, **Channel-Scoped Rolling Memory**, moderation warnings, guild configuration, and XP) in one local SQLite database configured with `WAL` journal mode and `FTS5` full-text indexes, organized behind focused domain mixins (`angel/db/`) re-exported through a single database facade.

- **Considered Options:** PostgreSQL or SQLite + Redis; ORM with external migration runner. Rejected for a single-host Discord bot because separate network services complicate backup/restore consistency, increase memory footprint inside a 1 GiB container, and add operational failure modes.
- **Consequences:** All state fits in one atomic filesystem snapshot with zero external database daemons, bounded by single-writer asyncio locking (`self._lock`) and an explicit migration version integer (`PRAGMA user_version`).
