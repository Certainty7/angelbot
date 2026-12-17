"""Reliability fixes: voice auto-advance race, rolling-context cap, /rank XP, metrics import."""

import asyncio
import math
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from angel.client import AngelDiscordBot
from angel.database import BotDatabase
from angel.db.community import xp_for_next_level
from angel.voice_engine import MusicEngine, Track

REPO = Path(__file__).resolve().parent.parent


def _guild():
    guild = MagicMock()
    guild.id = 1
    voice = MagicMock()
    voice.is_connected.return_value = True
    voice.is_playing.return_value = False
    voice.is_paused.return_value = False
    voice.disconnect = AsyncMock()
    guild.voice_client = voice
    return guild, voice


def _track(url):
    return Track(title="song", stream_url=url, duration=10.0, source="test")


def _engine():
    engine = MusicEngine(MagicMock())
    engine._wait_for_dave = AsyncMock(return_value={})
    engine._schedule_advance = MagicMock()
    engine._watch_audio = MagicMock()
    engine._notify = AsyncMock()
    return engine


class VoiceAutoAdvanceRaceTest(unittest.TestCase):
    """A delayed auto-advance must not dequeue a track another play/skip already started."""

    def test_play_next_returns_without_popping_while_audio_is_playing(self):
        guild, voice = _guild()
        voice.is_playing.return_value = True
        engine = _engine()
        state = engine.state(guild.id)
        active, queued = _track("https://example.com/active"), _track("https://example.com/queued")
        state.current = active
        state.tracks.append(queued)
        engine._make_source = MagicMock(return_value=(MagicMock(), 0))

        with patch("angel.voice_engine.validate_extracted_stream_url", AsyncMock()) as validate:
            result = asyncio.run(engine.play_next(guild))

        self.assertIs(result, active)
        self.assertIs(state.current, active)
        self.assertEqual(list(state.tracks), [queued], "the advance drained the queue")
        validate.assert_not_awaited()
        engine._make_source.assert_not_called()
        voice.play.assert_not_called()
        engine._schedule_advance.assert_not_called()

    def test_already_playing_error_requeues_the_popped_track(self):
        guild, voice = _guild()
        voice.play.side_effect = RuntimeError("Already playing audio.")
        engine = _engine()
        state = engine.state(guild.id)
        active, popped, later = (
            _track("https://example.com/active"),
            _track("https://example.com/popped"),
            _track("https://example.com/later"),
        )
        state.current = active
        state.tracks.extend([popped, later])
        source = MagicMock()
        engine._make_source = MagicMock(return_value=(source, 0))

        with patch("angel.voice_engine.validate_extracted_stream_url", AsyncMock()):
            result = asyncio.run(engine.play_next(guild))

        self.assertIs(result, active, "the playing track must stay current, not be nulled")
        self.assertIs(state.current, active)
        self.assertEqual(list(state.tracks), [popped, later], "the popped track was discarded")
        source.cleanup.assert_called_once()
        engine._schedule_advance.assert_not_called()

    def test_already_playing_with_loop_does_not_duplicate_the_track(self):
        guild, voice = _guild()
        voice.play.side_effect = RuntimeError("Already playing audio.")
        engine = _engine()
        state = engine.state(guild.id)
        looped = _track("https://example.com/looped")
        state.loop = True
        state.current = looped
        engine._make_source = MagicMock(return_value=(MagicMock(), 0))

        with patch("angel.voice_engine.validate_extracted_stream_url", AsyncMock()):
            result = asyncio.run(engine.play_next(guild))

        self.assertIs(result, looped)
        self.assertIs(state.current, looped)
        self.assertEqual(list(state.tracks), [], "the looped track was queued a second time")
        self.assertTrue(state.loop)

    def test_start_does_not_pop_while_audio_is_playing(self):
        guild, voice = _guild()
        voice.is_playing.return_value = True
        engine = _engine()
        state = engine.state(guild.id)
        active, queued = _track("https://example.com/active"), _track("https://example.com/queued")
        state.current = active
        state.tracks.append(queued)

        result = asyncio.run(engine.start(guild))

        self.assertIs(result, active)
        self.assertIs(state.current, active)
        self.assertEqual(list(state.tracks), [queued])
        voice.play.assert_not_called()


class ContextCapTest(unittest.TestCase):
    """Rolling prompt rows are hard-capped so a summarisation outage cannot grow them forever."""

    def test_get_context_data_returns_only_the_latest_50_rows_chronologically(self):
        async def scenario():
            fd, path = tempfile.mkstemp(suffix=".db")
            os.close(fd)
            db = BotDatabase(path)
            try:
                await db.initialize()
                for i in range(30):
                    await db.add_exchange(1, 42, f"u{i}", f"r{i}")
                _, messages = await db.get_context_data(1, 42)
                return messages
            finally:
                await db.close()
                os.unlink(path)

        messages = asyncio.run(scenario())

        self.assertEqual(len(messages), 50)
        ids = [m["id"] for m in messages]
        self.assertEqual(ids, sorted(ids), "rows must stay chronological")
        self.assertEqual(messages[0]["content"], "u5")
        self.assertEqual(messages[-1]["content"], "r29")


class SummarizeWarningTest(unittest.TestCase):
    def test_background_summarize_failure_is_logged_as_a_warning(self):
        class Locks(dict):
            def __missing__(self, key):
                lock = asyncio.Lock()
                self[key] = lock
                return lock

        bot = AngelDiscordBot.__new__(AngelDiscordBot)
        bot.user_locks = Locks()
        bot.db = MagicMock()
        bot.db.get_context_data = AsyncMock(side_effect=RuntimeError("model down"))
        bot.ai = MagicMock()

        with self.assertLogs("Angel", level="WARNING") as logs:
            asyncio.run(bot._background_summarize_user(42, 1))

        self.assertTrue(
            any("background summarize" in line and "model down" in line for line in logs.output),
            logs.output,
        )


class XpNextLevelTest(unittest.TestCase):
    def test_level_one_needs_100_xp_not_400(self):
        self.assertEqual(xp_for_next_level(1), 100)
        self.assertEqual(xp_for_next_level(2), 400)
        self.assertEqual(xp_for_next_level(3), 900)
        self.assertEqual(xp_for_next_level(10), 10000)

    def test_helper_inverts_the_level_formula(self):
        for lvl in range(1, 9):
            xp = xp_for_next_level(lvl)
            self.assertEqual(int(0.1 * math.sqrt(xp)) + 1, lvl + 1)
            self.assertEqual(int(0.1 * math.sqrt(xp - 1)) + 1, lvl)

    def test_rank_surfaces_use_the_shared_helper(self):
        xp_profile = (REPO / "cogs" / "xp_profile.py").read_text(encoding="utf-8")
        router = (REPO / "angel" / "router" / "commands.py").read_text(encoding="utf-8")
        self.assertIn("xp_for_next_level(lvl)", xp_profile)
        self.assertIn("xp_for_next_level(lvl)", router)
        self.assertNotIn("((lvl + 1) / 0.1)", xp_profile)
        self.assertNotIn("((lvl) / 0.1)", router)


class MetricsScriptImportTest(unittest.TestCase):
    """`python tools/metrics.py` from the repo root must not need PYTHONPATH=. ."""

    def test_metrics_imports_with_only_tools_on_sys_path(self):
        code = (
            "import importlib.util, sys\n"
            "sys.path = [p for p in sys.path if p not in ('', '.')]\n"
            "sys.path.insert(0, 'tools')\n"
            "spec = importlib.util.spec_from_file_location('metrics_as_script', 'tools/metrics.py')\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "spec.loader.exec_module(mod)\n"
            "print(mod.DB)\n"
        )
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=REPO,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
