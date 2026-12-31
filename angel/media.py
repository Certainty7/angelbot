"""Social media extraction facade: hardened yt-dlp first, minimal photo fallback."""
import asyncio
import hashlib
import html
import json
import re
import urllib.parse
from html.parser import HTMLParser
from http.cookies import CookieError, SimpleCookie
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
    _download_one_audio,
    _download_one_video,
    _download_photo_slides,
    _ensure_discord_playable_mp4,
    _fit_byte_budget,
    _fit_file_budget,
    _get_ffmpeg_semaphore,
    _is_valid_mp4_video_bytes,
    _mp4_transcode_argv,
    _mux_video_audio,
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
    "_download_one_audio",
    "_download_one_video",
    "_download_photo_slides",
    "_ensure_discord_playable_mp4",
    "_fit_byte_budget",
    "_fit_file_budget",
    "_get_ffmpeg_semaphore",
    "_is_valid_mp4_video_bytes",
    "_mp4_transcode_argv",
    "_mux_video_audio",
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
    r"^/(?:(?!share/)[A-Za-z0-9._]+/)?(?:p|reel|reels|tv)/([A-Za-z0-9_-]{5,64})(?:/|$)"
)
_IG_EMBED_PATH = re.compile(r"^/([A-Za-z0-9_-]{5,64})/?$")


def _is_instagram_host(url: str) -> bool:
  return is_allowed_hostname(url, _IG_HOSTS)


def _is_instagram_video_url(url: str) -> bool:
  """True for reel/TV/share-reel links where a cover image is never the answer."""
  if not _is_instagram_host(url):
    return False
  try:
    path = (urllib.parse.urlsplit(url).path or "").lower()
  except ValueError:
    return False
  parts = [part for part in path.split("/") if part]
  if not parts:
    return False
  if any(part in ("reel", "reels", "tv") for part in parts[:2]):
    return True
  if len(parts) >= 2 and parts[0] == "share" and parts[1] in ("r", "reel", "reels", "tv"):
    return True
  return False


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
    self.videos: List[str] = []
    self.has_video = False
    self._in_video = False

  def handle_starttag(self, tag: str, attrs) -> None:
    tag = tag.lower()
    attr = {str(k).lower(): (v or "") for k, v in attrs}
    if attr.get("data-media-type") == "GraphVideo":
      self.has_video = True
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
      elif key in {"og:video", "og:video:secure_url", "og:video:url"} and content:
        self.has_video = True
        self.videos.append(content)
    elif tag == "video":
      self.has_video = True
      self._in_video = True
      src = attr.get("src", "").strip()
      if src:
        self.videos.append(src)
    elif tag == "source" and self._in_video:
      src = attr.get("src", "").strip()
      if src:
        self.videos.append(src)

  def handle_endtag(self, tag: str) -> None:
    if tag.lower() == "video":
      self._in_video = False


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


def _find_tiktok_image_urls(value: Any, depth: int = 0) -> List[str]:
  if depth > 12:
    return []
  if isinstance(value, dict):
    image_post = value.get("imagePost")
    if isinstance(image_post, dict) and isinstance(image_post.get("images"), list):
      urls: List[str] = []
      for image in image_post["images"]:
        if not isinstance(image, dict):
          continue
        image_url = image.get("imageURL")
        if isinstance(image_url, dict):
          candidates = image_url.get("urlList")
          if isinstance(candidates, list):
            for candidate in candidates:
              if isinstance(candidate, str) and candidate.startswith(("http://", "https://")):
                urls.append(candidate)
                break
      if urls:
        return urls
    for child in value.values():
      found = _find_tiktok_image_urls(child, depth + 1)
      if found:
        return found
  elif isinstance(value, list):
    for child in value:
      found = _find_tiktok_image_urls(child, depth + 1)
      if found:
        return found
  return []


def _tiktok_photo_slide_urls(body: str) -> List[str]:
  """Extract ordered imagePost slides from TikTok's hydration JSON when present."""
  for match in re.finditer(r"<script\b[^>]*>(.*?)</script>", body, re.IGNORECASE | re.DOTALL):
    raw = match.group(1).strip()
    if not raw.startswith("{"):
      continue
    try:
      decoded = json.loads(raw)
    except (TypeError, ValueError):
      continue
    urls = _find_tiktok_image_urls(decoded)
    if urls:
      return urls[:10]
  return []


def _is_known_tiktok_video_url(url: str) -> bool:
  if not is_allowed_hostname(url, ("tiktok.com",)):
    return False
  try:
    path = (urllib.parse.urlsplit(url).path or "").lower()
  except ValueError:
    return False
  return "/video/" in path


def _decode_json_object_at(text: str, start: int) -> Optional[str]:
  """Extract one balanced JSON object starting at `start`, respecting strings."""
  depth = 0
  in_string = False
  escaped = False
  for idx in range(start, len(text)):
    ch = text[idx]
    if in_string:
      if escaped:
        escaped = False
      elif ch == "\\":
        escaped = True
      elif ch == '"':
        in_string = False
      continue
    if ch == '"':
      in_string = True
    elif ch == "{":
      depth += 1
    elif ch == "}":
      depth -= 1
      if depth == 0:
        return text[start : idx + 1]
  return None


def _iter_decoded_json(value: Any, depth: int = 0):
  """Yield dicts, decoding nested JSON strings such as contextJSON."""
  if depth > 8:
    return
  if isinstance(value, dict):
    yield value
    for child in value.values():
      yield from _iter_decoded_json(child, depth + 1)
  elif isinstance(value, list):
    for child in value:
      yield from _iter_decoded_json(child, depth + 1)
  elif isinstance(value, str) and value[:1] in "{[" and len(value) <= 2_000_000:
    try:
      parsed = json.loads(value)
    except (TypeError, ValueError):
      return
    yield from _iter_decoded_json(parsed, depth + 1)


def _shortcode_media_from_decoded(decoded: Any) -> Optional[Dict[str, Any]]:
  for obj in _iter_decoded_json(decoded):
    graphql = obj.get("graphql")
    if isinstance(graphql, dict) and isinstance(graphql.get("shortcode_media"), dict):
      return graphql["shortcode_media"]
    media = obj.get("shortcode_media")
    if isinstance(media, dict):
      return media
    typename = str(obj.get("__typename") or "")
    if typename.startswith("Graph") and any(
        key in obj for key in ("video_url", "display_url", "display_resources", "edge_sidecar_to_children")
    ):
      return obj
  return None


def _find_instagram_shortcode_media(body: str) -> Optional[Dict[str, Any]]:
  for marker in re.finditer(r"window\.__additionalDataLoaded\s*\(", body):
    brace = body.find("{", marker.end())
    if brace < 0:
      continue
    raw = _decode_json_object_at(body, brace)
    if not raw:
      continue
    try:
      decoded = json.loads(raw)
    except (TypeError, ValueError):
      continue
    found = _shortcode_media_from_decoded(decoded)
    if found:
      return found
  context_match = re.search(r'"contextJSON"\s*:\s*"((?:\\.|[^"\\])*)"', body)
  if context_match:
    try:
      inner = json.loads('"' + context_match.group(1) + '"')
      decoded = json.loads(inner)
    except (TypeError, ValueError):
      return None
    return _shortcode_media_from_decoded(decoded)
  return None


def _best_instagram_image_url(node: Dict[str, Any]) -> Optional[str]:
  best_url: Optional[str] = None
  best_key = (-1, -1)
  resources = node.get("display_resources")
  if isinstance(resources, list):
    for res in resources:
      if not isinstance(res, dict):
        continue
      url = res.get("src")
      if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        continue
      try:
        key = (int(res.get("config_width") or 0), int(res.get("config_height") or 0))
      except (TypeError, ValueError):
        key = (0, 0)
      if key >= best_key:
        best_key = key
        best_url = url
  versions = node.get("image_versions2")
  if isinstance(versions, dict):
    candidates = versions.get("candidates")
    if isinstance(candidates, list):
      for candidate in candidates:
        if not isinstance(candidate, dict):
          continue
        url = candidate.get("url")
        if not isinstance(url, str) or not url.startswith(("http://", "https://")):
          continue
        try:
          key = (int(candidate.get("width") or 0), int(candidate.get("height") or 0))
        except (TypeError, ValueError):
          key = (0, 0)
        if key >= best_key:
          best_key = key
          best_url = url
  if best_url:
    return best_url
  fallback = node.get("display_url")
  return fallback if isinstance(fallback, str) and fallback.startswith(("http://", "https://")) else None


def _best_instagram_video_url(node: Dict[str, Any]) -> Optional[str]:
  direct = node.get("video_url")
  if isinstance(direct, str) and direct.startswith(("http://", "https://")):
    return direct
  versions = node.get("video_versions")
  best_url: Optional[str] = None
  best_key = (-1, -1)
  if isinstance(versions, list):
    for version in versions:
      if not isinstance(version, dict):
        continue
      url = version.get("url")
      if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        continue
      try:
        key = (int(version.get("width") or 0), int(version.get("height") or 0))
      except (TypeError, ValueError):
        key = (0, 0)
      if key >= best_key:
        best_key = key
        best_url = url
  return best_url


def _instagram_structured_media(body: str) -> Tuple[bool, List[Tuple[str, str]]]:
  """Return ordered (kind, url) media from Instagram embed contextJSON."""
  media = _find_instagram_shortcode_media(body)
  if not isinstance(media, dict):
    return False, []
  items: List[Tuple[str, str]] = []

  def add_node(node: Any) -> None:
    if not isinstance(node, dict):
      return
    typename = str(node.get("__typename") or "")
    sidecar = node.get("edge_sidecar_to_children")
    if typename == "GraphSidecar" or isinstance(sidecar, dict):
      edges = sidecar.get("edges") if isinstance(sidecar, dict) else []
      if isinstance(edges, list):
        for edge in edges:
          if isinstance(edge, dict):
            add_node(edge.get("node") or edge)
      return
    is_video = (
        typename == "GraphVideo"
        or bool(node.get("is_video"))
        or bool(node.get("video_url"))
        or bool(node.get("video_versions"))
    )
    if is_video:
      url = _best_instagram_video_url(node)
      if url:
        items.append(("video", url))
    else:
      url = _best_instagram_image_url(node)
      if url:
        items.append(("image", url))

  add_node(media)
  return True, items


async def _download_instagram_structured(
    items: List[Tuple[str, str]], max_bytes: int
) -> List[Tuple[bytes, str]]:
  job_budget = SharedByteBudget(MAX_JOB_BYTES)
  files: List[Tuple[bytes, str]] = []
  image_batch: List[str] = []

  async def flush_images() -> None:
    nonlocal image_batch
    if not image_batch:
      return
    batch = list(dict.fromkeys(image_batch))[:10]
    image_batch = []
    slides = await _download_photo_slides(
        batch,
        max_bytes,
        "slide",
        referer="https://www.instagram.com/",
        budget=job_budget,
    )
    files.extend(slides)

  video_idx = 0
  for kind, raw_url in items:
    url = html.unescape(str(raw_url)).strip()
    if not _is_instagram_cdn_url(url):
      continue
    if not await asyncio.to_thread(_is_safe_public_http_url, url):
      continue
    if kind == "image":
      image_batch.append(url)
      if len(image_batch) >= 10:
        await flush_images()
      continue
    await flush_images()
    if video_idx >= 4 or job_budget.remaining <= 0:
      continue
    video_idx += 1
    got = await _download_one_video(
        url,
        {"User-Agent": _UA},
        min(max_bytes, job_budget.remaining),
        name=f"video_{video_idx}.mp4",
        budget=job_budget,
    )
    if got:
      files.append(got)
  await flush_images()
  return files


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
  structured_found, structured_items = _instagram_structured_media(body)
  if structured_found:
    return await _download_instagram_structured(structured_items, max_bytes)
  parser = _InstagramEmbedParser()
  try:
    parser.feed(body)
  except Exception:
    return []
  cleaned_videos: List[str] = []
  for candidate in dict.fromkeys(parser.videos):
    url = html.unescape(candidate).strip()
    if not _is_instagram_cdn_url(url):
      continue
    if not await asyncio.to_thread(_is_safe_public_http_url, url):
      continue
    cleaned_videos.append(url)
    if len(cleaned_videos) >= 4:
      break
  if cleaned_videos:
    job_budget = SharedByteBudget(MAX_JOB_BYTES)
    files: List[Tuple[bytes, str]] = []
    for idx, url in enumerate(cleaned_videos, start=1):
      if job_budget.remaining <= 0:
        break
      got = await _download_one_video(
          url,
          {"User-Agent": _UA, "Referer": "https://www.instagram.com/"},
          min(max_bytes, job_budget.remaining),
          name=f"video_{idx}.mp4",
          budget=job_budget,
      )
      if got:
        files.append(got)
    return files
  if parser.has_video or _is_instagram_video_url(source_url):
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


def _int_metric(node: Dict[str, Any], key: str) -> int:
  try:
    return int(node.get(key) or 0)
  except (TypeError, ValueError):
    return 0


def _node_is_image(node: Dict[str, Any]) -> bool:
  ext = str(node.get("ext") or "").lower()
  url = str(node.get("url") or "")
  if ext in ("jpg", "jpeg", "png", "webp", "heic") or _IMAGE_EXT.search(url):
    return True
  return node.get("vcodec") == "none" and node.get("acodec") == "none"


def _node_is_video(node: Dict[str, Any]) -> bool:
  vcodec = str(node.get("vcodec") or "").strip().lower()
  if vcodec == "none":
    return False
  ext = str(node.get("ext") or "").lower()
  url = str(node.get("url") or "")
  if ext in ("mp4", "mov", "m4v", "webm") or _VIDEO_EXT.search(url):
    return True
  return bool(vcodec)


def _node_is_audio(node: Dict[str, Any]) -> bool:
  if _node_is_image(node) or _node_is_video(node):
    return False
  ext = str(node.get("ext") or "").lower()
  url = str(node.get("url") or "")
  vcodec = str(node.get("vcodec") or "").strip().lower()
  acodec = str(node.get("acodec") or "").strip().lower()
  if vcodec == "none" and acodec and acodec != "none":
    return True
  if ext in ("m4a", "mp3", "aac", "opus", "ogg", "oga", "wav", "flac"):
    return True
  return bool(re.search(r"\.(?:m4a|mp3|aac|opus|ogg|oga|wav|flac)(?:$|[?#])", url, re.IGNORECASE))


def _node_has_audio(node: Dict[str, Any]) -> bool:
  acodec = node.get("acodec")
  if acodec is None:
    return True
  return str(acodec).strip().lower() not in ("", "none")


def _video_rank_key(node: Dict[str, Any]) -> Tuple[int, int, int, int, int]:
  vcodec = str(node.get("vcodec") or "").strip().lower()
  acodec = str(node.get("acodec") or "").strip().lower()
  video_ok = (not vcodec) or vcodec.startswith(("avc1", "avc", "h264"))
  audio_ok = (not acodec) or acodec.startswith(("mp4a", "aac"))
  ext = str(node.get("ext") or "").lower()
  url = str(node.get("url") or "").lower().split("?", 1)[0]
  mp4 = 1 if ext in ("mp4", "m4v") or url.endswith((".mp4", ".m4v")) else 0
  filesize = _int_metric(node, "filesize") or _int_metric(node, "filesize_approx")
  return (
      int(video_ok and audio_ok),
      mp4,
      filesize,
      _int_metric(node, "height"),
      _int_metric(node, "tbr"),
  )


def _audio_rank_key(node: Dict[str, Any]) -> Tuple[int, int, int, int, int]:
  acodec = str(node.get("acodec") or "").strip().lower()
  audio_ok = (not acodec) or acodec.startswith(("mp4a", "aac"))
  ext = str(node.get("ext") or "").lower()
  url = str(node.get("url") or "").lower().split("?", 1)[0]
  m4a = 1 if ext in ("m4a", "mp4", "aac") or url.endswith((".m4a", ".mp4", ".aac")) else 0
  filesize = _int_metric(node, "filesize") or _int_metric(node, "filesize_approx")
  return (
      int(audio_ok),
      m4a,
      filesize,
      _int_metric(node, "abr"),
      _int_metric(node, "tbr"),
  )


def _media_headers(node: Dict[str, Any], fallback: Dict[str, str]) -> Dict[str, str]:
  """yt-dlp keeps CDN cookies outside http_headers; TikTok answers 403 without them."""
  headers = dict(node.get("http_headers") or fallback)
  try:
    jar = SimpleCookie(node.get("cookies") or "")
  except CookieError:
    return headers
  pairs = [
      f"{name}={morsel.value}" for name, morsel in jar.items()
      if morsel["domain"] and is_allowed_hostname(str(node.get("url") or ""), (morsel["domain"],))
  ]
  if pairs:
    headers["Cookie"] = "; ".join(pairs)
  return headers


def _is_direct_format(node: Any) -> bool:
  """A single-file http(s) format; HLS/DASH manifests cannot be fetched as one body."""
  return (
      isinstance(node, dict) and isinstance(node.get("url"), str)
      and node["url"].startswith(("http://", "https://"))
      and node.get("protocol") in (None, "http", "https")
  )


def _append_best_audio(
    formats: List[Any], headers: Dict[str, str], out: List[Tuple[str, str, Dict[str, str]]]
) -> None:
  audios = [
      f for f in formats
      if _is_direct_format(f) and _node_is_audio(f)
  ]
  if not audios:
    return
  best = max(audios, key=_audio_rank_key)
  out.append(("audio", best["url"], _media_headers(best, headers)))


def _collect_formats(
    formats: List[Any], headers: Dict[str, str], out: List[Tuple[str, str, Dict[str, str]]]
) -> None:
  valid = [f for f in formats if _is_direct_format(f)]
  videos = [f for f in valid if _node_is_video(f)]
  if videos:
    muxed = [f for f in videos if _node_has_audio(f)]
    if muxed:
      best = max(muxed, key=_video_rank_key)
      out.append(("video", best["url"], _media_headers(best, headers)))
      return
    best = max(videos, key=_video_rank_key)
    out.append(("video", best["url"], _media_headers(best, headers)))
    _append_best_audio(valid, headers, out)
    return
  for fmt in valid:
    if _node_is_image(fmt):
      out.append(("image", fmt["url"], fmt.get("http_headers") or headers))


def _collect_media_candidates(info: Dict[str, Any], out: List[Tuple[str, str, Dict[str, str]]]) -> None:
  """Flatten yt-dlp info into ordered (kind, url, headers) candidates."""
  entries = info.get("entries")
  if isinstance(entries, list):
    found: List[Tuple[str, str, Dict[str, str]]] = []
    for entry in entries:
      if not isinstance(entry, dict):
        continue
      before = len(found)
      _collect_media_candidates(entry, found)
      # yt-dlp returns an Instagram carousel photo as an entry with thumbnails only.
      thumbs = entry.get("thumbnails") or []
      if len(found) == before and entry.get("extractor_key") == "Instagram" and thumbs and not entry.get("duration"):
        found.append(("image", str(thumbs[-1].get("url") or ""), {}))
    # A photo-only post keeps using the embed page.
    if any(kind != "image" or headers for kind, _url, headers in found):
      out.extend(found)
    return
  headers = _media_headers(info, {})
  formats = info.get("formats") if isinstance(info.get("formats"), list) else []
  requested = info.get("requested_formats") if isinstance(info.get("requested_formats"), list) else []
  direct = info.get("url")
  if isinstance(direct, str) and direct.startswith(("http://", "https://")):
    if _node_is_image(info):
      out.append(("image", direct, headers))
    elif _node_is_video(info) or formats:
      out.append(("video", direct, headers))
      if _node_is_video(info) and not _node_has_audio(info):
        _append_best_audio(formats or requested, headers, out)
    elif _node_is_audio(info):
      out.append(("audio", direct, headers))
    return
  if formats:
    _collect_formats(formats, headers, out)
    return
  if requested:
    _collect_formats(requested, headers, out)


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
  image_batch: List[str] = []

  async def flush_images() -> None:
    nonlocal image_batch
    if not image_batch:
      return
    pending = list(dict.fromkeys(image_batch))[:10]
    image_batch = []
    batch: List[str] = []
    for image_url in pending:
      if image_url in seen:
        continue
      if await asyncio.to_thread(_is_safe_public_http_url, image_url):
        seen.add(image_url)
        batch.append(image_url)
    if not batch:
      return
    slides = await _download_photo_slides(
        batch,
        max_bytes,
        "slide",
        referer=source_url,
        budget=job_budget,
    )
    files.extend(slides)

  video_idx = 0
  idx = 0
  while idx < len(candidates):
    kind, url, headers = candidates[idx]
    if kind == "image":
      image_batch.append(url)
      if len(image_batch) >= 10:
        await flush_images()
      idx += 1
      continue
    await flush_images()
    if kind == "audio":
      idx += 1
      continue
    if kind != "video":
      idx += 1
      continue
    audio_candidate = None
    if idx + 1 < len(candidates) and candidates[idx + 1][0] == "audio":
      audio_candidate = candidates[idx + 1]
      idx += 2
    else:
      idx += 1
    if video_idx >= 4 or url in seen:
      continue
    if job_budget.remaining <= 0 or not await asyncio.to_thread(_is_safe_public_http_url, url):
      continue
    video_idx += 1
    seen.add(url)
    got = await _download_one_video(
        url,
        headers or {"User-Agent": _UA},
        min(max_bytes, job_budget.remaining),
        name=f"video_{video_idx}.mp4",
        budget=job_budget,
    )
    if not got:
      continue
    if audio_candidate:
      _audio_kind, audio_url, audio_headers = audio_candidate
      if job_budget.remaining > 0 and await asyncio.to_thread(
          _is_safe_public_http_url, audio_url
      ):
        audio_bytes = await _download_one_audio(
            audio_url,
            audio_headers or {"User-Agent": _UA},
            min(max_bytes, job_budget.remaining),
            budget=job_budget,
        )
        if audio_bytes:
          merged = await _mux_video_audio(got[0], audio_bytes, max_bytes)
          if merged:
            got = (merged, got[1])
    files.append(got)
  await flush_images()
  caption = str(info.get("title") or info.get("description") or "").strip()[:280] or None
  return files, caption


async def _fallback_photo_slides(source_url: str, max_bytes: int) -> List[Tuple[bytes, str]]:
  """Fetch page metadata safely; Instagram uses its structured embed page."""
  if _is_instagram_host(source_url):
    return await _instagram_embed_slides(source_url, max_bytes)
  session_getter = facade_attr("get_shared_http_session", get_shared_http_session)
  session = await session_getter()
  try:
    final_url, status, _ctype, raw = await safe_fetch_response(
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
  cleaned = _tiktok_photo_slide_urls(body)
  if not cleaned and not any(map(_is_known_tiktok_video_url, (source_url, final_url))):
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
    if not files and info.get("url") and info.get("formats"):
      # Dead CDN mirror or over the upload cap: try the next-best format once.
      rest = [
          f for f in info["formats"]
          if f.get("url") != info["url"] and _int_metric(f, "filesize") <= max_bytes
      ]
      files, caption = await _download_from_info(
          {**info, "url": None, "formats": rest}, source_url, max_bytes
      )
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
