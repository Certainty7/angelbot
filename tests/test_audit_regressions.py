"""Red on 0c2588b, green after the audit fixes."""
import asyncio
import json
import subprocess
from unittest.mock import AsyncMock, patch

import aiohttp
import pytest

from angel import media, net
from angel.config import FFMPEG_EXE
from angel.media_pipeline import common

CDN = "https://scontent.cdninstagram.com/"


def _resolve(url, final):
  async def run():
    with patch.object(common, "_is_safe_public_http_url", lambda _u: True), \
         patch.object(common, "get_shared_http_session", AsyncMock(return_value=object())), \
         patch.object(media, "get_shared_http_session", AsyncMock(return_value=object())), \
         patch.object(common, "safe_fetch_response", AsyncMock(return_value=(final, 200, "text/html", b""))):
      return await common.resolve_social_redirect_and_clean(url)
  return asyncio.run(run())


def _fallback(url, body):
  download = AsyncMock(return_value=[(b"i", "slide_1.jpg")])

  async def run():
    with patch.object(media, "get_shared_http_session", AsyncMock(return_value=object())), \
         patch.object(media, "safe_fetch_response", AsyncMock(return_value=(url, 200, "text/html", body))), \
         patch.object(media, "_is_safe_public_http_url", lambda _u: True), \
         patch.object(media, "_download_photo_slides", download):
      await media._fallback_photo_slides(url, 10 ** 7)
  asyncio.run(run())
  return download.await_args.args[0] if download.await_args else None


def _collect(info):
  out = []
  media._collect_media_candidates(info, out)
  return out


def test_tiktok_format_cookie_reaches_only_its_own_domain():
  base = {"ext": "mp4", "vcodec": "h264", "acodec": "aac",
          "cookies": "tt_chain_token=\"abc==\"; Domain=.tiktok.com; Path=/; Secure"}
  own = _collect({**base, "url": "https://v16-webapp-prime.tiktok.com/v"})
  other = _collect({**base, "url": "https://cdn.example/v"})
  assert own[0][2].get("Cookie") == "tt_chain_token=abc=="
  assert "Cookie" not in other[0][2]


def test_failed_or_oversized_format_falls_back_to_next_best():
  def fmt(name, size):
    return {"url": f"https://cdn.example/{name}", "protocol": "https", "ext": "mp4", "vcodec": "h264", "acodec": "aac", "filesize": size}
  formats = [fmt("big-mirror", 20_000_000), fmt("small", 6_000_000), fmt("big", 20_000_000)]
  info = {**formats[-1], "formats": formats}

  async def download(url, *_a, **_kw):
    return (b"video", "video_1.mp4") if url.endswith("small") else None

  async def run():
    with patch.object(media, "yt_dlp", object()), \
         patch.object(media, "run_ytdlp_json", AsyncMock(return_value=info)), \
         patch.object(media, "_is_safe_public_http_url", lambda _u: True), \
         patch.object(media, "_download_one_video", download):
      return await media._extract_social_media("https://www.tiktok.com/@u/video/1", 10_000_000)
  files, _fixed, _caption = asyncio.run(run())
  assert files == [(b"video", "video_1.mp4")]


def test_shared_session_keeps_no_cookies_between_requests():
  async def run():
    session = await net.get_shared_http_session()
    try:
      return isinstance(session.cookie_jar, aiohttp.DummyCookieJar)
    finally:
      await net.close_shared_http_session()
  assert asyncio.run(run())


def test_hls_manifest_never_beats_a_direct_format():
  out = _collect({"formats": [
      {"url": "https://v.redd.it/x/HLS.m3u8", "protocol": "m3u8_native", "ext": "mp4", "vcodec": "avc1", "acodec": "none", "height": 640},
      {"url": "https://v.redd.it/x/DASH_1", "protocol": "https", "ext": "mp4", "vcodec": "avc1", "acodec": "none", "height": 480},
      {"url": "https://v.redd.it/x/audio", "protocol": "https", "ext": "m4a", "vcodec": "none", "acodec": "mp4a.40.2"},
  ]})
  assert [u for _k, u, _h in out] == ["https://v.redd.it/x/DASH_1", "https://v.redd.it/x/audio"]


def test_mixed_instagram_carousel_keeps_photos():
  def photo(n):
    return {"extractor_key": "Instagram", "formats": [], "thumbnails": [{"url": f"{CDN}{n}.jpg"}]}
  video = {"extractor_key": "Instagram", "url": f"{CDN}v.mp4", "ext": "mp4", "vcodec": "avc1", "formats": [{}]}
  out = _collect({"_type": "playlist", "entries": [photo(1), video, photo(3)]})
  assert [k for k, _u, _h in out] == ["image", "video", "image"]


@pytest.mark.parametrize("url,final,expected", [
    ("https://vm.tiktok.com/ZM1/", "https://www.tiktok.com/login?redirect_url=https%3A%2F%2Fwww.tiktok.com%2F%40u%2Fphoto%2F1", "https://www.tiktok.com/@u/photo/1"),
    ("https://www.instagram.com/share/r/BATOKEN12/", "https://www.instagram.com/accounts/login/?next=%2Freel%2FREALCODE1%2F", "https://www.instagram.com/reel/REALCODE1/"),
    ("https://vm.tiktok.com/ZM1/", "https://www.tiktok.com/login?redirect_url=http%3A%2F%2F169.254.169.254%2F", "https://vm.tiktok.com/ZM1/"),
    ("https://v.redd.it/abc123", "https://www.reddit.com/r/x/comments/1/t/", "https://www.reddit.com/r/x/comments/1/t/"),
])
def test_redirect_targets(url, final, expected):
  assert _resolve(url, final) == expected


def test_tiktok_slideshow_under_video_url_returns_slides_not_cover():
  slides = json.dumps({"imagePost": {"images": [{"imageURL": {"urlList": ["https://p16.tiktokcdn.com/a.jpg"]}}]}})
  body = f'<meta property="og:image" content="https://p16.tiktokcdn.com/cover.jpg"><script>{slides}</script>'
  assert _fallback("https://www.tiktok.com/@u/video/1", body.encode()) == ["https://p16.tiktokcdn.com/a.jpg"]


@pytest.mark.parametrize("path", ["marvel/reel/ABCDE1/", "p/ABCDE1/"])
def test_video_cover_is_never_posted_as_the_answer(path):
  body = f'<div data-media-type="GraphVideo"><img class="EmbeddedMediaImage" src="{CDN}cover.jpg"></div>'
  assert _fallback(f"https://www.instagram.com/{path}", body.encode()) is None


def test_share_token_is_not_a_shortcode():
  for kind in ("r", "reel", "p"):
    assert media._instagram_shortcode_from_url(f"https://www.instagram.com/share/{kind}/BATOKEN12/") is None


@pytest.mark.skipif(not FFMPEG_EXE, reason="ffmpeg missing")
def test_h264_mux_does_not_re_encode(tmp_path):
  argv = [FFMPEG_EXE, "-nostdin", "-y", "-loglevel", "error"]
  subprocess.run([*argv, "-f", "lavfi", "-i", "testsrc2=s=320x240:d=1", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(tmp_path / "v.mp4")], check=True)
  subprocess.run([*argv, "-f", "lavfi", "-i", "sine=d=1", "-c:a", "aac", str(tmp_path / "a.m4a")], check=True)
  seen = []
  real = asyncio.create_subprocess_exec

  async def spy(*args, **kwargs):
    seen.append(args)
    return await real(*args, **kwargs)
  with patch.object(common.asyncio, "create_subprocess_exec", spy):
    out = asyncio.run(common._mux_video_audio((tmp_path / "v.mp4").read_bytes(), (tmp_path / "a.m4a").read_bytes(), 10 ** 7))
  assert out and b"mp4a" in out
  assert seen[0][seen[0].index("-c:v") + 1] == "copy"
