"""Member memory, preferences, conversation context, erasure, rules, and knowledge."""

from datetime import datetime, timedelta, timezone
import json
import re
import time
from typing import Any, Dict, List, Optional, Tuple

import aiosqlite

from ..cache import BoundedDict
from ..config import get_bot, logger
from .helpers import _fts_query, _fuzzy_best, _like_escape

# Member index upkeep: records who spoke in a guild and when, never inferred profile topics.
_last_touch: Dict[tuple, float] = BoundedDict(10000)
TOUCH_COOLDOWN_SECONDS = 30.0

# Legacy v1.1.3 tables still present after the non-destructive migration. `/data delete`
# removes the member's rows from these in place; it never drops the tables.
LEGACY_USER_TABLES = (
    "user_summaries",
    "user_preferences",
    "user_profile",
    "user_dossier",
    "user_index",
    "harem_members",
    "user_xp",
    "afk_users",
    "afk_users_scoped",
    "ambient_log",
    "dm_logs",
)


async def touch(guild_id: int, user_id: int, display_name: str, text: str = "") -> None:
  """Update the member index when the client is installed, throttled per member."""
  if get_bot() is None:
    return
  now = time.monotonic()
  last_touch = _last_touch.get((guild_id, user_id))
  if last_touch is not None and now - last_touch < TOUCH_COOLDOWN_SECONDS:
    return
  _last_touch[(guild_id, user_id)] = now
  try:
    await get_bot().db.touch_user_index(guild_id, user_id, display_name, "")
  except Exception:
    pass


# Hard cap on rolling prompt rows: if background summarisation is down, the window must
# not grow without bound (every reply would re-send an ever-longer history).
CONTEXT_MESSAGE_LIMIT = 50


class MemoryMixin:
  """Unified member memory, rolling chat windows, rules, and `/data delete` coverage."""

  # Per-member tables and the column that identifies the member. `/data delete` iterates
  # this map, and tests/test_privacy_lifecycle.py (DeletionCoverageTest) fails when the
  # live schema grows a user-bearing table that is neither here nor in USER_DATA_EXEMPT.
  USER_DATA_TABLES = {
      "server_messages": "user_id",
      "messages": "user_id",
      "user_memory": "user_id",
  }
  # Deliberately retained, with the reason the user is told about:
  USER_DATA_EXEMPT = {
      "warnings": "moderation evidence owned by the server, not the member's chat history",
      "saved_playlists": "guild playlists, keyed by whoever added them",
      "server_knowledge": "staff-authored server notes",
      "rules": "the server's own rule text",
      "guild_settings": "guild configuration",
      "guild_daily_usage": "guild counters",
      "silent_channels": "guild configuration",
      "user_memory_fts": "FTS shadow of user_memory (synced by trigger)",
      "server_messages_fts": "FTS shadow of server_messages (synced by trigger)",
      "rules_fts": "FTS shadow of rules (synced by trigger)",
      "llm_usage": "aggregated cost counters, no member identity",
      "state": "bot state, no member identity (including opt-out markers)",
  }

  async def _is_opted_out(self, db, user_id: int) -> bool:
    async with db.execute(
        "SELECT 1 FROM state WHERE key = ? AND value = '1'", (f"opt_out:{user_id}",)
    ) as cur:
      if await cur.fetchone():
        return True
    async with db.execute(
        "SELECT 1 FROM user_memory WHERE kind = 'preference' AND user_id = ? "
        "AND key = 'opt_out' AND value = '1'",
        (user_id,),
    ) as cur:
      return await cur.fetchone() is not None

  @staticmethod
  async def _upsert_pref(db, user_id: int, key: str, value: str):
    await db.execute(
        """
        INSERT INTO user_memory (kind, guild_id, channel_id, user_id, key, value, source, updated_at)
        VALUES ('preference', 0, 0, ?, ?, ?, 'user', CURRENT_TIMESTAMP)
        ON CONFLICT(kind, guild_id, channel_id, user_id, key) DO UPDATE SET
            value = excluded.value, updated_at = CURRENT_TIMESTAMP
        """,
        (user_id, key, value),
    )

  async def get_opted_out_ids(self) -> set:
    """Every member who asked to be forgotten; prompt builders filter against this set."""
    async with self._connect() as db:
      ids = set()
      async with db.execute(
          "SELECT key FROM state WHERE key LIKE 'opt_out:%' AND value = '1'"
      ) as cur:
        async for row in cur:
          try:
            ids.add(int(str(row[0]).split(":", 1)[1]))
          except (TypeError, ValueError):
            continue
      async with db.execute(
          "SELECT user_id FROM user_memory WHERE kind = 'preference' "
          "AND key = 'opt_out' AND value = '1'"
      ) as cur:
        async for row in cur:
          ids.add(int(row[0]))
      return ids

  async def get_user_prefs(self, user_id: int) -> Dict[str, Any]:
    async with self._connect() as db:
      prefs = {"user_id": user_id, "pinned_facts": "", "style_mode": "realistic", "opt_out": 0}
      if await self._is_opted_out(db, user_id):
        prefs["opt_out"] = 1
        return prefs
      async with db.execute(
          "SELECT key, value FROM user_memory WHERE kind = 'preference' AND user_id = ?",
          (user_id,),
      ) as cur:
        async for row in cur:
          if row["key"] in ("pinned_facts", "style_mode"):
            prefs[row["key"]] = row["value"] or ""
          elif row["key"] == "opt_out" and str(row["value"]) == "1":
            prefs["opt_out"] = 1
      return prefs

  async def pin_user_fact(self, user_id: int, fact: str):
    # The read and the write share one connection on purpose: two pins that arrive together
    # would otherwise both read the old row and the second one would drop the first fact.
    async with self._connect() as db:
      async with db.execute(
          "SELECT value FROM user_memory WHERE kind = 'preference' AND user_id = ? "
          "AND key = 'pinned_facts'",
          (user_id,),
      ) as cur:
        row = await cur.fetchone()
      existing = [x.strip() for x in ((row[0] if row else "") or "").split("\n") if x.strip()]
      existing.append(f"• {fact.strip()}")
      await self._upsert_pref(db, user_id, "pinned_facts", "\n".join(existing[-15:]))
      await db.commit()

  async def set_user_style(self, user_id: int, style_mode: str):
    async with self._connect() as db:
      await self._upsert_pref(db, user_id, "style_mode", style_mode)
      await db.commit()

  async def forget_user_keyword(self, user_id: int, keyword: str):
    prefs = await self.get_user_prefs(user_id)
    kw_lower = keyword.lower().strip()
    lines = [
        x for x in (prefs.get("pinned_facts") or "").split("\n")
        if x.strip() and kw_lower not in x.lower()
    ]
    async with self._connect() as db:
      await db.execute(
          "UPDATE user_memory SET value = ?, updated_at = CURRENT_TIMESTAMP "
          "WHERE kind = 'preference' AND user_id = ? AND key = 'pinned_facts'",
          ("\n".join(lines), user_id),
      )
      await db.execute(
          "DELETE FROM messages WHERE user_id = ? AND LOWER(content) LIKE ? ESCAPE '\\'",
          (user_id, f"%{_like_escape(kw_lower)}%"),
      )
      # The archive is what recall quotes back into a later prompt, so a "forgotten" word
      # that survives there has not really been forgotten. The delete trigger keeps FTS in
      # sync; if it fails, the error must reach the caller so no success receipt is sent.
      await db.execute(
          "DELETE FROM server_messages WHERE user_id = ? AND LOWER(content) LIKE ? ESCAPE '\\'",
          (user_id, f"%{_like_escape(kw_lower)}%"),
      )
      # Also scrub or clear summaries so the forgotten keyword never re-enters prompt
      # context. Forgetting is a privacy erase, so it covers every conversation.
      async with db.execute(
          "SELECT id, value FROM user_memory WHERE kind = 'summary' AND user_id = ?",
          (user_id,),
      ) as cur:
        rows = await cur.fetchall()
      for row_id, old_sum in rows:
        if not old_sum or kw_lower not in old_sum.lower():
          continue
        kept_parts = [
            p.strip() for p in re.split(r"[.\n،!؟]+", old_sum)
            if p.strip() and kw_lower not in p.lower()
        ]
        if kept_parts:
          await db.execute(
              "UPDATE user_memory SET value = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
              ("، ".join(kept_parts) + ".", row_id),
          )
        else:
          await db.execute("DELETE FROM user_memory WHERE id = ?", (row_id,))
      # Facts and the dossier are what actually reach the prompt; a keyword that survives
      # there keeps being recalled after the user asked to forget it.
      await db.execute(
          "DELETE FROM user_memory WHERE kind = 'profile' AND user_id = ? "
          "AND (LOWER(key) LIKE ? ESCAPE '\\' OR LOWER(value) LIKE ? ESCAPE '\\')",
          (user_id, f"%{_like_escape(kw_lower)}%", f"%{_like_escape(kw_lower)}%"),
      )
      await db.execute(
          "DELETE FROM user_memory WHERE kind = 'dossier' AND user_id = ? "
          "AND (LOWER(value) LIKE ? ESCAPE '\\' OR LOWER(meta) LIKE ? ESCAPE '\\')",
          (user_id, f"%{_like_escape(kw_lower)}%", f"%{_like_escape(kw_lower)}%"),
      )
      await db.commit()

  async def check_and_expire_old_session(self, channel_id: int, user_id: int, timeout_hours: int) -> bool:
    async with self._connect() as db:
      async with db.execute(
          "SELECT MAX(created_at) FROM messages WHERE channel_id = ? AND user_id = ?",
          (channel_id, user_id),
      ) as cursor:
        row = await cursor.fetchone()
        if not row or not row[0]:
          return False
        last_time = datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) - last_time > timedelta(hours=timeout_hours):
          await db.execute(
              "DELETE FROM messages WHERE channel_id = ? AND user_id = ?", (channel_id, user_id)
          )
          await db.execute(
              "DELETE FROM user_memory WHERE kind = 'summary' AND channel_id = ? AND user_id = ?",
              (channel_id, user_id),
          )
          await db.commit()
          return True
    return False

  async def add_exchange(self, channel_id: int, user_id: int, user_msg: str, model_reply: str):
    async with self._connect() as db:
      # opt_out is evaluated in the statement: `/data delete` racing an in-flight reply used
      # to re-insert the member it had just erased.
      for role, text in (("user", user_msg), ("model", model_reply)):
        await db.execute(
            "INSERT INTO messages (channel_id, user_id, role, content) "
            "SELECT ?, ?, ?, ? WHERE NOT EXISTS ("
            "SELECT 1 FROM state WHERE key = 'opt_out:' || ? AND value = '1') "
            "AND NOT EXISTS ("
            "SELECT 1 FROM user_memory WHERE kind = 'preference' AND user_id = ? "
            "AND key = 'opt_out' AND value = '1')",
            (channel_id, user_id, role, text, user_id, user_id),
        )
      await db.commit()

  async def get_context_data(self, channel_id: int, user_id: int) -> Tuple[Optional[str], List[Dict[str, str]]]:
    async with self._connect() as db:
      if await self._is_opted_out(db, user_id):
        return None, []
      db.row_factory = aiosqlite.Row
      async with db.execute(
          "SELECT value FROM user_memory WHERE kind = 'summary' AND guild_id = 0 "
          "AND channel_id = ? AND user_id = ? AND key = ''",
          (channel_id, user_id),
      ) as cur_sum:
        sum_row = await cur_sum.fetchone()
        summary = sum_row["value"] if sum_row else None
      # Latest CONTEXT_MESSAGE_LIMIT rows, re-ordered chronologically for the prompt.
      async with db.execute(
          "SELECT id, role, content FROM ("
          "SELECT id, role, content FROM messages WHERE channel_id = ? AND user_id = ? "
          "ORDER BY id DESC LIMIT ?) ORDER BY id ASC",
          (channel_id, user_id, CONTEXT_MESSAGE_LIMIT),
      ) as cur_msg:
        rows = await cur_msg.fetchall()
        messages = [{"id": r["id"], "role": r["role"], "content": r["content"]} for r in rows]
      return summary, messages

  async def apply_summary_and_prune(self, channel_id: int, user_id: int, new_summary: str, max_id_to_delete: int):
    """Store a background summary. The opt-out guard covers the race where `/data delete`
    ran while `_background_summarize_user` was awaiting the model: the summary must not
    re-create rows for a member who just erased their data."""
    async with self._connect() as db:
      if await self._is_opted_out(db, user_id):
        return
      await db.execute(
          """
          INSERT INTO user_memory (kind, guild_id, channel_id, user_id, key, value, source, updated_at)
          VALUES ('summary', 0, ?, ?, '', ?, 'summary', CURRENT_TIMESTAMP)
          ON CONFLICT(kind, guild_id, channel_id, user_id, key) DO UPDATE SET
              value = excluded.value, updated_at = CURRENT_TIMESTAMP
          """,
          (channel_id, user_id, new_summary),
      )
      await db.execute(
          "DELETE FROM messages WHERE channel_id = ? AND user_id = ? AND id <= ?",
          (channel_id, user_id, max_id_to_delete),
      )
      await db.commit()

  async def clear_user_memory(self, channel_id: int, user_id: int):
    """Erase what Angel remembers about one conversation, not the whole member.

    Explicitly pinned preferences stay (the user asked to remember those on purpose) and
    so do other conversations.
    """
    async with self._connect() as db:
      await db.execute(
          "DELETE FROM messages WHERE channel_id = ? AND user_id = ?", (channel_id, user_id)
      )
      await db.execute(
          "DELETE FROM user_memory WHERE kind = 'summary' AND channel_id = ? AND user_id = ?",
          (channel_id, user_id),
      )
      await db.execute(
          "DELETE FROM user_memory WHERE kind IN ('profile', 'dossier') AND user_id = ?",
          (user_id,),
      )
      await db.commit()

  async def count_user_data(self, user_id: int) -> Dict[str, int]:
    """What the bot currently holds for one member, used by `/data view`.

    Counts the same tables that `/data delete` erases; reporting a shorter list was how
    the command told members "this is everything" while rows remained.
    """
    out: Dict[str, int] = {}
    failed: List[str] = []
    async with self._connect() as db:
      for table, column in self.USER_DATA_TABLES.items():
        try:
          async with db.execute(
              f"SELECT COUNT(*) FROM {table} WHERE {column} = ?", (user_id,)
          ) as cur:
            row = await cur.fetchone()
          out[table] = int(row[0] if row else 0)
        except Exception as exc:
          # A locked or damaged table must not silently vanish from the list the
          # member is told is complete; `delete_all_user_data` reports the same way.
          logger.warning("count from %s failed: %s: %s", table, type(exc).__name__, exc)
          failed.append(table)
    if failed:
      out["_failed_tables"] = failed  # type: ignore[assignment]
    return out

  async def delete_all_user_data(self, user_id: int) -> Dict[str, int]:
    """Erase every per-member row the bot holds, and stop learning from them.

    This is the `/data delete` path. It covers the archive, the rolling chat window, the
    summaries, preferences, facts, dossier and member index. An opt-out marker in `state`
    survives so nothing is re-learned on the next message. `warnings` stays because it is
    moderation evidence owned by the server; the reply text says so.
    """
    counts: Dict[str, int] = {}
    failed: List[str] = []
    async with self._connect() as db:
      try:
        async with db.execute(
            "SELECT value FROM user_memory WHERE kind = 'preference' AND user_id = ? "
            "AND key = 'pinned_facts'",
            (user_id,),
        ) as cur:
          pref_row = await cur.fetchone()
        counts["pinned_facts"] = len(
            [line for line in ((pref_row[0] if pref_row else "") or "").splitlines() if line.strip()]
        )
      except Exception as exc:
        logger.warning("read pinned_facts failed: %s: %s", type(exc).__name__, exc)
        counts["pinned_facts"] = 0
      for table, column in self.USER_DATA_TABLES.items():
        try:
          cur = await db.execute(f"DELETE FROM {table} WHERE {column} = ?", (user_id,))
          counts[table] = int(cur.rowcount or 0)
        except Exception as exc:
          # A locked or damaged table must not be reported as "deleted" to the member.
          logger.warning("delete from %s failed: %s: %s", table, type(exc).__name__, exc)
          failed.append(table)
      await db.execute(
          "INSERT INTO state (key, value, updated_at) VALUES (?, '1', CURRENT_TIMESTAMP) "
          "ON CONFLICT(key) DO UPDATE SET value = '1', updated_at = CURRENT_TIMESTAMP",
          (f"opt_out:{user_id}",),
      )
      legacy_deleted = 0
      try:
        async with db.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ) as cur:
          existing = {row[0] for row in await cur.fetchall()}
        for table in LEGACY_USER_TABLES:
          if table not in existing:
            continue
          async with db.execute(f"PRAGMA table_info({table})") as cur:
            columns = {row[1] for row in await cur.fetchall()}
          column = "sender_id" if "sender_id" in columns else (
              "user_id" if "user_id" in columns else None
          )
          if not column:
            continue
          try:
            legacy_cur = await db.execute(
                f"DELETE FROM {table} WHERE {column} = ?", (user_id,)
            )
            legacy_deleted += int(legacy_cur.rowcount or 0)
          except Exception as exc:
            logger.warning("legacy delete from %s failed: %s: %s", table, type(exc).__name__, exc)
            failed.append(table)
      except Exception as exc:
        logger.warning("legacy table scan failed: %s: %s", type(exc).__name__, exc)
      counts["legacy"] = legacy_deleted
      await db.commit()
    if failed:
      # The caller surfaces this instead of a clean receipt.
      counts["_failed"] = len(failed)  # type: ignore[assignment]
      counts["_failed_tables"] = failed  # type: ignore[assignment]
    return counts

  async def upsert_profile_fact(
      self, user_id: int, fact_key: str, fact_value: str, confidence: float = 0.7, source: str = "chat"
  ):
    key = (fact_key or "").strip()[:60].lower()
    val = (fact_value or "").strip()[:400]
    if not key or not val:
      return
    async with self._connect() as db:
      if await self._is_opted_out(db, user_id):
        return
      await db.execute(
          """
          INSERT INTO user_memory
              (kind, guild_id, channel_id, user_id, key, value, confidence, source, updated_at)
          VALUES ('profile', 0, 0, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
          ON CONFLICT(kind, guild_id, channel_id, user_id, key) DO UPDATE SET
              value = excluded.value,
              confidence = excluded.confidence,
              source = excluded.source,
              updated_at = CURRENT_TIMESTAMP
          """,
          (user_id, key, val, float(confidence), source),
      )
      await db.commit()

  async def get_profile_facts(self, user_id: int, limit: int = 40) -> List[Dict[str, Any]]:
    async with self._connect() as db:
      if await self._is_opted_out(db, user_id):
        return []
      db.row_factory = aiosqlite.Row
      async with db.execute(
          "SELECT key AS fact_key, value AS fact_value, confidence, updated_at "
          "FROM user_memory WHERE kind = 'profile' AND user_id = ? "
          "ORDER BY confidence DESC, updated_at DESC LIMIT ?",
          (user_id, limit),
      ) as cur:
        return [dict(r) async for r in cur]

  async def get_user_dossier(self, user_id: int):
    async with self._connect() as db:
      if await self._is_opted_out(db, user_id):
        return None
      db.row_factory = aiosqlite.Row
      async with db.execute(
          "SELECT value, meta FROM user_memory WHERE kind = 'dossier' AND user_id = ? LIMIT 1",
          (user_id,),
      ) as cur:
        row = await cur.fetchone()
        if not row:
          return None
        try:
          data = json.loads(row["meta"] or "{}")
        except Exception:
          data = {}
        return {
            "summary": row["value"] if row["value"] is not None else data.get("summary"),
            "facts_json": data.get("facts_json"),
            "style": data.get("style"),
            "topics": data.get("topics"),
            "notes": data.get("notes"),
        }

  async def touch_user_index(self, guild_id: int, user_id: int, display_name: str = "", topic: str = ""):
    async with self._connect() as db:
      if await self._is_opted_out(db, user_id):
        return
      async with db.execute(
          "SELECT value, meta FROM user_memory WHERE kind = 'index' AND guild_id = ? "
          "AND channel_id = 0 AND user_id = ? AND key = ''",
          (guild_id, user_id),
      ) as cur:
        row = await cur.fetchone()
      try:
        meta = json.loads(row["meta"] or "{}") if row else {}
      except Exception:
        meta = {}
      now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
      old_name = (row["value"] if row else "") or meta.get("display_name", "")
      new_name = (display_name or "")[:64] or old_name
      if topic:
        meta["topics"] = topic[:200]
      meta.update({
          "display_name": new_name,
          "first_seen": meta.get("first_seen") or now,
          "last_seen": now,
          "msg_count": int(meta.get("msg_count") or 0) + 1,
          "topics": meta.get("topics") or "",
      })
      await db.execute(
          """
          INSERT INTO user_memory
              (kind, guild_id, channel_id, user_id, key, value, source, meta, updated_at)
          VALUES ('index', ?, 0, ?, '', ?, 'index', ?, CURRENT_TIMESTAMP)
          ON CONFLICT(kind, guild_id, channel_id, user_id, key) DO UPDATE SET
              value = excluded.value, meta = excluded.meta, updated_at = CURRENT_TIMESTAMP
          """,
          (guild_id, user_id, new_name, json.dumps(meta, ensure_ascii=False)),
      )
      await db.commit()

  async def get_active_users(self, guild_id: int, limit: int = 25) -> List[Dict[str, Any]]:
    async with self._connect() as db:
      db.row_factory = aiosqlite.Row
      async with db.execute(
          "SELECT user_id, value, meta, updated_at FROM user_memory "
          "WHERE kind = 'index' AND guild_id = ? ORDER BY updated_at DESC LIMIT ?",
          (guild_id, limit),
      ) as cur:
        out = []
        async for row in cur:
          try:
            meta = json.loads(row["meta"] or "{}")
          except Exception:
            meta = {}
          out.append({
              "user_id": row["user_id"],
              "display_name": row["value"],
              "last_seen": meta.get("last_seen") or row["updated_at"],
              "msg_count": int(meta.get("msg_count") or 0),
          })
        return out

  async def add_knowledge(self, guild_id: int, topic: str, content: str, added_by: int) -> int:
    async with self._connect() as db:
      cur = await db.execute(
          "INSERT INTO server_knowledge (guild_id, topic, content, added_by) VALUES (?, ?, ?, ?)",
          (guild_id, topic.strip(), content.strip(), added_by),
      )
      await db.commit()
      return cur.lastrowid

  async def get_guild_knowledge(self, guild_id: int) -> List[Dict[str, Any]]:
    async with self._connect() as db:
      db.row_factory = aiosqlite.Row
      async with db.execute(
          "SELECT id, topic, content, added_by, created_at FROM server_knowledge WHERE guild_id = ? ORDER BY id ASC",
          (guild_id,),
      ) as cur:
        rows = await cur.fetchall()
        return [dict(r) for r in rows]

  async def delete_knowledge(self, guild_id: int, entry_id: int) -> bool:
    async with self._connect() as db:
      cur = await db.execute(
          "DELETE FROM server_knowledge WHERE guild_id = ? AND id = ?",
          (guild_id, entry_id),
      )
      await db.commit()
      return cur.rowcount > 0

  async def search_knowledge_for_prompt(self, guild_id: int, query: str) -> Optional[str]:
    entries = await self.get_guild_knowledge(guild_id)
    if not entries:
      return None
    q_words = [w for w in re.split(r"\s+", query.lower()) if len(w) >= 3]
    scored = []
    for e in entries:
      haystack = f"{e['topic']} {e['content']}".lower()
      hits = sum(1 for w in q_words if w in haystack)
      scored.append((hits, e))
    scored.sort(key=lambda x: x[0], reverse=True)
    selected = [e for hits, e in scored[:5] if hits > 0] or [e for _, e in scored[:3]]
    return "\n".join(f"• [{e['topic']}]: {e['content']}" for e in selected)

  async def add_admin_memory(self, guild_id: int, channel_id: int, topic: str, content: str, author_id: int = 0):
    async with self._connect() as db:
      await db.execute(
          """
          INSERT INTO user_memory
              (kind, guild_id, channel_id, user_id, key, value, topic, source, meta)
          VALUES ('admin', ?, ?, 0, lower(hex(randomblob(16))), ?, ?, 'admin', ?)
          """,
          (
              guild_id, channel_id, content[:800], topic[:80],
              json.dumps({"author_id": author_id}, ensure_ascii=False),
          ),
      )
      await db.commit()

  async def read_admin_memory(self, guild_id: int, query: str, limit: int = 4) -> List[Dict[str, Any]]:
    """Callers MUST pass angel.context_acl.require_admin_context first."""
    async with self._connect() as db:
      db.row_factory = aiosqlite.Row
      async with db.execute(
          "SELECT topic, value AS content, channel_id FROM user_memory "
          "WHERE kind = 'admin' AND guild_id = ? "
          "AND (topic LIKE ? ESCAPE '\\' OR value LIKE ? ESCAPE '\\') ORDER BY id DESC LIMIT ?",
          (guild_id, f"%{_like_escape(query[:60])}%", f"%{_like_escape(query[:60])}%", limit),
      ) as cur:
        rows = [dict(r) async for r in cur]
        if rows:
          return rows
      async with db.execute(
          "SELECT topic, value AS content, channel_id FROM user_memory "
          "WHERE kind = 'admin' AND guild_id = ? ORDER BY id DESC LIMIT 80",
          (guild_id,),
      ) as cur:
        candidates = [dict(r) async for r in cur]
      return _fuzzy_best(query, candidates, "content", limit) or _fuzzy_best(query, candidates, "topic", limit)

  async def clear_rules(self, guild_id: int) -> None:
    async with self._connect() as db:
      await db.execute("DELETE FROM rules WHERE guild_id = ?", (guild_id,))
      await db.commit()

  async def replace_rules(self, guild_id: int, rules: List[tuple]) -> int:
    """Replace every rule for a guild in ONE transaction.

    The old re-index loop cleared first and then upserted row by row; a failure halfway
    left the guild with a partial rule set.
    """
    async with self._connect() as db:
      # Finish anything the shared connection left open, otherwise BEGIN IMMEDIATE raises
      # "cannot start a transaction within a transaction" and a rollback would discard it.
      await db.commit()
      await db.execute("BEGIN IMMEDIATE")
      try:
        await db.execute("DELETE FROM rules WHERE guild_id = ?", (guild_id,))
        for key, content in rules:
          await db.execute(
              "INSERT INTO rules (guild_id, rule_key, content) VALUES (?, ?, ?)",
              (guild_id, key[:60], content[:1500]),
          )
        await db.commit()
      except Exception:
        await db.rollback()
        raise
    return len(rules)

  async def upsert_rule(self, guild_id: int, key: str, content: str):
    async with self._connect() as db:
      await db.execute(
          """INSERT INTO rules (guild_id, rule_key, content) VALUES (?, ?, ?)
             ON CONFLICT(guild_id, rule_key) DO UPDATE SET content = excluded.content, updated_at = CURRENT_TIMESTAMP""",
          (guild_id, key[:60], content[:1500]),
      )
      await db.commit()

  async def search_rules(self, guild_id: int, query: str, limit: int = 3) -> List[Dict[str, Any]]:
    match = _fts_query(query)
    async with self._connect() as db:
      db.row_factory = aiosqlite.Row
      if match:
        try:
          async with db.execute(
              """SELECT r.rule_key, r.content FROM rules_fts
                 JOIN rules r ON r.id = rules_fts.rowid
                 WHERE rules_fts MATCH ? AND r.guild_id = ? ORDER BY rank LIMIT ?""",
              (match, guild_id, limit),
          ) as cur:
            rows = [dict(r) async for r in cur]
            if rows:
              return rows
        except Exception as exc:
          logger.warning("rules FTS query failed: %s: %s", type(exc).__name__, exc)
      async with db.execute(
          "SELECT rule_key, content FROM rules WHERE guild_id = ? ORDER BY id LIMIT 300", (guild_id,)
      ) as cur:
        candidates = [dict(r) async for r in cur]
      return _fuzzy_best(query, candidates, "content", limit)

  async def rules_corpus_exists(self, guild_id: int) -> bool:
    """Whether any rule is indexed for this guild.

    An empty `search_rules` answer means the question matched nothing; it must not be
    read as "no corpus" or a populated index gets rebuilt from whatever channel the
    caller is standing in.
    """
    async with self._connect() as db:
      async with db.execute(
          "SELECT 1 FROM rules WHERE guild_id = ? LIMIT 1", (guild_id,)
      ) as cur:
        return await cur.fetchone() is not None
