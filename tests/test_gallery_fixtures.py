"""Offline gallery fixture harness migrated from tools/selftest.py."""
import asyncio
import glob
import hashlib
import json
import logging
import os
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX_DIR = os.path.join(ROOT, "tests", "fixtures", "gallery")
VIDEO_HEAD = b"\x00\x00\x00\x18ftypisom"


def _media_bytes(url, name):
    # Deterministic stand-ins that pass the resolvers' own validators:
    # 6400 B MP4 (ftyp header, >=4096) and 644 B JPEG (SOI magic, >=400/500).
    seed = hashlib.sha256(url.encode()).digest()
    return VIDEO_HEAD + seed * 200 if name.endswith(".mp4") else b"\xff\xd8\xff\xe0" + seed * 20


class _Content:
    def __init__(self, body):
        self.body = body

    async def iter_chunked(self, chunk):
        for i in range(0, len(self.body), chunk):
            yield self.body[i:i + chunk]


class _Response:
    """Just enough of aiohttp.ClientResponse for angel.net.read_bounded_stream."""

    def __init__(self, status, body, ctype, url):
        self.status, self.url, self.body = status, url, body
        self.headers = {"Content-Type": ctype, "Content-Length": str(len(body))}
        self.content = _Content(body)

    async def text(self):
        return self.body.decode("utf-8", "replace")

    async def json(self, **_kw):
        return json.loads(self.body)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc):
        return False


class _Session:
    def __init__(self, routes):
        from angel.net import SafeAsyncResolver

        self.routes, self.hits = routes, []
        # safe_fetch_response only accepts sessions backed by the connect-time resolver.
        self.connector = SimpleNamespace(_resolver=SafeAsyncResolver())

    def _response(self, url):
        self.hits.append(url)
        body, ctype, status = self.routes.get(url, (b"", "text/html", 404))
        return _Response(status, body, ctype, url)

    def get(self, url, **_kw):
        return self._response(url)

    def post(self, url, **_kw):
        return self._response(url)


class _LogCapture(logging.Handler):
    """Collects the resolver's own log lines so a case can assert what the journal shows."""

    def __init__(self):
        super().__init__(level=logging.INFO)
        self.messages = []

    def emit(self, record):
        try:
            self.messages.append(record.getMessage())
        except Exception:  # noqa: BLE001
            self.messages.append(str(record.msg))


def test_gallery_fixtures_produce_expected_slides_offline(monkeypatch):
    from angel import media

    # The conftest blocks real DNS; the resolver's SSRF pre-check only needs a public result.
    import socket

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))
        ],
    )
    capture = _LogCapture()

    async def run_case(case):
        routes = {}
        for url, spec in case.get("responses", {}).items():
            with open(os.path.join(FIX_DIR, spec["file"]), "rb") as fh:
                routes[url] = (fh.read(), "text/html", 200)
        want = []
        for slide in case["expect"]["slides"]:
            # `same_as` serves the exact bytes of another slide's URL: that is what a stale
            # mirror answering every slot of one media type with one placeholder looks like.
            body = _media_bytes(slide.get("same_as") or slide["url"], slide["name"])
            is_video = slide["name"].endswith(".mp4")
            routes[slide["url"]] = (body, "video/mp4" if is_video else "image/jpeg", 200)
            want.append({"name": slide["name"], "digest": hashlib.md5(body, usedforsecurity=False).hexdigest()})
        # `extra_routes` exist but must NOT reach the output: the duplicate placeholders the
        # resolver has to drop (and then repair) are served here.
        for extra in case.get("extra_routes", []):
            name = extra.get("name") or "ig_extra.jpg"
            body = _media_bytes(extra.get("same_as") or extra["url"], name)
            routes[extra["url"]] = (body, "video/mp4" if name.endswith(".mp4") else "image/jpeg", 200)
        session = _Session(routes)

        async def _fake_session():
            return session

        capture.messages.clear()
        real_session, real_ytdlp = media.get_shared_http_session, media.yt_dlp
        media.get_shared_http_session, media.yt_dlp = _fake_session, None
        try:
            files, fallback, _caption = await media.process_social_media_url_multi(case["url"])
        finally:
            media.get_shared_http_session, media.yt_dlp = real_session, real_ytdlp
        got = [{"name": fname, "digest": hashlib.md5(body, usedforsecurity=False).hexdigest()} for body, fname in files]
        assert got == want, f"{case['case']}: got {got} want {want}"
        assert fallback == case["expect"]["fallback"], f"{case['case']}: fallback {fallback!r}"
        want_log = case["expect"].get("log")
        if want_log:
            assert any(want_log in msg for msg in capture.messages), (
                f"{case['case']}: no log line containing {want_log!r}; saw {capture.messages}")
        no_log = case["expect"].get("no_log")
        if no_log:
            assert not any(no_log in msg for msg in capture.messages), (
                f"{case['case']}: unexpected log line {no_log!r}; saw {capture.messages}")

    paths = sorted(glob.glob(os.path.join(FIX_DIR, "*.case.json")))
    assert len(paths) >= 6, f"only {len(paths)} gallery fixtures in {FIX_DIR}"
    cases = []
    for path in paths:
        with open(path, encoding="utf-8") as fh:
            cases.append(json.load(fh))

    async def run_all():
        # one loop for every case: angel.media_pipeline.tiktok._TIKWM_LOCK binds to the first running loop
        angel_log = logging.getLogger("Angel")
        previous_level = angel_log.level
        angel_log.setLevel(logging.INFO)
        angel_log.addHandler(capture)
        try:
            for case in cases:
                await run_case(case)
        finally:
            angel_log.removeHandler(capture)
            angel_log.setLevel(previous_level)

    asyncio.run(run_all())
