"""SQLite connection management, schema initialization, migrations, and retention."""

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import os
from typing import Optional, Tuple

import aiosqlite

from ..config import logger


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
      if self._conn is not None:
        try:
          await self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
          await self._conn.close()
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
      # exists; an existing database is converted by migration v7 with a one-time VACUUM.
      async with db.execute("SELECT COUNT(*) FROM sqlite_master") as cur:
        master_count = (await cur.fetchone())[0]
      if master_count == 0:
        await db.execute("PRAGMA auto_vacuum = INCREMENTAL")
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
                CREATE TABLE IF NOT EXISTS user_summaries (
                    channel_id INTEGER NOT NULL DEFAULT 0,
                    user_id INTEGER NOT NULL,
                    summary TEXT NOT NULL,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (channel_id, user_id)
                )
            """)
      await db.execute("""
                CREATE TABLE IF NOT EXISTS user_preferences (
                    user_id INTEGER PRIMARY KEY,
                    pinned_facts TEXT DEFAULT '',
                    style_mode TEXT DEFAULT 'realistic',
                    opt_out INTEGER DEFAULT 0,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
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
      await db.execute(
          "CREATE INDEX IF NOT EXISTS idx_saved_playlists_guild_name ON saved_playlists (guild_id, name)"
      )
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
                    stay_voice_channel_id INTEGER
                )
            """)
      for col_sql in (
          "ALTER TABLE guild_settings ADD COLUMN autorole_id INTEGER",
          "ALTER TABLE guild_settings ADD COLUMN guard_mode TEXT DEFAULT 'off'",
          "ALTER TABLE guild_settings ADD COLUMN stay_voice_channel_id INTEGER",
          "ALTER TABLE guild_settings ADD COLUMN dialect TEXT DEFAULT 'gulf'",
          "ALTER TABLE guild_settings ADD COLUMN social_fixer_enabled INTEGER DEFAULT 1",
          "ALTER TABLE guild_settings ADD COLUMN daily_ai_limit INTEGER DEFAULT 40",
          "ALTER TABLE guild_settings ADD COLUMN updated_at TEXT",
      ):
        try:
          await db.execute(col_sql)
        except Exception as exc:
          logger.debug("guild_settings migration skipped: %s", exc)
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
                CREATE TABLE IF NOT EXISTS dm_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sender_id INTEGER NOT NULL,
                    sender_name TEXT NOT NULL,
                    content TEXT NOT NULL,
                    attachments TEXT,
                    angel_reply TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
      await db.execute("""
                CREATE TABLE IF NOT EXISTS afk_users (
                    guild_id INTEGER NOT NULL DEFAULT 0,
                    user_id INTEGER NOT NULL,
                    reason TEXT NOT NULL,
                    since TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (guild_id, user_id)
                )
            """)
      # Migrate the legacy per-user table once; AFK reasons must not cross guilds.
      async with db.execute("PRAGMA table_info(afk_users)") as cur:
        afk_cols = [row[1] for row in await cur.fetchall()]
      if "guild_id" not in afk_cols:
        await db.execute("""
                  CREATE TABLE afk_users_scoped (
                      guild_id INTEGER NOT NULL DEFAULT 0,
                      user_id INTEGER NOT NULL,
                      reason TEXT NOT NULL,
                      since TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                      PRIMARY KEY (guild_id, user_id)
                  )
              """)
        await db.execute(
            "INSERT OR IGNORE INTO afk_users_scoped (guild_id, user_id, reason, since) "
            "SELECT 0, user_id, reason, since FROM afk_users"
        )
        await db.execute("DROP TABLE afk_users")
        await db.execute("ALTER TABLE afk_users_scoped RENAME TO afk_users")
      await db.execute("""
                CREATE TABLE IF NOT EXISTS user_xp (
                    guild_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    xp INTEGER DEFAULT 0,
                    level INTEGER DEFAULT 1,
                    messages_count INTEGER DEFAULT 0,
                    rep_points INTEGER DEFAULT 0,
                    PRIMARY KEY (guild_id, user_id)
                )
            """)
      try:
        await db.execute("ALTER TABLE user_xp ADD COLUMN rep_points INTEGER DEFAULT 0")
      except Exception as exc:
        logger.debug("user_xp migration skipped: %s", exc)
      await db.execute("""
                CREATE TABLE IF NOT EXISTS auto_triggers (
                    guild_id INTEGER NOT NULL,
                    trigger_word TEXT NOT NULL,
                    response_text TEXT NOT NULL,
                    PRIMARY KEY (guild_id, trigger_word)
                )
            """)
      await db.execute("""
                CREATE TABLE IF NOT EXISTS giveaways (
                    message_id INTEGER PRIMARY KEY,
                    channel_id INTEGER NOT NULL,
                    guild_id INTEGER NOT NULL,
                    prize TEXT NOT NULL,
                    winners_count INTEGER NOT NULL,
                    end_at TIMESTAMP NOT NULL,
                    participants TEXT DEFAULT '',
                    ended INTEGER DEFAULT 0
                )
            """)
      await db.execute("""
                CREATE TABLE IF NOT EXISTS harem_members (
                    user_id INTEGER PRIMARY KEY,
                    display_name TEXT NOT NULL,
                    custom_title TEXT DEFAULT 'الحريم',
                    added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
      await db.execute("""
                CREATE TABLE IF NOT EXISTS custom_action_triggers (
                    guild_id INTEGER NOT NULL,
                    phrase TEXT NOT NULL,
                    action_type TEXT NOT NULL,
                    param_value INTEGER DEFAULT 15,
                    custom_reply TEXT DEFAULT '',
                    usage_count INTEGER DEFAULT 0,
                    PRIMARY KEY (guild_id, phrase)
                )
            """)
      try:
        await db.execute("ALTER TABLE custom_action_triggers ADD COLUMN usage_count INTEGER DEFAULT 0")
      except Exception as exc:
        logger.debug("custom_action migration skipped: %s", exc)
      await db.execute("""
                CREATE TABLE IF NOT EXISTS sticky_messages (
                    channel_id INTEGER PRIMARY KEY,
                    guild_id INTEGER NOT NULL,
                    content TEXT NOT NULL,
                    last_message_id INTEGER DEFAULT 0
                )
            """)
      # Legacy clean-up and retention are versioned and bounded; see _run_migrations().
      # --- Social memory, silence map & autonomous-chat state ---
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
                CREATE TABLE IF NOT EXISTS user_profile (
                    user_id INTEGER NOT NULL,
                    fact_key TEXT NOT NULL,
                    fact_value TEXT NOT NULL,
                    confidence REAL DEFAULT 0.7,
                    source TEXT DEFAULT 'chat',
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (user_id, fact_key)
                )
            """)
      await db.execute("""
                CREATE TABLE IF NOT EXISTS user_index (
                    guild_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    display_name TEXT DEFAULT '',
                    first_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    last_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    msg_count INTEGER DEFAULT 0,
                    topics TEXT DEFAULT '',
                    PRIMARY KEY (guild_id, user_id)
                )
            """)
      await db.execute("""
                CREATE TABLE IF NOT EXISTS gif_pool (
                    url TEXT PRIMARY KEY,
                    action TEXT DEFAULT '',
                    source TEXT DEFAULT '',
                    sapphic INTEGER DEFAULT 0,
                    added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
      await db.execute("""
                CREATE TABLE IF NOT EXISTS bot_flags (
                    flag_key TEXT PRIMARY KEY,
                    flag_value TEXT DEFAULT '',
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
      await db.execute("""
                CREATE TABLE IF NOT EXISTS ambient_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER NOT NULL,
                    channel_id INTEGER NOT NULL,
                    user_id INTEGER DEFAULT 0,
                    angel_text TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
      # --- Rules, usage, state, and admin memory ---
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
      await db.execute("CREATE INDEX IF NOT EXISTS idx_srv_msg_guild ON server_messages (guild_id, created_at)")
      await db.execute("CREATE INDEX IF NOT EXISTS idx_srv_msg_created ON server_messages (created_at)")
      await db.execute("CREATE INDEX IF NOT EXISTS idx_srv_msg_user ON server_messages (user_id, created_at)")
      await db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_srv_msg_mid ON server_messages (message_id)")
      await db.execute("""
                CREATE TABLE IF NOT EXISTS user_dossier (
                    user_id INTEGER PRIMARY KEY, display_name TEXT, summary TEXT,
                    facts_json TEXT, style TEXT, topics TEXT, notes TEXT,
                    msg_count INTEGER, model TEXT, updated_at TEXT
                )
            """)
      await db.execute("""
                CREATE TABLE IF NOT EXISTS admin_memory (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER NOT NULL,
                    channel_id INTEGER NOT NULL,
                    topic TEXT NOT NULL,
                    content TEXT NOT NULL,
                    author_id INTEGER DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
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
      # Without this trigger a deleted rule stays in the index and keeps matching forever.
      await db.execute("""
                CREATE TRIGGER IF NOT EXISTS rules_ad AFTER DELETE ON rules BEGIN
                    INSERT INTO rules_fts(rules_fts, rowid, rule_key, content)
                    VALUES ('delete', old.id, old.rule_key, old.content);
                END
            """)
      await db.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS user_profile_fts USING fts5(
                    fact_key, fact_value, content='user_profile', content_rowid='rowid',
                    tokenize='unicode61 remove_diacritics 2'
                )
            """)
      await db.execute("""
                CREATE TRIGGER IF NOT EXISTS user_profile_ai AFTER INSERT ON user_profile BEGIN
                    INSERT INTO user_profile_fts(rowid, fact_key, fact_value)
                    VALUES (new.rowid, new.fact_key, new.fact_value);
                END
            """)
      await db.execute("""
                CREATE TRIGGER IF NOT EXISTS user_profile_au AFTER UPDATE ON user_profile BEGIN
                    INSERT INTO user_profile_fts(user_profile_fts, rowid, fact_key, fact_value)
                    VALUES ('delete', old.rowid, old.fact_key, old.fact_value);
                    INSERT INTO user_profile_fts(rowid, fact_key, fact_value)
                    VALUES (new.rowid, new.fact_key, new.fact_value);
                END
            """)
      await db.execute("""
                CREATE TRIGGER IF NOT EXISTS user_profile_ad AFTER DELETE ON user_profile BEGIN
                    INSERT INTO user_profile_fts(user_profile_fts, rowid, fact_key, fact_value)
                    VALUES ('delete', old.rowid, old.fact_key, old.fact_value);
                END
            """)
      await db.execute("""
                CREATE TABLE IF NOT EXISTS persona_culture (
                    guild_id INTEGER PRIMARY KEY,
                    notes_json TEXT,
                    updated_at TEXT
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

  async def _run_migrations(self, db) -> None:
    """Versioned, one-time data migrations (PRAGMA user_version).

    The old initialize() rewrote rows and deleted every summary shorter than 35 characters
    on *every* boot: legitimate data ("يحب القهوة") vanished silently, and the write lock was
    held at startup for 50+ full-table statements. Schema DDL above stays idempotent; only
    data rewrites belong here.
    """
    async with db.execute("PRAGMA user_version") as cur:
      row = await cur.fetchone()
    version = int(row[0] if row else 0)
    if version < 1:
      for noisy_phrase in (
          "تفضلي يا اليقين، آمريني؟", "تأمرين يا اليقين، ", "تامرين يا اليقين، ",
          "يا اليقين، ", "يا اليقين.. ", "يا اليقين. ", " يا اليقين", "يا اليقين",
          "يا سيدتي، ", "يا سيدتي.. ", " يا سيدتي",
          "عيون أنجل وقلبها.. ", "عيون أنجل وقلبها، ", "تأمرين ", "تامرين ", "آمريني؟", "آمريني",
          "عيونof..", "عيونof",
      ):
        try:
          await db.execute(
              "UPDATE messages SET content = REPLACE(content, ?, '') WHERE role = 'model' AND content LIKE ?",
              (noisy_phrase, f"%{noisy_phrase}%"),
          )
          await db.execute(
              "UPDATE user_summaries SET summary = REPLACE(summary, ?, '') WHERE summary LIKE ?",
              (noisy_phrase, f"%{noisy_phrase}%"),
          )
          await db.execute(
              "UPDATE user_preferences SET pinned_facts = REPLACE(pinned_facts, ?, 'صاحبتي') WHERE pinned_facts LIKE ?",
              (noisy_phrase, f"%{noisy_phrase}%"),
          )
        except Exception as exc:
          logger.debug("preference cleanup skipped: %s", exc)
      await db.execute("PRAGMA user_version = 1")
      version = 1
    if version < 2:
      # user_dossier has had no writer since automatic profiling was removed; clear any row
      # inherited from an older build so the README's "no member files" claim is true.
      # user_index.topics holds the same legacy keyword profiles: `touch()` stopped
      # writing topics, but rows upgraded from older builds kept them forever.
      try:
        await db.execute("DELETE FROM user_dossier")
        await db.execute("UPDATE user_index SET topics = ''")
      except Exception as exc:
        logger.debug("legacy profile cleanup skipped: %s", exc)
      await db.execute("PRAGMA user_version = 2")
      version = 2
    if version < 3:
      # The archive index was created without `remove_diacritics`; recreate it and rebuild
      # once so a search for "مُحَمَّد" can match "محمد". A durable marker survives a crash
      # between the drop and the rebuild: otherwise the index would stay empty forever.
      for trigger in ("server_messages_ai", "server_messages_ad", "server_messages_au"):
        await db.execute(f"DROP TRIGGER IF EXISTS {trigger}")
      await db.execute(
          "INSERT INTO state (key, value, updated_at) VALUES ('fts_rebuild_pending', '1', CURRENT_TIMESTAMP) "
          "ON CONFLICT(key) DO UPDATE SET value = '1'"
      )
      await db.execute("DROP TABLE IF EXISTS server_messages_fts")
      self._fts_rebuild_needed = True
      await db.execute("PRAGMA user_version = 3")
      version = 3
    if version < 4:
      # Rolling memory used to be per member, so a DM line could be quoted into a guild
      # prompt. Legacy rows carry no channel and cannot be attributed, so they are discarded
      # rather than guessed at.
      async with db.execute("PRAGMA table_info(user_summaries)") as cur:
        summary_cols = {row[1] for row in await cur.fetchall()}
      if "channel_id" not in summary_cols:
        await db.execute("ALTER TABLE user_summaries RENAME TO user_summaries_legacy")
        await db.execute("""
                    CREATE TABLE user_summaries (
                        channel_id INTEGER NOT NULL DEFAULT 0,
                        user_id INTEGER NOT NULL,
                        summary TEXT NOT NULL,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        PRIMARY KEY (channel_id, user_id)
                    )
                """)
        await db.execute("DROP TABLE user_summaries_legacy")
      async with db.execute("PRAGMA table_info(messages)") as cur:
        message_cols = {row[1] for row in await cur.fetchall()}
      if "channel_id" not in message_cols:
        await db.execute(
            "ALTER TABLE messages ADD COLUMN channel_id INTEGER NOT NULL DEFAULT 0"
        )
      await db.execute("DELETE FROM messages")
      await db.execute("DROP INDEX IF EXISTS idx_user_messages")
      await db.execute(
          "CREATE INDEX IF NOT EXISTS idx_channel_user_messages ON messages (channel_id, user_id, id ASC)"
      )
      await db.execute("PRAGMA user_version = 4")
      version = 4
    if version < 5:
      # Automatic profiling is disabled; remove any legacy inferred rows from user_profile
      # inherited from older databases so they never enter model prompts.
      try:
        await db.execute("DELETE FROM user_profile")
      except Exception as exc:
        logger.debug("legacy user_profile cleanup skipped: %s", exc)
      await db.execute("PRAGMA user_version = 5")
      version = 5
    if version < 6:
      # A playlist used to hold one track: `PRIMARY KEY (guild_id, name)` made the second
      # save overwrite the first. Rebuild the table with a surrogate key and normalize the
      # legacy names to the same lower/strip form the writers use.
      async with db.execute("PRAGMA table_info(saved_playlists)") as cur:
        playlist_cols = {row[1] for row in await cur.fetchall()}
      if "id" not in playlist_cols:
        await db.execute("ALTER TABLE saved_playlists RENAME TO saved_playlists_legacy")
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
        await db.execute(
            "INSERT INTO saved_playlists (guild_id, name, query, added_by) "
            "SELECT guild_id, LOWER(TRIM(name)), query, added_by FROM saved_playlists_legacy"
        )
        await db.execute("DROP TABLE saved_playlists_legacy")
      await db.execute(
          "CREATE INDEX IF NOT EXISTS idx_saved_playlists_guild_name ON saved_playlists (guild_id, name)"
      )
      await db.execute("PRAGMA user_version = 6")
      version = 6
    if version < 7:
      # Incremental auto-vacuum lets the 6-hourly maintenance pass return freed pages to
      # the filesystem without the exclusive lock of a full VACUUM.
      async with db.execute("PRAGMA auto_vacuum") as cur:
        av_row = await cur.fetchone()
      if not av_row or int(av_row[0]) != 2:
        # VACUUM cannot execute inside an open transaction.
        await db.commit()
        await db.execute("PRAGMA auto_vacuum = INCREMENTAL")
        await db.execute("VACUUM")
      await db.execute("PRAGMA user_version = 7")
      version = 7

  async def _apply_retention(self, db) -> int:
    """Documented caps, applied at most once per UTC day instead of on every boot.

    - dm_logs: 30 days (the DM mirror is the most sensitive store in the database).
    - messages: the `MESSAGES_RETAINED_PER_USER` most recent chat lines per member, which
      is already far beyond the 10-line summary window the prompt uses.
    """
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    async with db.execute("SELECT value FROM state WHERE key = 'retention_day'") as cur:
      row = await cur.fetchone()
    if row and row[0] == today:
      return 0
    pruned = 0
    try:
      cur = await db.execute("DELETE FROM dm_logs WHERE created_at < datetime('now', '-30 days')")
      pruned += cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0
      # The published promise is one rolling year of the archive. Pruning lives here, once a
      # day, instead of riding a 1-in-500 insert counter: a bulk backfill could otherwise keep
      # rows far past the window until the counter happened to fire.
      cur = await db.execute(
          "DELETE FROM server_messages WHERE created_at < ?",
          ((datetime.now(timezone.utc) - timedelta(days=365)).isoformat(timespec="seconds"),),
      )
      pruned += cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0
      cur = await db.execute(
          f"""
          DELETE FROM messages
          WHERE id NOT IN (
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
          "DELETE FROM giveaways WHERE ended = 1 AND end_at <= datetime('now', '-3 days')",
          "DELETE FROM dm_logs WHERE created_at < datetime('now', '-30 days')",
          f"""
          DELETE FROM messages
          WHERE id NOT IN (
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
