"""Gemini quota, latency and rate-limit tracker."""

import asyncio
import inspect
import math
import time
import discord
from typing import Dict, Optional, Tuple
from datetime import datetime, timezone
from collections import defaultdict, deque
from .cache import BoundedDict
from .config import GLOBAL_MAX_RPM, MORTAL_COOLDOWN_SECONDS, MORTAL_DAILY_LIMIT, is_mistress, logger

# 2. Smart Quota & Diagnostics Tracker
class QuotaGuard:

  def __init__(self):
    self.user_last_call: Dict[int, float] = BoundedDict(5000)
    self.user_daily_counts: Dict[int, int] = defaultdict(int)
    self.current_day: str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    self.recent_api_timestamps: deque = deque(maxlen=max(100, GLOBAL_MAX_RPM * 2))
    self.total_api_calls: int = 0
    self.model_usage_stats: Dict[str, int] = defaultdict(int)
    self.model_latency_ms: Dict[str, float] = {}
    self.last_scheduler_error: Optional[str] = None
    self.last_api_error: Optional[str] = None
    self._rpm_lock = asyncio.Lock()

  def _roll_day_if_needed(self):
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if today != self.current_day:
      self.current_day = today
      self.user_daily_counts.clear()
      self.user_last_call.clear()

  def check_user_allowed(
      self, user: discord.abc.User, dry_run: bool = False
  ) -> Tuple[bool, Optional[str]]:
    self._roll_day_if_needed()
    if is_mistress(user):
      return True, None

    now = time.monotonic()
    last = self.user_last_call.get(user.id)
    elapsed = now - last if last is not None else None

    if elapsed is not None and elapsed < MORTAL_COOLDOWN_SECONDS:
      wait_s = math.ceil(MORTAL_COOLDOWN_SECONDS - elapsed)
      return False, f"انتظر **{wait_s} ثانية** قبل أن ترسل رسالة أخرى."

    used_today = self.user_daily_counts.get(user.id, 0)
    if used_today >= MORTAL_DAILY_LIMIT:
      return False, "انتهت حصتك اليومية من الرسائل."

    if not dry_run:
      self.user_last_call[user.id] = now
      self.user_daily_counts[user.id] += 1
    return True, None

  async def pace_global_rpm(self, high_priority: bool):
    async with self._rpm_lock:
      while True:
        now = time.monotonic()
        while self.recent_api_timestamps and now - self.recent_api_timestamps[0] > 60.0:
          self.recent_api_timestamps.popleft()

        if len(self.recent_api_timestamps) < GLOBAL_MAX_RPM:
          break
        if high_priority and len(self.recent_api_timestamps) < GLOBAL_MAX_RPM + 4:
          break
        wait_time = max(0.25, 60.0 - (now - self.recent_api_timestamps[0]) + 0.1)
        await asyncio.sleep(min(wait_time, 4.0))

      stamp = time.monotonic()
      self.recent_api_timestamps.append(stamp)
      self.total_api_calls += 1
      return stamp

  def release_api_timestamp(self, stamp: float) -> None:
    """Remove this request's own tick, never another request's oldest tick."""
    try:
      self.recent_api_timestamps.remove(stamp)
    except ValueError:
      pass


async def admit_ai_request(
    bot,
    user,
    *,
    guild=None,
    dry_run: bool = False,
    check_user: bool = True,
    consume_guild: bool = True,
    exempt_from_guild_quota: Optional[bool] = None,
) -> Tuple[bool, Optional[str], bool]:
    """Admit one AI call through the member quota and the guild daily AI quota.

    Returns ``(allowed, refusal_message, guild_quota_charged)``. The caller must pass
    ``guild_quota_charged`` back to :func:`refund_guild_quota` and refund the member call with
    :func:`refund_member_quota` when the provider or delivery fails, and only then.
    Owners/mistresses are exempt from the guild cap.
    """
    quota = getattr(bot, "quota", None)
    exempt = is_mistress(user) if exempt_from_guild_quota is None else bool(exempt_from_guild_quota)
    q_counts = getattr(quota, "user_daily_counts", None)
    q_last = getattr(quota, "user_last_call", None)
    prev_count = q_counts.get(user.id, 0) if isinstance(q_counts, dict) and user is not None else 0
    prev_last = q_last.get(user.id) if isinstance(q_last, dict) and user is not None else None

    def _restore_member_call():
      if dry_run or user is None:
        return
      if isinstance(q_counts, dict):
        if prev_count:
          q_counts[user.id] = prev_count
        else:
          q_counts.pop(user.id, None)
      if isinstance(q_last, dict):
        if prev_last is None:
          q_last.pop(user.id, None)
        else:
          q_last[user.id] = prev_last

    if check_user and user is not None:
        kwargs = {}
        if dry_run:
          kwargs["dry_run"] = True
        allowed, deny_reason = quota.check_user_allowed(user, **kwargs)
        if not allowed:
          return False, deny_reason, False

    if not consume_guild or guild is None or exempt:
        return True, None, False

    db = getattr(bot, "db", None)
    consume = getattr(db, "consume_guild_ai_quota", None)
    if not callable(consume):
        return True, None, False
    try:
        result = consume(guild.id)
        if not inspect.isawaitable(result):
            return True, None, False
        allowed_g, used_g = await result
    except Exception:
        _restore_member_call()
        return False, "تعذّر التحقق من حصة السيرفر الآن.", False
    if not allowed_g:
        _restore_member_call()
        refusal = (
            f"وصل السيرفر إلى حد استهلاك الذكاء الاصطناعي اليومي (`{used_g}`)."
            if used_g else "تعذّر التحقق من حصة السيرفر الآن."
        )
        return False, refusal, False
    return True, None, True


async def refund_member_quota(quota, user, *, log=None) -> None:
    """Give back one member daily call after a failed AI request or delivery."""
    try:
      uid = user if isinstance(user, int) else getattr(user, "id", None)
      if uid is None:
        return
      if not isinstance(user, int) and is_mistress(user):
        return
      counts = getattr(quota, "user_daily_counts", None)
      last_calls = getattr(quota, "user_last_call", None)
      if isinstance(counts, dict):
        current = counts.get(uid, 0)
        if current > 1:
          counts[uid] = current - 1
        else:
          counts.pop(uid, None)
      if isinstance(last_calls, dict):
        last_calls.pop(uid, None)
    except Exception as exc:
      (log or logger).warning("member quota refund failed: %s: %s", type(exc).__name__, exc)


async def refund_guild_quota(db, guild_id: int, *, log=None) -> None:
    """Give back a guild AI slot after a failed call, never masking the original error."""
    refund = getattr(db, "refund_guild_ai_quota", None)
    if not callable(refund):
        return
    try:
        result = refund(guild_id)
        if inspect.isawaitable(result):
            await result
    except Exception as exc:
        (log or logger).warning("guild quota refund failed: %s: %s", type(exc).__name__, exc)
