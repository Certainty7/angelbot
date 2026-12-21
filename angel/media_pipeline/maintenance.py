"""Host storage cleanup, cache trimming, and owner maintenance status report."""

import asyncio
import os
import shutil
import sys
import tempfile
import threading
import time
from typing import Any, Dict

from ..cache import cooldown_map
from ..config import BASE_DIR, _safe_gc_collect, get_bot

# Paths touched by an in-flight download/transcode are protected from periodic cleanup.
_ACTIVE_TEMP_LOCK = threading.Lock()
_ACTIVE_TEMP_PATHS: set = set()


def _canonical_temp_path(path: str) -> str:
  return os.path.realpath(os.path.abspath(path))


def register_active_temp_path(path: str) -> None:
  if not path:
    return
  with _ACTIVE_TEMP_LOCK:
    _ACTIVE_TEMP_PATHS.add(_canonical_temp_path(path))


def unregister_active_temp_path(path: str) -> None:
  if not path:
    return
  with _ACTIVE_TEMP_LOCK:
    _ACTIVE_TEMP_PATHS.discard(_canonical_temp_path(path))


register_active_path = register_active_temp_path
unregister_active_path = unregister_active_temp_path


def _active_snapshot() -> tuple:
  with _ACTIVE_TEMP_LOCK:
    return tuple(_ACTIVE_TEMP_PATHS)


def _is_active_path(path: str) -> bool:
  candidate = _canonical_temp_path(path)
  for active in _active_snapshot():
    if candidate == active or candidate.startswith(active + os.sep):
      return True
  return False


def _dir_contains_active_path(path: str) -> bool:
  candidate = _canonical_temp_path(path)
  for active in _active_snapshot():
    if active == candidate or active.startswith(candidate + os.sep):
      return True
  return False


async def perform_full_system_and_bot_update() -> Dict[str, Any]:
  """Read-only owner update report paired with ordinary storage cleanup."""
  clean_stats = await perform_storage_cleanup(deep=True)
  instructions = (
      "تحديث النظام يتم من السيرفر وليس من البوت (بدون sudo):\n"
      "1) ssh <user>@<host>\n"
      "2) sudo unattended-upgrade -d  (أو: sudo apt update && sudo apt full-upgrade -y)\n"
      "3) python -m pip install -r requirements.txt --upgrade\n"
      "4) sudo systemctl restart angelbot"
  )
  return {
      "logs_tail": instructions,
      "clean_stats": clean_stats,
      "reboot_required": os.path.isfile("/var/run/reboot-required"),
  }


async def perform_storage_cleanup(deep: bool = True) -> Dict[str, Any]:
  """Clean staged media/audio temp trees, prune SQLite, and trim C heap."""
  freed_bytes = 0
  deleted_files = 0

  def _clean_dir_tree(dir_path: str, min_age_sec: float = 0.0):
    nonlocal freed_bytes, deleted_files
    if not os.path.isdir(dir_path):
      return
    if _is_active_path(dir_path):
      return
    now_ts = time.time()
    for root, dirs, files in os.walk(dir_path, topdown=False):
      for fn in files:
        fp = os.path.abspath(os.path.join(root, fn))
        try:
          if _is_active_path(fp):
            continue
          st = os.stat(fp)
          if min_age_sec > 0 and (now_ts - st.st_mtime) < min_age_sec:
            continue
          sz = st.st_size
          os.remove(fp)
          freed_bytes += sz
          deleted_files += 1
        except Exception:
          pass
      for dn in dirs:
        dp = os.path.join(root, dn)
        try:
          if _dir_contains_active_path(dp):
            continue
          if not os.listdir(dp):
            os.rmdir(dp)
        except Exception:
          pass

  loop = asyncio.get_running_loop()
  tmp_root = tempfile.gettempdir()

  def _sync_disk_sweep():
    for entry in os.listdir(tmp_root):
      if entry.startswith(("angelbot_social_", "angelbot_transcode_")):
        _clean_dir_tree(os.path.join(tmp_root, entry), min_age_sec=3600.0)
    _clean_dir_tree(os.path.join(tmp_root, "angelbot_social"), min_age_sec=3600.0)
    _clean_dir_tree(
        os.path.join(tmp_root, "angelbot_ytdlp_cache"),
        min_age_sec=60.0 if deep else 3600.0,
    )
    if deep:
      _clean_dir_tree(os.path.join(BASE_DIR, "__pycache__"), min_age_sec=0.0)
      # Only AngelBot's own yt-dlp cache is ours to prune; never touch shared caches
      # such as ~/.cache/pip or ~/.cache/thumbnails.
      _clean_dir_tree(
          os.path.join(os.path.expanduser("~/.cache"), "yt-dlp"),
          min_age_sec=3600.0,
      )

  await loop.run_in_executor(None, _sync_disk_sweep)

  pruned_rows = 0
  db_size_bytes = 0
  b = get_bot()
  if b and getattr(b, "db", None):
    try:
      db_before = 0
      for sfx in ("", "-wal", "-shm"):
        p = b.db.db_path + sfx
        if os.path.isfile(p):
          db_before += os.path.getsize(p)
      pruned_rows, db_size_bytes = await b.db.cleanup_and_vacuum(deep=deep)
      if db_before > db_size_bytes:
        freed_bytes += (db_before - db_size_bytes)
    except Exception:
      pass

  if b:
    now_m = time.monotonic()
    fresh = cooldown_map()
    for k, v in b.social_url_cooldowns.items():
      if now_m - v < 60.0:
        fresh[k] = v
    b.social_url_cooldowns = fresh
    b.spam_tracker.clear()

  await loop.run_in_executor(None, _safe_gc_collect)
  if sys.platform.startswith("linux"):
    def _trim_heap():
      try:
        import ctypes
        ctypes.CDLL("libc.so.6").malloc_trim(0)
      except Exception:
        pass
    await loop.run_in_executor(None, _trim_heap)

  disk_free_gb = 0.0
  disk_total_gb = 0.0
  try:
    du = shutil.disk_usage(BASE_DIR)
    disk_free_gb = round(du.free / (1024 ** 3), 2)
    disk_total_gb = round(du.total / (1024 ** 3), 2)
  except Exception:
    pass

  ram_mb = 0.0
  if os.path.isfile("/proc/self/status"):
    try:
      with open("/proc/self/status", "r", encoding="utf-8") as sf:
        for ln in sf:
          if ln.startswith("VmRSS:"):
            parts = ln.split()
            if len(parts) >= 2 and parts[1].isdigit():
              ram_mb = round(int(parts[1]) / 1024.0, 1)
            break
    except Exception:
      pass

  return {
      "freed_bytes": freed_bytes,
      "freed_mb": round(freed_bytes / (1024 * 1024), 2),
      "deleted_files": deleted_files,
      "pruned_rows": pruned_rows,
      "db_size_kb": round(db_size_bytes / 1024.0, 1),
      "disk_free_gb": disk_free_gb,
      "disk_total_gb": disk_total_gb,
      "ram_mb": ram_mb,
  }
