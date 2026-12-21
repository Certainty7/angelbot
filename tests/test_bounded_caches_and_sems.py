"""Bounded cache types survive cleanup; FFmpeg semaphores are weak."""

import asyncio
import gc
import tempfile
import time
import unittest
import weakref
from unittest.mock import MagicMock, patch

from angel.cache import BoundedDict, WeakLockMap
from angel.media_pipeline import common, maintenance


class MaintenanceCacheTest(unittest.TestCase):
    def test_maintenance_cleanup_trims_stale_social_url_cooldowns(self):
        bot = MagicMock()
        bot.db = None
        bot.social_url_cooldowns = BoundedDict(10)
        bot.social_url_cooldowns["fresh"] = time.monotonic()
        bot.social_url_cooldowns["stale"] = time.monotonic() - 120.0
        bot.spam_tracker = BoundedDict(10)
        bot.spam_tracker[1] = 1
        bot.user_locks = WeakLockMap()
        held_lock = bot.user_locks[5]

        with tempfile.TemporaryDirectory(prefix="angel_maint_") as tmp, \
             patch.object(maintenance.tempfile, "gettempdir", return_value=tmp), \
             patch.object(maintenance, "get_bot", return_value=bot):
            asyncio.run(maintenance.perform_storage_cleanup(deep=False))

        self.assertIn("fresh", bot.social_url_cooldowns)
        self.assertNotIn("stale", bot.social_url_cooldowns)
        self.assertEqual(len(bot.spam_tracker), 0)
        self.assertIs(bot.user_locks[5], held_lock, "maintenance must not pop live locks")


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
