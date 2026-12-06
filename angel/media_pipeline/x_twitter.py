"""X / Twitter photo and video resolver via FxEmbed JSON and yt-dlp fallback."""

import json
import re
from typing import Any, Dict, List, Optional, Tuple

import aiohttp

from ..config import _safe_gc_collect, yt_dlp
from ..downloader import run_ytdlp_json
from ..net import SharedByteBudget, get_shared_http_session, read_bounded_stream
from .common import (
    MAX_JOB_BYTES,
    _download_one_video,
    _download_photo_slides,
    facade_attr,
)

_X_STATUS_RE = re.compile(r"/(?:status|statuses)/(\d+)", re.IGNORECASE)
_X_HANDLE_RE = re.compile(r"(?:x|twitter)\.com/([A-Za-z0-9_]{1,15})/(?:status|statuses)/", re.IGNORECASE)


def _x_status_id(url: str) -> Optional[str]:
  m = _X_STATUS_RE.search(url or "")
  return m.group(1) if m else None


def _x_fallback_url(url: str) -> str:
  return re.sub(
      r"https?://(?:[a-z0-9]+\.)?(?:x|twitter)\.com",
      "https://fxtwitter.com",
      url or "",
      flags=re.IGNORECASE,
  )


async def extract_x_media_items(
    url: str, max_bytes: int = 10 * 1024 * 1024
) -> Tuple[List[Tuple[bytes, str]], Optional[str], Optional[str]]:
  """Resolve photos or videos from one X post via FxEmbed JSON, yt-dlp, or embed URL."""
  status_id = _x_status_id(url)
  fixed = _x_fallback_url(url)
  if not status_id:
    return [], fixed, None

  handle = (_X_HANDLE_RE.search(url).group(1) if _X_HANDLE_RE.search(url) else "i")
  session_getter = facade_attr("get_shared_http_session", get_shared_http_session)
  session = await session_getter()
  job_budget = SharedByteBudget(MAX_JOB_BYTES)
  tweet: Optional[Dict[str, Any]] = None
  try:
    api_url = f"https://api.fxtwitter.com/{handle}/status/{status_id}"
    async with session.get(
        api_url,
        headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
        timeout=aiohttp.ClientTimeout(total=10),
        allow_redirects=False,
    ) as resp:
      if resp.status == 200:
        _x_bytes = await read_bounded_stream(resp, max_bytes=2 * 1024 * 1024)
        payload = json.loads(_x_bytes.decode("utf-8", "replace")) if _x_bytes else None
        if isinstance(payload, dict) and payload.get("code") == 200 and isinstance(payload.get("tweet"), dict):
          tweet = payload["tweet"]
  except Exception:
    tweet = None

  if tweet:
    author = (tweet.get("author") or {}).get("name") or handle
    text = (tweet.get("text") or "").strip()
    caption = f"🐦 **{author}**" + (f" — {text[:180]}" if text else "")
    tweet_media = tweet.get("media") or {}
    entries = [e for e in (tweet_media.get("all") or []) if isinstance(e, dict)]

    photos = [
        str(e.get("url")) for e in entries
        if e.get("type") == "photo" and str(e.get("url", "")).startswith("http")
    ]
    if photos:
      files = await _download_photo_slides(
          photos, max_bytes=max_bytes, prefix="x", referer=f"https://x.com/{handle}",
          budget=job_budget)
      if files:
        _safe_gc_collect()
        return files, None, caption

    for entry in entries:
      if entry.get("type") not in ("video", "gif"):
        continue
      variants = [
          v for v in (entry.get("variants") or [])
          if isinstance(v, dict) and str(v.get("url", "")).startswith("http")
          and ("mp4" in (v.get("content_type") or "") or str(v.get("url")).split("?")[0].endswith(".mp4"))
      ]
      variants.sort(key=lambda v: int(v.get("bitrate") or 0), reverse=True)
      for variant in variants[:2]:
        got = await _download_one_video(
            str(variant["url"]), {"User-Agent": "Mozilla/5.0"}, max_bytes, budget=job_budget)
        if got:
          _safe_gc_collect()
          return [got], None, f"🎬 {caption}"

  if facade_attr("yt_dlp", yt_dlp) is not None:
    try:
      info = await run_ytdlp_json(
          url, timeout=9.0,
          extra=["-f", "best[vcodec^=avc1][ext=mp4]/best[ext=mp4]/best"],
      )
    except Exception:
      info = None
    if isinstance(info, dict) and isinstance(info.get("url"), str):
      got = await _download_one_video(
          info["url"], info.get("http_headers") or {"User-Agent": "Mozilla/5.0"}, max_bytes,
          budget=job_budget)
      if got:
        return [got], None, "🎬 **X**"

  return [], fixed, None
