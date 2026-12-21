"""Resolve a playable audio stream without ever blocking the event loop.

One `yt-dlp -j` call per candidate returns metadata and the direct stream URL.
Search sources are tried in order (SoundCloud before YouTube), and
every failure is turned into a reason string instead of an exception into the
player.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import time
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

from .config import BASE_DIR, logger
from .net import (
    get_ytdlp_semaphore,
    is_valid_http_url_syntax,
    safe_fetch_response,
    safe_fetch_text,
    validate_extracted_stream_url,
)
from .images import _is_safe_public_http_url
from .downloader import (
    _find_youtube_cookies_file,
    _is_safe_cookie_target,
    read_bounded_subprocess_stdout,
    subprocess_session_kwargs,
    terminate_process_tree,
)

YTDLP = os.path.join(BASE_DIR, "venv", "bin", "yt-dlp")
DENO = "/usr/local/bin/deno"
DEFAULT_TIMEOUT = 30.0
MAX_DURATION = 6 * 3600  # a 6-hour stream is a mistake, not a request
MAX_YTDLP_STDOUT_BYTES = 2 * 1024 * 1024
RESOLVE_BEST_DEADLINE_S = 45.0
MAX_SPOTIFY_TRACKS = 15

# Search order: SoundCloud, then a direct URL, then YouTube.
SEARCH_SOURCES: Tuple[Tuple[str, str], ...] = (("SoundCloud", "scsearch"), ("YouTube", "ytsearch"))

# YouTube needs cookies (bot check) and a JS runtime (sig/nsig). Both are optional at runtime:
# without them the source drops out of the chain.
YOUTUBE_ENABLED = os.environ.get("MUSIC_YOUTUBE", "1").strip().lower() not in {"0", "false", "no", "off"}


def _build_args(target: str, *, json_flag: str = "-j", extra: Optional[List[str]] = None) -> List[str]:
  """Hardened yt-dlp argv: ignore user config, no generic extractor, `--`, scoped cookies.

  The cookie file is discovered exactly like the social-media path (`YOUTUBE_COOKIES_FILE`
  first), so the retry instruction that names that variable actually takes effect here.
  """
  args = [json_flag, "--ignore-config", "--no-warnings", "--no-playlist",
          "--use-extractors", "default,-generic", "-S", "proto:https"]
  if os.path.exists(DENO):
    args += ["--js-runtimes", f"deno:{DENO}"]
  if extra:
    args += list(extra)
  cookie_file = _find_youtube_cookies_file()
  if cookie_file and (
      target.startswith("ytsearch")
      or (is_valid_http_url_syntax(target) and _is_safe_cookie_target(target))
  ):
    args += ["--cookies", cookie_file]
  args += ["--", target]
  return args


class ResolveError(RuntimeError):
  """The query could not be turned into a playable stream."""


# What a user must never see in a "not found" reply.
_INTERNAL_NOISE = ("Expecting value", "JSONDecodeError", "UnicodeDecodeError", "Traceback",
                   "Expecting property name", "Extra data")


def clean_reason(text: str) -> str:
  """Turn a resolver failure into one short user-facing sentence.

  Parser errors are a bug in the extractor handshake, not a message for the owner:
  they collapse into the same "nothing found" line the user can act on.
  """
  raw = (text or "").strip()
  if not raw:
    return "لا توجد نتيجة لهذا البحث"
  if any(noise in raw for noise in _INTERNAL_NOISE):
    return "لا توجد نتيجة لهذا البحث"
  return raw[:180]


def _safe_ffmpeg_headers(headers: Any) -> Dict[str, str]:
    """Only the headers FFmpeg needs for a CDN, never credentials.

    SoundCloud/YouTube CDNs reject the default FFmpeg UA while accepting the
    browser-like UA yt-dlp used. Cookies/Authorization must not travel to a
    redirect target, so they are dropped here.
    """
    if not isinstance(headers, dict):
        return {}
    allowed = {"user-agent", "referer", "origin", "accept-language"}
    cleaned: Dict[str, str] = {}
    for k, v in headers.items():
        if not v:
            continue
        key = str(k).replace("\r", "").replace("\n", "")
        if key.lower() not in allowed:
            continue
        val = str(v).replace("\r", "").replace("\n", "")
        if val:
            cleaned[key] = val
    return cleaned


_YOUTUBE_HOSTS = frozenset({
    "youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be",
})


def _is_youtube_url(url: str) -> bool:
    try:
        host = (urllib.parse.urlparse(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    return host in _YOUTUBE_HOSTS or host.endswith(".youtube.com")


def _youtube_oembed_url(url: str) -> str:
    """Public metadata endpoint (no cookies): title for a SoundCloud fallback."""
    return "https://www.youtube.com/oembed?" + urllib.parse.urlencode({"url": url, "format": "json"})


async def _youtube_oembed_title(url: str) -> str:
    """Best-effort title for a YouTube URL that yt-dlp could not extract.

    The public oEmbed endpoint is not behind the bot check. If it answers, the
    caller can search SoundCloud for the same song and play that instead of
    failing the request with a raw `yt-dlp exit 1`.
    """
    try:
        _final, status, text = await safe_fetch_text(
            _youtube_oembed_url(url),
            allowed_domains=("youtube.com",),
            max_bytes=64 * 1024,
            headers={"User-Agent": "AngelBot/10"},
        )
    except Exception:
        return ""
    if status != 200:
        return ""
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return ""
    title = data.get("title") if isinstance(data, dict) else ""
    return str(title or "").strip()[:200]


def parse_info(payload: str) -> Dict[str, Any]:
  """Turn one `yt-dlp -j` document into the fields the player needs (pure)."""
  data = json.loads(payload)
  if isinstance(data, dict) and data.get("_type") == "playlist":
    entries = data.get("entries") or []
    if not entries:
      raise ResolveError("nothing found")
    data = entries[0]
  if not isinstance(data, dict):
    raise ResolveError("unexpected extractor output")

  url = data.get("url") or ""
  if not url:
    raise ResolveError("no stream url in extractor output")

  title = (data.get("title") or "بدون عنوان").strip()
  return {
      "title": title[:120],
      "stream_url": url,
      "webpage_url": data.get("webpage_url") or data.get("original_url") or "",
      "duration": float(data.get("duration") or 0),
      "ext": data.get("ext") or "",
      "uploader": data.get("uploader") or data.get("channel") or "",
      "http_headers": _safe_ffmpeg_headers(data.get("http_headers")),
  }


def build_target(query: str, source: str) -> str:
  """`url` passes through; a search source becomes yt-dlp's `scsearch1:<q>` form."""
  query = (query or "").strip()
  if source in {"url", "direct"}:
    return query
  return f"{source}1:{query}"


def is_url(text: str) -> bool:
  return (text or "").strip().lower().startswith(("http://", "https://"))


# Direct audio URLs are restricted to trusted media hosts; searches remain text queries.
_TRUSTED_AUDIO_HOSTS = frozenset({
    "youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "music.youtube.com",
    "soundcloud.com", "www.soundcloud.com", "m.soundcloud.com", "on.soundcloud.com", "snd.sc",
})

_SPOTIFY_HOST = "open.spotify.com"
_SPOTIFY_SHORT_HOSTS = frozenset({"spotify.link", "spoti.fi"})
_SPOTIFY_SHORT_ALLOWED = ("spotify.link", "spotify.app.link", "spoti.fi", "open.spotify.com")
_SPOTIFY_PATH = re.compile(
    r"^/(?:intl-[a-z]{2}(?:-[a-z]{2})?/)?(?:embed/)?(track|album|playlist)/([A-Za-z0-9]{22})/?$"
)
_SPOTIFY_BAD_URL = "رابط Spotify غير مدعوم. استخدم رابط أغنية أو ألبوم أو قائمة تشغيل من Spotify."



def is_trusted_audio_url(url: str) -> bool:
  """Compare the parsed hostname against trusted media hosts, never substrings."""
  try:
    parsed = urllib.parse.urlparse((url or "").strip())
  except ValueError:
    return False
  if parsed.scheme.lower() not in ("http", "https"):
    return False
  host = (parsed.hostname or "").lower().rstrip(".")
  return host in _TRUSTED_AUDIO_HOSTS


def _is_soundcloud_preview(info: Dict[str, Any]) -> bool:
  """True when SoundCloud returned a 30-second Go+ preview instead of the full track."""
  stream_url = info.get("stream_url", "")
  if not isinstance(stream_url, str):
    return False
  host = (urllib.parse.urlsplit(stream_url).hostname or "").lower().rstrip(".")
  return host == "cf-preview-media.sndcdn.com"


def _strict_https_host(url: str) -> Optional[str]:
  """Return the parsed host only for HTTPS URLs with no userinfo or odd port."""
  try:
    parsed = urllib.parse.urlsplit((url or "").strip())
    port = parsed.port
  except ValueError:
    return None
  if parsed.scheme.lower() != "https":
    return None
  if parsed.username or parsed.password:
    return None
  if port not in (None, 443):
    return None
  host = (parsed.hostname or "").lower().rstrip(".")
  return host or None


def classify_spotify_url(url: str) -> Optional[Tuple[str, str]]:
  """Strictly classify an open.spotify.com track/album/playlist URL."""
  if _strict_https_host(url) != _SPOTIFY_HOST:
    return None
  path = urllib.parse.urlsplit((url or "").strip()).path or "/"
  match = _SPOTIFY_PATH.match(path)
  if not match:
    return None
  return match.group(1), match.group(2)


def is_spotify_url(url: str) -> bool:
  host = _strict_https_host(url)
  if host == _SPOTIFY_HOST:
    return True
  return host in _SPOTIFY_SHORT_HOSTS


def _spotify_search_query(title: str, artist: str) -> str:
  query = " ".join(f"{title} {artist}".split())
  return query[:180]


_ISO_DURATION = re.compile(
    r"^P(?:\d+D)?T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?$", re.IGNORECASE
)


def _iso_duration_seconds(value: str) -> Optional[int]:
  match = _ISO_DURATION.match(value.strip())
  if not match or not any(match.groups()):
    return None
  hours, minutes, seconds = match.groups()
  total = (int(hours or 0) * 3600 + int(minutes or 0) * 60
           + float(seconds or 0))
  return round(total) if total > 0 else None


def _numeric_duration_seconds(value: Any, *, milliseconds: bool = False,
                              auto_ms: bool = False) -> Optional[int]:
  if isinstance(value, bool):
    return None
  if isinstance(value, str):
    text = value.strip()
    if not text:
      return None
    if text.upper().startswith("P"):
      return _iso_duration_seconds(text)
    try:
      value = float(text)
    except ValueError:
      return None
  if not isinstance(value, (int, float)) or value <= 0:
    return None
  if milliseconds:
    seconds = value / 1000.0
  elif auto_ms and value > 10800:
    seconds = value / 1000.0
  else:
    seconds = float(value)
  return round(seconds) if seconds > 0 else None


def _extract_duration_s(entity: Dict[str, Any]) -> Optional[int]:
  if not isinstance(entity, dict):
    return None
  for key in ("duration_ms", "durationMs", "durationMS"):
    seconds = _numeric_duration_seconds(entity.get(key), milliseconds=True)
    if seconds is not None:
      return seconds
  for key in ("duration_iso", "durationISO", "iso_duration", "isoDuration"):
    value = entity.get(key)
    if isinstance(value, str):
      seconds = _numeric_duration_seconds(value)
      if seconds is not None:
        return seconds
  for key in ("duration_s", "duration_seconds", "durationSeconds"):
    seconds = _numeric_duration_seconds(entity.get(key))
    if seconds is not None:
      return seconds
  if "duration" in entity:
    return _numeric_duration_seconds(entity.get("duration"), auto_ms=True)
  return None


def _spotify_html_duration_s(body: str) -> Optional[int]:
  for tag in re.findall(r"<meta\b[^>]*>", body or "", re.IGNORECASE):
    if "music:duration" not in tag.lower():
      continue
    content = re.search(r"""content=["']([^"']+)["']""", tag, re.IGNORECASE)
    if content:
      seconds = _numeric_duration_seconds(content.group(1))
      if seconds is not None:
        return seconds
  return None


def parse_spotify_embed(payload: Any, kind: str, spotify_id: str) -> Dict[str, Any]:
  """Parse __NEXT_DATA__ embed JSON into metadata + clean search queries."""
  if not isinstance(payload, dict):
    raise ResolveError("تعذر قراءة بيانات Spotify.")
  page = (payload.get("props") or {}).get("pageProps") or {}
  if page.get("status") == 404:
    raise ResolveError("لم أجد هذا العنصر على Spotify.")
  entity = ((page.get("state") or {}).get("data") or {}).get("entity")
  if not isinstance(entity, dict) or not entity:
    raise ResolveError("لم أجد هذا العنصر على Spotify.")
  entity_type = str(entity.get("type") or "").lower()
  entity_id = str(entity.get("id") or "").strip()
  if entity_type != kind or (entity_id and entity_id != spotify_id):
    raise ResolveError("بيانات Spotify لا تطابق الرابط المطلوب.")
  title = str(entity.get("title") or entity.get("name") or "").strip()
  if kind == "track":
    artists = [
        str(a.get("name") or "").strip()
        for a in (entity.get("artists") or [])
        if isinstance(a, dict) and str(a.get("name") or "").strip()
    ]
    artist = ", ".join(artists) or str(entity.get("subtitle") or "").strip()
    title = title or str(entity.get("name") or "").strip()
    if not title:
      raise ResolveError("لم أجد عنوان الأغنية على Spotify.")
    query = _spotify_search_query(title, artist)
    duration_s = _extract_duration_s(entity)
    track = {
        "title": title, "artist": artist, "search_query": query,
        "duration_s": duration_s, "expected_duration_s": duration_s,
    }
    return {
        "kind": kind,
        "id": spotify_id,
        "title": title,
        "tracks": [track],
        "total": 1,
        "duration_s": duration_s,
    }
  valid: List[Dict[str, str]] = []
  for item in entity.get("trackList") or []:
    if not isinstance(item, dict) or item.get("entityType") != "track":
      continue
    if item.get("isPlayable") is False:
      continue
    item_title = str(item.get("title") or item.get("name") or "").strip()
    if not item_title:
      continue
    artist = str(item.get("subtitle") or "").strip()
    if not artist:
      artists = [
          str(a.get("name") or "").strip()
          for a in (item.get("artists") or [])
          if isinstance(a, dict) and str(a.get("name") or "").strip()
      ]
      artist = ", ".join(artists)
    query = _spotify_search_query(item_title, artist)
    if query:
      duration_s = _extract_duration_s(item)
      valid.append({
          "title": item_title, "artist": artist, "search_query": query,
          "duration_s": duration_s, "expected_duration_s": duration_s,
      })
  total = len(valid)
  tracks = valid[:MAX_SPOTIFY_TRACKS]
  if not tracks:
    raise ResolveError("لا توجد أغاني قابلة للتشغيل في هذا العنصر.")
  return {
      "kind": kind,
      "id": spotify_id,
      "title": title,
      "tracks": tracks,
      "total": total,
  }


async def fetch_spotify_metadata(url: str, *, timeout: float = 10.0) -> Dict[str, Any]:
  """Read Spotify embed metadata without cookies; only search queries reach yt-dlp."""
  if _strict_https_host(url) in _SPOTIFY_SHORT_HOSTS:
    try:
      final_url, _status, _ctype, _raw = await safe_fetch_response(
          url.strip(),
          allowed_domains=_SPOTIFY_SHORT_ALLOWED,
          max_bytes=64 * 1024,
          headers={"User-Agent": "AngelBot/10"},
          timeout=min(10.0, max(0.1, timeout)),
          max_redirects=4,
      )
    except Exception:
      raise ResolveError(_SPOTIFY_BAD_URL)
    classified = classify_spotify_url(final_url)
    if classified is None:
      raise ResolveError(_SPOTIFY_BAD_URL)
    kind, spotify_id = classified
  else:
    classified = classify_spotify_url(url)
    if classified is None:
      raise ResolveError(_SPOTIFY_BAD_URL)
    kind, spotify_id = classified
  embed_url = f"https://open.spotify.com/embed/{kind}/{spotify_id}"
  try:
    _final, status, _ctype, raw = await safe_fetch_response(
        embed_url,
        allowed_domains=(_SPOTIFY_HOST,),
        max_bytes=512 * 1024,
        headers={"User-Agent": "AngelBot/10"},
        timeout=min(10.0, max(0.1, timeout)),
    )
  except Exception:
    raise ResolveError("تعذر جلب بيانات Spotify الآن. حاول مرة أخرى.")
  if status != 200 or not raw:
    raise ResolveError("تعذر جلب بيانات Spotify الآن. حاول مرة أخرى.")
  body = raw.decode("utf-8", "replace")
  match = re.search(
      r"<script\b[^>]*\bid=[\"']__NEXT_DATA__[\"'][^>]*>(.*?)</script>",
      body,
      re.IGNORECASE | re.DOTALL,
  )
  if not match:
    raise ResolveError("تعذر قراءة بيانات Spotify.")
  try:
    payload = json.loads(match.group(1))
  except (json.JSONDecodeError, ValueError):
    raise ResolveError("تعذر قراءة بيانات Spotify.")
  meta = parse_spotify_embed(payload, kind, spotify_id)
  html_duration = _spotify_html_duration_s(body)
  if html_duration is not None and meta.get("tracks") and (
      meta["tracks"][0].get("duration_s") is None
  ):
    meta["tracks"][0]["duration_s"] = html_duration
    meta["tracks"][0]["expected_duration_s"] = html_duration
    if kind == "track":
      meta["duration_s"] = html_duration
  return meta


async def resolve_spotify(url: str, *, timeout: float = DEFAULT_TIMEOUT) -> Dict[str, Any]:
  """Resolve a Spotify link by searching its first track's title + artist."""
  meta = await fetch_spotify_metadata(url, timeout=min(10.0, timeout))
  first_track = meta["tracks"][0]
  first = first_track["search_query"]
  expected_duration = first_track.get("expected_duration_s")
  info = await resolve_best(
      first, timeout=timeout, expected_duration_s=expected_duration
  )
  info["search_query"] = first
  info["spotify"] = meta
  return info


async def _run_ytdlp(args: List[str], timeout: float) -> str:
  if not (os.path.exists(YTDLP) or shutil.which("yt-dlp")):
    raise ResolveError("yt-dlp is not installed")
  async with get_ytdlp_semaphore():
    proc = await asyncio.create_subprocess_exec(
        YTDLP if os.path.exists(YTDLP) else "yt-dlp",
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        **subprocess_session_kwargs(),
    )
    try:
      out = await read_bounded_subprocess_stdout(proc, max_bytes=MAX_YTDLP_STDOUT_BYTES, timeout=timeout)
    except asyncio.TimeoutError:
      raise ResolveError(f"timed out after {timeout:.0f}s")
    except ValueError:
      raise ResolveError("extractor output too large")
    finally:
      if proc.returncode is None:
        terminate_process_tree(proc)
        try:
          asyncio.get_running_loop().create_task(proc.wait())
        except RuntimeError:
          pass
  if proc.returncode != 0:
    raise ResolveError(f"yt-dlp exit {proc.returncode}")
  return (out or b"").decode("utf-8", "replace")


async def resolve(query: str, *, timeout: float = DEFAULT_TIMEOUT) -> Dict[str, Any]:
  """Resolve a URL or a search phrase. Raises ResolveError with every attempt's reason."""
  text = (query or "").strip()
  if not text:
    raise ResolveError("empty query")
  if is_spotify_url(text):
    return await resolve_spotify(text, timeout=timeout)

  # Only trusted media hosts may be fetched directly; yt-dlp will otherwise follow any
  # public URL, and FFmpeg would then open redirect targets outside the host allowlist.
  if is_url(text):
    if not is_trusted_audio_url(text):
      raise ResolveError(
          "الرابط من موقع غير مدعوم للتشغيل. استخدم روابط YouTube أو SoundCloud أو Spotify أو اكتب اسم الأغنية."
      )
    loop = asyncio.get_running_loop()
    if not await loop.run_in_executor(None, _is_safe_public_http_url, text):
      raise ResolveError("unsupported url")

  targets = [("direct", "url")] if is_url(text) else list(SEARCH_SOURCES)
  if not YOUTUBE_ENABLED:
    targets = [t for t in targets if t[0] != "YouTube"]
  errors: List[str] = []

  for label, source in targets:
    target = build_target(text, source)
    try:
      payload = await _run_ytdlp(_build_args(target, extra=["-f", "ba/b"]), timeout)
      info = parse_info(payload)
      await validate_extracted_stream_url(info["stream_url"])
    except PermissionError:
      errors.append(f"{label}: مصدر البث غير موثوق")
      continue
    except json.JSONDecodeError:
      # yt-dlp printed something that is not JSON: an extractor handshake failure, not a
      # user-facing error. Keep the raw parser text out of the reply.
      errors.append(f"{label}: no usable result")
      continue
    except ResolveError as exc:
      msg = str(exc)
      if is_url(text) and _is_youtube_url(text) and "exit" in msg:
        # The raw exit code sends the user hunting; name the two required pieces.
        msg = "YouTube يحتاج cookies صالحة وDeno 2.9+ (YOUTUBE_COOKIES_FILE) ثم أعد المحاولة"
      errors.append(f"{label}: {msg}")
      continue

    if info["duration"] > MAX_DURATION:
      errors.append(f"{label}: too long ({info['duration'] / 3600:.1f}h)")
      continue

    info["source"] = label
    logger.info(
        f"music-resolve ok source={label} dur={info['duration']:.0f}s title={info['title'][:60]!r}"
    )
    return info

  # YouTube's extractor needs cookies + a JS runtime. When that fails, the public
  # oEmbed title still lets us play the same song from SoundCloud instead of
  # returning a raw `yt-dlp exit 1` to the user.
  if is_url(text) and _is_youtube_url(text):
    title = await _youtube_oembed_title(text)
    if title:
      try:
        info = await _resolve_target(f"scsearch1:{title}", timeout)
        # The fallback result must obey the same duration limit as a normal
        # extraction, or a 10-hour "1 hour" remix skips the queue's own guard.
        if info["duration"] > MAX_DURATION:
          errors.append(f"SoundCloud (YouTube title): too long ({info['duration'] / 3600:.1f}h)")
        else:
          info["source"] = "SoundCloud"
          info["search_title"] = title
          logger.info(f"music-resolve youtube-fallback title={title[:60]!r}")
          return info
      except ResolveError as exc:
        errors.append(f"SoundCloud (YouTube title): {exc}")

  raise ResolveError(" · ".join(errors) or "not found")


# Smart search: any song name -> best candidate across sources.

_DIACRITICS = re.compile(r"[\u0617-\u061A\u064B-\u0652\u0670\u0640]")
_WAKE = re.compile(r"^\s*(?:يا\s+)?(?:انجل|أنجل|إنجل|angel)\b[\s,،:.\-–—]*", re.IGNORECASE)
_VERB = re.compile(r"^(?:شغلي|شغّلي|شغليلي|شغل|play|اعزفي|عزفي|حملي)\b[\s,،:.\-–—]*", re.IGNORECASE)
_NOISE = (
    "slowed", "reverb", "sped up", "speed up", "nightcore", "daycore",
    "bootleg", "unofficial", "reupload", "cover", "remix", "live", "8d",
    "karaoke", "instrumental", "mashup", "edit", "flipped", "pitched",
    "loop", "1 hour", "10 hours", "teaser", "clip",
    "بطيء", "مبطأ", "مسرع", "ريمكس", "كفر", "لايف", "تبطيء", "تسريع",
    "البارت المحذوف", "مقطع",
)
_GENERIC = {"اغنيه", "اغنية", "أغنية", "موسيقي", "موسيقى", "فيديو", "song", "songs", "music",
            "video", "track", "official", "audio", "افضل", "احلى", "جديد", "جديده"}
_STOP = {"من", "في", "علي", "عن", "يا", "الي", "مع", "هذا", "هذه", "كان", "قد", "او", "انا",
         "انت", "هو", "هي", "كل", "بعد", "قبل", "لي", "لك", "له", "بي", "ولا", "ثم", "حتي"}


def normalize_ar(text: str) -> str:
  """Fold Arabic orthography (alef forms, ى) without collapsing ة->ه.

  Folding ة to ه makes 'عبدة' equal 'عبده' and lets an unrelated song outrank the real
  one, so only the alef/yā forms are unified here.
  """
  folded = _DIACRITICS.sub("", text or "")
  for src, dst in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ى", "ي")):
    folded = folded.replace(src, dst)
  return folded


def _tokens(text: str) -> set:
  return {tok for tok in re.findall(r"[0-9a-z\u0621-\u064a]{2,}", normalize_ar(text).lower())}


def _match_tokens(text: str) -> set:
  """Tokens used for matching only: ة folded to ه so 'أغنية' and 'اغنيه' meet.

  The strict tokens stay separate so a fold never decides which song is which.
  """
  return {tok.replace("ة", "ه") for tok in _tokens(text)}


def _normalize_noise_text(text: str) -> str:
  return " ".join(normalize_ar(text or "").lower().replace("ئ", "ء").split())


def _build_noise_patterns() -> Dict[str, re.Pattern]:
  patterns: Dict[str, re.Pattern] = {}
  for raw in _NOISE:
    term = _normalize_noise_text(raw)
    if not term or term in patterns:
      continue
    body = r"[\s\-_]+".join(re.escape(part) for part in term.split())
    patterns[term] = re.compile(
        rf"(?<![0-9a-z\u0621-\u064a]){body}(?![0-9a-z\u0621-\u064a])"
    )
  return patterns


_NOISE_PATTERNS = _build_noise_patterns()


def _requested_noise(query: str) -> set:
  asked = _normalize_noise_text(query)
  return {term for term, pattern in _NOISE_PATTERNS.items() if pattern.search(asked)}


def _unrequested_noise_terms(title: str, requested: set) -> list:
  lowered = _normalize_noise_text(title)
  return [
      term for term, pattern in _NOISE_PATTERNS.items()
      if term not in requested and pattern.search(lowered)
  ]


def parse_play_request(text: str) -> Optional[str]:
  """'انجل شغلي <اسم أو رابط>' -> the query; anything else -> None (pure, testable)."""
  raw = (text or "").strip()
  wake = _WAKE.match(raw)
  if not wake:
    return None
  rest = raw[wake.end():].strip()
  verb = _VERB.match(rest)
  if not verb:
    return None
  query = rest[verb.end():].strip(" \"'«»،,.:-–—")
  return query or None


def strip_command_words(text: str) -> str:
  """Remove the wake word and the play verb from a query typed inside /play."""
  cleaned = (text or "").strip()
  wake = _WAKE.match(cleaned)
  if wake:
    cleaned = cleaned[wake.end():]
  verb = _VERB.match(cleaned)
  if verb:
    cleaned = cleaned[verb.end():]
  return cleaned.strip(" \"'«»،,.:-–—") or (text or "").strip()


def score_candidate(title: str, duration: float, query: str, source: str = "",
                    expected_duration_s: Optional[float] = None) -> float:
  """Rank one search hit against the ask: token overlap, sane duration, no junk versions."""
  wanted = (_tokens(query) - _GENERIC - _STOP) or _tokens(query)
  if not wanted:
    return 0.0
  wanted_m = {t.replace("ة", "ه") for t in wanted}
  got = _match_tokens(title)
  overlap = len(wanted_m & got) / len(wanted_m)
  score = overlap * 100.0

  # The most distinctive word of the ask must actually be in the title, or the hit is a
  # different song that only shares a common word.
  key_token = max(wanted_m, key=len)
  if key_token not in got:
    score *= 0.35

  # A hit whose title only mentions the ask after a long unrelated prefix is usually a
  # mashup/remix that borrowed the words ("Crazy Story... But It's Lofi Hip Hop Radio").
  order = re.findall(r"[0-9a-z\u0621-\u064a]{2,}", normalize_ar(title).lower())
  first_hit = next((i for i, tok in enumerate(order) if tok.replace("ة", "ه") in wanted_m), None)
  if first_hit is not None and first_hit >= 2:
    score -= 22.0
  elif first_hit == 0:
    score += 15.0  # the title opens with what was asked for

  dur = float(duration or 0)
  if 120 <= dur <= 420:
    score += 15.0
  elif 20 <= dur <= 600:
    score += 8.0
  elif dur > 1800:
    score -= 20.0
  elif 0 < dur < 20:
    score -= 15.0

  if expected_duration_s and expected_duration_s > 0 and dur > 0:
    drift = abs(dur - float(expected_duration_s))
    if drift <= 5:
      score += 30.0
    elif drift <= 15:
      score += 12.0
    elif drift > 45:
      score -= 45.0
    elif drift > 25:
      score -= 20.0
  elif expected_duration_s and expected_duration_s > 0 and dur <= 0:
    score -= 10.0

  requested_noise = _requested_noise(query)
  for _term in _unrequested_noise_terms(title, requested_noise):
    score -= 60.0

  if source == "SoundCloud":  # tiebreak only; the score dominates
    score += 2.0
  return round(score, 2)


def _entry_url(entry: Dict[str, Any]) -> str:
  url = entry.get("webpage_url") or entry.get("url") or ""
  if isinstance(url, str) and url.startswith(("http://", "https://")):
    return url
  vid = entry.get("id")
  if vid and entry.get("ie_key") in (None, "Youtube"):
    return f"https://www.youtube.com/watch?v={vid}"
  return ""


async def _search_entries(source: str, query: str, limit: int, timeout: float) -> List[Dict[str, Any]]:
  payload = await _run_ytdlp(
      _build_args(f"{source}{limit}:{query}", json_flag="-J", extra=["--flat-playlist"]), timeout
  )
  data = json.loads(payload)
  entries = data.get("entries") if isinstance(data, dict) else None
  return [e for e in (entries or []) if isinstance(e, dict) and e.get("title")]


# In-process cache: a repeated request (same normalised query) skips the whole search.
_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_CACHE_TTL = 900.0
_CACHE_MAX = 48


def _cache_get(key: str) -> Optional[Dict[str, Any]]:
  hit = _CACHE.get(key)
  if not hit:
    return None
  stamp, info = hit
  if time.monotonic() - stamp > _CACHE_TTL:
    _CACHE.pop(key, None)
    return None
  return dict(info)


def _cache_put(key: str, info: Dict[str, Any]) -> None:
  if len(_CACHE) >= _CACHE_MAX:
    oldest = min(_CACHE, key=lambda k: _CACHE[k][0])
    _CACHE.pop(oldest, None)
  _CACHE[key] = (time.monotonic(), dict(info))


def invalidate_cache(query: str) -> None:
  """Drop one resolved stream URL so the next /play extracts a fresh signed URL."""
  key = f"{strip_command_words(query).lower()}|{YOUTUBE_ENABLED}"
  _CACHE.pop(key, None)


async def _collect_source(label: str, source: str, search_text: str, limit: int,
                          timeout: float,
                          expected_duration_s: Optional[float] = None) -> List[Dict[str, Any]]:
  """Search one source and score its hits; [] on any extractor failure."""
  try:
    entries = await _search_entries(source, search_text, limit, timeout)
  except (ResolveError, PermissionError, json.JSONDecodeError):
    return []
  found: List[Dict[str, Any]] = []
  for entry in entries:
    url = _entry_url(entry)
    if not url:
      continue
    dur = float(entry.get("duration") or 0)
    found.append({
        "title": entry.get("title") or "",
        "duration": dur,
        "url": url,
        "source": label,
        "score": score_candidate(
            entry.get("title") or "", dur, search_text, label, expected_duration_s
        ),
    })
  return found


async def _resolve_target(target: str, timeout: float) -> Dict[str, Any]:
  """Extract one explicit yt-dlp target (search pseudo-URL or video URL) directly."""
  payload = await _run_ytdlp(_build_args(target, extra=["-f", "ba/b"]), timeout)
  info = parse_info(payload)
  try:
    await validate_extracted_stream_url(info["stream_url"])
  except PermissionError:
    raise ResolveError("مصدر البث غير موثوق")
  return info


async def _resolve_youtube_best(query: str, timeout: float,
                                expected_duration_s: Optional[float] = None) -> Dict[str, Any]:
  """Search a few YouTube candidates, score them cleanly, then extract the best one."""
  deadline = time.monotonic() + max(0.05, timeout)
  step = max(0.05, deadline - time.monotonic())
  entries = await _search_entries("ytsearch", query, 3, step)
  scored: List[Dict[str, Any]] = []
  for entry in entries:
    url = _entry_url(entry)
    if not url:
      continue
    dur = float(entry.get("duration") or 0)
    scored.append({
        "title": entry.get("title") or "",
        "duration": dur,
        "url": url,
        "score": score_candidate(
            entry.get("title") or "", dur, query, "YouTube", expected_duration_s
        ),
    })
  if not scored:
    raise ResolveError("no usable YouTube result")
  scored.sort(key=lambda c: -c["score"])
  last_error = "no usable YouTube result"
  for cand in scored[:3]:
    remaining = deadline - time.monotonic()
    if remaining <= 0.05:
      last_error = last_error or "timed out"
      break
    try:
      info = await _resolve_target(cand["url"], remaining)
    except (ResolveError, PermissionError) as exc:
      last_error = str(exc)
      continue
    if info["duration"] > MAX_DURATION:
      last_error = f"too long ({info['duration'] / 3600:.1f}h)"
      continue
    info["source"] = "YouTube"
    info["score"] = cand["score"]
    info["search_title"] = cand["title"]
    return info
  raise ResolveError(last_error)


async def resolve_best(query: str, *, timeout: float = DEFAULT_TIMEOUT,
                       expected_duration_s: Optional[float] = None) -> Dict[str, Any]:
  """Any song name -> the best playable stream, fast.

  Latency strategy: SoundCloud is searched first (fast, scored); a confident hit (>=70) is
  played without touching YouTube. A weak result falls back to scored `ytsearch3` candidates
  instead of search-then-extract, roughly halving the YouTube-only wait. Results are cached.
  The whole walk is bounded by RESOLVE_BEST_DEADLINE_S so serial fallbacks cannot hang a
  `/play` for minutes.
  """
  text = strip_command_words(query)
  if is_url(text):
    return await resolve(text, timeout=timeout)

  key = f"{text.lower()}|{YOUTUBE_ENABLED}"
  cached = _cache_get(key)
  if cached is not None:
    # A cached direct URL is re-checked like a fresh extraction: signed CDN URLs expire
    # and a stale entry must never reach FFmpeg unvalidated.
    try:
      await validate_extracted_stream_url(cached["stream_url"])
    except (KeyError, PermissionError):
      _CACHE.pop(key, None)
    else:
      logger.info("music-search cache-hit %r" % text[:40])
      return cached

  deadline = time.monotonic() + RESOLVE_BEST_DEADLINE_S

  def _step_timeout() -> Optional[float]:
    remaining = deadline - time.monotonic()
    if remaining <= 0.05:
      return None
    return max(0.05, min(timeout, remaining))

  errors: List[str] = []
  step = _step_timeout()
  # Measured on the reference host: running yt-dlp beside the SoundCloud search
  # makes both slower, so the probe stays lazy -- it only starts when SoundCloud is weak.
  candidates = (
      await _collect_source(
          "SoundCloud", "scsearch", text, 5, step, expected_duration_s=expected_duration_s
      ) if step is not None else []
  )
  best_sc = max((c["score"] for c in candidates), default=-999.0)

  if not candidates or best_sc < 55.0:
    core = " ".join(sorted(_tokens(text) - _GENERIC - _STOP)) or text
    step = _step_timeout()
    if core and core != text and step is not None:
      candidates += await _collect_source(
          "SoundCloud", "scsearch", core, 3, step,
          expected_duration_s=expected_duration_s,
      )

  # A short, generic ask ("lofi hip hop") cannot be judged by word overlap alone: the
  # mashups score as high as the real stream. For those, demand a near-perfect SoundCloud
  # match and otherwise defer to YouTube's own relevance ranking.
  distinctive = len([t for t in _tokens(text) if t not in _GENERIC and t not in _STOP])
  threshold = 100.0 if distinctive <= 3 else 70.0
  youtube_tried = False
  preview_fallback = None
  if YOUTUBE_ENABLED and best_sc < threshold:
    youtube_tried = True
    step = _step_timeout()
    if step is not None:
      try:
        info = await _resolve_youtube_best(text, step, expected_duration_s)
        _cache_put(key, info)
        return info
      except (ResolveError, PermissionError) as exc:
        errors.append(f"YouTube: {exc}")

  if not candidates:
    raise ResolveError(" · ".join(errors) or "not found")

  candidates.sort(key=lambda c: -c["score"])
  logger.info(
      "music-search best=%s score=%.1f title=%r"
      % (candidates[0]["source"], candidates[0]["score"], candidates[0]["title"][:50])
  )

  for cand in candidates[:3]:
    step = _step_timeout()
    if step is None:
      errors.append(f"{cand['source']}: انتهت مهلة البحث")
      break
    try:
      info = await resolve(cand["url"], timeout=step)
    except (ResolveError, PermissionError) as exc:
      errors.append(f"{cand['source']}: {exc}")
      continue
    info["source"] = cand["source"]
    info["score"] = cand["score"]
    info["search_title"] = cand["title"]
    if cand["source"] == "SoundCloud" and _is_soundcloud_preview(info):
      preview_fallback = preview_fallback or info
      continue
    _cache_put(key, info)
    return info

  if YOUTUBE_ENABLED and not youtube_tried:
    step = _step_timeout()
    if step is not None:
      try:
        info = await _resolve_youtube_best(text, step, expected_duration_s)
        _cache_put(key, info)
        return info
      except (ResolveError, PermissionError) as exc:
        errors.append(f"YouTube: {exc}")

  if preview_fallback is not None:
    _cache_put(key, preview_fallback)
    return preview_fallback

  raise ResolveError(" · ".join(errors) or "not found")
