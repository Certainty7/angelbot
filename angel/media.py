"""Social media extraction facade: hardened yt-dlp first, minimal photo fallback."""
import asyncio
import hashlib
import html
import re
from typing import Any, Dict, List, Optional, Tuple

import aiohttp

from .config import FFMPEG_EXE, Image, logger, yt_dlp
from .downloader import run_ytdlp_json
from .images import _is_safe_public_http_url
from .media_pipeline import (
    MAX_JOB_BYTES,
    SOCIAL_URL_REGEX,
    _allowed_social_host,
    _create_private_temp_dir,
    _dedupe_downloaded_slides,
    _download_one_video,
    _download_photo_slides,
    _ensure_discord_playable_mp4,
    _fit_byte_budget,
    _fit_file_budget,
    _get_active_audio_stage_files,
    _get_ffmpeg_semaphore,
    _is_valid_mp4_video_bytes,
    _mp4_transcode_argv,
    _normalize_image_bytes,
    _normalize_image_bytes_sync,
    _read_file_sync,
    _write_file_sync,
    cap_retained_photos,
    chunk_slides,
    facade_attr,
    is_gif_payload,
    perform_full_system_and_bot_update,
    perform_storage_cleanup,
    resolve_social_redirect_and_clean,
)
from .net import SharedByteBudget, get_shared_http_session, is_allowed_hostname, safe_fetch_response

__all__ = [
    "FFMPEG_EXE",
    "Image",
    "MAX_JOB_BYTES",
    "SOCIAL_URL_REGEX",
    "_allowed_social_host",
    "_create_private_temp_dir",
    "_dedupe_downloaded_slides",
    "_download_one_video",
    "_download_photo_slides",
    "_ensure_discord_playable_mp4",
    "_fit_byte_budget",
    "_fit_file_budget",
    "_get_active_audio_stage_files",
    "_get_ffmpeg_semaphore",
    "_is_valid_mp4_video_bytes",
    "_mp4_transcode_argv",
    "_normalize_image_bytes",
    "_normalize_image_bytes_sync",
    "_process_social_media_url_multi",
    "_read_file_sync",
    "_write_file_sync",
    "cap_retained_photos",
    "chunk_slides",
    "facade_attr",
    "get_shared_http_session",
    "is_gif_payload",
    "perform_full_system_and_bot_update",
    "perform_storage_cleanup",
    "process_social_media_url",
    "process_social_media_url_multi",
    "resolve_social_redirect_and_clean",
    "run_ytdlp_json",
    "yt_dlp",
]

_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
_IMAGE_EXT = re.compile(r"\.(?:jpe?g|png|webp|heic)(?:$|[?#])", re.IGNORECASE)
_VIDEO_EXT = re.compile(r"\.(?:mp4|mov|m4v|webm)(?:$|[?#])", re.IGNORECASE)
_META_IMAGE = re.compile(
    r"<meta\b[^>]*(?:property|name)=[\"'](?:og:image(?::secure_url)?|twitter:image)[\"'][^>]*"
    r"content=[\"']([^\"']+)[\"']"
    r"|<meta\b[^>]*content=[\"']([^\"']+)[\"'][^>]*"
    r"(?:property|name)=[\"'](?:og:image(?::secure_url)?|twitter:image)[\"']",
    re.IGNORECASE,
)
_HTML_IMAGE = re.compile(
    r"https?://[^\s\"'<>\\]+?\.(?:jpe?g|png|webp)(?:\?[^\s\"'<>\\]*)?", re.IGNORECASE
)


def _node_is_image(node: Dict[str, Any]) -> bool:
  ext = str(node.get("ext") or "").lower()
  url = str(node.get("url") or "")
  if ext in ("jpg", "jpeg", "png", "webp", "heic") or _IMAGE_EXT.search(url):
    return True
  return node.get("vcodec") == "none" and node.get("acodec") == "none"


def _node_is_video(node: Dict[str, Any]) -> bool:
  ext = str(node.get("ext") or "").lower()
  url = str(node.get("url") or "")
  vcodec = node.get("vcodec")
  if ext in ("mp4", "mov", "m4v", "webm") or _VIDEO_EXT.search(url):
    return True
  return bool(vcodec and vcodec != "none")


def _collect_media_candidates(info: Dict[str, Any], out: List[Tuple[str, str, Dict[str, str]]]) -> None:
  """Flatten yt-dlp info into ordered (kind, url, headers) candidates."""
  entries = info.get("entries")
  if isinstance(entries, list):
    for entry in entries:
      if isinstance(entry, dict):
        _collect_media_candidates(entry, out)
    return
  headers = info.get("http_headers") if isinstance(info.get("http_headers"), dict) else {}
  direct = info.get("url")
  if isinstance(direct, str) and direct.startswith(("http://", "https://")):
    if _node_is_image(info):
      out.append(("image", direct, headers))
    elif _node_is_video(info) or info.get("formats"):
      out.append(("video", direct, headers))
    return
  formats = info.get("formats")
  if isinstance(formats, list):
    videos = [f for f in formats if isinstance(f, dict) and isinstance(f.get("url"), str)
              and f["url"].startswith(("http://", "https://")) and _node_is_video(f)]
    if videos:
      best = max(
          videos,
          key=lambda f: (
              int(f.get("filesize") or f.get("filesize_approx") or 0),
              int(f.get("height") or 0),
              int(f.get("tbr") or 0),
          ),
      )
      out.append(("video", best["url"], best.get("http_headers") or headers))
      return
    for fmt in formats:
      if isinstance(fmt, dict) and isinstance(fmt.get("url"), str) and _node_is_image(fmt):
        out.append(("image", fmt["url"], fmt.get("http_headers") or headers))


async def _download_from_info(
    info: Dict[str, Any], source_url: str, max_bytes: int
) -> Tuple[List[Tuple[bytes, str]], Optional[str]]:
  candidates: List[Tuple[str, str, Dict[str, str]]] = []
  _collect_media_candidates(info, candidates)
  if not candidates:
    return [], None
  job_budget = SharedByteBudget(MAX_JOB_BYTES)
  files: List[Tuple[bytes, str]] = []
  seen: set = set()
  videos = [c for c in candidates if c[0] == "video"]
  images = [c[1] for c in candidates if c[0] == "image"]
  if videos:
    for idx, (_kind, url, headers) in enumerate(videos[:4], start=1):
      if job_budget.remaining <= 0 or not await asyncio.to_thread(_is_safe_public_http_url, url):
        break
      got = await _download_one_video(
          url,
          headers or {"User-Agent": _UA},
          min(max_bytes, job_budget.remaining),
          name=f"video_{idx}.mp4",
          budget=job_budget,
      )
      if got:
        files.append(got)
        seen.add(url)
  uniq_images = [u for u in dict.fromkeys(images) if u not in seen]
  if uniq_images:
    slides = await _download_photo_slides(
        uniq_images,
        max_bytes,
        "slide",
        referer=source_url,
        budget=job_budget,
    )
    files.extend(slides)
  caption = str(info.get("title") or info.get("description") or "").strip()[:280] or None
  return files, caption


async def _fallback_photo_slides(source_url: str, max_bytes: int) -> List[Tuple[bytes, str]]:
  """Fetch page HTML safely and download og:image / embedded photo URLs."""
  session_getter = facade_attr("get_shared_http_session", get_shared_http_session)
  session = await session_getter()
  try:
    _final, status, _ctype, raw = await safe_fetch_response(
        source_url,
        headers={"User-Agent": _UA, "Accept": "text/html,application/xhtml+xml"},
        max_bytes=1024 * 1024,
        session=session,
        timeout=aiohttp.ClientTimeout(total=12),
    )
  except Exception:
    return []
  if status != 200 or not raw:
    return []
  body = raw.decode("utf-8", "replace")
  urls: List[str] = []
  for m in _META_IMAGE.finditer(body):
    value = m.group(1) or m.group(2)
    if value:
      urls.append(html.unescape(value))
  if not urls:
    urls = [html.unescape(m.group(0)) for m in _HTML_IMAGE.finditer(body)]
  cleaned = [u for u in dict.fromkeys(urls) if u.startswith(("http://", "https://"))][:10]
  if not cleaned:
    return []
  job_budget = SharedByteBudget(MAX_JOB_BYTES)
  return await _download_photo_slides(
      cleaned, max_bytes, "slide", referer=source_url, budget=job_budget
  )


async def _extract_social_media(
    source_url: str, max_bytes: int
) -> Tuple[List[Tuple[bytes, str]], Optional[str], Optional[str]]:
  info = None
  if facade_attr("yt_dlp", yt_dlp) is not None:
    try:
      info = await run_ytdlp_json(source_url, timeout=25.0)
    except Exception:
      info = None
  if isinstance(info, dict):
    files, caption = await _download_from_info(info, source_url, max_bytes)
    if files:
      return files, None, caption
  if is_allowed_hostname(source_url, ("reddit.com", "redd.it")):
    fixed = re.sub(
        r"https?://(?:[a-z0-9]+\.)?reddit\.com",
        "https://rxddit.com",
        source_url,
        flags=re.IGNORECASE,
    )
    return [], fixed, None
  slides = await _fallback_photo_slides(source_url, max_bytes)
  if slides:
    return slides, None, None
  return [], None, None


async def process_social_media_url_multi(
    url: str, max_bytes: int = 10 * 1024 * 1024
) -> Tuple[List[Tuple[bytes, str]], Optional[str], Optional[str]]:
  """Extract media inside the per-job byte budget."""
  files, fixed_url, caption = await _process_social_media_url_multi(url, max_bytes)
  if files:
    kept, dropped = _fit_file_budget(files)
    if dropped:
      logger.info(
          "gallery-budget url_sha=%s dropped=%d kept=%d budget_mb=%d",
          hashlib.sha256(url.encode()).hexdigest()[:8],
          dropped,
          len(kept),
          MAX_JOB_BYTES // (1024 * 1024),
      )
    files = kept
  return files, fixed_url, caption


async def _process_social_media_url_multi(
    url: str, max_bytes: int = 10 * 1024 * 1024
) -> Tuple[List[Tuple[bytes, str]], Optional[str], Optional[str]]:
  """Extract playable video(s) or photo albums from supported social hosts."""
  if not _allowed_social_host(url):
    return [], None, None
  resolved_url = await resolve_social_redirect_and_clean(url)
  if not _allowed_social_host(resolved_url) or not await asyncio.to_thread(
      _is_safe_public_http_url, resolved_url
  ):
    return [], None, None
  if is_allowed_hostname(resolved_url, ("instagram.com", "instagr.am", "ddinstagram.com")):
    resolved_url = re.sub(r"/reels/", "/reel/", resolved_url, flags=re.IGNORECASE)
  return await _extract_social_media(resolved_url, max_bytes)


async def process_social_media_url(url: str) -> Tuple[Optional[bytes], Optional[str], Optional[str], str]:
  """Backward-compatible single-file wrapper around process_social_media_url_multi."""
  files, fixed_url, caption = await process_social_media_url_multi(url)
  if files:
    return files[0][0], None, caption, files[0][1]
  return None, fixed_url, caption, "video.mp4"
