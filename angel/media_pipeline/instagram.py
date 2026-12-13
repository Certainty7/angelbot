"""Instagram Reel and Carousel media resolver."""

import asyncio
import base64
import hashlib
import html as html_lib
import json as json_mod
import re
import urllib.parse
from typing import Any, Dict, List, Optional, Set, Tuple

import aiohttp

from ..config import _safe_gc_collect, logger
from ..net import (
    SharedByteBudget,
    get_shared_http_session,
    is_allowed_hostname,
    read_bounded_stream,
    safe_fetch_response,
    validate_ig_shortcode,
)
from .common import (
    MAX_JOB_BYTES,
    _dedupe_downloaded_slides,
    _ensure_discord_playable_mp4,
    _fit_byte_budget,
    _is_valid_mp4_video_bytes,
    _normalize_image_bytes,
    facade_attr,
)


def _unescape_ig_url(raw_u: str) -> str:
  """Unescape double-escaped or unicode-escaped URLs from Instagram embedded payloads."""
  if not raw_u:
    return ""
  s = raw_u.strip()
  for _ in range(2):
    s = s.replace(r"\\/", "/").replace(r"\/", "/").replace(r"\u0026", "&").replace(r"\u0025", "%")
    try:
      if r"\u" in s:
        s = s.encode("utf-8").decode("unicode_escape")
    except Exception:
      pass
  s = html_lib.unescape(s).strip('"\'')
  return s


def _decode_snapsave_eval(h: str, u: int, n: str, t: int, e: int) -> str:
  """Decode obfuscated `eval` payloads safely with strict size and alphabet bounds."""
  MAX_FIELD = 64 * 1024
  MAX_OUTPUT = 2 * 1024 * 1024
  MAX_OFFSET = 1_000_000
  alphabet = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ+/"

  if not isinstance(h, str) or not isinstance(n, str):
    raise ValueError("snapsave payload fields must be strings")
  if len(h) > MAX_FIELD or len(n) > MAX_FIELD:
    raise ValueError("snapsave payload exceeds the 64 KiB field cap")
  if len(n) < 2 or len(n) > 128:
    raise ValueError("snapsave alphabet has an unsupported length")
  if len(set(n)) != len(n):
    raise ValueError("snapsave alphabet characters must be unique")
  if not (0 <= u <= MAX_OFFSET):
    raise ValueError("snapsave offset out of range")
  if not (0 <= t <= 0x10FFFF):
    raise ValueError("snapsave code offset out of range")
  if not (2 <= e < len(n)):
    raise ValueError("snapsave base must index the alphabet")

  table = {ord(ch): str(idx) for idx, ch in enumerate(n)}
  sep_char = n[e]

  res: List[str] = []
  total = 0
  for token in h.split(sep_char):
    if not token:
      continue
    digits = token.translate(table)
    val = 0
    for ch in digits:
      pos = alphabet.find(ch)
      if pos == -1 or pos >= e:
        val = -1
        break
      val = val * e + pos
      if val - u > 0x10FFFF:
        val = -1
        break
    if val < 0:
      continue
    code_val = val - u
    if 0 <= code_val <= 0x10FFFF:
      res.append(chr(code_val))
      total += 1
      if total > MAX_OUTPUT:
        raise ValueError("snapsave decoded output exceeds the 2 MiB cap")

  raw_latin1 = "".join(res)
  try:
    decoded_utf8 = raw_latin1.encode("latin-1").decode("utf-8")
  except Exception:
    decoded_utf8 = raw_latin1
  return urllib.parse.unquote(decoded_utf8)


_APP_STORE_HOSTS = ("play.google.com", "apps.apple.com")


def _is_app_store_link(href: str) -> bool:
  """Download pages advertise their mobile apps; skip those links by host, not by substring."""
  return is_allowed_hostname(href, _APP_STORE_HOSTS)


async def _fetch_snapsave_instagram_slides(
    session: aiohttp.ClientSession, clean_ig_url: str, is_reel_url: bool
) -> List[Tuple[str, str]]:
  """Race SnapSave / SaveIG endpoints concurrently and return deduplicated slides."""

  async def _query_one_endpoint(action_ep: str) -> List[Tuple[str, str]]:
    slides_found: List[Tuple[str, str]] = []
    seen_keys: Set[str] = set()
    try:
      is_snapsave_php = "action.php" in action_ep
      form_data = {"url": clean_ig_url} if is_snapsave_php else {"q": clean_ig_url, "t": "media", "lang": "en"}
      origin_host = (
          "https://snapsave.app"
          if is_snapsave_php
          else ("https://snapsave.io" if is_allowed_hostname(action_ep, ("snapsave.io",)) else "https://saveig.app")
      )
      headers = {
          "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
          "Origin": origin_host,
          "Referer": f"{origin_host}/",
          "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
          "X-Requested-With": "XMLHttpRequest",
      }
      async with session.post(
          action_ep,
          data=form_data,
          headers=headers,
          timeout=aiohttp.ClientTimeout(total=5.5),
          allow_redirects=False,
      ) as resp:
        if resp.status != 200:
          return []
        body_bytes = await read_bounded_stream(resp, max_bytes=2 * 1024 * 1024)
        if not body_bytes:
          return []
        body_txt = body_bytes.decode("utf-8", "replace")
        decoded_html = body_txt
        eval_m = re.search(
            r'\(\s*"([^"]+)"\s*,\s*(\d+)\s*,\s*"([^"]+)"\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)',
            body_txt,
        )
        if eval_m:
          try:
            decoded_html = _decode_snapsave_eval(
                eval_m.group(1),
                int(eval_m.group(2)),
                eval_m.group(3),
                int(eval_m.group(4)),
                int(eval_m.group(5)),
            )
          except ValueError:
            return []
        elif body_txt.lstrip().startswith("{"):
          try:
            j_obj = json_mod.loads(body_txt)
            decoded_html = str(j_obj.get("data") or "")
          except Exception:
            pass

        decoded_html = decoded_html.replace(r'\"', '"').replace(r"\/", "/")
        blocks = re.split(r'class="[^"]*download-items__', decoded_html)
        search_chunks = blocks[1:] if len(blocks) > 1 else [decoded_html]

        for chunk in search_chunks:
          for a_m in re.finditer(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', chunk, re.IGNORECASE | re.DOTALL):
            href = _unescape_ig_url(a_m.group(1))
            inner = a_m.group(2).lower()
            if not href.startswith("http") or _is_app_store_link(href):
              continue
            is_vid_link = ("video" in inner) or (".mp4" in href.lower()) or ("icon-dlvideo" in chunk and is_reel_url)
            dedup_key = href.split("?")[0]
            tok_m = re.search(r"token=([A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+)", href)
            if tok_m:
              try:
                b64_part = tok_m.group(1).split(".")[1]
                b64_part += "=" * ((4 - len(b64_part) % 4) % 4)
                jwt_json = json_mod.loads(base64.urlsafe_b64decode(b64_part).decode("utf-8", errors="ignore"))
                inner_u = str(jwt_json.get("url") or "")
                inner_fn = str(jwt_json.get("filename") or "").lower()
                if inner_u:
                  dedup_key = inner_u.split("?")[0]
                if ".mp4" in inner_u.lower() or inner_fn.endswith(".mp4"):
                  is_vid_link = True
                elif any(ext in inner_u.lower() or inner_fn.endswith(ext) for ext in (".jpg", ".jpeg", ".webp", ".png")):
                  is_vid_link = False
              except Exception:
                pass
            if dedup_key not in seen_keys:
              seen_keys.add(dedup_key)
              slides_found.append(("video" if is_vid_link else "image", href))
              if len(blocks) > 1:
                break
    except Exception:
      pass
    return slides_found

  results = await asyncio.gather(
      _query_one_endpoint("https://snapsave.app/action.php?lang=en"),
      _query_one_endpoint("https://snapsave.io/api/ajaxSearch"),
      _query_one_endpoint("https://saveig.app/api/ajaxSearch"),
      return_exceptions=True,
  )
  best_slides: List[Tuple[str, str]] = []
  for r in results:
    if isinstance(r, list) and len(r) > len(best_slides):
      best_slides = r
  return best_slides


def _extract_single_ig_node_media(node: Dict[str, Any]) -> Optional[Tuple[str, str]]:
  """Extract the best ('video' | 'image', url) from one Instagram media node."""
  if not isinstance(node, dict):
    return None
  is_vid = node.get("is_video")
  m_type = node.get("media_type")
  v_u = node.get("video_url")
  if isinstance(v_u, str) and v_u.startswith("http"):
    return ("video", _unescape_ig_url(v_u))
  v_vers = node.get("video_versions")
  if isinstance(v_vers, list) and v_vers:
    first_v = v_vers[0]
    if isinstance(first_v, dict) and isinstance(first_v.get("url"), str) and first_v["url"].startswith("http"):
      return ("video", _unescape_ig_url(first_v["url"]))

  if is_vid is True or m_type == 2:
    return None

  d_res = node.get("display_resources")
  if isinstance(d_res, list) and d_res:
    last_r = d_res[-1]
    if isinstance(last_r, dict) and isinstance(last_r.get("src"), str) and last_r["src"].startswith("http"):
      u_clean = _unescape_ig_url(last_r["src"])
      if not any(av in u_clean for av in ("s150x150", "s320x320", "p150x150")):
        return ("image", u_clean)

  d_u = node.get("display_url") or node.get("display_src")
  if isinstance(d_u, str) and d_u.startswith("http"):
    u_clean = _unescape_ig_url(d_u)
    if not any(av in u_clean for av in ("s150x150", "s320x320", "p150x150")):
      return ("image", u_clean)

  img_v2 = node.get("image_versions2")
  if isinstance(img_v2, dict):
    cands = img_v2.get("candidates")
    if isinstance(cands, list) and cands:
      best_img = cands[0]
      if isinstance(best_img, dict) and isinstance(best_img.get("url"), str) and best_img["url"].startswith("http"):
        u_clean = _unescape_ig_url(best_img["url"])
        if not any(av in u_clean for av in ("s150x150", "s320x320", "p150x150")):
          return ("image", u_clean)
  return None


def _collect_ig_slides_from_json_obj(
    obj: Any,
    slides: List[Tuple[str, str]],
    seen_urls: Set[str],
    _depth: int = 0,
    _max_depth: int = 32,
):
  """Walk Instagram GraphQL / contextJSON / xig_polaris_media objects safely."""
  if _depth > _max_depth:
    return
  if isinstance(obj, dict):
    sidecar = obj.get("edge_sidecar_to_children")
    if isinstance(sidecar, dict) and isinstance(sidecar.get("edges"), list) and sidecar["edges"]:
      for edge in sidecar["edges"]:
        child_node = edge.get("node") if isinstance(edge, dict) else None
        if isinstance(child_node, dict):
          item = _extract_single_ig_node_media(child_node)
          if item and item[1].split("?")[0] not in seen_urls:
            seen_urls.add(item[1].split("?")[0])
            slides.append(item)
      return

    c_media = obj.get("carousel_media")
    if isinstance(c_media, list) and c_media:
      for child_node in c_media:
        if isinstance(child_node, dict):
          item = _extract_single_ig_node_media(child_node)
          if item and item[1].split("?")[0] not in seen_urls:
            seen_urls.add(item[1].split("?")[0])
            slides.append(item)
      return

    if any(k in obj for k in ("shortcode", "code", "video_url", "video_versions")) and not any(
        k in obj for k in ("edge_sidecar_to_children", "carousel_media")
    ):
      item = _extract_single_ig_node_media(obj)
      if item and item[1].split("?")[0] not in seen_urls:
        seen_urls.add(item[1].split("?")[0])
        slides.append(item)
        return

    for k, val in obj.items():
      if k in (
          "owner", "user", "comment", "edge_media_to_comment", "edge_media_preview_comment",
          "caption", "edge_web_media_to_related_media", "edge_owner_to_timeline_media",
          "thumbnail_resources", "thumbnail_src",
      ):
        continue
      _collect_ig_slides_from_json_obj(val, slides, seen_urls, _depth + 1, _max_depth)
  elif isinstance(obj, list):
    for elem in obj:
      _collect_ig_slides_from_json_obj(elem, slides, seen_urls, _depth + 1, _max_depth)


async def _fetch_ig_embed_and_graphql_slides(
    session: aiohttp.ClientSession, shortcode: str, is_reel_url: bool
) -> List[Tuple[str, str]]:
  """Extract slides from Instagram embed captioned HTML or public GraphQL query."""
  slides: List[Tuple[str, str]] = []
  seen_urls: Set[str] = set()

  embed_u = f"https://www.instagram.com/p/{shortcode}/embed/captioned/"
  try:
    _final_u, status, _ctype, _html_bytes = await safe_fetch_response(
        embed_u,
        allowed_domains=("instagram.com",),
        max_bytes=3 * 1024 * 1024,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        },
        session=session,
        timeout=aiohttp.ClientTimeout(total=5.5),
    )
    if status == 200:
        html_txt = _html_bytes.decode("utf-8", "replace") if _html_bytes else ""

        ctx_m = re.search(r'"contextJSON"\s*:\s*("(?:\\.|[^"\\])*")', html_txt)
        if ctx_m:
          try:
            ctx_raw_str = json_mod.loads(ctx_m.group(1))
            ctx_obj = json_mod.loads(ctx_raw_str)
            _collect_ig_slides_from_json_obj(ctx_obj, slides, seen_urls)
          except Exception:
            pass

        if not slides:
          for sjs_m in re.finditer(r"<script[^>]*data-sjs[^>]*>(.*?)</script>", html_txt, re.DOTALL):
            sjs_body = sjs_m.group(1)
            if any(k in sjs_body for k in ("xig_polaris_media", "xdt_shortcode_media", "edge_sidecar_to_children", "carousel_media", "video_versions", "display_url")):
              try:
                sjs_json = json_mod.loads(sjs_body)
                _collect_ig_slides_from_json_obj(sjs_json, slides, seen_urls)
              except Exception:
                pass

        if not slides:
          unesc_txt = html_txt.replace(r'\\"', '"').replace(r'\"', '"').replace(r"\\/", "/").replace(r"\/", "/")
          for vpat in (
              r'"video_url"\s*:\s*"(https?:[^"]+)"',
              r'property="og:video(?::secure_url)?"\s+content="(https?:[^"]+)"',
              r'<video[^>]+src="(https?:[^"]+)"',
          ):
            for vm in re.finditer(vpat, unesc_txt, re.IGNORECASE):
              vu = _unescape_ig_url(vm.group(1))
              if vu.startswith("http") and vu.split("?")[0] not in seen_urls:
                seen_urls.add(vu.split("?")[0])
                slides.append(("video", vu))

          if not slides and not is_reel_url:
            for ipat in (
                r'"display_url"\s*:\s*"(https?:[^"]+)"',
                r'<img[^>]+class="[^"]*EmbeddedMediaImage[^"]*"[^>]+src="([^"]+)"',
                r'<img[^>]+src="([^"]+)"[^>]+class="[^"]*EmbeddedMediaImage[^"]*"',
            ):
              for im in re.finditer(ipat, unesc_txt, re.IGNORECASE):
                iu = _unescape_ig_url(im.group(1))
                if iu.startswith("http") and not any(av in iu for av in ("s150x150", "s320x320", "p150x150", "rsrc.php")):
                  if iu.split("?")[0] not in seen_urls:
                    seen_urls.add(iu.split("?")[0])
                    slides.append(("image", iu))
  except Exception:
    pass

  if slides:
    return slides

  graphql_vars = json_mod.dumps({"shortcode": shortcode})
  encoded_vars = urllib.parse.quote(graphql_vars)
  for doc_id in ("8845758582119845", "24368985919464652", "10015901848480474"):
    gql_body = f"av=0&__d=www&__user=0&__a=1&__req=1&lsd=AVqbxe3J_YA&variables={encoded_vars}&doc_id={doc_id}"
    gql_headers = {
        "Accept": "*/*",
        "Accept-Language": "en-US,en;q=0.9",
        "Content-Type": "application/x-www-form-urlencoded",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        "X-IG-App-ID": "936619743392459",
        "X-FB-LSD": "AVqbxe3J_YA",
        "X-ASBD-ID": "129477",
        "Origin": "https://www.instagram.com",
        "Referer": f"https://www.instagram.com/p/{shortcode}/",
    }
    try:
      async with session.post(
          "https://www.instagram.com/graphql/query",
          headers=gql_headers,
          data=gql_body,
          timeout=aiohttp.ClientTimeout(total=4.5),
          allow_redirects=False,
      ) as gresp:
        if gresp.status == 200:
          _gql_bytes = await read_bounded_stream(gresp, max_bytes=2 * 1024 * 1024)
          gdata = json_mod.loads(_gql_bytes.decode("utf-8", "replace")) if _gql_bytes else None
          if isinstance(gdata, dict) and gdata.get("data"):
            _collect_ig_slides_from_json_obj(gdata["data"], slides, seen_urls)
            if slides:
              break
    except Exception:
      continue

  return slides


async def extract_instagram_media_items(
    clean_ig_url: str, max_bytes: int = 10 * 1024 * 1024
) -> Tuple[List[Tuple[bytes, str]], Optional[str], Optional[str]]:
  """Parallel Instagram Reel & Carousel extractor bounded by SharedByteBudget."""
  shortcode_m = re.search(r"/(reel|reels|p|tv)/([A-Za-z0-9_\-]+)", clean_ig_url, re.IGNORECASE)
  url_kind = (shortcode_m.group(1).lower() if shortcode_m else "p")
  shortcode = shortcode_m.group(2) if shortcode_m else None
  if shortcode:
    try:
      validate_ig_shortcode(shortcode)
    except ValueError:
      shortcode = None
  is_reel_url = url_kind in ("reel", "reels", "tv")
  session_getter = facade_attr("get_shared_http_session", get_shared_http_session)
  session = await session_getter()

  slides: List[Tuple[str, str]] = []
  ss_list: List[Tuple[str, str]] = []
  em_list: List[Tuple[str, str]] = []
  if shortcode:
    ss_task = asyncio.create_task(_fetch_snapsave_instagram_slides(session, clean_ig_url, is_reel_url))
    em_task = asyncio.create_task(_fetch_ig_embed_and_graphql_slides(session, shortcode, is_reel_url))
    ss_slides, em_slides = await asyncio.gather(ss_task, em_task, return_exceptions=True)
    ss_list = ss_slides if isinstance(ss_slides, list) else []
    em_list = em_slides if isinstance(em_slides, list) else []

    if len(em_list) > len(ss_list):
      slides = em_list + [s for s in ss_list if s not in em_list]
    elif ss_list:
      slides = ss_list
    else:
      slides = em_list

  if shortcode and not slides:
    async def _probe_ig_proxy(proxy_host: str) -> List[Tuple[str, str]]:
      p_slides: List[Tuple[str, str]] = []
      proxy_url = f"https://{proxy_host}/{'reel' if is_reel_url else 'p'}/{shortcode}/"
      try:
        final_url, status, ctype, body = await safe_fetch_response(
            proxy_url,
            allowed_domains=("kkinstagram.com", "instagramez.com", "vxinstagram.com", "ddinstagram.com"),
            max_bytes=2 * 1024 * 1024,
            headers={"User-Agent": "Mozilla/5.0 (compatible; Discordbot/2.0; +https://discordapp.com)"},
            session=session,
        )
        if status != 200:
          return []
        if "video/" in ctype or "image/" in ctype:
          return [("video" if "video/" in ctype else "image", final_url)]
        phtml = (body or b"").decode("utf-8", "replace")
        if "Login • Instagram" in phtml or "accounts/login" in final_url or "Due to a legal request" in phtml:
          return []
        for og_vpat in (
            r'<meta[^>]+property="og:video(?::secure_url)?"[^>]+content="([^"]+)"',
            r'<meta[^>]+content="([^"]+)"[^>]+property="og:video(?::secure_url)?"',
        ):
          for om in re.finditer(og_vpat, phtml, re.IGNORECASE):
            vlink = _unescape_ig_url(om.group(1))
            if vlink.startswith("http") and ("video", vlink) not in p_slides:
              p_slides.append(("video", vlink))
        if not is_reel_url:
          for og_ipat in (
              r'<meta[^>]+property="og:image"[^>]+content="([^"]+)"',
              r'<meta[^>]+content="([^"]+)"[^>]+property="og:image"',
          ):
            for im in re.finditer(og_ipat, phtml, re.IGNORECASE):
              ilink = _unescape_ig_url(im.group(1))
              if ilink.startswith("http") and not any(av in ilink for av in ("s150x150", "rsrc.php")):
                if ("image", ilink) not in p_slides:
                  p_slides.append(("image", ilink))
      except Exception:
        pass
      return p_slides

    proxy_results = await asyncio.gather(
        *(
            _probe_ig_proxy(h)
            for h in ("kkinstagram.com", "instagramez.com", "www.vxinstagram.com", "www.ddinstagram.com")
        ),
        return_exceptions=True,
    )
    for pr in proxy_results:
      if isinstance(pr, list) and len(pr) > len(slides):
        slides = pr

  dl_sem = asyncio.Semaphore(4)
  job_budget = SharedByteBudget(MAX_JOB_BYTES)

  async def _download_slide(idx: int, kind: str, media_u: str) -> Optional[Tuple[int, bytes, str]]:
    if job_budget.remaining <= 0:
      return None
    async with dl_sem:
      try:
        _final, status, m_ctype, raw_bytes = await safe_fetch_response(
            media_u,
            max_bytes=max_bytes,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36", "Referer": "https://www.instagram.com/"},
            session=session,
            budget=job_budget,
        )
        if status != 200 or len(raw_bytes or b"") < 500:
          job_budget.release(len(raw_bytes or b""))
          return None
        if "text/html" in m_ctype or "application/json" in m_ctype:
          job_budget.release(len(raw_bytes))
          return None
        if kind == "video" or "video/" in m_ctype:
          if not _is_valid_mp4_video_bytes(raw_bytes, m_ctype):
            if not is_reel_url:
              norm_img = await _normalize_image_bytes(raw_bytes, budget=job_budget)
              if norm_img:
                return (idx, norm_img, f"ig_{idx}.jpg")
            job_budget.release(len(raw_bytes))
            return None
          clean_vid = await _ensure_discord_playable_mp4(raw_bytes, max_bytes=max_bytes)
          return (idx, clean_vid, f"ig_{idx}.mp4")
        norm_img = await _normalize_image_bytes(raw_bytes, budget=job_budget)
        if not norm_img:
          job_budget.release(len(raw_bytes))
          return None
        ext = "png" if norm_img.startswith(b"\x89PNG") else "jpg"
        return (idx, norm_img, f"ig_{idx}.{ext}")
      except Exception:
        return None

  downloaded_files: List[Tuple[bytes, str]] = []
  discovered = 0
  if slides:
    filtered_slides = [s for s in slides if s[0] == "video"] if is_reel_url else slides
    if not filtered_slides:
      filtered_slides = slides
    filtered_slides = filtered_slides[:20]
    discovered = len(filtered_slides)
    tried_urls = {u for _k, u in filtered_slides}
    tasks_dl = [_download_slide(i, k, u) for i, (k, u) in enumerate(filtered_slides, start=1)]
    dl_results = await asyncio.gather(*tasks_dl, return_exceptions=True)
    valid_items = [r for r in dl_results if isinstance(r, tuple) and len(r) == 3]
    valid_items.sort(key=lambda x: x[0])
    seen_hashes: Set[str] = set()
    kept, duplicate_bytes, missing = _dedupe_downloaded_slides(valid_items, seen_hashes)
    valid_items.clear()
    dl_results.clear()
    job_budget.release(duplicate_bytes)
    kept_indices = {i for i, _b, _f in kept}
    missing = sorted(set(missing) | {i for i in range(1, discovered + 1) if i not in kept_indices})

    if missing:
      async def _repair_from(candidate: List[Tuple[str, str]]) -> None:
        if not isinstance(candidate, list) or len(candidate) != discovered:
          return
        pending = [(i, candidate[i - 1][0], candidate[i - 1][1]) for i in list(missing) if 1 <= i <= len(candidate)]
        pending = [p for p in pending if p[2] not in tried_urls]
        if not pending:
          return
        for r in await asyncio.gather(*(_download_slide(i, k, u) for i, k, u in pending), return_exceptions=True):
          if not (isinstance(r, tuple) and len(r) == 3) or r[0] not in missing:
            continue
          h = hashlib.md5(r[1], usedforsecurity=False).hexdigest()
          if h in seen_hashes:
            continue
          seen_hashes.add(h)
          kept.append((r[0], r[1], r[2]))
          tried_urls.add(r[2])
          missing.remove(r[0])

      for alt in (em_list, ss_list):
        if not missing:
          break
        await _repair_from(alt)

      if missing:
        async def _no_embed() -> List[Tuple[str, str]]:
          return []

        async def _requote() -> List[Tuple[str, str]]:
          a, b = await asyncio.gather(
              _fetch_snapsave_instagram_slides(session, clean_ig_url, is_reel_url),
              _fetch_ig_embed_and_graphql_slides(session, shortcode, is_reel_url) if shortcode else _no_embed(),
              return_exceptions=True,
          )
          fresh = [x for x in (a, b) if isinstance(x, list) and len(x) == discovered]
          fresh.sort(key=lambda lst: sum(1 for _k, u in lst if u not in tried_urls), reverse=True)
          return fresh[0] if fresh else []

        await asyncio.sleep(1.0)
        try:
          fresh_list = await asyncio.wait_for(_requote(), timeout=8.0)
        except Exception:
          fresh_list = []
        if missing and fresh_list:
          await _repair_from(fresh_list)

    kept.sort(key=lambda x: x[0])
    kept, over_budget = _fit_byte_budget(kept)
    if over_budget:
      logger.info(
          "gallery-budget platform=instagram dropped=%d kept=%d budget_mb=%d url=%s",
          over_budget, len(kept), MAX_JOB_BYTES // (1024 * 1024), clean_ig_url,
      )
    downloaded_files = [(b, f) for _i, b, f in kept]
    if discovered and len(downloaded_files) < discovered:
      logger.info(
          "gallery-shortfall platform=instagram discovered=%d delivered=%d url=%s",
          discovered, len(downloaded_files), clean_ig_url,
      )

  if downloaded_files:
    _safe_gc_collect()
    has_video = any(fn.endswith(".mp4") for _, fn in downloaded_files)
    if is_reel_url or (len(downloaded_files) == 1 and has_video):
      cap = "🎬 **Instagram Reel**"
    elif len(downloaded_files) > 1:
      cap = f"📸 **Instagram Post ({len(downloaded_files)})**"
    else:
      cap = "📸 **Instagram Post**"
    return downloaded_files, None, cap

  fallback_u = re.sub(
      r"(?:www\.|m\.)?(?:instagram\.com|instagr\.am)",
      "www.kkinstagram.com",
      clean_ig_url,
      flags=re.IGNORECASE,
  )
  return [], fallback_u, None


async def extract_instagram_media(
    clean_ig_url: str,
) -> Tuple[Optional[bytes], Optional[str], str]:
  """Backward-compatible single-item wrapper around extract_instagram_media_items."""
  files, _, cap = await extract_instagram_media_items(clean_ig_url)
  if files:
    return files[0][0], cap, files[0][1]
  return None, None, "video.mp4"


async def extract_instagram_direct_mp4(clean_ig_url: str) -> Tuple[Optional[bytes], Optional[str]]:
  """Backward-compatible wrapper returning (media_bytes, caption)."""
  media_bytes, cap, _ = await extract_instagram_media(clean_ig_url)
  return media_bytes, cap
