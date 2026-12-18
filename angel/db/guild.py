"""Guild settings, moderation warnings, silence map, quotas, and operational counters."""

from datetime import datetime, timezone
import json
from typing import Any, Dict, List, Optional, Tuple

import aiosqlite


class GuildMixin:
  """Server settings, moderation records, quotas, and usage counters."""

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
    async with self._connect() as db:
      await db.execute(
          """INSERT INTO state (key, value, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP)
             ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = CURRENT_TIMESTAMP""",
          (key, json.dumps(value)),
      )
      await db.commit()

  async def get_state_value(self, key: str, default: Any = None) -> Any:
    async with self._connect() as db:
      async with db.execute("SELECT value FROM state WHERE key = ?", (key,)) as cur:
        row = await cur.fetchone()
        return json.loads(row["value"]) if row else default
