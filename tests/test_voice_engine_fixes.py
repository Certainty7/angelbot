"""MusicEngine stop/play serialization and loop failure recovery."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from angel.voice_engine import MusicEngine, Track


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


def _track(url="https://example.com/stream"):
    return Track(title="song", stream_url=url, duration=10.0, source="test")


class StopLockTest(unittest.TestCase):
    def test_stop_waits_for_guild_lock_during_play_next(self):
        guild, voice = _guild()
        engine = MusicEngine(MagicMock())
        state = engine.state(guild.id)
        state.tracks.append(_track())

        entered = asyncio.Event()
        release = asyncio.Event()
        order = []

        async def gated_dave(_voice):
            entered.set()
            await release.wait()
            return {}

        async def fake_play_next(g):
            async with engine._guild_lock(g.id):
                return await engine._play_next_locked(g)

        engine._wait_for_dave = gated_dave
        engine._make_source = MagicMock(return_value=(MagicMock(), 0))
        engine._watch_audio = MagicMock()
        engine._notify = AsyncMock()
        voice.disconnect = AsyncMock(side_effect=lambda **kw: order.append("disconnect"))

        async def run():
            play = asyncio.create_task(fake_play_next(guild))
            await entered.wait()
            stop = asyncio.create_task(engine.stop(guild))
            await asyncio.sleep(0.05)
            self.assertFalse(state.tracks == [] and state.current is None and "disconnect" in order,
                             "stop cleared state or disconnected while play held the lock")
            release.set()
            await play
            await stop

        with patch("angel.voice_engine.validate_extracted_stream_url", AsyncMock()):
            asyncio.run(run())

        self.assertIsNone(state.current)
        self.assertEqual(len(state.tracks), 0)
        self.assertEqual(order, ["disconnect"])


class LoopFailureTest(unittest.TestCase):
    def _engine(self):
        engine = MusicEngine(MagicMock())
        engine._wait_for_dave = AsyncMock(return_value={})
        engine._schedule_advance = MagicMock()
        engine._watch_audio = MagicMock()
        engine._notify = AsyncMock()
        return engine

    def test_looped_track_permission_error_clears_current_and_disables_loop(self):
        guild, _voice = _guild()
        engine = self._engine()
        state = engine.state(guild.id)
        state.loop = True
        state.tracks.append(_track())

        with patch("angel.voice_engine.validate_extracted_stream_url",
                   AsyncMock(side_effect=PermissionError("blocked"))) as validate:
            self.assertIsNone(asyncio.run(engine.play_next(guild)))
            self.assertIsNone(state.current)
            self.assertFalse(state.loop)
            self.assertIsNone(asyncio.run(engine.play_next(guild)))
        self.assertEqual(validate.await_count, 1)

    def test_looped_track_voice_play_error_clears_current_and_disables_loop(self):
        guild, voice = _guild()
        engine = self._engine()
        state = engine.state(guild.id)
        state.loop = True
        state.tracks.append(_track())
        source = MagicMock()
        engine._make_source = MagicMock(return_value=(source, 0))
        voice.play.side_effect = RuntimeError("ffmpeg died")

        with patch("angel.voice_engine.validate_extracted_stream_url", AsyncMock()):
            self.assertIsNone(asyncio.run(engine.play_next(guild)))
            self.assertIsNone(state.current)
            self.assertFalse(state.loop)
            self.assertIsNone(asyncio.run(engine.play_next(guild)))
        source.cleanup.assert_called_once()

    def test_non_looped_failed_track_advances_to_next_queued_track(self):
        guild, _voice = _guild()
        engine = self._engine()
        state = engine.state(guild.id)
        bad, good = _track("https://example.com/bad"), _track("https://example.com/good")
        state.tracks.extend([bad, good])
        source = MagicMock()
        engine._make_source = MagicMock(return_value=(source, 0))

        with patch("angel.voice_engine.validate_extracted_stream_url",
                   AsyncMock(side_effect=[PermissionError("blocked"), None])):
            self.assertIsNone(asyncio.run(engine.play_next(guild)))
            self.assertIsNone(state.current)
            self.assertIs(asyncio.run(engine.play_next(guild)), good)
        self.assertIs(state.current, good)


if __name__ == "__main__":
    unittest.main()
