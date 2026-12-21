"""Guild saved-playlists storage."""

from typing import Any, Dict, List

import aiosqlite


class PlaylistsMixin:
  """Named playlists per guild with a bounded track cap."""

  MAX_PLAYLIST_TRACKS = 50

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
