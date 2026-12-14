"""Untrusted media URLs must pass the SSRF guard.

A URL that arrives inside a third-party media response is untrusted: a loopback or metadata
literal, or a redirect to one, must be refused before the shared aiohttp session is touched.
"""

from __future__ import annotations

import asyncio

import pytest

from types import SimpleNamespace

from angel import brain, media, net
from angel.net import SafeAsyncResolver


class _RecordingSession:
    """Minimal stand-in for the shared session: records every request attempt."""

    def __init__(self, response=None):
        self.calls: list[str] = []
        self.requests: list[tuple[str, str, dict]] = []
        self._response = response
        # safe_fetch_response only checks that the session is backed by the connect-time
        # resolver; `__new__` avoids the resolver's event-loop-bound internals.
        self.connector = SimpleNamespace(_resolver=object.__new__(SafeAsyncResolver))

    def _record(self, method, url, kwargs):
        self.calls.append(str(url))
        self.requests.append((method, str(url), dict(kwargs)))
        if self._response is not None:
            return self._response
        raise RuntimeError("network access attempted for an untrusted URL")

    def get(self, url, **kwargs):
        return self._record("GET", url, kwargs)

    def post(self, url, **kwargs):
        return self._record("POST", url, kwargs)


class _Resp:
    def __init__(self, status=200, headers=None, body=b"x" * 4096):
        self.status = status
        self.headers = headers or {}
        self._body = body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def read(self, n=-1):
        body, self._body = self._body, b""
        return body


def _patch_session(monkeypatch, session):
    monkeypatch.setattr(net, "get_shared_http_session", _async_return(session))
    monkeypatch.setattr(media, "get_shared_http_session", _async_return(session))
    monkeypatch.setattr(brain, "get_shared_http_session", _async_return(session))


def _async_return(value):
    async def _inner(*args, **kwargs):
        return value

    return _inner


def test_video_download_refuses_loopback_literal_without_a_request(monkeypatch):
    session = _RecordingSession()
    _patch_session(monkeypatch, session)

    result = asyncio.run(media._download_one_video("http://127.0.0.1:9/video.mp4", {}, 1024 * 1024))

    assert result is None
    assert session.calls == [], f"guard let a request through: {session.calls}"


def test_photo_downloader_refuses_loopback_literal_without_a_request(monkeypatch):
    session = _RecordingSession()
    _patch_session(monkeypatch, session)

    result = asyncio.run(
        media._download_photo_slides(["http://127.0.0.1:9/a.jpg"], 1024 * 1024, "x")
    )

    assert result == []
    assert session.calls == [], f"guard let a request through: {session.calls}"


def test_safe_fetch_response_refuses_redirect_to_loopback(monkeypatch):
    session = _RecordingSession(_Resp(302, {"Location": "http://127.0.0.1:9/secret"}))
    monkeypatch.setattr(net, "get_shared_http_session", _async_return(session))

    with pytest.raises(PermissionError):
        asyncio.run(net.safe_fetch_response("https://cdn.example.com/a.mp4"))

    assert session.calls == ["https://cdn.example.com/a.mp4"]
    assert all("127.0.0.1" not in call for call in session.calls)


def test_pollinations_fallback_blocks_redirect_to_metadata_ip(monkeypatch):
    from angel import brain as brain_mod
    from angel.brain import AIServiceError

    from angel.quota import QuotaGuard

    session = _RecordingSession(_Resp(302, {"Location": "http://169.254.169.254/latest/meta-data/"}))
    _patch_session(monkeypatch, session)

    engine = brain_mod.AngelBrainService(
        api_key="test-key", models_list=["gemini-image-test"], quota_guard=QuotaGuard()
    )

    async def scenario():
        monkeypatch.setattr(engine, "budget_blocked", _async_return(False))
        return await engine.generate_image_bytes("a cat")

    with pytest.raises(AIServiceError):
        asyncio.run(scenario())

    get_requests = [r for r in session.requests if r[0] == "GET"]
    assert get_requests, "pollinations fallback never issued a GET"
    for method, _url, kwargs in get_requests:
        assert kwargs.get("allow_redirects") is False, f"{method} followed redirects"
    assert all("169.254.169.254" not in call for call in session.calls)


def test_instagram_embed_blocks_redirect_to_loopback():
    from angel.media_pipeline import instagram

    session = _RecordingSession(_Resp(302, {"Location": "http://127.0.0.1:8080/secret"}))

    slides = asyncio.run(
        instagram._fetch_ig_embed_and_graphql_slides(session, "ABC123", False)
    )

    assert slides == []
    assert session.requests, "no request recorded"
    for method, _url, kwargs in session.requests:
        assert kwargs.get("allow_redirects") is False, f"{method} followed redirects"
    assert all("127.0.0.1" not in call for call in session.calls)


def test_instagram_snapsave_post_disables_redirects():
    from angel.media_pipeline import instagram

    session = _RecordingSession(_Resp(302, {"Location": "http://169.254.169.254/"}))

    slides = asyncio.run(
        instagram._fetch_snapsave_instagram_slides(
            session, "https://www.instagram.com/p/ABC123/", False
        )
    )

    assert slides == []
    assert session.requests, "no request recorded"
    for method, _url, kwargs in session.requests:
        assert kwargs.get("allow_redirects") is False, f"{method} followed redirects"
    assert all("169.254.169.254" not in call for call in session.calls)


def test_tiktok_api_endpoints_block_redirects_to_loopback(monkeypatch):
    from angel import media as media_mod
    from angel.media_pipeline import tiktok

    session = _RecordingSession(_Resp(302, {"Location": "http://127.0.0.1:9/"}))
    _patch_session(monkeypatch, session)
    monkeypatch.setattr(tiktok, "yt_dlp", None)
    monkeypatch.setattr(media_mod, "yt_dlp", None)
    monkeypatch.setattr(tiktok, "_LAST_TIKWM_CALL_AT", 0.0)

    asyncio.run(tiktok.extract_tiktok_media_items("https://www.tiktok.com/@u/video/123"))

    assert session.requests, "no request recorded"
    for method, _url, kwargs in session.requests:
        assert kwargs.get("allow_redirects") is False, f"{method} followed redirects"
    assert all("127.0.0.1" not in call for call in session.calls)
