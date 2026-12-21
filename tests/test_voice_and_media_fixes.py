"""Offline regressions for Instagram fallback, SoundCloud HLS, DAVE and Spotify."""
import asyncio
import inspect
import io
import json
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import discord
from PIL import Image as PILImage

from angel import audio_source, events, media
from angel.media_pipeline import common as common_mod
from angel.voice_engine import MusicEngine, Track
from cogs.music import Music

ROOT = Path(__file__).resolve().parents[1]


def _jpeg_bytes(size: int) -> bytes:
    buf = io.BytesIO()
    PILImage.new("RGB", (size, size), (120, 80, 40)).save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def _spotify_payload(entity: dict) -> dict:
    return {"props": {"pageProps": {"state": {"data": {"entity": entity}}}}}


def _spotify_embed_html(payload: dict) -> str:
    return (
        "<html><head></head><body><script id=\"__NEXT_DATA__\" type=\"application/json\">"
        + json.dumps(payload)
        + "</script></body></html>"
    )


class InstagramFallbackTest(unittest.TestCase):
    def test_login_wall_share_never_scrapes_sprites(self):
        shell = (
            '<html><head><title>Instagram</title></head><body>'
            '<img src="https://static.cdninstagram.com/rsrc.php/yr/r/sprite1.webp">'
            '<img src="https://static.cdninstagram.com/rsrc.php/yj/r/sprite2.webp">'
            "</body></html>"
        )

        async def run():
            with patch.object(media, "get_shared_http_session", AsyncMock(return_value=object())), \
                 patch.object(media, "safe_fetch_response", AsyncMock(
                     return_value=("https://www.instagram.com/share/abc/", 200, "text/html", shell.encode())
                 )), \
                 patch.object(media, "_download_photo_slides", AsyncMock(return_value=[])) as download:
                slides = await media._fallback_photo_slides(
                    "https://www.instagram.com/share/abc/", 1024 * 1024
                )
            return slides, download

        slides, download = asyncio.run(run())
        self.assertEqual(slides, [])
        download.assert_not_awaited()

    def test_meta_placeholder_and_raw_html_sprites_are_ignored(self):
        page = (
            '<html><head><meta property="og:image" '
            'content="https://static.cdninstagram.com/rsrc.php/v4/yD/r/brand.png">'
            '</head><body><img src="https://example.com/photo.jpg"></body></html>'
        )

        async def run():
            with patch.object(media, "get_shared_http_session", AsyncMock(return_value=object())), \
                 patch.object(media, "safe_fetch_response", AsyncMock(
                     return_value=("https://www.tiktok.com/@u/photo/1", 200, "text/html", page.encode())
                 )), \
                 patch.object(media, "_download_photo_slides", AsyncMock(return_value=[])) as download:
                slides = await media._fallback_photo_slides(
                    "https://www.tiktok.com/@u/photo/1", 1024 * 1024
                )
            return slides, download

        slides, download = asyncio.run(run())
        self.assertEqual(slides, [])
        download.assert_not_awaited()

    def test_embed_extracts_only_real_cdn_media(self):
        embed = (
            '<html><head><meta property="og:image" '
            'content="https://static.cdninstagram.com/rsrc.php/v4/yD/r/brand.png"></head><body>'
            '<img class="EmbeddedMediaImage" '
            'src="https://scontent.cdninstagram.com/v/t51/photo.jpg?x=1&amp;y=2">'
            '<img class="EmbeddedMediaImage" '
            'src="https://static.cdninstagram.com/rsrc.php/yr/r/sprite.webp">'
            "</body></html>"
        )

        async def run():
            with patch.object(media, "get_shared_http_session", AsyncMock(return_value=object())), \
                 patch.object(media, "safe_fetch_response", AsyncMock(
                     return_value=(
                         "https://www.instagram.com/p/ABC123/embed/captioned/?_fb_noscript=1",
                         200,
                         "text/html",
                         embed.encode(),
                     )
                 )) as fetch, \
                 patch.object(media, "_is_safe_public_http_url", lambda _u: True), \
                 patch.object(media, "_download_photo_slides", AsyncMock(
                     return_value=[(b"image", "slide_1.jpg")]
                 )) as download:
                slides = await media._fallback_photo_slides(
                    "https://www.instagram.com/p/ABC123/", 1024 * 1024
                )
            return slides, fetch, download

        slides, fetch, download = asyncio.run(run())
        self.assertEqual(slides, [(b"image", "slide_1.jpg")])
        self.assertEqual(fetch.await_args.args[0],
                         "https://www.instagram.com/p/ABC123/embed/captioned/?_fb_noscript=1")
        self.assertEqual(fetch.await_args.kwargs["allowed_domains"], ("instagram.com", "www.instagram.com"))
        urls = download.await_args.args[0]
        self.assertEqual(urls, ["https://scontent.cdninstagram.com/v/t51/photo.jpg?x=1&y=2"])

    def test_share_page_canonical_link_resolves_shortcode(self):
        share_page = (
            '<html><head><link rel="canonical" href="https://www.instagram.com/p/SHARE123/">'
            "</head><body>login</body></html>"
        )
        embed = (
            '<html><body><img class="EmbeddedMediaImage" '
            'src="https://scontent.cdninstagram.com/v/t51/real.jpg"></body></html>'
        )

        async def run():
            fetch = AsyncMock(side_effect=[
                ("https://www.instagram.com/share/abc/", 200, "text/html", share_page.encode()),
                ("https://www.instagram.com/p/SHARE123/embed/captioned/?_fb_noscript=1",
                 200, "text/html", embed.encode()),
            ])
            with patch.object(media, "get_shared_http_session", AsyncMock(return_value=object())), \
                 patch.object(media, "safe_fetch_response", fetch), \
                 patch.object(media, "_is_safe_public_http_url", lambda _u: True), \
                 patch.object(media, "_download_photo_slides", AsyncMock(
                     return_value=[(b"ok", "slide_1.jpg")]
                 )) as download:
                slides = await media._fallback_photo_slides(
                    "https://www.instagram.com/share/abc/", 1024 * 1024
                )
            return slides, fetch, download

        slides, fetch, download = asyncio.run(run())
        self.assertEqual(len(slides), 1)
        self.assertIn("/p/SHARE123/embed/captioned/", fetch.await_args_list[1].args[0])
        download.assert_awaited_once()

    def test_download_photo_slides_rejects_small_images(self):
        small = _jpeg_bytes(100)
        large = _jpeg_bytes(320)
        urls = ["https://cdn.example/small.jpg", "https://cdn.example/large.jpg"]

        async def fake_fetch(url, **_kwargs):
            body = small if url.endswith("small.jpg") else large
            return url, 200, "image/jpeg", body

        async def run():
            with patch.object(common_mod, "get_shared_http_session", AsyncMock(return_value=object())), \
                 patch.object(common_mod, "safe_fetch_response", AsyncMock(side_effect=fake_fetch)):
                return await common_mod._download_photo_slides(urls, 2 * 1024 * 1024, "slide")

        slides = asyncio.run(run())
        self.assertEqual(len(slides), 1)
        self.assertEqual(slides[0][1], "slide_2.jpg")


class SoundCloudAndResolverTest(unittest.TestCase):
    def test_default_hls_host_is_exact_and_lookalikes_are_rejected(self):
        import angel.net as net

        async def public_dns(_host, _port):
            return ["93.184.216.34"]

        async def run():
            good = "https://playback.media-streaming.soundcloud.cloud/1/a/playlist.m3u8"
            self.assertEqual(await net.validate_extracted_stream_url(good, resolver_fn=public_dns), good)
            for bad in (
                "https://evil.soundcloud.cloud/1/a/playlist.m3u8",
                "https://playback.media-streaming.soundcloud.cloud.evil.com/1/a/playlist.m3u8",
            ):
                with self.subTest(url=bad):
                    with self.assertRaises(PermissionError):
                        await net.validate_extracted_stream_url(bad, resolver_fn=public_dns)

        asyncio.run(run())

    def test_mobile_hosts_are_trusted_audio_urls(self):
        for url in (
            "https://m.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://m.soundcloud.com/forss/flickermood",
        ):
            self.assertTrue(audio_source.is_trusted_audio_url(url))
        for url in (
            "https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT",
            "https://m.youtube.com.evil.com/watch?v=x",
        ):
            self.assertFalse(audio_source.is_trusted_audio_url(url))

    def test_permission_error_becomes_resolve_error(self):
        async def run():
            info = {
                "title": "song", "url": "https://playback.media-streaming.soundcloud.cloud/x.m3u8",
                "webpage_url": "", "duration": 30.0, "ext": "mp3",
                "uploader": "", "http_headers": {},
            }
            with patch.object(audio_source, "_run_ytdlp", AsyncMock(return_value=json.dumps(info))), \
                 patch.object(audio_source, "_is_safe_public_http_url", lambda _u: True), \
                 patch.object(audio_source, "validate_extracted_stream_url",
                              AsyncMock(side_effect=PermissionError("Rejected HLS manifest"))):
                with self.assertRaises(audio_source.ResolveError) as ctx:
                    await audio_source.resolve(
                        "https://soundcloud.com/forss/flickermood", timeout=1.0
                    )
            return str(ctx.exception)

        message = asyncio.run(run())
        self.assertIn("مصدر البث غير موثوق", message)
        self.assertNotIn("Rejected HLS manifest", message)

    def test_resolve_target_converts_permission_error(self):
        info = {
            "title": "song", "url": "https://cdn.example/x.m3u8",
            "webpage_url": "", "duration": 30.0, "ext": "mp3",
            "uploader": "", "http_headers": {},
        }

        async def run():
            with patch.object(audio_source, "_run_ytdlp", AsyncMock(return_value=json.dumps(info))), \
                 patch.object(audio_source, "validate_extracted_stream_url",
                              AsyncMock(side_effect=PermissionError("blocked"))):
                with self.assertRaises(audio_source.ResolveError) as ctx:
                    await audio_source._resolve_target("scsearch1:test", 1.0)
            return str(ctx.exception)

        self.assertIn("مصدر البث غير موثوق", asyncio.run(run()))

    def test_resolve_best_falls_back_when_candidate_raises_permission_error(self):
        candidates = [
            {
                "title": "song", "duration": 30.0, "url": "https://soundcloud.com/a/b",
                "source": "SoundCloud", "score": 99.0,
            },
            {
                "title": "song", "duration": 30.0, "url": "https://soundcloud.com/a/c",
                "source": "SoundCloud", "score": 50.0,
            },
        ]
        ok_info = {
            "title": "song", "stream_url": "https://cdn.example/audio.webm",
            "webpage_url": "https://soundcloud.com/a/b", "duration": 30.0, "ext": "webm",
            "uploader": "", "http_headers": {},
        }
        audio_source._CACHE.clear()

        async def run():
            with patch.object(audio_source, "_collect_source", AsyncMock(return_value=candidates)), \
                 patch.object(audio_source, "resolve", AsyncMock(
                     side_effect=[PermissionError("blocked"), dict(ok_info)]
                 )):
                return await audio_source.resolve_best("permission fallback test song", timeout=1.0)

        try:
            result = asyncio.run(run())
        finally:
            audio_source._CACHE.clear()
        self.assertEqual(result["stream_url"], "https://cdn.example/audio.webm")

    def test_soundcloud_preview_falls_back_to_full_youtube_track(self):
        preview = {
            "title": "Never Gonna Give You Up",
            "stream_url": "https://cf-preview-media.sndcdn.com/preview/a.mp3",
            "webpage_url": "https://soundcloud.com/a/b", "duration": 30.0, "ext": "mp3",
            "uploader": "", "http_headers": {},
        }
        full = {
            "title": "Never Gonna Give You Up",
            "stream_url": "https://cdn.example/full.webm",
            "webpage_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "duration": 213.0, "ext": "webm", "uploader": "", "http_headers": {},
        }
        candidates = [{
            "title": "Never Gonna Give You Up Rick Astley", "duration": 213.0,
            "url": "https://soundcloud.com/a/b", "source": "SoundCloud", "score": 99.0,
        }]
        youtube_entries = [{
            "title": "Never Gonna Give You Up Rick Astley", "duration": 213.0,
            "webpage_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        }]
        audio_source._CACHE.clear()

        async def run():
            with patch.object(audio_source, "_collect_source", AsyncMock(return_value=candidates)), \
                 patch.object(audio_source, "resolve", AsyncMock(return_value=dict(preview))), \
                 patch.object(audio_source, "_search_entries",
                              AsyncMock(return_value=youtube_entries)) as search, \
                 patch.object(audio_source, "_resolve_target", AsyncMock(return_value=dict(full))) as youtube, \
                 patch.object(audio_source, "YOUTUBE_ENABLED", True):
                result = await audio_source.resolve_best(
                    "Never Gonna Give You Up Rick Astley", timeout=5.0
                )
            return result, search, youtube

        try:
            result, search, youtube = asyncio.run(run())
        finally:
            audio_source._CACHE.clear()
        self.assertEqual(result["stream_url"], "https://cdn.example/full.webm")
        self.assertEqual(result["source"], "YouTube")
        search.assert_awaited_once()
        self.assertEqual(search.await_args.args[:3],
                         ("ytsearch", "Never Gonna Give You Up Rick Astley", 3))
        youtube.assert_awaited_once()
        self.assertEqual(
            youtube.await_args.args[0], "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        )

    def test_soundcloud_preview_used_only_when_youtube_fails(self):
        preview = {
            "title": "Never Gonna Give You Up",
            "stream_url": "https://cf-preview-media.sndcdn.com/preview/a.mp3",
            "webpage_url": "https://soundcloud.com/a/b", "duration": 30.0, "ext": "mp3",
            "uploader": "", "http_headers": {},
        }
        candidates = [{
            "title": "Never Gonna Give You Up Rick Astley", "duration": 213.0,
            "url": "https://soundcloud.com/a/b", "source": "SoundCloud", "score": 99.0,
        }]
        youtube_entries = [{
            "title": "Never Gonna Give You Up Rick Astley", "duration": 213.0,
            "webpage_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        }]
        audio_source._CACHE.clear()

        async def run():
            with patch.object(audio_source, "_collect_source", AsyncMock(return_value=candidates)), \
                 patch.object(audio_source, "resolve", AsyncMock(return_value=dict(preview))), \
                 patch.object(audio_source, "_search_entries",
                              AsyncMock(return_value=youtube_entries)), \
                 patch.object(audio_source, "_resolve_target",
                              AsyncMock(side_effect=audio_source.ResolveError("YouTube down"))) as youtube, \
                 patch.object(audio_source, "YOUTUBE_ENABLED", True):
                result = await audio_source.resolve_best(
                    "Never Gonna Give You Up Rick Astley", timeout=5.0
                )
            return result, youtube

        try:
            result, youtube = asyncio.run(run())
        finally:
            audio_source._CACHE.clear()
        youtube.assert_awaited_once()
        self.assertEqual(result["stream_url"], "https://cf-preview-media.sndcdn.com/preview/a.mp3")
        self.assertEqual(result["source"], "SoundCloud")
        self.assertEqual(result["search_title"], "Never Gonna Give You Up Rick Astley")

    def test_soundcloud_preview_continues_to_full_soundcloud_candidate(self):
        preview = {
            "title": "Song", "stream_url": "https://cf-preview-media.sndcdn.com/preview/a.mp3",
            "webpage_url": "", "duration": 30.0, "ext": "mp3",
            "uploader": "", "http_headers": {},
        }
        full = {
            "title": "Song", "stream_url": "https://cdn.example/full.webm",
            "webpage_url": "", "duration": 180.0, "ext": "webm",
            "uploader": "", "http_headers": {},
        }
        candidates = [
            {"title": "Song Preview", "duration": 30.0, "url": "https://soundcloud.com/a/preview",
             "source": "SoundCloud", "score": 99.0},
            {"title": "Song Full", "duration": 180.0, "url": "https://soundcloud.com/a/full",
             "source": "SoundCloud", "score": 95.0},
        ]
        audio_source._CACHE.clear()

        async def run():
            with patch.object(audio_source, "_collect_source", AsyncMock(return_value=candidates)), \
                 patch.object(audio_source, "resolve", AsyncMock(side_effect=[dict(preview), dict(full)])), \
                 patch.object(audio_source, "_resolve_target", AsyncMock()) as youtube, \
                 patch.object(audio_source, "YOUTUBE_ENABLED", True):
                result = await audio_source.resolve_best("Midnight Velvet Echoes Horizon", timeout=5.0)
            return result, youtube

        try:
            result, youtube = asyncio.run(run())
        finally:
            audio_source._CACHE.clear()
        self.assertEqual(result["stream_url"], "https://cdn.example/full.webm")
        self.assertEqual(result["search_title"], "Song Full")
        youtube.assert_not_awaited()

    def test_resolve_best_respects_overall_deadline(self):
        audio_source._CACHE.clear()
        saved_deadline = audio_source.RESOLVE_BEST_DEADLINE_S

        async def run():
            audio_source.RESOLVE_BEST_DEADLINE_S = 0.0
            try:
                with patch.object(audio_source, "_collect_source", AsyncMock(return_value=[])) as collect:
                    with self.assertRaises(audio_source.ResolveError):
                        await audio_source.resolve_best("deadline test song", timeout=1.0)
                return collect
            finally:
                audio_source.RESOLVE_BEST_DEADLINE_S = saved_deadline

        collect = asyncio.run(run())
        collect.assert_not_awaited()


class DaveCompatibilityTest(unittest.TestCase):
    def test_requirements_pin_davey_01_while_discord_uses_old_api(self):
        req = (ROOT / "requirements.txt").read_text(encoding="utf-8")
        self.assertIn("discord.py==2.7.1", req)
        self.assertIn("davey==0.1.7", req)
        dependabot = (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
        self.assertIn("davey", dependabot)
        self.assertIn("0.2.0", dependabot)
        from discord import gateway as discord_gateway

        source = inspect.getsource(discord_gateway)
        self.assertIn("process_commit", source)
        self.assertIn("process_welcome", source)
        self.assertNotIn(".prepare_transition(", source)
        self.assertNotIn(".execute_transition(", source)

    def test_dave_blocked_retries_are_capped_with_progressive_backoff(self):
        guild = MagicMock()
        guild.id = 1
        voice = MagicMock()
        voice.is_connected.return_value = True
        voice.is_playing.return_value = False
        voice.is_paused.return_value = False
        voice.channel = MagicMock()
        voice.channel.members = [MagicMock(bot=False), MagicMock(bot=True)]
        voice._connection = MagicMock()
        voice._connection.dave_protocol_version = 1
        voice._connection.can_encrypt = False
        voice._connection.dave_pending_transitions = {}
        voice._connection.dave_session = MagicMock(ready=False)
        guild.voice_client = voice
        engine = MusicEngine(MagicMock())
        state = engine.state(1)
        state.text_channel_id = 5
        track = Track(title="Song", stream_url="https://cdn.example/a.mp3", duration=120.0)
        state.tracks.append(track)
        engine._wait_for_dave = AsyncMock(return_value={"ver": 1, "can_encrypt": False})
        engine._recover_dave = AsyncMock(side_effect=lambda _g, v: v)
        engine._notify = AsyncMock()
        engine._schedule_advance = MagicMock()

        for _ in range(4):
            self.assertIsNone(asyncio.run(engine._play_next_locked(guild)))

        delays = [c.kwargs["delay"] for c in engine._schedule_advance.call_args_list]
        self.assertEqual(delays, [2.0, 4.0, 6.0])
        self.assertNotIn(1, engine._dave_blocked_retries)
        self.assertEqual(len(state.tracks), 1)
        self.assertGreaterEqual(engine._notify.await_count, 2)
        self.assertIn("E2EE", engine._notify.await_args.args[1])


class VoiceAndMessagingTest(unittest.TestCase):
    def test_cancel_pending_leave_and_transition_guard(self):
        async def run():
            engine = MusicEngine(MagicMock())

            async def sleeper():
                await asyncio.sleep(30)

            task = asyncio.create_task(sleeper())
            engine.track_leave_task(1, task)
            engine.cancel_pending_leave(1)
            cancelled = False
            try:
                await task
            except asyncio.CancelledError:
                cancelled = True
            self.assertTrue(cancelled)

            guild = MagicMock()
            guild.id = 2
            voice = MagicMock()
            voice.channel = MagicMock(id=9, members=[MagicMock(bot=True)])
            voice.is_playing.return_value = False
            voice.is_paused.return_value = False
            voice.is_connected.return_value = True
            voice.disconnect = AsyncMock()
            guild.voice_client = voice
            engine._enter_transition(2)
            await engine.leave_if_empty(guild)
            voice.disconnect.assert_not_awaited()
            engine._exit_transition(2)
            await engine.leave_if_empty(guild)
            voice.disconnect.assert_awaited_once_with(force=False)

        asyncio.run(run())

    def test_music_play_resolves_before_connecting(self):
        bot = MagicMock()
        cog = Music(bot)
        cog.engine.resolve_play_plan = AsyncMock(side_effect=audio_source.ResolveError("لا نتيجة"))
        cog.engine.ensure_connected = AsyncMock()
        interaction = MagicMock()
        interaction.response.defer = AsyncMock()
        interaction.followup.send = AsyncMock()
        interaction.guild.id = 1
        interaction.guild.voice_client = None
        interaction.channel_id = 5
        interaction.user.id = 7
        interaction.channel = MagicMock(mention="<#2>")

        async def run():
            with patch.object(Music, "_require_voice", AsyncMock(return_value=MagicMock())):
                await Music.play.callback(cog, interaction, "song")

        asyncio.run(run())
        cog.engine.ensure_connected.assert_not_awaited()
        text = interaction.followup.send.await_args.args[0]
        self.assertIn("تعذر إيجاد الصوت", text)
        self.assertNotIn("الدخول", text)

    def test_music_play_does_not_claim_queue_when_start_returns_none(self):
        bot = MagicMock()
        cog = Music(bot)
        track = Track(title="Song", stream_url="https://cdn.example/a.mp3", duration=120.0, source="SoundCloud")
        cog.engine.resolve_play_plan = AsyncMock(return_value=(track, [], 1))
        cog.engine.ensure_connected = AsyncMock()
        cog.engine.start = AsyncMock(return_value=None)
        interaction = MagicMock()
        interaction.response.defer = AsyncMock()
        interaction.followup.send = AsyncMock()
        interaction.guild.id = 1
        interaction.guild.voice_client = None
        interaction.channel_id = 5
        interaction.user.id = 7
        interaction.channel = MagicMock(mention="<#2>")

        async def run():
            with patch.object(Music, "_require_voice", AsyncMock(return_value=MagicMock())):
                await Music.play.callback(cog, interaction, "song")

        asyncio.run(run())
        text = interaction.followup.send.await_args.args[0]
        self.assertIn("تعذر تشغيل الأغنية", text)
        self.assertNotIn("تمت الإضافة", text)

    def test_message_play_resolves_before_connecting(self):
        bot = MagicMock()
        cog = MagicMock()
        cog.engine.resolve_play_plan = AsyncMock(side_effect=audio_source.ResolveError("لا نتيجة"))
        cog.engine.ensure_connected = AsyncMock()
        bot.get_cog.return_value = cog
        channel = MagicMock(spec=discord.VoiceChannel)
        message = MagicMock(spec=discord.Message)
        message.guild = MagicMock(id=1, voice_client=None)
        message.author = MagicMock()
        message.author.voice.channel = channel
        message.channel = MagicMock(id=5)
        typing_cm = AsyncMock()
        typing_cm.__aenter__ = AsyncMock()
        typing_cm.__aexit__ = AsyncMock(return_value=False)
        message.channel.typing.return_value = typing_cm
        reply = AsyncMock()

        async def run():
            with patch.object(events, "get_bot", return_value=bot), \
                 patch.object(events, "safe_reply", reply):
                await events._play_from_message(message, "song")

        asyncio.run(run())
        cog.engine.ensure_connected.assert_not_awaited()
        text = reply.await_args.args[1]
        self.assertIn("تعذر العثور على الصوت", text)
        self.assertNotIn("الدخول", text)

    def test_enqueue_many_background_is_non_blocking_and_cancelled_on_stop(self):
        async def run():
            engine = MusicEngine(MagicMock())
            guild = MagicMock(id=1)
            channel = MagicMock()
            channel.guild = guild
            requester = MagicMock(id=9)
            started = asyncio.Event()
            cancelled = asyncio.Event()

            async def slow_enqueue(_channel, _item, _requester):
                started.set()
                try:
                    await asyncio.sleep(30)
                except asyncio.CancelledError:
                    cancelled.set()
                    raise

            engine.enqueue = slow_enqueue
            task = engine.enqueue_many_background(channel, ["one", "two"], requester)
            self.assertIsInstance(task, asyncio.Task)
            await asyncio.wait_for(started.wait(), 1.0)
            self.assertFalse(task.done())
            self.assertIs(engine._enqueue_tasks[1], task)
            guild.voice_client = None
            await engine.stop(guild)
            with self.assertRaises(asyncio.CancelledError):
                await task
            await asyncio.sleep(0)
            self.assertTrue(cancelled.is_set())
            self.assertNotIn(1, engine._enqueue_tasks)

        asyncio.run(run())

    def test_message_play_rejects_when_queue_is_full(self):
        bot = MagicMock()
        cog = MagicMock()
        state = MagicMock()
        state.tracks = [MagicMock() for _ in range(50)]
        cog.engine.state.return_value = state
        cog.engine.resolve_play_plan = AsyncMock()
        bot.get_cog.return_value = cog
        channel = MagicMock(spec=discord.VoiceChannel)
        message = MagicMock(spec=discord.Message)
        message.guild = MagicMock(id=1, voice_client=None)
        message.author = MagicMock()
        message.author.voice.channel = channel
        message.channel = MagicMock(id=5)
        reply = AsyncMock()

        async def run():
            with patch.object(events, "get_bot", return_value=bot), \
                 patch.object(events, "safe_reply", reply):
                await events._play_from_message(message, "song")

        asyncio.run(run())
        reply.assert_awaited_once()
        self.assertIn("ممتلئة", reply.await_args.args[1])
        cog.engine.resolve_play_plan.assert_not_awaited()
        state.add.assert_not_called()


class SpotifyResolverTest(unittest.TestCase):
    def test_strict_url_classifier(self):
        track = "https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT"
        self.assertEqual(audio_source.classify_spotify_url(track), ("track", "4cOdK2wGLETKBW3PvgPWqT"))
        self.assertEqual(
            audio_source.classify_spotify_url("https://open.spotify.com/intl-ar/album/151w1FgRZfnKZA9FEcg9Z3"),
            ("album", "151w1FgRZfnKZA9FEcg9Z3"),
        )
        self.assertEqual(
            audio_source.classify_spotify_url("https://open.spotify.com/embed/playlist/37i9dQZF1DXcBWIGoYBM5M"),
            ("playlist", "37i9dQZF1DXcBWIGoYBM5M"),
        )
        for bad in (
            "http://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT",
            "https://user:pass@open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT",
            "https://open.spotify.com:8443/track/4cOdK2wGLETKBW3PvgPWqT",
            "https://open.spotify.com.evil.com/track/4cOdK2wGLETKBW3PvgPWqT",
            "https://open.spotify.com/track/short",
            "https://open.spotify.com/album/4cOdK2wGLETKBW3PvgPWqT/extra",
        ):
            with self.subTest(url=bad):
                self.assertIsNone(audio_source.classify_spotify_url(bad))
        self.assertTrue(audio_source.is_spotify_url("https://spotify.link/abc"))
        self.assertTrue(audio_source.is_spotify_url("https://open.spotify.com/bad"))
        self.assertFalse(audio_source.is_spotify_url("https://spotify.link.evil.com/abc"))

    def test_track_embed_parses_artist_and_ignores_preview(self):
        payload = _spotify_payload({
            "type": "track",
            "id": "4cOdK2wGLETKBW3PvgPWqT",
            "name": "Never Gonna Give You Up",
            "title": "Never Gonna Give You Up",
            "artists": [{"name": "Rick Astley"}],
            "audioPreview": {"url": "https://p.scdn.co/mp3-preview/short"},
        })
        meta = audio_source.parse_spotify_embed(payload, "track", "4cOdK2wGLETKBW3PvgPWqT")
        self.assertEqual(meta["total"], 1)
        self.assertEqual(meta["tracks"][0]["search_query"], "Never Gonna Give You Up Rick Astley")
        self.assertNotIn("p.scdn.co", json.dumps(meta))

    def test_album_and_playlist_cap_at_15_tracks(self):
        items = [
            {"entityType": "track", "title": f"Song {i}", "subtitle": "Artist",
             "audioPreview": {"url": f"https://p.scdn.co/preview/{i}"}}
            for i in range(20)
        ]
        items.insert(1, {"entityType": "ad", "title": "Ad"})
        items.insert(2, {"entityType": "track", "title": ""})
        payload = _spotify_payload({
            "type": "playlist", "id": "37i9dQZF1DXcBWIGoYBM5M",
            "title": "Test List", "trackList": items,
        })
        meta = audio_source.parse_spotify_embed(payload, "playlist", "37i9dQZF1DXcBWIGoYBM5M")
        self.assertEqual(meta["total"], 20)
        self.assertEqual(len(meta["tracks"]), audio_source.MAX_SPOTIFY_TRACKS)
        self.assertEqual(meta["tracks"][0]["search_query"], "Song 0 Artist")
        self.assertNotIn("p.scdn.co", json.dumps(meta))

    def test_playlist_skips_unplayable_tracks_before_cap(self):
        items = [
            {"entityType": "track", "title": f"Song {i}", "subtitle": "Artist",
             "isPlayable": i != 3}
            for i in range(17)
        ]
        payload = _spotify_payload({
            "type": "playlist", "id": "37i9dQZF1DXcBWIGoYBM5M",
            "title": "Unplayable List", "trackList": items,
        })
        meta = audio_source.parse_spotify_embed(payload, "playlist", "37i9dQZF1DXcBWIGoYBM5M")
        titles = [t["title"] for t in meta["tracks"]]
        self.assertEqual(meta["total"], 16)
        self.assertEqual(len(titles), 15)
        self.assertNotIn("Song 3", titles)
        self.assertIn("Song 15", titles)

    def test_404_and_type_mismatch_raise_clean_resolve_error(self):
        not_found = {"props": {"pageProps": {"status": 404, "title": "Page not found"}}}
        with self.assertRaises(audio_source.ResolveError) as ctx:
            audio_source.parse_spotify_embed(not_found, "album", "151w1FgRZfnKZA9FEcg9Z3")
        self.assertIn("Spotify", str(ctx.exception))
        wrong = _spotify_payload({
            "type": "track", "id": "151w1FgRZfnKZA9FEcg9Z3", "title": "x", "artists": [],
        })
        with self.assertRaises(audio_source.ResolveError):
            audio_source.parse_spotify_embed(wrong, "album", "151w1FgRZfnKZA9FEcg9Z3")

    def test_fetch_metadata_reads_embed_page_only(self):
        payload = _spotify_payload({
            "type": "track", "id": "4cOdK2wGLETKBW3PvgPWqT",
            "title": "Never Gonna Give You Up", "artists": [{"name": "Rick Astley"}],
        })
        html = _spotify_embed_html(payload).encode()
        fetch = AsyncMock(return_value=(
            "https://open.spotify.com/embed/track/4cOdK2wGLETKBW3PvgPWqT", 200, "text/html", html
        ))

        async def run():
            with patch.object(audio_source, "safe_fetch_response", fetch):
                return await audio_source.fetch_spotify_metadata(
                    "https://open.spotify.com/intl-ar/track/4cOdK2wGLETKBW3PvgPWqT"
                )

        meta = asyncio.run(run())
        self.assertEqual(meta["tracks"][0]["title"], "Never Gonna Give You Up")
        call_args = fetch.await_args
        self.assertEqual(call_args.args[0], "https://open.spotify.com/embed/track/4cOdK2wGLETKBW3PvgPWqT")
        self.assertEqual(call_args.kwargs["allowed_domains"], ("open.spotify.com",))

    def test_short_link_requires_final_open_spotify_url(self):
        payload = _spotify_payload({
            "type": "track", "id": "4cOdK2wGLETKBW3PvgPWqT",
            "title": "Never Gonna Give You Up", "artists": [{"name": "Rick Astley"}],
        })
        html = _spotify_embed_html(payload).encode()

        async def bad_run():
            fetch = AsyncMock(return_value=("https://evil.example/track/x", 200, "text/html", b""))
            with patch.object(audio_source, "safe_fetch_response", fetch):
                with self.assertRaises(audio_source.ResolveError):
                    await audio_source.fetch_spotify_metadata("https://spotify.link/abc")

        asyncio.run(bad_run())

        async def good_run():
            fetch = AsyncMock(side_effect=[
                ("https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT", 200, "text/html", b""),
                ("https://open.spotify.com/embed/track/4cOdK2wGLETKBW3PvgPWqT", 200, "text/html", html),
            ])
            with patch.object(audio_source, "safe_fetch_response", fetch):
                return await audio_source.fetch_spotify_metadata("https://spotify.link/abc"), fetch

        meta, fetch = asyncio.run(good_run())
        self.assertEqual(meta["kind"], "track")
        self.assertEqual(fetch.await_args_list[0].kwargs["max_redirects"], 4)
        self.assertIn("spotify.app.link", fetch.await_args_list[0].kwargs["allowed_domains"])

    def test_spotify_resolve_never_hands_spotify_url_to_ytdlp(self):
        payload = _spotify_payload({
            "type": "track", "id": "4cOdK2wGLETKBW3PvgPWqT",
            "title": "Never Gonna Give You Up", "artists": [{"name": "Rick Astley"}],
        })
        html = _spotify_embed_html(payload).encode()
        playable = {
            "title": "Never Gonna Give You Up", "stream_url": "https://cdn.example/a.webm",
            "webpage_url": "https://soundcloud.com/a/b", "duration": 213.0, "ext": "webm",
            "uploader": "", "http_headers": {}, "source": "SoundCloud",
        }

        async def run():
            search = AsyncMock(return_value=dict(playable))
            with patch.object(audio_source, "safe_fetch_response", AsyncMock(return_value=(
                    "https://open.spotify.com/embed/track/4cOdK2wGLETKBW3PvgPWqT",
                    200, "text/html", html))), \
                 patch.object(audio_source, "resolve_best", search), \
                 patch.object(audio_source, "_run_ytdlp", AsyncMock(side_effect=AssertionError("yt-dlp got Spotify"))):
                result = await audio_source.resolve(
                    "https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT", timeout=10.0
                )
            return result, search

        result, search = asyncio.run(run())
        search.assert_awaited_once()
        self.assertEqual(search.await_args.args[0], "Never Gonna Give You Up Rick Astley")
        self.assertEqual(result["search_query"], "Never Gonna Give You Up Rick Astley")

    def test_spotify_track_query_matches_cache_invalidation_key(self):
        engine = MusicEngine(MagicMock())
        requester = MagicMock(id=9, display_name="User")
        info = {
            "title": "Never Gonna Give You Up", "stream_url": "https://cdn.example/a.webm",
            "webpage_url": "", "duration": 213.0, "ext": "webm", "uploader": "",
            "http_headers": {}, "search_query": "Never Gonna Give You Up Rick Astley",
        }
        track = engine._track_from_info(info, "https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT", requester)
        self.assertEqual(track.query, "Never Gonna Give You Up Rick Astley")
        audio_source._CACHE.clear()
        key = f"{track.query.lower()}|{audio_source.YOUTUBE_ENABLED}"
        audio_source._CACHE[key] = (time.monotonic(), dict(info))
        audio_source.invalidate_cache(track.query)
        self.assertNotIn(key, audio_source._CACHE)


if __name__ == "__main__":
    unittest.main()
