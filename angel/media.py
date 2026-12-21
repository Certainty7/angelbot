"""Social media extraction facade: hardened yt-dlp first, minimal photo fallback."""
import asyncio
import hashlib
import html
import re
import urllib.parse
from html.parser import HTMLParser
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
    is_instagram_placeholder_url,
    perform_full_system_and_bot_update,
    perform_storage_cleanup,
    resolve_social_redirect_and_clean,
)
from .net import (
    SharedByteBudget,
    get_shared_http_session,
    is_allowed_hostname,
    safe_fetch_response,
    validate_ig_shortcode,
)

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
    "is_instagram_placeholder_url",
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

_IG_HOSTS = ("instagram.com", "instagr.am")
_IG_SHORTCODE_PATH = re.compile(
    r"^/(?:[A-Za-z0-9._]+/)?(?:p|reel|reels|tv)/([A-Za-z0-9_-]{5,64})(?:/|$)"
)
_IG_EMBED_PATH = re.compile(r"^/([A-Za-z0-9_-]{5,64})/?$")


def _is_instagram_host(url: str) -> bool:
  return is_allowed_hostname(url, _IG_HOSTS)


def _instagram_shortcode_from_url(url: str) -> Optional[str]:
  try:
    parsed = urllib.parse.urlsplit(url)
  except ValueError:
    return None
  if not _is_instagram_host(url):
    return None
  host = (parsed.hostname or "").lower().rstrip(".")
  path = parsed.path or "/"
  match = _IG_SHORTCODE_PATH.match(path)
  if match:
    try:
      return validate_ig_shortcode(match.group(1))
    except ValueError:
      return None
  if host == "instagr.am" or host.endswith(".instagr.am"):
    match = _IG_EMBED_PATH.match(path)
    if match:
      try:
        return validate_ig_shortcode(match.group(1))
      except ValueError:
        return None
  return None


class _InstagramPageParser(HTMLParser):
  """Collect canonical/og:url links from a public Instagram page."""

  def __init__(self) -> None:
    super().__init__(convert_charrefs=True)
    self.urls: List[str] = []

  def handle_starttag(self, tag: str, attrs) -> None:
    if tag.lower() != "link":
      return
    attr = {str(k).lower(): (v or "") for k, v in attrs}
    rels = attr.get("rel", "").lower().split()
    href = attr.get("href", "").strip()
    if "canonical" in rels and href:
      self.urls.append(href)


class _InstagramEmbedParser(HTMLParser):
  """Parse real post media from Instagram's cookie-free embed markup."""

  def __init__(self) -> None:
    super().__init__(convert_charrefs=True)
    self.images: List[str] = []
    self.meta_images: List[str] = []

  def handle_starttag(self, tag: str, attrs) -> None:
    tag = tag.lower()
    attr = {str(k).lower(): (v or "") for k, v in attrs}
    if tag == "img":
      classes = attr.get("class", "").split()
      src = attr.get("src", "").strip()
      if "EmbeddedMediaImage" in classes and src:
        self.images.append(src)
    elif tag == "meta":
      key = (attr.get("property") or attr.get("name") or "").lower()
      content = attr.get("content", "").strip()
      if key in {"og:image", "og:image:secure_url"} and content:
        self.meta_images.append(content)


def _is_instagram_cdn_url(url: str) -> bool:
  try:
    parsed = urllib.parse.urlsplit(url)
  except ValueError:
    return False
  if parsed.scheme.lower() != "https" or parsed.username or parsed.password:
    return False
  host = (parsed.hostname or "").lower().rstrip(".")
  if not host:
    return False
  if not (host == "cdninstagram.com" or host.endswith(".cdninstagram.com")
          or host == "fbcdn.net" or host.endswith(".fbcdn.net")):
    return False
  return not is_instagram_placeholder_url(url)


def _meta_image_urls(body: str) -> List[str]:
  urls: List[str] = []
  for m in _META_IMAGE.finditer(body):
    value = m.group(1) or m.group(2)
    if value:
      urls.append(html.unescape(value))
  return [u for u in dict.fromkeys(urls) if not is_instagram_placeholder_url(u)]


async def _canonical_instagram_shortcode(url: str, headers: Dict[str, str]) -> Optional[str]:
  shortcode = _instagram_shortcode_from_url(url)
  if shortcode:
    return shortcode
  if not _is_instagram_host(url):
    return None
  session_getter = facade_attr("get_shared_http_session", get_shared_http_session)
  try:
    session = await session_getter()
    final_url, status, _ctype, raw = await safe_fetch_response(
        url,
        allowed_domains=_IG_HOSTS,
        max_bytes=1024 * 1024,
        headers=headers,
        session=session,
        timeout=10.0,
    )
  except Exception:
    return None
  if not _is_instagram_host(final_url):
    return None
  shortcode = _instagram_shortcode_from_url(final_url)
  if shortcode:
    return shortcode
  if status != 200 or not raw:
    return None
  body = raw.decode("utf-8", "replace")
  parser = _InstagramPageParser()
  try:
    parser.feed(body)
  except Exception:
    return None
  candidates = list(parser.urls)
  for m in re.finditer(
      r"<meta\b[^>]*(?:property|name)=[\"'](?:og:url)[\"'][^>]*content=[\"']([^\"']+)[\"']|"
      r"<meta\b[^>]*content=[\"']([^\"']+)[\"'][^>]*(?:property|name)=[\"'](?:og:url)[\"']",
      body,
      re.IGNORECASE,
  ):
    value = m.group(1) or m.group(2)
    if value:
      candidates.append(html.unescape(value))
  for candidate in candidates:
    if not _is_instagram_host(candidate):
      continue
    shortcode = _instagram_shortcode_from_url(candidate)
    if shortcode:
      return shortcode
  return None


async def _instagram_embed_slides(source_url: str, max_bytes: int) -> List[Tuple[bytes, str]]:
  headers = {"User-Agent": _UA, "Accept": "text/html,application/xhtml+xml"}
  shortcode = await _canonical_instagram_shortcode(source_url, headers)
  if not shortcode:
    return []
  embed_url = f"https://www.instagram.com/p/{shortcode}/embed/captioned/?_fb_noscript=1"
  session_getter = facade_attr("get_shared_http_session", get_shared_http_session)
  try:
    session = await session_getter()
    _final, status, _ctype, raw = await safe_fetch_response(
        embed_url,
        allowed_domains=("instagram.com", "www.instagram.com"),
        max_bytes=1024 * 1024,
        headers=headers,
        session=session,
        timeout=12.0,
    )
  except Exception:
    return []
  if status != 200 or not raw:
    return []
  body = raw.decode("utf-8", "replace")
  parser = _InstagramEmbedParser()
  try:
    parser.feed(body)
  except Exception:
    return []
  candidates = list(dict.fromkeys(parser.images + parser.meta_images))
  cleaned: List[str] = []
  for candidate in candidates:
    url = html.unescape(candidate).strip()
    if not _is_instagram_cdn_url(url):
      continue
    if not await asyncio.to_thread(_is_safe_public_http_url, url):
      continue
    cleaned.append(url)
    if len(cleaned) >= 10:
      break
  if not cleaned:
    return []
  job_budget = SharedByteBudget(MAX_JOB_BYTES)
  return await _download_photo_slides(
      cleaned,
      max_bytes,
      "slide",
      referer="https://www.instagram.com/",
      budget=job_budget,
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
  """Fetch page metadata safely; Instagram uses its structured embed page."""
  if _is_instagram_host(source_url):
    return await _instagram_embed_slides(source_url, max_bytes)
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
  cleaned = _meta_image_urls(body)[:10]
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
