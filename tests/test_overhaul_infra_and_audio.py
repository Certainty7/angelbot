"""Regression tests for the four disjoint infrastructure and audio reliability fixes."""

from __future__ import annotations

import asyncio
import json
import os
import time
from unittest.mock import AsyncMock, patch

from angel import audio_source
from angel.sendqueue import SendJob, Sender


def _spotify_payload(entity: dict) -> dict:
    return {"props": {"pageProps": {"state": {"data": {"entity": entity}}}}}


def test_original_recordings_beat_noise_variants_unless_requested():
    faouzia_query = "Faouzia - Born Without A Heart"
    original = audio_source.score_candidate(
        "Faouzia - Born Without A Heart", 213, faouzia_query, "SoundCloud"
    )
    slowed = audio_source.score_candidate(
        "Faouzia - Born Without A Heart (slowed Down)", 213, faouzia_query, "SoundCloud"
    )
    assert original > slowed

    rick_query = "Never Gonna Give You Up"
    rick_original = audio_source.score_candidate(
        "Never Gonna Give You Up", 213, rick_query, "SoundCloud"
    )
    bootleg = audio_source.score_candidate(
        "Rick Astley - Never Gonna Give You Up (CAP Bootleg)", 213, rick_query, "SoundCloud"
    )
    assert rick_original > bootleg

    explicit_query = "Faouzia Born Without A Heart slowed"
    plain = audio_source.score_candidate(
        "Faouzia - Born Without A Heart", 213, explicit_query, "SoundCloud"
    )
    explicit_slowed = audio_source.score_candidate(
        "Faouzia - Born Without A Heart (slowed Down)", 213, explicit_query, "SoundCloud"
    )
    assert explicit_slowed > plain

    arabic_query = "اغنية فوزية"
    arabic_original = audio_source.score_candidate("فوزية", 213, arabic_query, "SoundCloud")
    arabic_remix = audio_source.score_candidate(
        "فوزية ريمكس", 213, arabic_query, "SoundCloud"
    )
    assert arabic_original > arabic_remix


def test_spotify_duration_is_extracted_and_preferred_in_scoring():
    payload = _spotify_payload({
        "type": "track",
        "id": "4cOdK2wGLETKBW3PvgPWqT",
        "title": "Born Without A Heart",
        "artists": [{"name": "Faouzia"}],
        "duration_ms": 213000,
    })
    meta = audio_source.parse_spotify_embed(payload, "track", "4cOdK2wGLETKBW3PvgPWqT")
    track = meta["tracks"][0]
    assert track["duration_s"] == 213
    assert track["expected_duration_s"] == 213

    iso_payload = _spotify_payload({
        "type": "track",
        "id": "4cOdK2wGLETKBW3PvgPWqT",
        "title": "Born Without A Heart",
        "artists": [{"name": "Faouzia"}],
        "duration": "PT3M33S",
    })
    iso_meta = audio_source.parse_spotify_embed(iso_payload, "track", "4cOdK2wGLETKBW3PvgPWqT")
    assert iso_meta["tracks"][0]["expected_duration_s"] == 213

    seconds_payload = _spotify_payload({
        "type": "track",
        "id": "4cOdK2wGLETKBW3PvgPWqT",
        "title": "Long Track",
        "artists": [{"name": "Faouzia"}],
        "duration_s": 1200,
    })
    seconds_meta = audio_source.parse_spotify_embed(
        seconds_payload, "track", "4cOdK2wGLETKBW3PvgPWqT"
    )
    assert seconds_meta["tracks"][0]["expected_duration_s"] == 1200

    ambiguous_payload = _spotify_payload({
        "type": "track",
        "id": "4cOdK2wGLETKBW3PvgPWqT",
        "title": "Ambiguous",
        "artists": [{"name": "Faouzia"}],
        "duration": 213000,
    })
    ambiguous_meta = audio_source.parse_spotify_embed(
        ambiguous_payload, "track", "4cOdK2wGLETKBW3PvgPWqT"
    )
    assert ambiguous_meta["tracks"][0]["expected_duration_s"] == 213
    assert audio_source._spotify_html_duration_s(
        '<meta property="music:duration" content="1200">'
    ) == 1200
    assert audio_source._numeric_duration_seconds(1200) == 1200
    assert audio_source._numeric_duration_seconds(213000, milliseconds=True) == 213
    assert audio_source._numeric_duration_seconds(213000, auto_ms=True) == 213

    original = audio_source.score_candidate(
        "Born Without A Heart", 213, "Born Without A Heart Faouzia",
        "SoundCloud", expected_duration_s=213,
    )
    bootleg = audio_source.score_candidate(
        "Born Without A Heart", 333, "Born Without A Heart Faouzia",
        "SoundCloud", expected_duration_s=213,
    )
    assert original > bootleg

    async def run():
        info = {"title": "Born Without A Heart", "duration": 213.0}
        search = AsyncMock(return_value=dict(info))
        with patch.object(audio_source, "fetch_spotify_metadata",
                          AsyncMock(return_value=meta)), \
             patch.object(audio_source, "resolve_best", search):
            await audio_source.resolve_spotify(
                "https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT", timeout=5.0
            )
        return search

    search = asyncio.run(run())
    assert search.await_args.kwargs["expected_duration_s"] == 213


def test_youtube_fallback_calls_ytsearch_source_and_real_ytdlp_target():
    async def run():
        search_payload = json.dumps({
            "entries": [{
                "title": "Never Gonna Give You Up Rick Astley",
                "duration": 213.0,
                "webpage_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            }],
        })
        extract_payload = json.dumps({
            "title": "Never Gonna Give You Up Rick Astley",
            "url": "https://cdn.example/stream.webm",
            "webpage_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "duration": 213.0,
            "ext": "webm",
        })
        run_calls = []

        async def fake_run_ytdlp(args, _timeout):
            run_calls.append(list(args))
            return search_payload if len(run_calls) == 1 else extract_payload

        seen = {}
        real_search_entries = audio_source._search_entries

        async def spy_search_entries(source, query, limit, timeout):
            seen.update({"source": source, "query": query, "limit": limit})
            return await real_search_entries(source, query, limit, timeout)

        with patch.object(audio_source, "_run_ytdlp", side_effect=fake_run_ytdlp), \
             patch.object(audio_source, "_search_entries", side_effect=spy_search_entries), \
             patch.object(audio_source, "validate_extracted_stream_url", AsyncMock()):
            info = await audio_source._resolve_youtube_best(
                "Never Gonna Give You Up Rick Astley", timeout=5.0
            )
        return info, seen, run_calls

    info, seen, run_calls = asyncio.run(run())
    assert info["source"] == "YouTube"
    assert seen["source"] == "ytsearch"
    assert seen["limit"] == 3
    assert run_calls[0][-1] == "ytsearch3:Never Gonna Give You Up Rick Astley"
    assert "-J" in run_calls[0] and "--flat-playlist" in run_calls[0]


def test_archive_search_chunks_more_than_1000_readable_channels(tmp_path):
    from angel.db import BotDatabase

    async def run():
        db = BotDatabase(str(tmp_path / "archive.db"))
        try:
            await db.initialize()
            await db.log_server_message(1, 4242, 7, "member", "unique needle phrase")
            allowed = set(range(1, 1200)) | {4242}
            return await db.search_archive(["needle"], limit=5, allowed_channels=allowed)
        finally:
            await db.close()

    rows = asyncio.run(run())
    assert rows and rows[0]["channel_id"] == 4242


def test_maintenance_skips_active_paths_and_leaves_pip_cache_alone(tmp_path, monkeypatch):
    from angel.media_pipeline import maintenance

    old = time.time() - 7200
    tmp_root = tmp_path / "tmp"
    tmp_root.mkdir()

    active_dir = tmp_root / "angelbot_social_active"
    active_dir.mkdir()
    active_file = active_dir / "active.part"
    active_file.write_text("x", encoding="utf-8")
    os.utime(active_file, (old, old))

    expired_dir = tmp_root / "angelbot_social_expired"
    expired_dir.mkdir()
    expired_file = expired_dir / "expired.part"
    expired_file.write_text("x", encoding="utf-8")
    os.utime(expired_file, (old, old))

    fake_home = tmp_path / "home"
    caches = {
        "pip": fake_home / ".cache" / "pip" / "wheel.whl",
        "thumbnails": fake_home / ".cache" / "thumbnails" / "thumb.jpg",
        "yt-dlp": fake_home / ".cache" / "yt-dlp" / "old.cache",
    }
    for path in caches.values():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")
        os.utime(path, (old, old))

    app_dir = tmp_path / "app"
    app_dir.mkdir()

    real_expanduser = os.path.expanduser
    monkeypatch.setattr(maintenance.tempfile, "gettempdir", lambda: str(tmp_root))
    monkeypatch.setattr(maintenance, "get_bot", lambda: None)
    monkeypatch.setattr(maintenance, "BASE_DIR", str(app_dir))
    monkeypatch.setattr(
        maintenance.os.path,
        "expanduser",
        lambda p: str(fake_home) + p[1:] if p.startswith("~") else real_expanduser(p),
    )

    maintenance.register_active_temp_path(str(active_dir))
    try:
        asyncio.run(maintenance.perform_storage_cleanup(deep=True))
    finally:
        maintenance.unregister_active_temp_path(str(active_dir))

    assert active_file.exists(), "an active temp path must not be cleaned"
    assert not expired_file.exists(), "expired AngelBot temp files should still be cleaned"
    assert caches["pip"].exists(), "shared ~/.cache/pip must never be touched"
    assert caches["thumbnails"].exists(), "non-AngelBot cache must not be touched"
    assert not caches["yt-dlp"].exists(), "expired yt-dlp cache should be cleaned"


def test_sendqueue_eviction_does_not_cancel_active_delivery():
    async def run():
        started = asyncio.Event()
        release = asyncio.Event()
        done = asyncio.Event()

        class SlowChannel:
            sent = []

            async def send(self, content, **_kwargs):
                started.set()
                await release.wait()
                self.sent.append(content)
                done.set()

        class FastChannel:
            sent = []

            async def send(self, content, **_kwargs):
                self.sent.append(content)

        channels = {1: SlowChannel(), 2: FastChannel()}

        class Client:
            def is_closed(self):
                return False

            async def wait_until_ready(self):
                return None

            def get_channel(self, channel_id):
                return channels.get(channel_id)

        sender = Sender(
            Client(), capacity=5, rate_per_sec=50.0, max_channels=1, idle_ttl_seconds=5.0
        )
        sender.start()
        await sender.enqueue(SendJob(channel_id=1, content="one"))
        await asyncio.wait_for(started.wait(), timeout=1.0)
        worker1 = sender._workers[1]
        await sender.enqueue(SendJob(channel_id=2, content="two"))
        await asyncio.sleep(0.05)
        assert sender._workers.get(1) is worker1
        assert not worker1.task.cancelled(), "in-flight worker was cancelled by eviction"
        release.set()
        await asyncio.wait_for(done.wait(), timeout=1.0)
        for _ in range(50):
            if channels[2].sent:
                break
            await asyncio.sleep(0.01)
        assert channels[1].sent == ["one"]
        assert channels[2].sent == ["two"]
        await sender.stop()

    asyncio.run(run())
