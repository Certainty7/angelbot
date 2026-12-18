"""SQLite connection management, lean v2 schema, migrations, and retention."""

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import json
import os
from typing import Optional, Tuple

import aiosqlite

from ..config import logger

SCHEMA_VERSION = 8
MIGRATION_MARKER = "db_v2_migrated"

LEGACY_MEMORY_TABLES = (
    "user_summaries",
    "user_preferences",
    "user_profile",
    "user_dossier",
    "user_index",
    "admin_memory",
)
LEGACY_DEAD_TABLES = (
    "harem_members",
    "custom_action_triggers",
    "giveaways",
    "sticky_messages",
    "user_xp",
    "afk_users",
    "auto_triggers",
    "gif_pool",
    "ambient_log",
    "persona_culture",
    "dm_logs",
    "bot_flags",
    "user_profile_fts",
    "saved_playlists_legacy",
)


class SchemaMixin:
  """Connection lifecycle, schema migrations, retention, and vacuum."""

  # One shared cap for every retention path: `_apply_retention` and the 30-minute
  # `cleanup_and_vacuum` must never disagree on how many chat lines a member keeps.
  MESSAGES_RETAINED_PER_USER = 60

  def __init__(self, db_path: str):
    self.db_path = str(db_path)
    self._conn: Optional[aiosqlite.Connection] = None
    self._lock = asyncio.Lock()

  async def _ensure_conn(self) -> aiosqlite.Connection:
    # Public state only: `close()` sets this to None, so a closed database is reopened.
    if self._conn is None:
      self._conn = await aiosqlite.connect(self.db_path)
      self._conn.row_factory = aiosqlite.Row
      await self._conn.execute("PRAGMA journal_mode=WAL")
      await self._conn.execute("PRAGMA synchronous=NORMAL")
      await self._conn.execute("PRAGMA temp_store=MEMORY")
      await self._conn.execute("PRAGMA cache_size=-4000")
      await self._conn.execute("PRAGMA busy_timeout=5000")
    return self._conn

  @asynccontextmanager
  async def _connect(self):
    async with self._lock:
      db = await self._ensure_conn()
      db.row_factory = aiosqlite.Row
      try:
        yield db
      except BaseException:
        # Every query shares this one connection, so a write interrupted mid-transaction
        # would be committed by whatever runs next. Roll it back before releasing the lock.
        if db.in_transaction:
          try:
            await db.rollback()
          except Exception as exc:
            logger.warning("database rollback failed: %s: %s", type(exc).__name__, exc)
        raise

  async def close(self):
    async with self._lock:
      conn = self._conn
      if conn is not None:
        try:
          await conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except Exception as exc:
          logger.warning("database checkpoint failed: %s: %s", type(exc).__name__, exc)
        try:
          await conn.close()
        except Exception as exc:
          logger.warning("database close failed: %s: %s", type(exc).__name__, exc)
        self._conn = None

  async def health_check(self) -> Tuple[bool, int]:
    """Live SELECT 1 plus the real table count (the old dashboard hardcoded '19')."""
    async with self._connect() as db:
      async with db.execute(
          "SELECT COUNT(*) FROM sqlite_master WHERE type = 'table'"
      ) as cur:
        row = await cur.fetchone()
      async with db.execute("SELECT 1") as cur:
        await cur.fetchone()
    return True, int(row[0]) if row else 0

  async def initialize(self):
    async with self._connect() as db:
      await db.execute("PRAGMA journal_mode=WAL")
      await db.execute("PRAGMA synchronous=NORMAL")
      await db.execute("PRAGMA temp_store=MEMORY")
      await db.execute("PRAGMA cache_size=-4000")
      await db.execute("PRAGMA busy_timeout=5000")
      # `auto_vacuum` only sticks on a brand-new empty database before the first table
      # exists; an existing database is converted by migration with a one-time VACUUM.
      async with db.execute("SELECT COUNT(*) FROM sqlite_master") as cur:
        master_count = (await cur.fetchone())[0]
      if master_count == 0:
        await db.execute("PRAGMA auto_vacuum = INCREMENTAL")

      # Lean v2 core tables only. Legacy v1.1.3 tables are never created or dropped here.
      await db.execute("""
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    channel_id INTEGER NOT NULL DEFAULT 0,
                    user_id INTEGER NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
      await db.execute("""
                CREATE TABLE IF NOT EXISTS user_memory (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    guild_id INTEGER NOT NULL DEFAULT 0,
                    channel_id INTEGER NOT NULL DEFAULT 0,
                    user_id INTEGER NOT NULL DEFAULT 0,
                    key TEXT NOT NULL DEFAULT '',
                    value TEXT NOT NULL DEFAULT '',
                    topic TEXT NOT NULL DEFAULT '',
                    confidence REAL DEFAULT 0.7,
                    source TEXT DEFAULT 'chat',
                    meta TEXT NOT NULL DEFAULT '{}',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
      await db.execute(
          "CREATE UNIQUE INDEX IF NOT EXISTS idx_user_memory_key "
          "ON user_memory (kind, guild_id, channel_id, user_id, key)"
      )
      await db.execute("CREATE INDEX IF NOT EXISTS idx_user_memory_user ON user_memory (user_id)")
      await db.execute("""
                CREATE TABLE IF NOT EXISTS server_knowledge (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER NOT NULL,
                    topic TEXT NOT NULL,
                    content TEXT NOT NULL,
                    added_by INTEGER NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
      await db.execute("CREATE INDEX IF NOT EXISTS idx_guild_knowledge ON server_knowledge (guild_id)")
      await db.execute("""
                CREATE TABLE IF NOT EXISTS saved_playlists (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER NOT NULL,
                    name TEXT NOT NULL,
                    query TEXT NOT NULL,
                    added_by INTEGER NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
      await db.execute("""
                CREATE TABLE IF NOT EXISTS warnings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    moderator_id INTEGER NOT NULL,
                    reason TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
      await db.execute("CREATE INDEX IF NOT EXISTS idx_guild_user_warnings ON warnings (guild_id, user_id)")
      await db.execute("""
                CREATE TABLE IF NOT EXISTS guild_settings (
                    guild_id INTEGER PRIMARY KEY,
                    modlog_channel_id INTEGER,
                    welcome_channel_id INTEGER,
                    dmlog_channel_id INTEGER,
                    autorole_id INTEGER,
                    guard_mode TEXT DEFAULT 'off',
                    stay_voice_channel_id INTEGER,
                    dialect TEXT DEFAULT 'gulf',
                    social_fixer_enabled INTEGER DEFAULT 1,
                    daily_ai_limit INTEGER DEFAULT 40,
                    updated_at TEXT
                )
            """)
      await db.execute("""
                CREATE TABLE IF NOT EXISTS guild_daily_usage (
                    guild_id INTEGER NOT NULL,
                    day_utc TEXT NOT NULL,
                    ai_calls INTEGER NOT NULL DEFAULT 0,
                    catchup_calls INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (guild_id, day_utc)
                )
            """)
      await db.execute("""
                CREATE TABLE IF NOT EXISTS silent_channels (
                    guild_id INTEGER NOT NULL,
                    channel_id INTEGER NOT NULL,
                    added_by INTEGER DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (guild_id, channel_id)
                )
            """)
      await db.execute("""
                CREATE TABLE IF NOT EXISTS server_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER NOT NULL,
                    channel_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    display_name TEXT,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    message_id TEXT
                )
            """)
      await db.execute("""
                CREATE TABLE IF NOT EXISTS rules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER NOT NULL,
                    rule_key TEXT NOT NULL,
                    content TEXT NOT NULL,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(guild_id, rule_key)
                )
            """)
      await db.execute("""
                CREATE TABLE IF NOT EXISTS llm_usage (
                    day TEXT PRIMARY KEY,
                    calls INTEGER DEFAULT 0,
                    input_tokens INTEGER DEFAULT 0,
                    output_tokens INTEGER DEFAULT 0,
                    cost_usd REAL DEFAULT 0.0,
                    blocked INTEGER DEFAULT 0
                )
            """)
      await db.execute("""
                CREATE TABLE IF NOT EXISTS state (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
      await db.commit()

      await self._run_migrations(db)
      await self._apply_retention(db)
      await db.commit()
    # Archive FTS + its sync triggers must exist on every deployment, not only where an
    # operator created them by hand: search_archive() silently returns [] without them.
    await self.ensure_archive_index()
    logger.info("Database initialized.")

  async def _table_exists(self, db, table: str) -> bool:
    async with db.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
    ) as cur:
      return await cur.fetchone() is not None

  async def _columns(self, db, table: str) -> set:
    async with db.execute(f"PRAGMA table_info({table})") as cur:
      return {row[1] for row in await cur.fetchall()}

  async def _rows(self, db, table: str):
    if not await self._table_exists(db, table):
      return []
    async with db.execute(f"SELECT * FROM {table}") as cur:
      return [dict(row) for row in await cur.fetchall()]

  async def _create_fts_tables(self, db) -> None:
    await db.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS rules_fts USING fts5(
                    rule_key, content, content='rules', content_rowid='id',
                    tokenize='unicode61 remove_diacritics 2'
                )
            """)
    await db.execute("""
                CREATE TRIGGER IF NOT EXISTS rules_ai AFTER INSERT ON rules BEGIN
                    INSERT INTO rules_fts(rowid, rule_key, content) VALUES (new.id, new.rule_key, new.content);
                END
            """)
    await db.execute("""
                CREATE TRIGGER IF NOT EXISTS rules_au AFTER UPDATE ON rules BEGIN
                    INSERT INTO rules_fts(rules_fts, rowid, rule_key, content)
                    VALUES ('delete', old.id, old.rule_key, old.content);
                    INSERT INTO rules_fts(rowid, rule_key, content) VALUES (new.id, new.rule_key, new.content);
                END
            """)
    await db.execute("""
                CREATE TRIGGER IF NOT EXISTS rules_ad AFTER DELETE ON rules BEGIN
                    INSERT INTO rules_fts(rules_fts, rowid, rule_key, content)
                    VALUES ('delete', old.id, old.rule_key, old.content);
                END
            """)
    await db.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS user_memory_fts USING fts5(
                    key, value, content='user_memory', content_rowid='id',
                    tokenize='unicode61 remove_diacritics 2'
                )
            """)
    await db.execute("""
                CREATE TRIGGER IF NOT EXISTS user_memory_ai AFTER INSERT ON user_memory
                WHEN new.kind = 'profile' BEGIN
                    INSERT INTO user_memory_fts(rowid, key, value) VALUES (new.id, new.key, new.value);
                END
            """)
    await db.execute("""
                CREATE TRIGGER IF NOT EXISTS user_memory_au AFTER UPDATE ON user_memory
                WHEN old.kind = 'profile' OR new.kind = 'profile' BEGIN
                    INSERT INTO user_memory_fts(user_memory_fts, rowid, key, value)
                    SELECT 'delete', old.id, old.key, old.value WHERE old.kind = 'profile';
                    INSERT INTO user_memory_fts(rowid, key, value)
                    SELECT new.id, new.key, new.value WHERE new.kind = 'profile';
                END
            """)
    await db.execute("""
                CREATE TRIGGER IF NOT EXISTS user_memory_ad AFTER DELETE ON user_memory
                WHEN old.kind = 'profile' BEGIN
                    INSERT INTO user_memory_fts(user_memory_fts, rowid, key, value)
                    VALUES ('delete', old.id, old.key, old.value);
                END
            """)

  async def _ensure_structural_migrations(self, db) -> None:
    """Additive, non-destructive upgrades for legacy active tables."""
    for column, sql_type in (
        ("autorole_id", "INTEGER"),
        ("guard_mode", "TEXT DEFAULT 'off'"),
        ("stay_voice_channel_id", "INTEGER"),
        ("dialect", "TEXT DEFAULT 'gulf'"),
        ("social_fixer_enabled", "INTEGER DEFAULT 1"),
        ("daily_ai_limit", "INTEGER DEFAULT 40"),
        ("updated_at", "TEXT"),
    ):
      if column not in await self._columns(db, "guild_settings"):
        await db.execute(f"ALTER TABLE guild_settings ADD COLUMN {column} {sql_type}")

    if "channel_id" not in await self._columns(db, "messages"):
      await db.execute("ALTER TABLE messages ADD COLUMN channel_id INTEGER NOT NULL DEFAULT 0")
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_channel_user_messages ON messages (channel_id, user_id, id ASC)"
    )

    playlist_cols = await self._columns(db, "saved_playlists")
    if "id" not in playlist_cols:
      # Keep the old table as a rollback copy instead of dropping it.
      backup = "saved_playlists_legacy"
      suffix = 2
      while await self._table_exists(db, backup):
        backup = f"saved_playlists_legacy_{suffix}"
        suffix += 1
      await db.execute(f"ALTER TABLE saved_playlists RENAME TO {backup}")
      await db.execute("""
                    CREATE TABLE saved_playlists (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        guild_id INTEGER NOT NULL,
                        name TEXT NOT NULL,
                        query TEXT NOT NULL,
                        added_by INTEGER NOT NULL,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
      created_expr = "created_at" if "created_at" in playlist_cols else "CURRENT_TIMESTAMP"
      await db.execute(
          "INSERT OR IGNORE INTO saved_playlists (guild_id, name, query, added_by, created_at) "
          f"SELECT guild_id, LOWER(TRIM(name)), query, added_by, {created_expr} FROM {backup}"
      )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_saved_playlists_guild_name ON saved_playlists (guild_id, name)"
    )
    for index_sql in (
        "CREATE INDEX IF NOT EXISTS idx_srv_msg_guild ON server_messages (guild_id, created_at)",
        "CREATE INDEX IF NOT EXISTS idx_srv_msg_created ON server_messages (created_at)",
        "CREATE INDEX IF NOT EXISTS idx_srv_msg_user ON server_messages (user_id, created_at)",
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_srv_msg_mid ON server_messages (message_id)",
    ):
      await db.execute(index_sql)
    await self._create_fts_tables(db)

  async def _migrate_legacy_memory(self, db) -> None:
    """Copy legacy v1.1.3 memory rows into user_memory, leaving every old table intact.

    Every insert is keyed so an interrupted or repeated pass cannot duplicate rows.
    """
    async def insert_memory(**row):
      await db.execute(
          "INSERT OR IGNORE INTO user_memory "
          "(kind, guild_id, channel_id, user_id, key, value, topic, confidence, source, meta, created_at, updated_at) "
          "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, COALESCE(?, CURRENT_TIMESTAMP), COALESCE(?, CURRENT_TIMESTAMP))",
          (
              row["kind"], row.get("guild_id", 0), row.get("channel_id", 0), row.get("user_id", 0),
              row.get("key", ""), row.get("value", ""), row.get("topic", ""),
              row.get("confidence", 0.7), row.get("source", "chat"), row.get("meta", "{}"),
              row.get("created_at"), row.get("updated_at"),
          ),
      )

    opted_out = set()
    async with db.execute(
        "SELECT key FROM state WHERE key LIKE 'opt_out:%' AND value = '1'"
    ) as cur:
      for (key,) in await cur.fetchall():
        try:
          opted_out.add(int(str(key).split(":", 1)[1]))
        except (TypeError, ValueError):
          continue
    for row in await self._rows(db, "user_preferences"):
      if int(row.get("opt_out") or 0) == 1:
        opted_out.add(row.get("user_id", 0))

    for row in await self._rows(db, "user_summaries"):
      if row.get("user_id", 0) in opted_out:
        continue
      await insert_memory(
          kind="summary", channel_id=row.get("channel_id", 0) or 0,
          user_id=row.get("user_id", 0), value=row.get("summary") or "",
          source="legacy", updated_at=row.get("updated_at"),
      )

    for row in await self._rows(db, "user_preferences"):
      uid = row.get("user_id", 0)
      updated = row.get("updated_at")
      opt_out = int(row.get("opt_out") or 0)
      if opt_out == 1 or uid in opted_out:
        await insert_memory(
            kind="preference", user_id=uid, key="opt_out",
            value="1", source="legacy", updated_at=updated,
        )
        await db.execute(
            "INSERT INTO state (key, value, updated_at) VALUES (?, '1', CURRENT_TIMESTAMP) "
            "ON CONFLICT(key) DO UPDATE SET value = '1', updated_at = CURRENT_TIMESTAMP",
            (f"opt_out:{uid}",),
        )
        continue
      await insert_memory(
          kind="preference", user_id=uid, key="pinned_facts",
          value=row.get("pinned_facts") or "", source="legacy", updated_at=updated,
      )
      await insert_memory(
          kind="preference", user_id=uid, key="style_mode",
          value=row.get("style_mode") or "realistic", source="legacy", updated_at=updated,
      )
      await insert_memory(
          kind="preference", user_id=uid, key="opt_out",
          value="0", source="legacy", updated_at=updated,
      )
    for uid in opted_out:
      await db.execute(
          "INSERT OR IGNORE INTO user_memory "
          "(kind, guild_id, channel_id, user_id, key, value, source) "
          "VALUES ('preference', 0, 0, ?, 'opt_out', '1', 'legacy')",
          (uid,),
      )
      await db.execute(
          "INSERT INTO state (key, value, updated_at) VALUES (?, '1', CURRENT_TIMESTAMP) "
          "ON CONFLICT(key) DO UPDATE SET value = '1', updated_at = CURRENT_TIMESTAMP",
          (f"opt_out:{uid}",),
      )

    for row in await self._rows(db, "user_profile"):
      if row.get("user_id", 0) in opted_out:
        continue
      await insert_memory(
          kind="profile", user_id=row.get("user_id", 0),
          key=row.get("fact_key") or "", value=row.get("fact_value") or "",
          confidence=float(row.get("confidence") or 0.7), source=row.get("source") or "chat",
          updated_at=row.get("updated_at"),
      )

    for row in await self._rows(db, "user_dossier"):
      if row.get("user_id", 0) in opted_out:
        continue
      await insert_memory(
          kind="dossier", user_id=row.get("user_id", 0), value=row.get("summary") or "",
          source="legacy", meta=json.dumps(row, ensure_ascii=False, default=str),
          updated_at=row.get("updated_at"),
      )

    for row in await self._rows(db, "user_index"):
      if row.get("user_id", 0) in opted_out:
        continue
      meta = {
          "display_name": row.get("display_name") or "",
          "first_seen": row.get("first_seen"),
          "last_seen": row.get("last_seen"),
          "msg_count": int(row.get("msg_count") or 0),
          "topics": row.get("topics") or "",
      }
      await insert_memory(
          kind="index", guild_id=row.get("guild_id", 0), user_id=row.get("user_id", 0),
          value=row.get("display_name") or "", source="legacy",
          meta=json.dumps(meta, ensure_ascii=False),
          created_at=row.get("first_seen"), updated_at=row.get("last_seen"),
      )

    for pos, row in enumerate(await self._rows(db, "admin_memory")):
      original_id = row.get("id", pos)
      meta = {
          "author_id": row.get("author_id", 0),
          "original_id": original_id,
          "created_at": row.get("created_at"),
      }
      await insert_memory(
          kind="admin", guild_id=row.get("guild_id", 0), channel_id=row.get("channel_id", 0),
          key=f"legacy:{original_id}", value=row.get("content") or "",
          topic=row.get("topic") or "", source="legacy",
          meta=json.dumps(meta, ensure_ascii=False, default=str),
          created_at=row.get("created_at"),
      )

  async def _run_migrations(self, db) -> None:
    """Non-destructive v2 migration; repeated runs are idempotent no-ops."""
    await self._ensure_structural_migrations(db)
    async with db.execute("SELECT value FROM state WHERE key = ?", (MIGRATION_MARKER,)) as cur:
      marker = await cur.fetchone()
    if not (marker and marker[0] == "1"):
      await self._migrate_legacy_memory(db)
      # Rules migrated from v1.1.3 predate the FTS triggers; rebuild once so MATCH sees them.
      async with db.execute("SELECT COUNT(*) FROM rules") as cur:
        if int((await cur.fetchone())[0]) > 0:
          await db.execute("INSERT INTO rules_fts(rules_fts) VALUES('rebuild')")
      await db.execute(
          "INSERT INTO state (key, value, updated_at) VALUES (?, '1', CURRENT_TIMESTAMP) "
          "ON CONFLICT(key) DO UPDATE SET value = '1', updated_at = CURRENT_TIMESTAMP",
          (MIGRATION_MARKER,),
      )

    async with db.execute("PRAGMA auto_vacuum") as cur:
      av_row = await cur.fetchone()
    if not av_row or int(av_row[0]) != 2:
      # VACUUM cannot execute inside an open transaction.
      await db.commit()
      await db.execute("PRAGMA auto_vacuum = INCREMENTAL")
      await db.execute("VACUUM")

    async with db.execute("PRAGMA user_version") as cur:
      row = await cur.fetchone()
    version = int(row[0] if row else 0)
    if version < SCHEMA_VERSION:
      await db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

  async def _apply_retention(self, db) -> int:
    """Documented caps, applied at most once per UTC day instead of on every boot.

    - server_messages: one rolling year of the archive.
    - messages: the `MESSAGES_RETAINED_PER_USER` most recent chat lines per member and
      conversation, already far beyond the 10-line summary window the prompt uses.
    """
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    async with db.execute("SELECT value FROM state WHERE key = 'retention_day'") as cur:
      row = await cur.fetchone()
    if row and row[0] == today:
      return 0
    pruned = 0
    try:
      cur = await db.execute(
          "DELETE FROM server_messages WHERE created_at < ?",
          ((datetime.now(timezone.utc) - timedelta(days=365)).isoformat(timespec="seconds"),),
      )
      pruned += cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0
      cur = await db.execute(
          f"""
          DELETE FROM messages
          WHERE channel_id != 0 AND id NOT IN (
              SELECT id FROM (
                  SELECT id, ROW_NUMBER() OVER (PARTITION BY channel_id, user_id ORDER BY id DESC) AS rn
                  FROM messages
              ) WHERE rn <= {self.MESSAGES_RETAINED_PER_USER}
          )
          """
      )
      pruned += cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0
    except Exception as exc:
      # Do not mark the day as done: a transient lock would otherwise defer the pass by 24h.
      logger.warning("retention pass failed: %s: %s", type(exc).__name__, exc)
      return 0
    await db.execute(
        "INSERT INTO state (key, value, updated_at) VALUES ('retention_day', ?, CURRENT_TIMESTAMP) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = CURRENT_TIMESTAMP",
        (today,),
    )
    return pruned

  async def cleanup_and_vacuum(self, deep: bool = False) -> Tuple[int, int]:
    """
    Prune old transient records, checkpoint WAL to 0 bytes, and optionally VACUUM the SQLite database
    so disk space is reclaimed on the server. Returns (pruned_rows, final_db_bytes).

    The message cap is the shared retention constant: a private 50-row cap here deleted
    rows 51-60 for every member on each 30-minute pass, fighting `_apply_retention`'s
    documented 60. Short summaries are preserved because a legitimate summary like
    "يحب القهوة" can be shorter than 35 characters.
    """
    pruned = 0
    async with self._connect() as db:
      for sql in (
          f"""
          DELETE FROM messages
          WHERE channel_id != 0 AND id NOT IN (
              SELECT id FROM (
                  SELECT id, ROW_NUMBER() OVER (PARTITION BY channel_id, user_id ORDER BY id DESC) AS rn
                  FROM messages
              ) WHERE rn <= {self.MESSAGES_RETAINED_PER_USER}
          )
          """,
      ):
        try:
          cur = await db.execute(sql)
          if cur.rowcount and cur.rowcount > 0:
            pruned += cur.rowcount
        except Exception as exc:
          logger.debug("cleanup statement skipped: %s", exc)
      pruned += await self._apply_retention(db)
      await db.commit()
      if deep:
        try:
          # VACUUM takes an exclusive lock and blocks every other DB call on this host;
          # a passive checkpoint plus incremental vacuum keeps the file healthy without it.
          await db.execute("PRAGMA wal_checkpoint(PASSIVE)")
          await db.execute("PRAGMA incremental_vacuum")
          await db.commit()
        except Exception as exc:
          logger.warning("maintenance checkpoint failed: %s: %s", type(exc).__name__, exc)
      try:
        await db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        await db.execute("PRAGMA optimize")
        await db.commit()
      except Exception as exc:
        logger.warning("maintenance optimize failed: %s: %s", type(exc).__name__, exc)

    total_db_bytes = 0
    for suffix in ("", "-wal", "-shm"):
      p = self.db_path + suffix
      if os.path.isfile(p):
        try:
          total_db_bytes += os.path.getsize(p)
        except Exception:
          pass
    return pruned, total_db_bytes


async def cleanup_legacy_tables(db_path: str) -> list:
  """Explicit opt-in post-bake-in cleanup; never called by initialize()."""
  dropped = []
  async with aiosqlite.connect(str(db_path)) as db:
    async with db.execute(
        "SELECT name FROM sqlite_master WHERE type IN ('table', 'view')"
    ) as cur:
      existing = {row[0] for row in await cur.fetchall()}
    for table in LEGACY_DEAD_TABLES + LEGACY_MEMORY_TABLES:
      if table in existing:
        if table == "user_profile_fts":
          await db.execute("DROP TABLE IF EXISTS user_profile_fts")
        else:
          await db.execute(f"DROP TABLE IF EXISTS {table}")
        dropped.append(table)
    for table in [t for t in existing if t.startswith("saved_playlists_legacy")]:
      if table not in dropped:
        await db.execute(f"DROP TABLE IF EXISTS {table}")
        dropped.append(table)
    await db.commit()
  return dropped
