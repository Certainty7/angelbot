"""Bounded message purge engine shared by slash and natural-language moderation.

Scans past the requested count to find the author's messages, bulk-deletes recent ones in
100-message chunks, falls back to individual deletes for old (>14 days) and rejected chunks,
and honours Discord's 429 retry_after instead of blind retries.
"""
import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, List, Optional

import discord

from angel.config import logger

MAX_LIMIT = 500
BULK_CHUNK = 100
BULK_PACE_SECONDS = 0.8
INDIVIDUAL_PACE_SECONDS = 0.45
MAX_RETRIES = 3
CUTOFF_AGE = timedelta(days=13, hours=23)


@dataclass
class PurgeReport:
  requested: int
  scanned: int = 0
  matched: int = 0
  deleted: int = 0
  pinned_skipped: int = 0
  old_deleted: int = 0
  failed: int = 0
  reached_scan_cap: bool = False
  cutoff_14d: Optional[datetime] = None

  @property
  def skipped_pinned(self) -> int:
    return self.pinned_skipped

  @property
  def skipped_old(self) -> int:
    return 0

  def summary(self) -> str:
    parts = [f"تم مسح **{self.deleted}** رسالة"]
    if self.matched == 0:
      parts = ["لم أجد رسائل مطابقة للمسح"]
    notes = []
    if self.pinned_skipped:
      notes.append(f"تخطيت **{self.pinned_skipped}** رسالة مثبتة")
    if self.old_deleted:
      notes.append(f"حذفت **{self.old_deleted}** رسالة قديمة أكثر من 14 يوماً بشكل فردي")
    if self.failed:
      notes.append(f"تعذر حذف **{self.failed}** رسالة")
    if self.reached_scan_cap:
      notes.append("توقفت عند حد الفحص الآمن")
    text = parts[0]
    if notes:
      text += " (" + "، ".join(notes) + ")"
    return text + "."

  def total_gone(self) -> int:
    return self.deleted


def _retry_after(exc: discord.HTTPException) -> Optional[float]:
  value = getattr(exc, "retry_after", None)
  if value is None:
    headers = getattr(exc, "response", None)
    headers = getattr(headers, "headers", None)
    if headers is not None:
      try:
        value = float(headers.get("Retry-After", ""))
      except (TypeError, ValueError):
        value = None
  if value is None:
    return None
  return max(0.0, float(value))


def _is_rate_limit(exc: discord.HTTPException) -> bool:
  return getattr(exc, "status", None) == 429 or getattr(exc, "code", None) == 429


async def _with_retry(action, *, on_rate_limit=None) -> bool:
  """Run one delete call; retry up to MAX_RETRIES on 429, return success."""
  for attempt in range(MAX_RETRIES + 1):
    try:
      await action()
      return True
    except discord.NotFound:
      return True  # already gone counts as removed
    except discord.Forbidden:
      return False
    except discord.HTTPException as exc:
      if _is_rate_limit(exc) and attempt < MAX_RETRIES:
        delay = _retry_after(exc)
        await asyncio.sleep(delay if delay is not None else 1.0)
        if on_rate_limit:
          on_rate_limit()
        continue
      logger.warning("purge delete failed: %s: %s", type(exc).__name__, exc)
      return False
    except Exception as exc:  # noqa: BLE001 - one message failure must not abort the purge
      logger.warning("purge delete error: %s: %s", type(exc).__name__, exc)
      return False
  return False


async def execute_purge(
    channel: Any,
    *,
    limit: int,
    author_id: Optional[int] = None,
    include_pinned: bool = False,
    before: Optional[datetime] = None,
) -> PurgeReport:
  """Delete up to `limit` matching messages from `channel`."""
  limit = max(1, min(MAX_LIMIT, int(limit)))
  cutoff = datetime.now(timezone.utc) - CUTOFF_AGE
  report = PurgeReport(requested=limit, cutoff_14d=cutoff)
  scan_cap = max(limit * 5, 2500)
  scanned = 0
  matched: List[Any] = []

  async for msg in channel.history(limit=None, before=before):
    if scanned >= scan_cap:
      report.reached_scan_cap = True
      break
    scanned += 1
    if author_id is not None and getattr(msg.author, "id", None) != author_id:
      continue
    if getattr(msg, "pinned", False) and not include_pinned:
      report.pinned_skipped += 1
      continue
    matched.append(msg)
    report.matched += 1
    if report.matched >= limit:
      break
  else:
    if scanned >= scan_cap and report.matched < limit:
      # A full page that ran out naturally is not a cap hit; only flag when a next page exists.
      pass

  report.scanned = scanned
  if not matched:
    return report

  fresh: List[Any] = []
  old: List[Any] = []
  for msg in matched:
    created = getattr(msg, "created_at", None)
    if created is not None and created.tzinfo is None:
      created = created.replace(tzinfo=timezone.utc)
    if created is not None and created < cutoff:
      old.append(msg)
    else:
      fresh.append(msg)

  # Bulk-delete recent messages in chunks of at most 100.
  chunks = [fresh[i:i + BULK_CHUNK] for i in range(0, len(fresh), BULK_CHUNK)]
  for idx, chunk in enumerate(chunks):
    if idx and BULK_PACE_SECONDS:
      await asyncio.sleep(BULK_PACE_SECONDS)
    if len(chunk) == 1:
      msg = chunk[0]
      ok = await _with_retry(lambda m=msg: m.delete())
      if ok:
        report.deleted += 1
      else:
        report.failed += 1
      continue
    bulk_ok = False
    for attempt in range(MAX_RETRIES + 1):
      try:
        await channel.delete_messages(chunk)
        bulk_ok = True
        break
      except discord.NotFound:
        bulk_ok = True  # already gone counts as removed
        break
      except discord.HTTPException as exc:
        if _is_rate_limit(exc) and attempt < MAX_RETRIES:
          delay = _retry_after(exc)
          await asyncio.sleep(delay if delay is not None else 1.0)
          continue
        logger.warning("purge bulk failed, falling back: %s: %s", type(exc).__name__, exc)
        break
      except Exception as exc:  # noqa: BLE001 - fallback handles per-message failures
        logger.warning("purge bulk failed, falling back: %s: %s", type(exc).__name__, exc)
        break
    if bulk_ok:
      report.deleted += len(chunk)
    else:
      for idx, msg in enumerate(chunk):
        if idx and INDIVIDUAL_PACE_SECONDS:
          await asyncio.sleep(INDIVIDUAL_PACE_SECONDS)
        ok = await _with_retry(lambda m=msg: m.delete())
        if ok:
          report.deleted += 1
        else:
          report.failed += 1

  # Old messages (>14 days) cannot be bulk deleted; go one by one with pacing.
  for idx, msg in enumerate(old):
    if idx and INDIVIDUAL_PACE_SECONDS:
      await asyncio.sleep(INDIVIDUAL_PACE_SECONDS)
    ok = await _with_retry(lambda m=msg: m.delete())
    if ok:
      report.deleted += 1
      report.old_deleted += 1
    else:
      report.failed += 1
  return report
