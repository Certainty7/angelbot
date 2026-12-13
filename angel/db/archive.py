"""Channel archive FTS5 indexing/search, DM mirror logs, and ambient history."""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import aiosqlite

from ..config import logger
from .helpers import _fts_query, _like_escape


class ArchiveMixin:
  """Server message archive, DM mirror, and ambient reply history."""

  async def ensure_archive_index(self) -> None:
    """FTS5 over the human archive. Built once, then kept in sync by triggers.

    INSERT alone is not enough: the 365-day retention deletes rows, and an external-content
    FTS table without a delete trigger keeps them in the index (stale hits, failed
    integrity-check). Update is covered for completeness.
    """
    rebuild = getattr(self, "_fts_rebuild_needed", False)
    async with self._connect() as db:
      if not rebuild:
        try:
          async with db.execute(
              "SELECT value FROM state WHERE key = 'fts_rebuild_pending'"
          ) as cur:
            row = await cur.fetchone()
          rebuild = bool(row and row[0] == "1")
        except Exception:
          rebuild = False
      await db.executescript(
          "CREATE VIRTUAL TABLE IF NOT EXISTS server_messages_fts USING fts5("
          " content, display_name, channel_id UNINDEXED, created_at UNINDEXED,"
          " content='server_messages', content_rowid='id',"
          " tokenize='unicode61 remove_diacritics 2');"
      )
      await db.executescript(
          "CREATE TRIGGER IF NOT EXISTS server_messages_ai AFTER INSERT ON server_messages BEGIN "
          " INSERT INTO server_messages_fts(rowid, content, display_name, channel_id, created_at)"
          " VALUES (new.id, new.content, new.display_name, new.channel_id, new.created_at); END;"
      )
      await db.executescript(
          "CREATE TRIGGER IF NOT EXISTS server_messages_ad AFTER DELETE ON server_messages BEGIN "
          " INSERT INTO server_messages_fts(server_messages_fts, rowid, content, display_name, channel_id, created_at)"
          " VALUES ('delete', old.id, old.content, old.display_name, old.channel_id, old.created_at); END;"
      )
      await db.executescript(
          "CREATE TRIGGER IF NOT EXISTS server_messages_au AFTER UPDATE ON server_messages BEGIN "
          " INSERT INTO server_messages_fts(server_messages_fts, rowid, content, display_name, channel_id, created_at)"
          " VALUES ('delete', old.id, old.content, old.display_name, old.channel_id, old.created_at);"
          " INSERT INTO server_messages_fts(rowid, content, display_name, channel_id, created_at)"
          " VALUES (new.id, new.content, new.display_name, new.channel_id, new.created_at); END;"
      )
      await db.commit()
      if rebuild:
        # The tokenizer migration dropped the old index; repopulate it from the archive.
        await db.execute("INSERT INTO server_messages_fts(server_messages_fts) VALUES('rebuild')")
        await db.execute("DELETE FROM state WHERE key = 'fts_rebuild_pending'")
        await db.commit()
        self._fts_rebuild_needed = False

  async def reindex_archive(self) -> int:
    await self.ensure_archive_index()
    async with self._connect() as db:
      await db.execute("INSERT INTO server_messages_fts(server_messages_fts) VALUES('rebuild')")
      await db.commit()
      async with db.execute("SELECT count(*) FROM server_messages_fts") as cur:
        return (await cur.fetchone())[0]

  async def search_archive(self, keywords: list, limit: int = 8,
                           guild_id: Optional[int] = None,
                           allowed_channels: Optional[set] = None):
    """Top archive lines for a question, newest first among the best matches.

    `guild_id` and `allowed_channels` keep a recall answer inside the room the asker can
    actually read: the archive holds every channel the bot sees, including tickets.
    """
    clean = [k for k in keywords if k and len(k) >= 3][:6]
    if not clean:
      return []
    match = _fts_query(" ".join(clean))
    if not match:
      return []
    if allowed_channels is None:
      # Fail closed: the archive holds tickets and staff rooms, so an unfiltered search is
      # never the safe default.
      logger.warning("archive search refused: no allowed channel set")
      return []
    allowed = [int(c) for c in allowed_channels]
    if not allowed:
      return []
    async with self._connect() as db:
      db.row_factory = aiosqlite.Row
      try:
        placeholders = ",".join("?" for _ in allowed)
        sql = ("SELECT m.content, m.display_name, m.channel_id, m.created_at "
               "FROM server_messages_fts f JOIN server_messages m ON m.id = f.rowid "
               f"WHERE server_messages_fts MATCH ? AND m.channel_id IN ({placeholders})")
        params: list = [match, *allowed]
        if guild_id is not None:
          sql += " AND m.guild_id = ?"
          params.append(guild_id)
        sql += " ORDER BY rank LIMIT ?"
        params.append(limit)
        async with db.execute(sql, params) as cur:
          return [dict(r) async for r in cur]
      except Exception as exc:
        logger.warning("archive FTS query failed: %s: %s", type(exc).__name__, exc)
        return []

  async def channel_of_quote(self, user_id: int, quote: str) -> Optional[int]:
    """Channel the cited words came from; a dossier cites the member, not the room."""
    async with self._connect() as db:
      async with db.execute(
          "SELECT channel_id FROM server_messages WHERE user_id = ? AND content LIKE ? ESCAPE '\\' "
          "ORDER BY created_at DESC LIMIT 1",
          (user_id, f"%{_like_escape(quote)}%"),
      ) as cur:
        row = await cur.fetchone()
        return row[0] if row else None

  async def log_server_message(self, guild_id: int, channel_id: int, user_id: int,
                               display_name: str, content: str,
                               message_id: Optional[int] = None) -> None:
    """Every human message is a lesson: keep the raw line so learning can look back at it.

    Growth is bounded: rows older than 365 days are pruned by the daily retention pass
    (`_apply_retention`) on startup and during the periodic `cleanup_and_vacuum()`, keeping
    the table near a rolling year without a per-insert counter.
    """
    text = (content or "").strip()
    if not text:
      return
    async with self._connect() as db:
      if not getattr(self, "_server_log_ready", False):
        await db.executescript(
            "CREATE TABLE IF NOT EXISTS server_messages ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " guild_id INTEGER NOT NULL, channel_id INTEGER NOT NULL,"
            " user_id INTEGER NOT NULL, display_name TEXT,"
            " content TEXT NOT NULL, created_at TEXT NOT NULL, message_id TEXT);"
            "CREATE INDEX IF NOT EXISTS idx_srv_msg_guild ON server_messages (guild_id, created_at);"
            "CREATE INDEX IF NOT EXISTS idx_srv_msg_user ON server_messages (user_id, created_at);"
      "CREATE INDEX IF NOT EXISTS idx_srv_msg_created ON server_messages (created_at);"
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_srv_msg_mid ON server_messages (message_id);"
            # The insert below carries the opt-out predicate, so the preferences table must
            # exist even when this tool is the first thing to touch the file.
            "CREATE TABLE IF NOT EXISTS user_preferences ("
            " user_id INTEGER PRIMARY KEY, pinned_facts TEXT DEFAULT '',"
            " style_mode TEXT DEFAULT 'realistic', opt_out INTEGER DEFAULT 0,"
            " updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);"
        )
        self._server_log_ready = True
      # message_id makes the live line and a later backfill of the same Discord message one
      # row instead of two (the text/timestamp pair was never identical between the two).
      await db.execute(
          "INSERT OR IGNORE INTO server_messages "
          "(guild_id, channel_id, user_id, display_name, content, created_at, message_id) "
          "SELECT ?, ?, ?, ?, ?, ?, ? WHERE NOT EXISTS ("
          "SELECT 1 FROM user_preferences WHERE user_id = ? AND opt_out = 1)",
          (guild_id, channel_id, user_id, display_name[:80], text[:1500],
           datetime.now(timezone.utc).isoformat(timespec="seconds"),
           str(message_id) if message_id else None, user_id),
      )
      await db.commit()

  async def log_dm(self, sender_id: int, sender_name: str, content: str, attachments: str, angel_reply: str):
    async with self._connect() as db:
      # A member who deleted their data (`opt_out = 1`) must not be logged again.
      await db.execute(
          "INSERT INTO dm_logs (sender_id, sender_name, content, attachments, angel_reply) "
          "SELECT ?, ?, ?, ?, ? WHERE NOT EXISTS ("
          "SELECT 1 FROM user_preferences WHERE user_id = ? AND opt_out = 1)",
          (sender_id, sender_name, content, attachments, angel_reply, sender_id),
      )
      await db.commit()

  async def get_recent_dm_logs(self, limit: int = 15) -> List[Dict[str, Any]]:
    async with self._connect() as db:
      db.row_factory = aiosqlite.Row
      async with db.execute("SELECT * FROM dm_logs ORDER BY id DESC LIMIT ?", (limit,)) as cursor:
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]

  async def log_ambient(self, guild_id: int, channel_id: int, user_id: int, angel_text: str):
    async with self._connect() as db:
      await db.execute(
          "INSERT INTO ambient_log (guild_id, channel_id, user_id, angel_text) "
          "SELECT ?, ?, ?, ? WHERE NOT EXISTS ("
          "SELECT 1 FROM user_preferences WHERE user_id = ? AND opt_out = 1)",
          (guild_id, channel_id, user_id, (angel_text or "")[:600], user_id),
      )
      await db.execute(
          "DELETE FROM ambient_log WHERE id NOT IN (SELECT id FROM ambient_log ORDER BY id DESC LIMIT 400)"
      )
      await db.commit()

  async def get_recent_ambient(self, guild_id: int, channel_id: int, limit: int = 12) -> List[str]:
    async with self._connect() as db:
      async with db.execute(
          "SELECT angel_text FROM ambient_log WHERE guild_id = ? AND channel_id = ? "
          "ORDER BY id DESC LIMIT ?",
          (guild_id, channel_id, limit),
      ) as cur:
        return [r["angel_text"] for r in [x async for x in cur]]
