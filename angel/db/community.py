"""Guild moderation, XP, rules, giveaways, triggers, quotas, and bot flags."""

from datetime import datetime, timezone
import math
import re
from typing import Any, Dict, List, Optional, Tuple

import aiosqlite

from ..config import logger
from .helpers import _fts_query, _fuzzy_best, _like_escape


def xp_for_next_level(level: int) -> int:
  """XP needed to reach the next level, inverting `level = int(0.1 * sqrt(xp)) + 1`.

  Level `L + 1` starts at `100 * L * L` XP, so a level-1 member needs 100 XP (not 400).
  """
  level = int(level)
  if level <= 0:
    return 0
  return 100 * level * level


class CommunityMixin:
  """Server settings, moderation records, community utilities, and usage counters."""

  # Also reachable as `BotDatabase.xp_for_next_level` for callers holding a db instance.
  xp_for_next_level = staticmethod(xp_for_next_level)

  # Matches `MAX_QUEUE` in cogs/music.py: one playlist cannot store more tracks than the
  # player can hold, so a guild cannot grow a single playlist without bound.
  MAX_PLAYLIST_TRACKS = 50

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

  async def save_playlist_track(self, guild_id: int, name: str, query: str, added_by: int) -> bool:
    norm_name = name.lower().strip()
    norm_query = query.strip()
    async with self._connect() as db:
      async with db.execute(
          "SELECT COUNT(*) FROM saved_playlists WHERE guild_id = ? AND name = ?",
          (guild_id, norm_name),
      ) as cur:
        row = await cur.fetchone()
      if row and int(row[0]) >= self.MAX_PLAYLIST_TRACKS:
        return False
      await db.execute(
          """
          INSERT INTO saved_playlists (guild_id, name, query, added_by)
          VALUES (?, ?, ?, ?)
          """,
          (guild_id, norm_name, norm_query, added_by),
      )
      await db.commit()
      return True

  async def get_saved_playlists(self, guild_id: int) -> List[Dict[str, Any]]:
    async with self._connect() as db:
      db.row_factory = aiosqlite.Row
      async with db.execute(
          "SELECT * FROM saved_playlists WHERE guild_id = ? ORDER BY id ASC", (guild_id,)
      ) as cur:
        rows = await cur.fetchall()
        return [dict(r) for r in rows]

  async def delete_playlist_track(self, guild_id: int, name: str) -> bool:
    async with self._connect() as db:
      cur = await db.execute(
          "DELETE FROM saved_playlists WHERE guild_id = ? AND name = ?",
          (guild_id, name.lower().strip()),
      )
      await db.commit()
      return cur.rowcount > 0

  async def set_guard_mode(self, guild_id: int, mode: str):
    async with self._connect() as db:
      await db.execute(
          """
          INSERT INTO guild_settings (guild_id, guard_mode)
          VALUES (?, ?)
          ON CONFLICT(guild_id) DO UPDATE SET guard_mode = excluded.guard_mode
          """,
          (guild_id, mode),
      )
      await db.commit()

  async def get_guard_mode(self, guild_id: int) -> str:
    async with self._connect() as db:
      async with db.execute("SELECT guard_mode FROM guild_settings WHERE guild_id = ?", (guild_id,)) as cur:
        row = await cur.fetchone()
        return (row[0] if row and row[0] else "off")

  async def add_rep(self, guild_id: int, user_id: int) -> int:
    async with self._connect() as db:
      # `/rep` writes member data like any other path: an opted-out member must not
      # have a `user_xp` row re-created through it. The guard lives in SQL.
      async with db.execute(
          "SELECT 1 FROM user_preferences WHERE user_id = ? AND opt_out = 1", (user_id,)
      ) as opt_cur:
        if await opt_cur.fetchone():
          return 0
      await db.execute(
          """
          INSERT INTO user_xp (guild_id, user_id, xp, level, messages_count, rep_points)
          VALUES (?, ?, 0, 1, 0, 1)
          ON CONFLICT(guild_id, user_id) DO UPDATE SET rep_points = COALESCE(rep_points, 0) + 1
          """,
          (guild_id, user_id),
      )
      await db.commit()
      async with db.execute("SELECT rep_points FROM user_xp WHERE guild_id = ? AND user_id = ?", (guild_id, user_id)) as cur:
        row = await cur.fetchone()
        return row[0] if row else 1

  async def set_sticky(self, channel_id: int, guild_id: int, content: str, last_msg_id: int = 0):
    async with self._connect() as db:
      await db.execute(
          """
                INSERT INTO sticky_messages (channel_id, guild_id, content, last_message_id)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(channel_id) DO UPDATE SET
                    content = excluded.content,
                    last_message_id = excluded.last_message_id
                """,
          (channel_id, guild_id, content, last_msg_id),
      )
      await db.commit()

  async def remove_sticky(self, channel_id: int, guild_id: int) -> int:
    async with self._connect() as db:
      cursor = await db.execute(
          "DELETE FROM sticky_messages WHERE channel_id = ? AND guild_id = ?",
          (channel_id, guild_id),
      )
      await db.commit()
      return cursor.rowcount

  async def get_all_stickies(self, guild_id: Optional[int] = None) -> Dict[int, Dict[str, Any]]:
    async with self._connect() as db:
      db.row_factory = aiosqlite.Row
      if guild_id is None:
        cursor = await db.execute("SELECT * FROM sticky_messages")
      else:
        cursor = await db.execute(
            "SELECT * FROM sticky_messages WHERE guild_id = ?", (guild_id,)
        )
      async with cursor:
        rows = await cursor.fetchall()
        return {r["channel_id"]: dict(r) for r in rows}

  async def set_autorole(self, guild_id: int, role_id: Optional[int]):
    async with self._connect() as db:
      await db.execute(
          """
                INSERT INTO guild_settings (guild_id, autorole_id)
                VALUES (?, ?)
                ON CONFLICT(guild_id) DO UPDATE SET autorole_id = excluded.autorole_id
                """,
          (guild_id, role_id),
      )
      await db.commit()

  async def get_autorole(self, guild_id: int) -> Optional[int]:
    async with self._connect() as db:
      async with db.execute("SELECT autorole_id FROM guild_settings WHERE guild_id = ?", (guild_id,)) as cursor:
        row = await cursor.fetchone()
        return row[0] if row and row[0] else None

  async def set_stay_voice_channel(self, guild_id: int, channel_id: Optional[int]):
    async with self._connect() as db:
      await db.execute(
          """
                INSERT INTO guild_settings (guild_id, stay_voice_channel_id)
                VALUES (?, ?)
                ON CONFLICT(guild_id) DO UPDATE SET stay_voice_channel_id = excluded.stay_voice_channel_id
                """,
          (guild_id, channel_id),
      )
      await db.commit()

  async def get_stay_voice_channel(self, guild_id: int) -> Optional[int]:
    async with self._connect() as db:
      async with db.execute("SELECT stay_voice_channel_id FROM guild_settings WHERE guild_id = ?", (guild_id,)) as cursor:
        row = await cursor.fetchone()
        return row[0] if row and row[0] else None

  async def set_action_trigger(
      self, guild_id: int, phrase: str, action_type: str, param_value: int = 15, custom_reply: str = ""
  ):
    async with self._connect() as db:
      await db.execute(
          """
                INSERT INTO custom_action_triggers (guild_id, phrase, action_type, param_value, custom_reply)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(guild_id, phrase) DO UPDATE SET
                    action_type = excluded.action_type,
                    param_value = excluded.param_value,
                    custom_reply = excluded.custom_reply
                """,
          (guild_id, phrase.lower().strip(), action_type.lower().strip(), param_value, custom_reply),
      )
      await db.commit()

  async def increment_trigger_usage(self, guild_id: int, phrase: str):
    async with self._connect() as db:
      await db.execute(
          "UPDATE custom_action_triggers SET usage_count = COALESCE(usage_count, 0) + 1 WHERE guild_id = ? AND phrase = ?",
          (guild_id, phrase.lower().strip()),
      )
      await db.commit()

  async def remove_action_trigger(self, guild_id: int, phrase: str) -> int:
    async with self._connect() as db:
      cursor = await db.execute(
          "DELETE FROM custom_action_triggers WHERE guild_id = ? AND phrase = ?",
          (guild_id, phrase.lower().strip()),
      )
      await db.commit()
      return cursor.rowcount

  async def get_action_triggers(self, guild_id: int) -> Dict[str, Dict[str, Any]]:
    async with self._connect() as db:
      db.row_factory = aiosqlite.Row
      async with db.execute(
          "SELECT phrase, action_type, param_value, custom_reply, COALESCE(usage_count, 0) AS usage_count FROM custom_action_triggers WHERE guild_id = ?",
          (guild_id,),
      ) as cursor:
        rows = await cursor.fetchall()
        return {r["phrase"]: dict(r) for r in rows}

  async def add_harem_member(self, user_id: int, display_name: str, custom_title: str = "الحريم"):
    async with self._connect() as db:
      await db.execute(
          """
                INSERT INTO harem_members (user_id, display_name, custom_title)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    display_name = excluded.display_name,
                    custom_title = excluded.custom_title
                """,
          (user_id, display_name, custom_title),
      )
      await db.commit()

  async def remove_harem_member(self, user_id: int) -> int:
    async with self._connect() as db:
      cursor = await db.execute("DELETE FROM harem_members WHERE user_id = ?", (user_id,))
      await db.commit()
      return cursor.rowcount

  async def get_all_harem_members(self) -> Dict[int, Dict[str, Any]]:
    async with self._connect() as db:
      db.row_factory = aiosqlite.Row
      async with db.execute("SELECT * FROM harem_members ORDER BY added_at ASC") as cursor:
        rows = await cursor.fetchall()
        return {r["user_id"]: dict(r) for r in rows}

  async def add_warning(self, guild_id: int, user_id: int, moderator_id: int, reason: str) -> int:
    async with self._connect() as db:
      await db.execute(
          "INSERT INTO warnings (guild_id, user_id, moderator_id, reason) VALUES (?, ?, ?, ?)",
          (guild_id, user_id, moderator_id, reason),
      )
      await db.commit()
      async with db.execute("SELECT COUNT(*) FROM warnings WHERE guild_id = ? AND user_id = ?", (guild_id, user_id)) as cursor:
        row = await cursor.fetchone()
        return row[0] if row else 1

  async def get_warnings(self, guild_id: int, user_id: int) -> List[Dict]:
    async with self._connect() as db:
      db.row_factory = aiosqlite.Row
      async with db.execute(
          "SELECT id, moderator_id, reason, created_at FROM warnings WHERE guild_id = ? AND user_id = ? ORDER BY id DESC",
          (guild_id, user_id),
      ) as cursor:
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]

  async def clear_warnings(self, guild_id: int, user_id: int) -> int:
    async with self._connect() as db:
      cursor = await db.execute("DELETE FROM warnings WHERE guild_id = ? AND user_id = ?", (guild_id, user_id))
      await db.commit()
      return cursor.rowcount

  async def set_modlog_channel(self, guild_id: int, channel_id: Optional[int]):
    async with self._connect() as db:
      await db.execute(
          """
                INSERT INTO guild_settings (guild_id, modlog_channel_id)
                VALUES (?, ?)
                ON CONFLICT(guild_id) DO UPDATE SET modlog_channel_id = excluded.modlog_channel_id
                """,
          (guild_id, channel_id),
      )
      await db.commit()

  async def get_modlog_channel(self, guild_id: int) -> Optional[int]:
    async with self._connect() as db:
      async with db.execute("SELECT modlog_channel_id FROM guild_settings WHERE guild_id = ?", (guild_id,)) as cursor:
        row = await cursor.fetchone()
        return row[0] if row and row[0] else None

  async def set_afk(self, guild_id: int, user_id: int, reason: str) -> bool:
    """Set AFK state. Returns False for an opted-out member: the SQL guard keeps their
    rows gone after `/data delete`, and the caller must not cache the state either."""
    async with self._connect() as db:
      async with db.execute(
          "SELECT 1 FROM user_preferences WHERE user_id = ? AND opt_out = 1", (user_id,)
      ) as opt_cur:
        if await opt_cur.fetchone():
          return False
      await db.execute(
          "INSERT OR REPLACE INTO afk_users (guild_id, user_id, reason, since) "
          "VALUES (?, ?, ?, CURRENT_TIMESTAMP)",
          (guild_id, user_id, reason),
      )
      await db.commit()
      return True

  async def remove_afk(self, guild_id: int, user_id: int) -> Optional[Tuple[str, str]]:
    async with self._connect() as db:
      async with db.execute(
          "SELECT reason, since FROM afk_users WHERE guild_id = ? AND user_id = ?",
          (guild_id, user_id),
      ) as cursor:
        row = await cursor.fetchone()
        if not row:
          return None
      await db.execute(
          "DELETE FROM afk_users WHERE guild_id = ? AND user_id = ?", (guild_id, user_id)
      )
      await db.commit()
      return row[0], row[1]

  async def get_afk(self, guild_id: int, user_id: int) -> Optional[Tuple[str, str]]:
    async with self._connect() as db:
      async with db.execute(
          "SELECT reason, since FROM afk_users WHERE guild_id = ? AND user_id = ?",
          (guild_id, user_id),
      ) as cursor:
        row = await cursor.fetchone()
        return (row[0], row[1]) if row else None

  async def get_all_afk(self) -> Dict[Tuple[int, int], Tuple[str, str]]:
    async with self._connect() as db:
      async with db.execute("SELECT guild_id, user_id, reason, since FROM afk_users") as cursor:
        rows = await cursor.fetchall()
        return {(r[0], r[1]): (r[2], r[3]) for r in rows}

  async def get_all_guild_settings_map(self) -> Dict[int, Dict[str, Any]]:
    async with self._connect() as db:
      db.row_factory = aiosqlite.Row
      async with db.execute("SELECT * FROM guild_settings") as cursor:
        rows = await cursor.fetchall()
        return {r["guild_id"]: dict(r) for r in rows}

  async def get_guild_settings(self, guild_id: int) -> Optional[Dict[str, Any]]:
    async with self._connect() as db:
      db.row_factory = aiosqlite.Row
      async with db.execute("SELECT * FROM guild_settings WHERE guild_id = ?", (guild_id,)) as cursor:
        row = await cursor.fetchone()
        if row is None:
          return None
        data = dict(row)
        data["guard_level"] = data.get("guard_mode") or "off"
        return data

  async def upsert_guild_settings(
      self,
      guild_id: int,
      *,
      dialect: Optional[str] = None,
      guard_level: Optional[str] = None,
      social_fixer_enabled: Optional[bool] = None,
  ) -> None:
    """Update only the fields that were supplied; omitted fields keep their value."""
    fields = []
    params: list = []
    if dialect is not None:
      fields.append("dialect = ?")
      params.append(dialect)
    if guard_level is not None:
      fields.append("guard_mode = ?")
      params.append(guard_level)
    if social_fixer_enabled is not None:
      fields.append("social_fixer_enabled = ?")
      params.append(int(bool(social_fixer_enabled)))
    async with self._connect() as db:
      await db.execute("INSERT OR IGNORE INTO guild_settings (guild_id) VALUES (?)", (guild_id,))
      if fields:
        fields.append("updated_at = ?")
        params.extend([datetime.now(timezone.utc).isoformat(), guild_id])
        await db.execute(
            f"UPDATE guild_settings SET {', '.join(fields)} WHERE guild_id = ?", params)
      await db.commit()

  async def consume_guild_ai_quota(self, guild_id: int) -> Tuple[bool, int]:
    """Atomically reserve one AI reply for a guild today: (allowed, used_after)."""
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    async with self._connect() as db:
      await db.execute(
          "INSERT INTO guild_daily_usage (guild_id, day_utc, ai_calls) VALUES (?, ?, 0) "
          "ON CONFLICT(guild_id, day_utc) DO NOTHING",
          (guild_id, day),
      )
      limit = 40
      async with db.execute("SELECT daily_ai_limit FROM guild_settings WHERE guild_id = ?", (guild_id,)) as cursor:
        row = await cursor.fetchone()
        if row and row[0] is not None:
          limit = int(row[0])
      cursor = await db.execute(
          "UPDATE guild_daily_usage SET ai_calls = ai_calls + 1 "
          "WHERE guild_id = ? AND day_utc = ? AND ai_calls < ?",
          (guild_id, day, limit),
      )
      allowed = cursor.rowcount == 1
      async with db.execute(
          "SELECT ai_calls FROM guild_daily_usage WHERE guild_id = ? AND day_utc = ?",
          (guild_id, day),
      ) as cursor:
        used_row = await cursor.fetchone()
      await db.commit()
    return bool(allowed), int(used_row[0]) if used_row else 0

  async def get_guild_ai_usage(self, guild_id: int) -> Tuple[int, int]:
    """Read-only (used, limit) for today's guild AI quota."""
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    async with self._connect() as db:
      limit = 40
      async with db.execute(
          "SELECT daily_ai_limit FROM guild_settings WHERE guild_id = ?", (guild_id,)
      ) as cursor:
        row = await cursor.fetchone()
        if row and row[0] is not None:
          limit = int(row[0])
      async with db.execute(
          "SELECT ai_calls FROM guild_daily_usage WHERE guild_id = ? AND day_utc = ?",
          (guild_id, day),
      ) as cursor:
        used_row = await cursor.fetchone()
    return (int(used_row[0]) if used_row else 0), limit

  async def refund_guild_ai_quota(self, guild_id: int) -> None:
    """Give back one reserved call when the provider failed before answering."""
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    async with self._connect() as db:
      await db.execute(
          "UPDATE guild_daily_usage "
          "SET ai_calls = CASE WHEN ai_calls > 0 THEN ai_calls - 1 ELSE 0 END "
          "WHERE guild_id = ? AND day_utc = ?",
          (guild_id, day),
      )
      await db.commit()

  async def add_xp(self, guild_id: int, user_id: int, xp_gain: int) -> Tuple[int, int, bool]:
    async with self._connect() as db:
      # A member who ran `/data delete` must not have an XP row re-created by the next line
      # they type. The predicate lives in SQL so a concurrent write cannot win.
      async with db.execute(
          "SELECT 1 FROM user_preferences WHERE user_id = ? AND opt_out = 1", (user_id,)
      ) as opt_cur:
        if await opt_cur.fetchone():
          return 0, 1, False
      async with db.execute("SELECT xp, level, messages_count FROM user_xp WHERE guild_id = ? AND user_id = ?", (guild_id, user_id)) as cursor:
        row = await cursor.fetchone()
        curr_xp, curr_lvl, msgs = (row[0], row[1], row[2]) if row else (0, 1, 0)
      new_xp = curr_xp + xp_gain
      new_msgs = msgs + 1
      calc_lvl = max(1, int(0.1 * math.sqrt(new_xp)) + 1)
      leveled_up = calc_lvl > curr_lvl
      await db.execute(
          """
                INSERT INTO user_xp (guild_id, user_id, xp, level, messages_count)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(guild_id, user_id) DO UPDATE SET
                    xp = excluded.xp, level = excluded.level, messages_count = excluded.messages_count
                """,
          (guild_id, user_id, new_xp, calc_lvl, new_msgs),
      )
      await db.commit()
      return new_xp, calc_lvl, leveled_up

  async def get_user_rank(self, guild_id: int, user_id: int) -> Tuple[int, int, int, int, int]:
    async with self._connect() as db:
      async with db.execute("SELECT xp, level, messages_count, COALESCE(rep_points, 0) FROM user_xp WHERE guild_id = ? AND user_id = ?", (guild_id, user_id)) as cursor:
        row = await cursor.fetchone()
        if not row:
          return 0, 1, 0, 0, 0
        xp, lvl, msgs, rep = row[0], row[1], row[2], row[3]
      async with db.execute("SELECT COUNT(*) FROM user_xp WHERE guild_id = ? AND xp > ?", (guild_id, xp)) as cur_rank:
        r_row = await cur_rank.fetchone()
        rank_pos = (r_row[0] if r_row else 0) + 1
      return xp, lvl, msgs, rank_pos, rep

  async def get_leaderboard(self, guild_id: int, limit: int = 10) -> List[Dict[str, Any]]:
    async with self._connect() as db:
      db.row_factory = aiosqlite.Row
      async with db.execute("SELECT user_id, xp, level, messages_count, COALESCE(rep_points, 0) AS rep_points FROM user_xp WHERE guild_id = ? ORDER BY xp DESC LIMIT ?", (guild_id, limit)) as cursor:
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]

  async def set_auto_trigger(self, guild_id: int, trigger_word: str, response_text: str):
    async with self._connect() as db:
      await db.execute(
          """
                INSERT INTO auto_triggers (guild_id, trigger_word, response_text)
                VALUES (?, ?, ?)
                ON CONFLICT(guild_id, trigger_word) DO UPDATE SET response_text = excluded.response_text
                """,
          (guild_id, trigger_word.lower().strip(), response_text),
      )
      await db.commit()

  async def remove_auto_trigger(self, guild_id: int, trigger_word: str) -> int:
    async with self._connect() as db:
      cursor = await db.execute("DELETE FROM auto_triggers WHERE guild_id = ? AND trigger_word = ?", (guild_id, trigger_word.lower().strip()))
      await db.commit()
      return cursor.rowcount

  async def get_auto_triggers(self, guild_id: int) -> Dict[str, str]:
    async with self._connect() as db:
      async with db.execute("SELECT trigger_word, response_text FROM auto_triggers WHERE guild_id = ?", (guild_id,)) as cursor:
        rows = await cursor.fetchall()
        return {r[0]: r[1] for r in rows}

  async def create_giveaway(self, message_id: int, channel_id: int, guild_id: int, prize: str, winners_count: int, end_at_str: str):
    async with self._connect() as db:
      await db.execute(
          "INSERT INTO giveaways (message_id, channel_id, guild_id, prize, winners_count, end_at) VALUES (?, ?, ?, ?, ?, ?)",
          (message_id, channel_id, guild_id, prize, winners_count, end_at_str),
      )
      await db.commit()

  async def toggle_giveaway_participant(self, message_id: int, user_id: int) -> Tuple[Optional[bool], int]:
    async with self._connect() as db:
      async with db.execute("SELECT participants, ended FROM giveaways WHERE message_id = ?", (message_id,)) as cursor:
        row = await cursor.fetchone()
        if not row or row[1] == 1:
          return None, 0
        parts = set(x for x in (row[0] or "").split(",") if x.strip())
        uid_str = str(user_id)
        if uid_str in parts:
          parts.remove(uid_str)
          entered = False
        else:
          parts.add(uid_str)
          entered = True
      await db.execute("UPDATE giveaways SET participants = ? WHERE message_id = ?", (",".join(parts), message_id))
      await db.commit()
      return entered, len(parts)

  async def get_due_giveaways(self, now_str: str) -> List[Dict[str, Any]]:
    async with self._connect() as db:
      db.row_factory = aiosqlite.Row
      async with db.execute("SELECT * FROM giveaways WHERE ended = 0 AND end_at <= ?", (now_str,)) as cursor:
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]

  async def mark_giveaway_ended(self, message_id: int):
    async with self._connect() as db:
      await db.execute("UPDATE giveaways SET ended = 1 WHERE message_id = ?", (message_id,))
      await db.commit()

  async def set_silent(self, guild_id: int, channel_id: int, silent: bool, added_by: int = 0):
    """channel_id = 0 means the whole guild is silenced."""
    async with self._connect() as db:
      if silent:
        await db.execute(
            "INSERT OR REPLACE INTO silent_channels (guild_id, channel_id, added_by) VALUES (?, ?, ?)",
            (guild_id, channel_id, added_by),
        )
      else:
        await db.execute(
            "DELETE FROM silent_channels WHERE guild_id = ? AND channel_id = ?",
            (guild_id, channel_id),
        )
      await db.commit()

  async def get_silent_map(self) -> Dict[int, set]:
    async with self._connect() as db:
      out: Dict[int, set] = {}
      async with db.execute("SELECT guild_id, channel_id FROM silent_channels") as cur:
        async for row in cur:
          out.setdefault(int(row["guild_id"]), set()).add(int(row["channel_id"]))
      return out

  async def get_persona_culture(self, guild_id: int):
    async with self._connect() as db:
      await db.execute(
          "CREATE TABLE IF NOT EXISTS persona_culture ("
          " guild_id INTEGER PRIMARY KEY, notes_json TEXT, updated_at TEXT)"
      )
      await db.commit()
      async with db.execute("SELECT notes_json FROM persona_culture WHERE guild_id = ?", (guild_id,)) as cur:
        row = await cur.fetchone()
        return row[0] if row else None

  async def set_persona_culture(self, guild_id: int, notes_json: str) -> None:
    async with self._connect() as db:
      await db.execute(
          "CREATE TABLE IF NOT EXISTS persona_culture ("
          " guild_id INTEGER PRIMARY KEY, notes_json TEXT, updated_at TEXT)"
      )
      await db.execute(
          "INSERT INTO persona_culture (guild_id, notes_json, updated_at) VALUES (?,?,datetime('now')) "
          "ON CONFLICT(guild_id) DO UPDATE SET notes_json=excluded.notes_json, updated_at=datetime('now')",
          (guild_id, notes_json),
      )
      await db.commit()

  async def get_flag(self, key: str, default: str = "") -> str:
    async with self._connect() as db:
      async with db.execute("SELECT flag_value FROM bot_flags WHERE flag_key = ?", (key,)) as cur:
        row = await cur.fetchone()
        return str(row["flag_value"]) if row else default

  async def get_flags_with_prefix(self, prefix: str) -> Dict[str, str]:
    """All flags whose key starts with `prefix`, without a LIKE wildcard injection surface."""
    async with self._connect() as db:
      async with db.execute(
          "SELECT flag_key, flag_value FROM bot_flags WHERE substr(flag_key, 1, ?) = ?",
          (len(prefix), prefix),
      ) as cur:
        return {r["flag_key"]: str(r["flag_value"]) async for r in cur}

  async def set_flag(self, key: str, value: str):
    async with self._connect() as db:
      await db.execute(
          """
          INSERT INTO bot_flags (flag_key, flag_value, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP)
          ON CONFLICT(flag_key) DO UPDATE SET flag_value = excluded.flag_value, updated_at = CURRENT_TIMESTAMP
          """,
          (key, str(value)),
      )
      await db.commit()

  async def add_gif_url(self, url: str, action: str = "", source: str = "", sapphic: bool = False):
    if not url:
      return
    async with self._connect() as db:
      await db.execute(
          "INSERT OR IGNORE INTO gif_pool (url, action, source, sapphic) VALUES (?, ?, ?, ?)",
          (url, action[:24], source[:24], 1 if sapphic else 0),
      )
      await db.execute(
          "DELETE FROM gif_pool WHERE rowid NOT IN (SELECT rowid FROM gif_pool ORDER BY rowid DESC LIMIT 600)"
      )
      await db.commit()

  async def get_random_gif_urls(self, action: str, sapphic: bool, limit: int = 6) -> List[str]:
    async with self._connect() as db:
      async with db.execute(
          "SELECT url FROM gif_pool WHERE action = ? AND sapphic = ? ORDER BY RANDOM() LIMIT ?",
          (action[:24], 1 if sapphic else 0, limit),
      ) as cur:
        return [r["url"] for r in [x async for x in cur]]

  async def add_admin_memory(self, guild_id: int, channel_id: int, topic: str, content: str, author_id: int = 0):
    async with self._connect() as db:
      await db.execute(
          "INSERT INTO admin_memory (guild_id, channel_id, topic, content, author_id) VALUES (?, ?, ?, ?, ?)",
          (guild_id, channel_id, topic[:80], content[:800], author_id),
      )
      await db.commit()

  async def read_admin_memory(self, guild_id: int, query: str, limit: int = 4) -> List[Dict[str, Any]]:
    """Callers MUST pass angel.context_acl.require_admin_context first."""
    async with self._connect() as db:
      db.row_factory = aiosqlite.Row
      async with db.execute(
          "SELECT topic, content, channel_id FROM admin_memory WHERE guild_id = ? "
          "AND (topic LIKE ? ESCAPE '\\' OR content LIKE ? ESCAPE '\\') ORDER BY id DESC LIMIT ?",
          (guild_id, f"%{_like_escape(query[:60])}%", f"%{_like_escape(query[:60])}%", limit),
      ) as cur:
        rows = [dict(r) async for r in cur]
        if rows:
          return rows
      async with db.execute(
          "SELECT topic, content, channel_id FROM admin_memory WHERE guild_id = ? ORDER BY id DESC LIMIT 80",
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

  async def add_usage(self, day: str, in_tokens: int, out_tokens: int, cost: float, blocked: bool = False) -> float:
    async with self._connect() as db:
      await db.execute(
          """INSERT INTO llm_usage (day, calls, input_tokens, output_tokens, cost_usd, blocked)
             VALUES (?, 1, ?, ?, ?, ?)
             ON CONFLICT(day) DO UPDATE SET
               calls = llm_usage.calls + 1,
               input_tokens = llm_usage.input_tokens + excluded.input_tokens,
               output_tokens = llm_usage.output_tokens + excluded.output_tokens,
               cost_usd = llm_usage.cost_usd + excluded.cost_usd,
               blocked = llm_usage.blocked + excluded.blocked""",
          (day, in_tokens, out_tokens, cost, 1 if blocked else 0),
      )
      await db.commit()
      async with db.execute("SELECT cost_usd FROM llm_usage WHERE day = ?", (day,)) as cur:
        row = await cur.fetchone()
        return float(row["cost_usd"]) if row else 0.0

  async def day_cost(self, day: str) -> float:
    async with self._connect() as db:
      async with db.execute("SELECT cost_usd FROM llm_usage WHERE day = ?", (day,)) as cur:
        row = await cur.fetchone()
        return float(row["cost_usd"]) if row else 0.0

  async def set_state_value(self, key: str, value: Any):
    import json as _json

    async with self._connect() as db:
      await db.execute(
          """INSERT INTO state (key, value, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP)
             ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = CURRENT_TIMESTAMP""",
          (key, _json.dumps(value)),
      )
      await db.commit()

  async def get_state_value(self, key: str, default: Any = None) -> Any:
    import json as _json

    async with self._connect() as db:
      async with db.execute("SELECT value FROM state WHERE key = ?", (key,)) as cur:
        row = await cur.fetchone()
        return _json.loads(row["value"]) if row else default
