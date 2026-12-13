"""TikTok video and photo slideshow media resolver."""

import asyncio
import hashlib
import html as html_lib
import json
import re
import time
import urllib.parse
from typing import Any, Dict, List, Optional, Set, Tuple

import aiohttp

from ..config import _safe_gc_collect, yt_dlp
from ..downloader import run_ytdlp_json
from ..net import SharedByteBudget, get_shared_http_session, safe_fetch_response
from .common import (
    MAX_JOB_BYTES,
    _ensure_discord_playable_mp4,
    _is_valid_mp4_video_bytes,
    _normalize_image_bytes,
    cap_retained_photos,
    facade_attr,
)

_TIKWM_LOCK = asyncio.Lock()
_LAST_TIKWM_CALL_AT: float = 0.0


async def extract_tiktok_media_items(
    resolved_url: str, max_bytes: int = 10 * 1024 * 1024
) -> Tuple[List[Tuple[bytes, str]], Optional[str], Optional[str]]:
  """TikTok video and photo slideshow extractor (TikWM -> Tiklydown -> OGP -> yt-dlp -> tfxktok)."""
  global _LAST_TIKWM_CALL_AT
  session_getter = facade_attr("get_shared_http_session", get_shared_http_session)
  session = await session_getter()
  timeout = aiohttp.ClientTimeout(total=14)
  dl_sem = asyncio.Semaphore(2)
  job_budget = SharedByteBudget(MAX_JOB_BYTES)

  async def _download_photo_list(img_urls: List[str], requote=None) -> List[Tuple[bytes, str]]:
    async def _dl_one_img(idx: int, u: str) -> Optional[Tuple[int, bytes, str]]:
      if job_budget.remaining <= 0:
        return None
      async with dl_sem:
        try:
          _final, istatus, _ict, raw = await safe_fetch_response(
              u,
              max_bytes=max_bytes,
              headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36", "Referer": "https://www.tiktok.com/"},
              session=session,
              budget=job_budget,
          )
          if istatus != 200 or not raw or len(raw) < 400:
            job_budget.release(len(raw or b""))
            return None
          norm = await _normalize_image_bytes(raw, budget=job_budget)
          if norm:
            ext = "png" if norm.startswith(b"\x89PNG") else "jpg"
            return (idx, norm, f"tiktok_{idx}.{ext}")
          job_budget.release(len(raw))
        except Exception:
          pass
        return None

    urls = img_urls[:10]
    res_list = await asyncio.gather(*(_dl_one_img(i, u) for i, u in enumerate(urls, start=1)), return_exceptions=True)
    got: Dict[int, Tuple[bytes, str]] = {r[0]: (r[1], r[2]) for r in res_list if isinstance(r, tuple) and len(r) == 3}
    total_bytes = sum(len(b) for b, _ in got.values())
    for idx in list(got):
      if total_bytes <= 25 * 1024 * 1024:
        break
      total_bytes -= len(got[idx][0])
      job_budget.release(len(got[idx][0]))
      got.pop(idx)
    if requote and len(got) < len(urls):
      await asyncio.sleep(1.0)
      fresh = [u for u in (await requote() or []) if isinstance(u, str) and u.startswith("http")][:10]
      if len(fresh) == len(urls):
        missing = [(i, fresh[i - 1]) for i in range(1, len(urls) + 1) if i not in got]

        async def _retry_slide(pos: int, idx: int, u: str):
          await asyncio.sleep(0.25 * pos)
          return await _dl_one_img(idx, u)

        for r in await asyncio.gather(*(_retry_slide(p, i, u) for p, (i, u) in enumerate(missing)), return_exceptions=True):
          if isinstance(r, tuple) and len(r) == 3:
            got[r[0]] = (r[1], r[2])
    got = cap_retained_photos(got, 25 * 1024 * 1024, job_budget)
    seen_h: Set[str] = set()
    out_files: List[Tuple[bytes, str]] = []
    for idx in sorted(got):
      b_data, fn = got[idx]
      h = hashlib.md5(b_data, usedforsecurity=False).hexdigest()
      if h not in seen_h:
        seen_h.add(h)
        out_files.append((b_data, fn))
      else:
        job_budget.release(len(b_data))
    return out_files

  async def _tikwm_quote() -> Dict[str, Any]:
    global _LAST_TIKWM_CALL_AT
    for attempt in range(2):
      try:
        async with _TIKWM_LOCK:
          elapsed = time.monotonic() - _LAST_TIKWM_CALL_AT
          if elapsed < 1.05:
            await asyncio.sleep(1.05 - elapsed)
          _LAST_TIKWM_CALL_AT = time.monotonic()
        api_url = f"https://www.tikwm.com/api/?url={urllib.parse.quote(resolved_url)}&hd=0"
        _final_u, status, _ctype, _raw = await safe_fetch_response(
            api_url,
            allowed_domains=("tikwm.com",),
            max_bytes=2 * 1024 * 1024,
            headers={"User-Agent": "Mozilla/5.0 AngelBot/10.0"},
            session=session,
            timeout=aiohttp.ClientTimeout(total=8),
        )
        if status == 200 and _raw:
          data = json.loads(_raw.decode("utf-8", "replace"))
          if isinstance(data, dict) and data.get("code") == 0 and isinstance(data.get("data"), dict):
            return data["data"]
        if attempt == 0:
          await asyncio.sleep(1.1)
      except Exception:
        if attempt == 0:
          await asyncio.sleep(0.8)
    return {}

  vdata = await _tikwm_quote()
  if vdata:
    title = (vdata.get("title") or "").strip()[:180]
    author_name = (vdata.get("author") or {}).get("nickname") or (vdata.get("author") or {}).get("unique_id") or "TikTok"
    images_list = vdata.get("images")
    if isinstance(images_list, list) and images_list:
      photo_urls = [u for u in images_list if isinstance(u, str) and u.startswith("http")]
      if photo_urls:
        async def _fresh_photo_urls():
          return (await _tikwm_quote()).get("images")

        photo_files = await _download_photo_list(photo_urls, requote=_fresh_photo_urls)
        if photo_files:
          _safe_gc_collect()
          cap = f"📸 **{author_name}**" + (f" — {title}" if title else "")
          return photo_files, None, cap
    else:
      for v_key in ("play", "wmplay", "hdplay"):
        play_url = vdata.get(v_key)
        if not isinstance(play_url, str) or not play_url.startswith("http"):
          continue
        if play_url.lower().split("?")[0].endswith(".mp3"):
          continue
        try:
          _final, v_status, v_ctype, video_bytes = await safe_fetch_response(
              play_url,
              max_bytes=max_bytes,
              headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.tikwm.com/"},
              session=session,
              budget=job_budget,
          )
          if v_status == 200 and video_bytes and len(video_bytes) >= 4096:
            if _is_valid_mp4_video_bytes(video_bytes, v_ctype):
              clean_vid = await _ensure_discord_playable_mp4(video_bytes, max_bytes=max_bytes)
              _safe_gc_collect()
              cap = f"🎬 **{author_name}**" + (f" — {title}" if title else "")
              return [(clean_vid, "video.mp4")], None, cap
          job_budget.release(len(video_bytes or b""))
        except Exception:
          continue

  for tikly_ep in (
      f"https://api.tiklydown.eu.org/api/download?url={urllib.parse.quote(resolved_url)}",
      f"https://api.tiklydown.eu.org/api/download/v3?url={urllib.parse.quote(resolved_url)}",
  ):
    try:
      _final_u, tstatus, _tctype, _t_bytes = await safe_fetch_response(
          tikly_ep,
          allowed_domains=("tiklydown.eu.org",),
          max_bytes=2 * 1024 * 1024,
          headers={"User-Agent": "Mozilla/5.0"},
          session=session,
          timeout=aiohttp.ClientTimeout(total=6.5),
      )
      if tstatus == 200 and _t_bytes:
          tdata = json.loads(_t_bytes.decode("utf-8", "replace"))
          if isinstance(tdata, dict):
            res_obj = tdata.get("result") if isinstance(tdata.get("result"), dict) else tdata
            t_title = (res_obj.get("title") or res_obj.get("desc") or "").strip()[:180]
            t_author = (res_obj.get("author") or {}).get("name") or (res_obj.get("author") or {}).get("nickname") or "TikTok"
            t_imgs = res_obj.get("images")
            if isinstance(t_imgs, list) and t_imgs:
              p_urls = [
                  (im.get("url") if isinstance(im, dict) else im)
                  for im in t_imgs
                  if isinstance(im, (str, dict))
              ]
              p_urls = [u for u in p_urls if isinstance(u, str) and u.startswith("http")]
              if p_urls:
                photo_files = await _download_photo_list(p_urls)
                if photo_files:
                  _safe_gc_collect()
                  cap = f"📸 **{t_author}**" + (f" — {t_title}" if t_title else "")
                  return photo_files, None, cap

            vid_obj = res_obj.get("video") or {}
            v_cand = (
                (vid_obj.get("noWatermark") if isinstance(vid_obj, dict) else None)
                or (vid_obj.get("watermark") if isinstance(vid_obj, dict) else None)
                or (res_obj.get("video") if isinstance(res_obj.get("video"), str) else None)
            )
            if isinstance(v_cand, str) and v_cand.startswith("http"):
              _final, v_status, v_ctype, v_bytes = await safe_fetch_response(
                  v_cand,
                  headers={"User-Agent": "Mozilla/5.0"},
                  max_bytes=max_bytes,
                  budget=job_budget,
                  timeout=timeout,
              )
              if v_status == 200 and v_bytes and len(v_bytes) >= 4096:
                if _is_valid_mp4_video_bytes(v_bytes, (v_ctype or "").lower()):
                  clean_vid = await _ensure_discord_playable_mp4(v_bytes, max_bytes=max_bytes)
                  _safe_gc_collect()
                  cap = f"🎬 **{t_author}**" + (f" — {t_title}" if t_title else "")
                  return [(clean_vid, "video.mp4")], None, cap
                job_budget.release(len(v_bytes or b""))
              elif v_bytes:
                job_budget.release(len(v_bytes))
    except Exception:
      continue

  is_photo_url = "/photo/" in resolved_url.lower()
  for proxy_dom in ("www.tfxktok.com", "a.tnktok.com", "tnktok.com"):
    proxy_u = re.sub(r"(?:www\.|vm\.|vt\.|m\.|lite\.)?tiktok\.com", proxy_dom, resolved_url, flags=re.IGNORECASE)
    try:
      _final_p, p_status, p_ct, p_body = await safe_fetch_response(
          proxy_u,
          allowed_domains=("tfxktok.com", "tnktok.com"),
          max_bytes=max_bytes,
          headers={"User-Agent": "Mozilla/5.0 (compatible; Discordbot/2.0; +https://discordapp.com)"},
          session=session,
          budget=job_budget,
      )
      if p_status == 200:
        if "video/" in p_ct:
          v_bytes = p_body
          if _is_valid_mp4_video_bytes(v_bytes, p_ct):
            clean_vid = await _ensure_discord_playable_mp4(v_bytes, max_bytes=max_bytes)
            return [(clean_vid, "video.mp4")], None, "🎬 **TikTok**"
          job_budget.release(len(v_bytes or b""))
        phtml = (p_body or b"").decode("utf-8", "replace")
        if p_body:
          job_budget.release(len(p_body))
        if "Due to a legal request" in phtml:
          continue
        if not is_photo_url:
          for og_vpat in (
              r'<meta[^>]+property="og:video(?::secure_url)?"[^>]+content="([^"]+)"',
              r'<meta[^>]+content="([^"]+)"[^>]+property="og:video(?::secure_url)?"',
          ):
            vm = re.search(og_vpat, phtml, re.IGNORECASE)
            if vm:
              vu = html_lib.unescape(vm.group(1)).strip()
              if vu.startswith("http"):
                _dv_final, dv_status, dv_ct, v_bytes = await safe_fetch_response(
                    vu, max_bytes=max_bytes,
                    headers={"User-Agent": "Mozilla/5.0"}, session=session, budget=job_budget)
                if dv_status == 200 and _is_valid_mp4_video_bytes(v_bytes, dv_ct):
                  clean_vid = await _ensure_discord_playable_mp4(v_bytes, max_bytes=max_bytes)
                  return [(clean_vid, "video.mp4")], None, "🎬 **TikTok**"
                job_budget.release(len(v_bytes or b""))
        og_imgs: List[str] = []
        for og_ipat in (
            r'<meta[^>]+property="og:image"[^>]+content="([^"]+)"',
            r'<meta[^>]+content="([^"]+)"[^>]+property="og:image"',
        ):
          for im in re.finditer(og_ipat, phtml, re.IGNORECASE):
            iu = html_lib.unescape(im.group(1)).strip()
            if iu.startswith("http") and iu not in og_imgs:
              og_imgs.append(iu)
        if og_imgs and is_photo_url:
          photo_files = await _download_photo_list(og_imgs)
          if photo_files:
            return photo_files, None, "📸 **TikTok Photo**"
    except Exception:
      continue

  if facade_attr("yt_dlp", yt_dlp) is not None and not is_photo_url:
    try:
      info = await run_ytdlp_json(
          resolved_url, timeout=7.5,
          extra=["-f", "best[vcodec^=avc1][ext=mp4]/best[ext=mp4]/best"],
      )
      if isinstance(info, dict):
        v_u = info.get("url")
        v_hdrs = info.get("http_headers") or {}
        v_title = (info.get("title") or "").strip()[:140]
        if isinstance(v_u, str) and v_u.startswith("http"):
          _final, v_status, v_ctype, v_bytes = await safe_fetch_response(
              v_u,
              headers=v_hdrs,
              max_bytes=max_bytes,
              budget=job_budget,
              timeout=timeout,
          )
          if v_status == 200 and v_bytes and len(v_bytes) >= 4096:
            if _is_valid_mp4_video_bytes(v_bytes, v_ctype or ""):
              clean_vid = await _ensure_discord_playable_mp4(v_bytes, max_bytes=max_bytes)
              return [(clean_vid, "video.mp4")], None, "🎬 **TikTok**" + (f" — {v_title}" if v_title else "")
            job_budget.release(len(v_bytes or b""))
          elif v_bytes:
            job_budget.release(len(v_bytes))
    except Exception:
      pass

  fixed = re.sub(
      r"(?:www\.|vm\.|vt\.|m\.|lite\.)?tiktok\.com",
      "www.tfxktok.com",
      resolved_url,
      flags=re.IGNORECASE,
  )
  return [], fixed, None
