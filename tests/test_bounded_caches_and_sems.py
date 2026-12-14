"""Bounded cache types survive cleanup and harem mutations; FFmpeg semaphores are weak."""

import asyncio
import gc
import tempfile
import unittest
import weakref
from pathlib import Path
from types import MethodType, SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from angel.cache import BoundedDict, BoundedTTLCache, cooldown_map
from angel.client import AngelDiscordBot
from angel.media_pipeline import common, maintenance
from angel.router import commands

REPO = Path(__file__).resolve().parent.parent


class MaintenanceCacheTest(unittest.TestCase):
    def test_maintenance_cleanup_preserves_xp_cooldowns_bounded_type(self):
        bot = MagicMock()
        bot.db = None
        bot.xp_cooldowns = cooldown_map()
        import time
        bot.xp_cooldowns[1] = time.monotonic()
        bot.xp_cooldowns[2] = time.monotonic() - 120.0
        bot.social_url_cooldowns = BoundedDict(10)
        bot.spam_tracker = BoundedDict(10)
        bot.user_locks = {}

        with tempfile.TemporaryDirectory(prefix="angel_maint_") as tmp, \
             patch.object(maintenance.tempfile, "gettempdir", return_value=tmp), \
             patch.object(maintenance, "get_bot", return_value=bot):
            asyncio.run(maintenance.perform_storage_cleanup(deep=False))

        self.assertIsInstance(bot.xp_cooldowns, BoundedTTLCache)
        self.assertIn(1, bot.xp_cooldowns)
        self.assertNotIn(2, bot.xp_cooldowns)


class HaremCacheTest(unittest.TestCase):
    def _fake_bot(self):
        bot = SimpleNamespace(
            harem_cache=BoundedDict(10000),
            db=SimpleNamespace(get_all_harem_members=AsyncMock(
                return_value={5: {"custom_title": "x", "display_name": "member"}}
            )),
        )
        bot.harem_cache[99] = {"custom_title": "old"}
        return bot

    def test_refresh_harem_cache_preserves_bounded_dict_in_place(self):
        bot = self._fake_bot()
        cache = bot.harem_cache
        result = asyncio.run(AngelDiscordBot.refresh_harem_cache(bot))
        self.assertIs(result, cache)
        self.assertIs(bot.harem_cache, cache)
        self.assertIsInstance(bot.harem_cache, BoundedDict)
        self.assertNotIn(99, bot.harem_cache)
        self.assertIn(5, bot.harem_cache)

    def test_owner_and_router_harem_mutations_preserve_bounded_dict(self):
        bot = self._fake_bot()
        bot.refresh_harem_cache = MethodType(AngelDiscordBot.refresh_harem_cache, bot)

        with patch.object(commands, "safe_reply_proxy", AsyncMock()):
            asyncio.run(commands._handle_sovereign_owner_commands(
                bot, MagicMock(), MagicMock(), MagicMock(), None, "اعرضي الحريم", "اعرضي الحريم"
            ))
        self.assertIsInstance(bot.harem_cache, BoundedDict)

        # No source path replaces the cache with a plain dict any more.
        for relative in ("cogs/owner.py", "angel/router/commands.py", "angel/router/triggers.py"):
            source = (REPO / relative).read_text(encoding="utf-8")
            self.assertNotIn("harem_cache = await", source, relative)


class FfmpegSemaphoreTest(unittest.TestCase):
    def test_ffmpeg_semaphores_use_weak_key_dict_and_release_closed_loops(self):
        self.assertIsInstance(common._FFMPEG_SEMS, weakref.WeakKeyDictionary)
        baseline = len(common._FFMPEG_SEMS)

        loop = asyncio.new_event_loop()
        sem = loop.run_until_complete(_get_sem())
        self.assertIsNotNone(sem)
        self.assertEqual(len(common._FFMPEG_SEMS), baseline + 1)
        loop.close()
        del loop
        gc.collect()
        self.assertEqual(len(common._FFMPEG_SEMS), baseline)


async def _get_sem():
    return common._get_ffmpeg_semaphore()


if __name__ == "__main__":
    unittest.main()
