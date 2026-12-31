"""Shared social media download, validation, transcoding, and byte-budget primitives."""

import asyncio
import hashlib
import io
import os
import random
import re
import shutil
import sys
import tempfile
import urllib.parse
import weakref
from typing import Any, Dict, List, Optional, Set, Tuple

import aiohttp

from ..config import FFMPEG_EXE, Image
from ..images import _is_safe_public_http_url
from ..net import (
    SharedByteBudget,
    get_image_proc_semaphore,
    get_shared_http_session,
    is_allowed_hostname,
    rewrite_mirror_host,
    safe_fetch_response,
)

SOCIAL_URL_REGEX = re.compile(
    r"https?://(?:www\.|vm\.|vt\.|m\.|lite\.|dd|vx|kk|fx|tn)?(?:tiktok\.com|tnktok\.com|tfxktok\.com|vxtiktok\.com|instagram\.com|instagr\.am|twitter\.com|x\.com|reddit\.com|redd\.it)/[^\s<>\"']+",
    re.IGNORECASE,
)

# A member link is routed by its parsed host, never by a substring: a URL such as
# `http://169.254.169.254/?tiktok.com` must not reach the TikTok resolver.
_SOCIAL_ALLOWED_HOSTS = (
    "tiktok.com", "tnktok.com", "tfxktok.com", "vxtiktok.com", "tiktxk.com", "kktiktok.com",
    "instagram.com", "instagr.am", "ddinstagram.com", "vxinstagram.com",
    "kkinstagram.com", "instagramez.com", "eeinstagram.com", "uuinstagram.com",
    "x.com", "twitter.com", "fxtwitter.com", "vxtwitter.com", "fixupx.com",
    "reddit.com", "redd.it", "rxddit.com", "vxreddit.com",
)

# Mirror host aliases rewrite to the canonical service on the netloc only; member links
# are matched against exact hosts so a lookalike domain cannot enter the resolver.
_SOCIAL_MIRROR_HOSTS = {}
for _mirror in ("vxtiktok.com", "tnktok.com", "tfxktok.com", "tiktxk.com", "kktiktok.com",
                "www.vxtiktok.com", "www.tnktok.com", "www.tfxktok.com"):
  _SOCIAL_MIRROR_HOSTS[_mirror] = "www.tiktok.com"
for _mirror in ("vxinstagram.com", "ddinstagram.com", "kkinstagram.com", "instagramez.com",
                "eeinstagram.com", "uuinstagram.com", "www.vxinstagram.com",
                "www.ddinstagram.com"):
  _SOCIAL_MIRROR_HOSTS[_mirror] = "www.instagram.com"
for _mirror in ("fxtwitter.com", "vxtwitter.com", "fixupx.com", "www.fxtwitter.com",
                "www.vxtwitter.com", "www.fixupx.com"):
  _SOCIAL_MIRROR_HOSTS[_mirror] = "x.com"
for _mirror in ("rxddit.com", "vxreddit.com", "www.rxddit.com", "www.vxreddit.com"):
  _SOCIAL_MIRROR_HOSTS[_mirror] = "www.reddit.com"

_FFMPEG_SEMS: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore]" = weakref.WeakKeyDictionary()

# One media job may hold at most this much image/video data in RAM. The container is capped
# at 1 GB and also runs Python, Pillow and the Discord client; 20 carousel slides at the
# 25 MB upload ceiling would be 500 MB for a single job.
MAX_JOB_BYTES = 50 * 1024 * 1024

# A decoded RGB buffer costs width*height*3 bytes, so a compressed handful of KiB can
# claim hundreds of MiB. 12 MP is the largest photo the bot normalizes.
_MAX_NORMALIZED_PIXELS = 12_000_000


def facade_attr(name: str, default: Any = None) -> Any:
  """Read mutable test/runtime seams from `angel.media` when loaded."""
  mod = sys.modules.get("angel.media")
  if mod is not None and hasattr(mod, name):
    return getattr(mod, name)
  return default


def is_instagram_placeholder_url(url: str) -> bool:
  """True for Instagram UI sprites/brand assets that are never post media."""
  try:
    parsed = urllib.parse.urlsplit((url or "").strip())
  except ValueError:
    return True
  host = (parsed.hostname or "").lower().rstrip(".")
  if host == "static.cdninstagram.com" or host.endswith(".static.cdninstagram.com"):
    return True
  return "/rsrc.php" in (parsed.path or "").lower()


def _image_is_large_enough(data: bytes, min_side: int = 200) -> bool:
  """Reject tiny icons/avatars/sprites when Pillow can inspect the image."""
  image_mod = facade_attr("Image", Image)
  if image_mod is None:
    return True
  try:
    with image_mod.open(io.BytesIO(data)) as image:
      width, height = image.size
  except Exception:
    return False
  return width >= min_side and height >= min_side


def _allowed_social_host(url: str) -> bool:
  return is_allowed_hostname(url, _SOCIAL_ALLOWED_HOSTS)


def _fit_byte_budget(
    items: List[Tuple[int, bytes, str]], budget: int = MAX_JOB_BYTES
) -> Tuple[List[Tuple[int, bytes, str]], int]:
  """Keep slides until their combined payload reaches `budget`; return (kept, dropped)."""
  kept: List[Tuple[int, bytes, str]] = []
  total = 0
  dropped = 0
  for item in items:
    size = len(item[1])
    if kept and total + size > budget:
      dropped += 1
      continue
    kept.append(item)
    total += size
  return kept, dropped


def _fit_file_budget(
    files: List[Tuple[bytes, str]], budget: int = MAX_JOB_BYTES
) -> Tuple[List[Tuple[bytes, str]], int]:
  """Same budget for the (bytes, filename) shape the extractors return."""
  kept: List[Tuple[bytes, str]] = []
  total = 0
  dropped = 0
  for data, name in files:
    if kept and total + len(data) > budget:
      dropped += 1
      continue
    kept.append((data, name))
    total += len(data)
  return kept, dropped


def _get_ffmpeg_semaphore(limit: int = 2) -> asyncio.Semaphore:
  """Loop-scoped semaphore capping concurrent libx264 transcodes."""
  loop = asyncio.get_running_loop()
  sem = _FFMPEG_SEMS.get(loop)
  if sem is None:
    sem = asyncio.Semaphore(limit)
    _FFMPEG_SEMS[loop] = sem
  return sem


def _dedupe_downloaded_slides(
    valid_items: List[Tuple[int, bytes, str]], seen_hashes: Set[str]
) -> Tuple[List[Tuple[int, bytes, str]], int, List[int]]:
  """Split downloaded slides into (kept, discarded_bytes, missing_indices)."""
  kept: List[Tuple[int, bytes, str]] = []
  missing: List[int] = []
  discarded_bytes = 0
  for item in valid_items:
    idx, b_data, _fname = item
    h = hashlib.md5(b_data, usedforsecurity=False).hexdigest()
    if h not in seen_hashes:
      seen_hashes.add(h)
      kept.append(item)
    else:
      missing.append(idx)
      discarded_bytes += len(b_data)
  return kept, discarded_bytes, missing


def _create_private_temp_dir(prefix: str = "angelbot_social_") -> str:
  path = tempfile.mkdtemp(prefix=prefix)
  try:
    os.chmod(path, 0o700)
  except OSError:
    pass
  return path


def chunk_slides(items, size: int = 10):
  """Batch extracted slides into Discord-sized groups (10 attachments per message)."""
  size = max(1, int(size))
  items = list(items or [])
  return [items[i:i + size] for i in range(0, len(items), size)]


_SOCIAL_SHORT_HOSTS = frozenset({
    "vm.tiktok.com", "vt.tiktok.com", "lite.tiktok.com",
    "redd.it", "www.redd.it", "v.redd.it", "instagr.am", "www.instagr.am",
})


def _needs_social_redirect_resolution(url: str) -> bool:
  """Follow short/share URLs using parsed host/path decisions, never substrings."""
  if not _allowed_social_host(url):
    return False
  try:
    parsed = urllib.parse.urlsplit(url)
  except ValueError:
    return False
  host = (parsed.hostname or "").lower().rstrip(".")
  path = (parsed.path or "").lower()
  if host in _SOCIAL_SHORT_HOSTS or host.endswith(".instagr.am"):
    return True
  if path.startswith("/share/") and is_allowed_hostname(url, ("instagram.com",)):
    return True
  if path.startswith("/t/") and is_allowed_hostname(url, ("tiktok.com",)):
    return True
  return False


def _is_login_wall_url(url: str) -> bool:
  """Login/challenge pages must not replace the original share/short URL."""
  try:
    path = (urllib.parse.urlsplit(url).path or "").lower()
  except ValueError:
    return False
  segments = [segment for segment in path.split("/") if segment]
  return any(segment in {"login", "signin", "challenge", "checkpoint"} for segment in segments)


def _login_wall_target(url: str) -> Optional[str]:
  """The post a login wall would return to (`redirect_url` on TikTok, `next` on Instagram)."""
  query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
  for key in ("redirect_url", "next"):
    if query.get(key):
      target = urllib.parse.urljoin(url, query[key][0])
      if _allowed_social_host(target) and not _is_login_wall_url(target):
        return target
  return None


async def resolve_social_redirect_and_clean(url: str) -> str:
  clean_url = rewrite_mirror_host(url.strip().strip("<>"), _SOCIAL_MIRROR_HOSTS)

  headers = {
      "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
      "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
      "Accept-Language": "en-US,en;q=0.9",
  }
  if _needs_social_redirect_resolution(clean_url):
    if not await asyncio.to_thread(_is_safe_public_http_url, clean_url):
      return clean_url
    try:
      session_getter = facade_attr("get_shared_http_session", get_shared_http_session)
      session = await session_getter()
      final_u, _status, _ctype, _body = await safe_fetch_response(
          clean_url,
          allowed_domains=_SOCIAL_ALLOWED_HOSTS,
          max_bytes=256 * 1024,
          headers=headers,
          session=session,
      )
      # Accept the final URL when the last response is not 200 (a short link may
      # redirect to a login wall), but never replace the share URL with a login page.
      if _allowed_social_host(final_u):
        target = _login_wall_target(final_u)
        if target and await asyncio.to_thread(_is_safe_public_http_url, target):
          clean_url = target
        elif not _is_login_wall_url(final_u):
          clean_url = final_u
    except Exception:
      pass

  parsed = urllib.parse.urlsplit(clean_url)
  if _allowed_social_host(clean_url):
    clean_url = urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))
  return clean_url


def _is_valid_mp4_video_bytes(data: Optional[bytes], content_type: str = "") -> bool:
  """Verify that downloaded bytes are a genuine playable video container."""
  if not data or len(data) < 4096:
    return False
  ct = (content_type or "").lower()
  if any(bad_ct in ct for bad_ct in ("audio/", "image/", "text/html", "application/json")):
    return False
  head = data[:64]
  head_lstrip = head.lstrip()
  if head_lstrip.startswith((b"<!DOCTYPE", b"<!doctype", b"<html", b"<HTML", b"{", b"[")):
    return False
  if head.startswith(b"ID3") or (len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0):
    return False
  if head.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"GIF87a", b"GIF89a")):
    return False
  if head.startswith(b"RIFF") and b"WEBP" in head[:16]:
    return False
  if b"ftypM4A " in head[:24] or b"ftypmp4a" in head[:24]:
    return False
  if b"ftyp" in head[:32] or b"moov" in head[:64] or b"mdat" in head[:64] or head.startswith(b"\x1a\x45\xdf\xa3"):
    return True
  return "video/" in ct


def _normalize_image_bytes_sync(data: bytes) -> Optional[bytes]:
  """Validate image bytes and convert WebP / non-standard image formats into JPEG."""
  if not data or len(data) < 400:
    return None
  head = data[:32].lstrip()
  if head.startswith((b"<!DOCTYPE", b"<!doctype", b"<html", b"<HTML", b"{")):
    return None
  if data[:3] == b"ID3" or b"ftyp" in data[:24]:
    return None
  if data.startswith(b"\xff\xd8\xff") or data.startswith(b"\x89PNG\r\n\x1a\n"):
    return data
  pil_image = facade_attr("Image", Image)
  if pil_image is not None:
    try:
      with pil_image.open(io.BytesIO(data)) as im:
        width, height = im.size
        if width * height > _MAX_NORMALIZED_PIXELS:
          return None
        rgb = im.convert("RGB")
        out = io.BytesIO()
        rgb.save(out, format="JPEG", quality=92)
        return out.getvalue()
    except Exception:
      pass
  if data.startswith(b"RIFF") and b"WEBP" in data[:16]:
    return data
  return None


async def _normalize_image_bytes(
    data: Optional[bytes], budget: Optional[SharedByteBudget] = None
) -> Optional[bytes]:
  if not data:
    return None
  if data.startswith(b"\xff\xd8\xff") or data.startswith(b"\x89PNG\r\n\x1a\n"):
    return data
  loop = asyncio.get_running_loop()
  async with get_image_proc_semaphore():
    sync_fn = facade_attr("_normalize_image_bytes_sync", _normalize_image_bytes_sync)
    out = await loop.run_in_executor(None, sync_fn, data)
  if out is None:
    return None
  if budget is not None:
    delta = len(out) - len(data)
    if delta > 0:
      granted = budget.claim(delta)
      if granted < delta:
        budget.release(granted)
        return None
    elif delta < 0:
      budget.release(-delta)
  return out


def _mp4_transcode_argv(
    in_p: str, out_p: str, max_bytes: int, audio_p: Optional[str] = None,
    copy_video: bool = False,
) -> list:
  """FFmpeg argv for H.264/AAC output, optionally muxing a separate audio input."""
  ffmpeg_exe = facade_attr("FFMPEG_EXE", FFMPEG_EXE)
  argv = [
      ffmpeg_exe, "-nostdin", "-y", "-loglevel", "error",
      "-protocol_whitelist", "file,pipe",
      "-i", in_p,
  ]
  if audio_p:
    argv += ["-protocol_whitelist", "file,pipe", "-i", audio_p]
    argv += ["-map", "0:v:0", "-map", "1:a:0?"]
  else:
    argv += ["-map", "0:v:0?", "-map", "0:a:0?"]
  argv += ["-c:v", "copy"] if copy_video else [
      "-c:v", "libx264", "-preset", "ultrafast", "-crf", "25", "-pix_fmt", "yuv420p",
  ]
  argv += [
      "-c:a", "aac", "-b:a", "128k",
      "-movflags", "+faststart",
      "-fs", str(int(max_bytes)),
      out_p,
  ]
  return argv


async def _transcode_with_ffmpeg(
    in_p: str, out_p: str, max_bytes: int, audio_p: Optional[str] = None,
    copy_video: bool = False,
) -> Optional[bytes]:
  """Run the capped ffmpeg fallback and return its output bytes when valid."""
  if not facade_attr("FFMPEG_EXE", FFMPEG_EXE):
    return None
  async with _get_ffmpeg_semaphore():
    proc = await asyncio.create_subprocess_exec(
        *_mp4_transcode_argv(in_p, out_p, max_bytes, audio_p, copy_video),
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
    )
    try:
      await asyncio.wait_for(proc.wait(), timeout=14.0)
    except asyncio.TimeoutError:
      raise
    finally:
      if proc.returncode is None:
        try:
          proc.kill()
        except ProcessLookupError:
          pass
        try:
          asyncio.get_running_loop().create_task(proc.wait())
        except RuntimeError:
          pass
  if os.path.isfile(out_p):
    sz = os.path.getsize(out_p)
    if 4096 < sz <= max_bytes:
      return await asyncio.to_thread(_read_file_sync, out_p)
  return None


async def _mux_video_audio(video_bytes: bytes, audio_bytes: bytes, max_bytes: int) -> Optional[bytes]:
  """Mux a video-only stream with a separate audio stream into an H.264/AAC MP4."""
  if not video_bytes or not audio_bytes:
    return None
  ffmpeg_exe = facade_attr("FFMPEG_EXE", FFMPEG_EXE)
  if not ffmpeg_exe:
    return None
  tmp_dir = _create_private_temp_dir("angelbot_transcode_")
  try:
    rnd = f"{os.getpid()}_{random.randint(1000, 9999)}"
    video_p = os.path.join(tmp_dir, f"video_{rnd}.mp4")
    audio_p = os.path.join(tmp_dir, f"audio_{rnd}.m4a")
    out_p = os.path.join(tmp_dir, f"out_{rnd}.mp4")
    await asyncio.to_thread(_write_file_sync, video_p, video_bytes)
    await asyncio.to_thread(_write_file_sync, audio_p, audio_bytes)
    # Re-encoding H.264 overruns the 14 s / size caps and loses the audio; just remux it.
    is_h264 = b"avc1" in video_bytes[:131072] or b"avc1" in video_bytes[-131072:]
    return await _transcode_with_ffmpeg(
        video_p, out_p, max_bytes, audio_p=audio_p, copy_video=is_h264
    )
  except Exception:
    return None
  finally:
    await asyncio.to_thread(shutil.rmtree, tmp_dir, True)


async def _ensure_discord_playable_mp4(video_bytes: bytes, max_bytes: int = 10 * 1024 * 1024) -> bytes:
  """Fast-transcode HEVC/ByteVC1 MP4 streams without AVC1 to H.264 for Discord clients."""
  ffmpeg_exe = facade_attr("FFMPEG_EXE", FFMPEG_EXE)
  if not video_bytes or not ffmpeg_exe:
    return video_bytes
  head_sample = video_bytes[: min(len(video_bytes), 131072)]
  tail_sample = video_bytes[max(0, len(video_bytes) - 131072) :]
  has_hevc = (b"hvc1" in head_sample or b"hev1" in head_sample or b"hvc1" in tail_sample or b"hev1" in tail_sample)
  has_avc1 = (b"avc1" in head_sample or b"avc1" in tail_sample)
  if not (has_hevc and not has_avc1):
    return video_bytes

  tmp_dir = _create_private_temp_dir("angelbot_transcode_")
  try:
    rnd = f"{os.getpid()}_{random.randint(1000, 9999)}"
    in_p = os.path.join(tmp_dir, f"in_{rnd}.mp4")
    out_p = os.path.join(tmp_dir, f"out_{rnd}.mp4")
    await asyncio.to_thread(_write_file_sync, in_p, video_bytes)
    clean = await _transcode_with_ffmpeg(in_p, out_p, max_bytes)
    if clean:
      video_bytes = clean
  except Exception:
    pass
  finally:
    await asyncio.to_thread(shutil.rmtree, tmp_dir, True)
  return video_bytes


def _write_file_sync(path: str, data: bytes) -> None:
  with open(path, "wb") as handle:
    handle.write(data)


def _read_file_sync(path: str) -> bytes:
  with open(path, "rb") as handle:
    return handle.read()


def is_gif_payload(data: Optional[bytes], content_type: Optional[str]) -> bool:
  """Return True only when magic bytes and declared content type agree on GIF."""
  if not data or len(data) < 16:
    return False
  if not data.startswith((b"GIF87a", b"GIF89a")):
    return False
  if content_type and "gif" not in content_type.lower():
    return False
  return True


def cap_retained_photos(
    items: Dict[int, Tuple[bytes, str]], cap: int, budget: SharedByteBudget
) -> Dict[int, Tuple[bytes, str]]:
  """Keep retained photo payloads under `cap`, releasing every dropped claim."""
  total = sum(len(b) for b, _ in items.values())
  for idx in sorted(items):
    if total <= cap:
      break
    payload = items[idx][0]
    total -= len(payload)
    budget.release(len(payload))
    items.pop(idx)
  return items


async def _download_photo_slides(
    img_urls: List[str],
    max_bytes: int,
    prefix: str,
    referer: str = "",
    budget: Optional[SharedByteBudget] = None,
) -> List[Tuple[bytes, str]]:
  """Download image slides in order, normalizing to Discord-safe JPEG/PNG payloads."""
  sem = asyncio.Semaphore(4)
  img_urls = [u for u in img_urls if not is_instagram_placeholder_url(u)][:10]
  session_getter = facade_attr("get_shared_http_session", get_shared_http_session)
  session = await session_getter()

  async def _one(idx: int, target: str) -> Optional[Tuple[int, bytes, str]]:
    if budget is not None and budget.remaining <= 0:
      return None
    async with sem:
      try:
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        if referer:
          headers["Referer"] = referer
        _final, status, _ctype, raw = await safe_fetch_response(
            target,
            headers=headers,
            max_bytes=max_bytes,
            budget=budget,
            session=session,
            timeout=aiohttp.ClientTimeout(total=12),
        )
        if status != 200 or not raw or len(raw) < 400:
          if budget is not None and raw:
            budget.release(len(raw))
          return None
        norm = await _normalize_image_bytes(raw, budget=budget)
        if norm and not _image_is_large_enough(norm):
          if budget is not None:
            budget.release(len(norm))
          return None
        if norm:
          ext = "png" if norm.startswith(b"\x89PNG") else "jpg"
          return (idx, norm, f"{prefix}_{idx}.{ext}")
        if budget is not None:
          budget.release(len(raw or b""))
      except Exception:
        pass
      return None

  gathered = await asyncio.gather(*(_one(i, u) for i, u in enumerate(img_urls, start=1)), return_exceptions=True)
  ordered = sorted((g for g in gathered if isinstance(g, tuple)), key=lambda t: t[0])
  return [(body, name) for _idx, body, name in ordered]


async def _download_one_video(
    video_url: str,
    headers: Dict[str, str],
    max_bytes: int,
    name: str = "video.mp4",
    budget: Optional[SharedByteBudget] = None,
) -> Optional[Tuple[bytes, str]]:
  session_getter = facade_attr("get_shared_http_session", get_shared_http_session)
  session = await session_getter()
  try:
    _final, status, ctype, body = await safe_fetch_response(
        video_url,
        headers=headers,
        max_bytes=max_bytes,
        budget=budget,
        session=session,
        timeout=aiohttp.ClientTimeout(total=25),
    )
    if status != 200 or not body or len(body) < 4096:
      if budget is not None and body:
        budget.release(len(body))
      return None
    if not _is_valid_mp4_video_bytes(body, ctype or ""):
      if budget is not None:
        budget.release(len(body or b""))
      return None
    clean = await _ensure_discord_playable_mp4(body, max_bytes=max_bytes)
    return clean, name
  except Exception:
    return None


async def _download_one_audio(
    audio_url: str,
    headers: Dict[str, str],
    max_bytes: int,
    budget: Optional[SharedByteBudget] = None,
) -> Optional[bytes]:
  """Download a separate audio stream for muxing with a video-only format."""
  session_getter = facade_attr("get_shared_http_session", get_shared_http_session)
  session = await session_getter()
  try:
    _final, status, ctype, body = await safe_fetch_response(
        audio_url,
        headers=headers,
        max_bytes=max_bytes,
        budget=budget,
        session=session,
        timeout=aiohttp.ClientTimeout(total=25),
    )
    if status != 200 or not body or len(body) < 256:
      if budget is not None and body:
        budget.release(len(body))
      return None
    ct = (ctype or "").lower()
    if any(bad in ct for bad in ("text/html", "application/json", "image/")):
      if budget is not None:
        budget.release(len(body))
      return None
    head = body[:64].lstrip()
    if head.startswith((b"<", b"{", b"[", b"<!DOCTYPE", b"<!doctype")):
      if budget is not None:
        budget.release(len(body))
      return None
    return body
  except Exception:
    return None
