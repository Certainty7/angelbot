"""TikTok / Instagram / X / Reddit resolvers and storage cleaner facade."""

import asyncio
import hashlib
import re
from typing import List, Optional, Tuple

from .config import FFMPEG_EXE, Image, logger, yt_dlp
from .images import _is_safe_public_http_url
from .media_pipeline import (
    MAX_JOB_BYTES,
    SOCIAL_URL_REGEX,
    _allowed_social_host,
    _collect_ig_slides_from_json_obj,
    _create_private_temp_dir,
    _decode_snapsave_eval,
    _dedupe_downloaded_slides,
    _download_one_video,
    _download_photo_slides,
    _ensure_discord_playable_mp4,
    _extract_single_ig_node_media,
    _fetch_ig_embed_and_graphql_slides,
    _fetch_snapsave_instagram_slides,
    _fit_byte_budget,
    _fit_file_budget,
    _get_active_audio_stage_files,
    _get_ffmpeg_semaphore,
    _is_valid_mp4_video_bytes,
    _mp4_transcode_argv,
    _normalize_image_bytes,
    _normalize_image_bytes_sync,
    _read_file_sync,
    _unescape_ig_url,
    _write_file_sync,
    _x_fallback_url,
    _x_status_id,
    cap_retained_photos,
    chunk_slides,
    extract_instagram_direct_mp4,
    extract_instagram_media,
    extract_instagram_media_items,
    extract_tiktok_media_items,
    extract_x_media_items,
    is_gif_payload,
    perform_full_system_and_bot_update,
    perform_storage_cleanup,
    resolve_social_redirect_and_clean,
)
from .net import get_shared_http_session, is_allowed_hostname

__all__ = [
    "FFMPEG_EXE",
    "Image",
    "MAX_JOB_BYTES",
    "SOCIAL_URL_REGEX",
    "_allowed_social_host",
    "_collect_ig_slides_from_json_obj",
    "_create_private_temp_dir",
    "_decode_snapsave_eval",
    "_dedupe_downloaded_slides",
    "_download_one_video",
    "_download_photo_slides",
    "_ensure_discord_playable_mp4",
    "_extract_single_ig_node_media",
    "_fetch_ig_embed_and_graphql_slides",
    "_fetch_snapsave_instagram_slides",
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
    "_unescape_ig_url",
    "_write_file_sync",
    "_x_fallback_url",
    "_x_status_id",
    "cap_retained_photos",
    "chunk_slides",
    "extract_instagram_direct_mp4",
    "extract_instagram_media",
    "extract_instagram_media_items",
    "extract_tiktok_media_items",
    "extract_x_media_items",
    "get_shared_http_session",
    "is_gif_payload",
    "perform_full_system_and_bot_update",
    "perform_storage_cleanup",
    "process_social_media_url",
    "process_social_media_url_multi",
    "resolve_social_redirect_and_clean",
    "yt_dlp",
]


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
  """Extract playable video(s) or photo albums from TikTok, Instagram, X, or Reddit."""
  if not _allowed_social_host(url):
    return [], None, None
  resolved_url = await resolve_social_redirect_and_clean(url)
  if not _allowed_social_host(resolved_url) or not await asyncio.to_thread(
      _is_safe_public_http_url, resolved_url
  ):
    return [], None, None

  if is_allowed_hostname(resolved_url, ("tiktok.com", "tnktok.com", "tfxktok.com", "vxtiktok.com")):
    return await extract_tiktok_media_items(resolved_url, max_bytes=max_bytes)

  if is_allowed_hostname(resolved_url, ("instagram.com", "instagr.am", "ddinstagram.com")):
    norm_ig = re.sub(r"/reels/", "/reel/", resolved_url, flags=re.IGNORECASE)
    return await extract_instagram_media_items(norm_ig, max_bytes=max_bytes)

  if is_allowed_hostname(resolved_url, ("x.com", "twitter.com", "fxtwitter.com", "vxtwitter.com", "fixupx.com")):
    return await extract_x_media_items(resolved_url, max_bytes=max_bytes)

  if is_allowed_hostname(resolved_url, ("reddit.com", "redd.it")):
    fixed = re.sub(r"https?://(?:[a-z0-9]+\.)?reddit\.com", "https://rxddit.com", resolved_url, flags=re.IGNORECASE)
    return [], fixed, None

  return [], None, None


async def process_social_media_url(url: str) -> Tuple[Optional[bytes], Optional[str], Optional[str], str]:
  """Backward-compatible single-file wrapper around process_social_media_url_multi."""
  files, fixed_url, caption = await process_social_media_url_multi(url)
  if files:
    return files[0][0], None, caption, files[0][1]
  return None, fixed_url, caption, "video.mp4"
