"""Saved playlists: multi-track rows, case-insensitive load, and the v6 migration."""

import asyncio
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from angel.database import BotDatabase
from angel.voice_engine import GuildQueue
from cogs.music import Music


def _db():
    return BotDatabase(Path(tempfile.mkdtemp(prefix="angel_pl_")) / "db.sqlite")


class PlaylistStoreTest(unittest.TestCase):
    def test_save_multiple_tracks_preserves_all_in_order(self):
        async def run():
            db = _db()
            await db.initialize()
            try:
                for name, query in (("Chill", "song1"), ("chill", "song2"), ("CHILL", "song3")):
                    self.assertTrue(await db.save_playlist_track(1, name, query, 9))
                return await db.get_saved_playlists(1)
            finally:
                await db.close()

        rows = asyncio.run(run())
        self.assertEqual([r["name"] for r in rows], ["chill", "chill", "chill"])
        self.assertEqual([r["query"] for r in rows], ["song1", "song2", "song3"])

    def test_save_playlist_enforces_track_cap(self):
        async def run():
            db = _db()
            await db.initialize()
            try:
                for i in range(db.MAX_PLAYLIST_TRACKS):
                    self.assertTrue(await db.save_playlist_track(1, "cap", f"s{i}", 9))
                self.assertFalse(await db.save_playlist_track(1, "cap", "overflow", 9))
                return await db.get_saved_playlists(1)
            finally:
                await db.close()

        rows = asyncio.run(run())
        self.assertEqual(len(rows), 50)

    def test_delete_playlist_removes_all_tracks_case_insensitively(self):
        async def run():
            db = _db()
            await db.initialize()
            try:
                for query in ("song1", "song2", "song3"):
                    await db.save_playlist_track(1, "Chill", query, 9)
                removed = await db.delete_playlist_track(1, "CHILL")
                return removed, await db.get_saved_playlists(1)
            finally:
                await db.close()

        removed, rows = asyncio.run(run())
        self.assertTrue(removed)
        self.assertEqual(rows, [])

    def test_migration_v5_to_v6_preserves_legacy_rows_and_allows_multi_track(self):
        path = Path(tempfile.mkdtemp(prefix="angel_pl_legacy_")) / "db.sqlite"
        legacy = sqlite3.connect(path)
        legacy.executescript(
            """
            CREATE TABLE saved_playlists (
                guild_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                query TEXT NOT NULL,
                added_by INTEGER NOT NULL,
                PRIMARY KEY (guild_id, name)
            );
            INSERT INTO saved_playlists VALUES (1, 'Chill', 'song1', 9);
            INSERT INTO saved_playlists VALUES (1, 'Lofi', 'song2', 9);
            PRAGMA user_version = 5;
            """
        )
        legacy.commit()
        legacy.close()

        async def run():
            db = BotDatabase(path)
            await db.initialize()
            try:
                rows = await db.get_saved_playlists(1)
                added = await db.save_playlist_track(1, "Chill", "song3", 9)
                async with db._connect() as conn:
                    async with conn.execute("PRAGMA user_version") as cur:
                        version = (await cur.fetchone())[0]
                return rows, added, version
            finally:
                await db.close()

        rows, added, version = asyncio.run(run())
        self.assertEqual({r["name"] for r in rows}, {"chill", "lofi"})
        self.assertTrue(added)
        self.assertGreaterEqual(version, 6)


class PlaylistLoadTest(unittest.TestCase):
    def test_playlist_load_is_case_insensitive(self):
        bot = MagicMock()
        bot.db.get_saved_playlists = AsyncMock(
            return_value=[{"name": "chill", "query": "song1"}, {"name": "chill", "query": "song2"}]
        )
        cog = Music(bot)
        interaction = MagicMock()
        interaction.guild.id = 1
        interaction.guild.voice_client = None
        interaction.channel_id = 5
        interaction.response.defer = AsyncMock()
        interaction.followup.send = AsyncMock()
        channel = MagicMock()

        with patch.object(Music, "_require_voice", AsyncMock(return_value=channel)), \
             patch.object(cog.engine, "ensure_connected", AsyncMock()), \
             patch.object(cog.engine, "enqueue", AsyncMock()) as enqueue, \
             patch.object(cog.engine, "start", AsyncMock()), \
             patch.object(cog.engine, "state", MagicMock(return_value=GuildQueue())):
            asyncio.run(Music.playlist.callback(cog, interaction, MagicMock(value="load"), name="Chill"))

        self.assertEqual(enqueue.await_count, 2)
        self.assertEqual([c.args[1] for c in enqueue.await_args_list], ["song1", "song2"])


if __name__ == "__main__":
    unittest.main()
