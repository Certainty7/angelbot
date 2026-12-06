"""Member preferences, rolling conversation context, and data-erasure controls."""

from datetime import datetime, timedelta, timezone
import re
from typing import Any, Dict, List, Optional, Tuple

import aiosqlite

from ..config import logger
from .helpers import _fts_query, _fuzzy_best, _like_escape


class MemoryMixin:
  """Explicit member memory, rolling chat windows, and `/data delete` coverage."""

  # Per-member tables and the column that identifies the member. `/data delete` iterates
  # this map, and tests/test_privacy_lifecycle.py (DeletionCoverageTest) fails when the
  # live schema grows a user-bearing table that is neither here nor in USER_DATA_EXEMPT.
  USER_DATA_TABLES = {
      "server_messages": "user_id",
      "messages": "user_id",
      "user_summaries": "user_id",
      "user_profile": "user_id",
      "user_dossier": "user_id",
      "dm_logs": "sender_id",
      "user_index": "user_id",
      "ambient_log": "user_id",
      "afk_users": "user_id",
      "harem_members": "user_id",
      "user_xp": "user_id",
  }
  # Deliberately retained, with the reason the user is told about:
  USER_DATA_EXEMPT = {
      "user_preferences": "kept with opt_out=1 only, so nothing is learned again",
      "warnings": "moderation evidence owned by the server, not the member's chat history",
      "saved_playlists": "guild playlists, keyed by whoever added them",
      "server_knowledge": "staff-authored server notes",
      "admin_memory": "staff-authored admin notes",
      "rules": "the server's own rule text",
      "giveaways": "guild-scoped, participants stored as an opaque id list",
      "custom_action_triggers": "guild automation",
      "auto_triggers": "guild automation",
      "guild_settings": "guild configuration",
      "guild_daily_usage": "guild counters",
      "silent_channels": "guild configuration",
      "sticky_messages": "guild configuration",
      "sticky_state": "guild configuration",
      "persona_culture": "guild aggregate derived from speech; cleared when the member spoke there",
      "server_messages_fts": "FTS shadow of server_messages (synced by trigger)",
      "user_profile_fts": "FTS shadow of user_profile (synced by trigger)",
      "rules_fts": "FTS shadow of rules (synced by trigger)",
      "llm_usage": "aggregated cost counters, no member identity",
      "state": "bot state, no member identity",
      "bot_flags": "bot state, no member identity",
      "gif_pool": "GIF URLs only",
      "persona_state": "persona state",
      "modlog": "guild configuration",
      "metrics": "aggregated counters",
  }

  async def get_opted_out_ids(self) -> set:
    """Every member who asked to be forgotten; prompt builders filter against this set."""
    async with self._connect() as db:
      async with db.execute("SELECT user_id FROM user_preferences WHERE opt_out = 1") as cur:
        return {int(row[0]) async for row in cur}

  async def get_user_prefs(self, user_id: int) -> Dict[str, Any]:
    async with self._connect() as db:
      db.row_factory = aiosqlite.Row
      async with db.execute("SELECT * FROM user_preferences WHERE user_id = ?", (user_id,)) as cur:
        row = await cur.fetchone()
        if row:
          return dict(row)
        return {"user_id": user_id, "pinned_facts": "", "style_mode": "realistic", "opt_out": 0}

  async def pin_user_fact(self, user_id: int, fact: str):
    # The read and the write share one connection on purpose: two pins that arrive together
    # would otherwise both read the old row and the second one would drop the first fact.
    async with self._connect() as db:
      cur = await db.execute(
          "SELECT pinned_facts, style_mode, opt_out FROM user_preferences WHERE user_id = ?",
          (user_id,),
      )
      row = await cur.fetchone()
      prefs = dict(row) if row else {"pinned_facts": "", "style_mode": "realistic", "opt_out": 0}
      existing = [x.strip() for x in (prefs.get("pinned_facts") or "").split("\n") if x.strip()]
      existing.append(f"• {fact.strip()}")
      merged = "\n".join(existing[-15:])
      await db.execute(
          """
          INSERT INTO user_preferences (user_id, pinned_facts, style_mode, opt_out, updated_at)
          VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
          ON CONFLICT(user_id) DO UPDATE SET pinned_facts = excluded.pinned_facts, updated_at = CURRENT_TIMESTAMP
          """,
          (user_id, merged, prefs.get("style_mode", "realistic"), prefs.get("opt_out", 0)),
      )
      await db.commit()

  async def set_user_style(self, user_id: int, style_mode: str):
    async with self._connect() as db:
      cur = await db.execute(
          "SELECT pinned_facts, opt_out FROM user_preferences WHERE user_id = ?",
          (user_id,),
      )
      row = await cur.fetchone()
      prefs = dict(row) if row else {"pinned_facts": "", "opt_out": 0}
      await db.execute(
          """
          INSERT INTO user_preferences (user_id, pinned_facts, style_mode, opt_out, updated_at)
          VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
          ON CONFLICT(user_id) DO UPDATE SET style_mode = excluded.style_mode, updated_at = CURRENT_TIMESTAMP
          """,
          (user_id, prefs.get("pinned_facts", ""), style_mode, prefs.get("opt_out", 0)),
      )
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
          "UPDATE user_preferences SET pinned_facts = ? WHERE user_id = ?",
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
      # Also scrub or clear user_summaries so the forgotten keyword never re-enters prompt
      # context. Forgetting is a privacy erase, so it covers every conversation.
      async with db.execute(
          "SELECT channel_id, summary FROM user_summaries WHERE user_id = ?", (user_id,)
      ) as cur:
        rows = await cur.fetchall()
      for channel_id, old_sum in rows:
        if not old_sum or kw_lower not in old_sum.lower():
          continue
        kept_parts = [
            p.strip() for p in re.split(r"[.\n،!؟]+", old_sum)
            if p.strip() and kw_lower not in p.lower()
        ]
        if kept_parts:
          await db.execute(
              "UPDATE user_summaries SET summary = ?, updated_at = CURRENT_TIMESTAMP "
              "WHERE channel_id = ? AND user_id = ?",
              ("، ".join(kept_parts) + ".", channel_id, user_id),
          )
        else:
          await db.execute(
              "DELETE FROM user_summaries WHERE channel_id = ? AND user_id = ?",
              (channel_id, user_id),
          )
      # Facts and the dossier are what actually reach the prompt; a keyword that survives
      # there keeps being recalled after the user asked to forget it.
      await db.execute(
          "DELETE FROM user_profile WHERE user_id = ? AND (LOWER(fact_key) LIKE ? ESCAPE '\\' "
          "OR LOWER(fact_value) LIKE ? ESCAPE '\\')",
          (user_id, f"%{_like_escape(kw_lower)}%", f"%{_like_escape(kw_lower)}%"),
      )
      await db.execute(
          "DELETE FROM user_dossier WHERE user_id = ? AND (LOWER(COALESCE(facts_json, '')) LIKE ? ESCAPE '\\' "
          "OR LOWER(COALESCE(summary, '')) LIKE ? ESCAPE '\\')",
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
              "DELETE FROM user_summaries WHERE channel_id = ? AND user_id = ?",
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
            "SELECT 1 FROM user_preferences WHERE user_id = ? AND opt_out = 1)",
            (channel_id, user_id, role, text, user_id),
        )
      await db.commit()

  async def get_context_data(self, channel_id: int, user_id: int) -> Tuple[Optional[str], List[Dict[str, str]]]:
    async with self._connect() as db:
      db.row_factory = aiosqlite.Row
      async with db.execute(
          "SELECT summary FROM user_summaries WHERE channel_id = ? AND user_id = ?",
          (channel_id, user_id),
      ) as cur_sum:
        sum_row = await cur_sum.fetchone()
        summary = sum_row["summary"] if sum_row else None
      async with db.execute(
          "SELECT id, role, content FROM messages WHERE channel_id = ? AND user_id = ? ORDER BY id ASC",
          (channel_id, user_id),
      ) as cur_msg:
        rows = await cur_msg.fetchall()
        messages = [{"id": r["id"], "role": r["role"], "content": r["content"]} for r in rows]
      return summary, messages

  async def apply_summary_and_prune(self, channel_id: int, user_id: int, new_summary: str, max_id_to_delete: int):
    """Store a background summary. The opt-out guard covers the race where `/data delete`
    ran while `_background_summarize_user` was awaiting the model: the summary must not
    re-create rows for a member who just erased their data."""
    async with self._connect() as db:
      async with db.execute(
          "SELECT 1 FROM user_preferences WHERE user_id = ? AND opt_out = 1", (user_id,)
      ) as opt_cur:
        if await opt_cur.fetchone():
          return
      await db.execute(
          """
                INSERT INTO user_summaries (channel_id, user_id, summary, updated_at)
                VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(channel_id, user_id) DO UPDATE SET summary = excluded.summary, updated_at = CURRENT_TIMESTAMP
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

    The old version kept `user_profile` and `user_dossier`, so "forget me" was false: the
    facts kept being re-injected into every later prompt. Explicitly pinned preferences stay
    (the user asked to remember those on purpose) and so do other conversations.
    """
    async with self._connect() as db:
      await db.execute(
          "DELETE FROM messages WHERE channel_id = ? AND user_id = ?", (channel_id, user_id)
      )
      await db.execute(
          "DELETE FROM user_summaries WHERE channel_id = ? AND user_id = ?", (channel_id, user_id)
      )
      await db.execute("DELETE FROM user_profile WHERE user_id = ?", (user_id,))
      await db.execute("DELETE FROM user_dossier WHERE user_id = ?", (user_id,))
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
    summary, inferred facts, the member index, ambient lines, AFK state, harem membership,
    XP and the DM mirror. The preference row survives only to carry `opt_out = 1`, so
    nothing is re-learned on the next message. `warnings` stays because it is moderation
    evidence owned by the server; the reply text says so.
    """
    counts: Dict[str, int] = {}
    failed: List[str] = []
    async with self._connect() as db:
      # persona_culture is an aggregate derived from member speech: clear the guilds this
      # member actually spoke in, otherwise the aggregate keeps reflecting them.
      async with db.execute(
          "SELECT DISTINCT guild_id FROM server_messages WHERE user_id = ? "
          "UNION SELECT DISTINCT guild_id FROM user_index WHERE user_id = ?",
          (user_id, user_id),
      ) as cur:
        guild_ids = [row[0] for row in await cur.fetchall()]
      for table, column in self.USER_DATA_TABLES.items():
        try:
          cur = await db.execute(f"DELETE FROM {table} WHERE {column} = ?", (user_id,))
          counts[table] = int(cur.rowcount or 0)
        except Exception as exc:
          # A locked or damaged table must not be reported as "deleted" to the member.
          logger.warning("delete from %s failed: %s: %s", table, type(exc).__name__, exc)
          failed.append(table)
      for gid in guild_ids:
        try:
          cur = await db.execute("DELETE FROM persona_culture WHERE guild_id = ?", (gid,))
          counts["persona_culture"] = counts.get("persona_culture", 0) + int(cur.rowcount or 0)
        except Exception as exc:
          logger.warning("persona_culture delete failed: %s", type(exc).__name__)
          failed.append("persona_culture")
          break
      try:
        async with db.execute(
            "SELECT pinned_facts FROM user_preferences WHERE user_id = ?", (user_id,)
        ) as cur:
          pref_row = await cur.fetchone()
        counts["pinned_facts"] = len(
            [line for line in ((pref_row[0] if pref_row else "") or "").splitlines() if line.strip()]
        )
      except Exception as exc:
        logger.warning("read user_preferences.pinned_facts failed: %s: %s", type(exc).__name__, exc)
        counts["pinned_facts"] = 0
      await db.execute(
          "INSERT INTO user_preferences (user_id, pinned_facts, style_mode, opt_out, updated_at) "
          "VALUES (?, '', 'realistic', 1, CURRENT_TIMESTAMP) "
          "ON CONFLICT(user_id) DO UPDATE SET pinned_facts = '', opt_out = 1, updated_at = CURRENT_TIMESTAMP",
          (user_id,),
      )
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
      await db.execute(
          """
          INSERT INTO user_profile (user_id, fact_key, fact_value, confidence, source, updated_at)
          VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
          ON CONFLICT(user_id, fact_key) DO UPDATE SET
              fact_value = excluded.fact_value,
              confidence = excluded.confidence,
              source = excluded.source,
              updated_at = CURRENT_TIMESTAMP
          """,
          (user_id, key, val, float(confidence), source),
      )
      await db.commit()

  async def get_profile_facts(self, user_id: int, limit: int = 40) -> List[Dict[str, Any]]:
    async with self._connect() as db:
      db.row_factory = aiosqlite.Row
      async with db.execute(
          "SELECT fact_key, fact_value, confidence, updated_at FROM user_profile "
          "WHERE user_id = ? ORDER BY confidence DESC, updated_at DESC LIMIT ?",
          (user_id, limit),
      ) as cur:
        return [dict(r) async for r in cur]

  async def get_user_dossier(self, user_id: int):
    async with self._connect() as db:
      db.row_factory = aiosqlite.Row
      async with db.execute(
          "SELECT summary, facts_json, style, topics, notes FROM user_dossier WHERE user_id = ?",
          (user_id,),
      ) as cur:
        row = await cur.fetchone()
        return dict(row) if row else None

  async def get_facts_by_keys(self, user_id: int, keys: List[str], limit: int = 12) -> List[Dict[str, Any]]:
    """Exact fact_key recall: a question about "شغلك" must find the stored `job` fact."""
    clean = [k for k in dict.fromkeys(keys) if k]
    if not clean:
      return []
    placeholders = ",".join("?" for _ in clean)
    async with self._connect() as db:
      db.row_factory = aiosqlite.Row
      async with db.execute(
          f"SELECT fact_key, fact_value, confidence, updated_at FROM user_profile "
          f"WHERE user_id = ? AND fact_key IN ({placeholders}) "
          f"ORDER BY confidence DESC, updated_at DESC LIMIT ?",
          (user_id, *clean, limit),
      ) as cur:
        return [dict(r) async for r in cur]

  async def search_profile_facts(self, user_id: int, keywords: List[str], limit: int = 12) -> List[Dict[str, Any]]:
    """FTS5 recall with LIKE and fuzzy fallbacks (Arabic morphology friendly)."""
    if not keywords:
      return await self.get_profile_facts(user_id, limit)
    match = _fts_query(" ".join(keywords[:8]))
    async with self._connect() as db:
      db.row_factory = aiosqlite.Row
      if match:
        try:
          async with db.execute(
              """SELECT p.fact_key, p.fact_value, p.confidence
                 FROM user_profile_fts JOIN user_profile p ON p.rowid = user_profile_fts.rowid
                 WHERE user_profile_fts MATCH ? AND p.user_id = ? ORDER BY rank LIMIT ?""",
              (match, user_id, limit),
          ) as cur:
            rows = [dict(r) async for r in cur]
            if rows:
              return rows
        except Exception as exc:
          logger.warning("profile FTS query failed: %s: %s", type(exc).__name__, exc)
      clauses, params = [], [user_id]
      for kw in keywords[:8]:
        clauses.append("(fact_key LIKE ? ESCAPE '\\' OR fact_value LIKE ? ESCAPE '\\')")
        params.extend([f"%{_like_escape(kw)}%", f"%{_like_escape(kw)}%"])
      params.append(limit)
      async with db.execute(
          "SELECT fact_key, fact_value, confidence FROM user_profile WHERE user_id = ? AND ("
          + " OR ".join(clauses) + ") ORDER BY confidence DESC LIMIT ?",
          params,
      ) as cur:
        rows = [dict(r) async for r in cur]
        if rows:
          return rows
      async with db.execute(
          "SELECT fact_key, fact_value, confidence FROM user_profile WHERE user_id = ? ORDER BY confidence DESC LIMIT 80",
          (user_id,),
      ) as cur:
        candidates = [dict(r) async for r in cur]
      return _fuzzy_best(" ".join(keywords[:8]), candidates, "fact_value", limit) or _fuzzy_best(
          " ".join(keywords[:8]), candidates, "fact_key", limit
      )

  async def prune_profile_facts(self, user_id: int, cap: int = 40):
    async with self._connect() as db:
      await db.execute(
          """
          DELETE FROM user_profile WHERE user_id = ? AND fact_key NOT IN (
              SELECT fact_key FROM user_profile WHERE user_id = ?
              ORDER BY confidence DESC, updated_at DESC LIMIT ?
          )
          """,
          (user_id, user_id, cap),
      )
      await db.commit()

  async def touch_user_index(self, guild_id: int, user_id: int, display_name: str = "", topic: str = ""):
    async with self._connect() as db:
      await db.execute(
          """
          INSERT INTO user_index (guild_id, user_id, display_name, last_seen, msg_count, topics)
          SELECT ?, ?, ?, CURRENT_TIMESTAMP, 1, ?
          WHERE NOT EXISTS (SELECT 1 FROM user_preferences WHERE user_id = ? AND opt_out = 1)
          ON CONFLICT(guild_id, user_id) DO UPDATE SET
              display_name = CASE WHEN excluded.display_name != '' THEN excluded.display_name ELSE user_index.display_name END,
              last_seen = CURRENT_TIMESTAMP,
              msg_count = user_index.msg_count + 1,
              topics = CASE WHEN excluded.topics != '' THEN excluded.topics ELSE user_index.topics END
          """,
          (guild_id, user_id, (display_name or "")[:64], (topic or "")[:200], user_id),
      )
      await db.commit()

  async def get_active_users(self, guild_id: int, limit: int = 25) -> List[Dict[str, Any]]:
    async with self._connect() as db:
      db.row_factory = aiosqlite.Row
      async with db.execute(
          "SELECT user_id, display_name, last_seen, msg_count FROM user_index "
          "WHERE guild_id = ? ORDER BY last_seen DESC LIMIT ?",
          (guild_id, limit),
      ) as cur:
        return [dict(r) async for r in cur]
