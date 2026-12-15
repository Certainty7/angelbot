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
from .config import GLOBAL_MAX_RPM, HAREM_COOLDOWN_SECONDS, HAREM_DAILY_LIMIT, MORTAL_COOLDOWN_SECONDS, MORTAL_DAILY_LIMIT, is_mistress, logger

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
      self, user: discord.abc.User, is_harem: bool = False, dry_run: bool = False
  ) -> Tuple[bool, Optional[str]]:
    self._roll_day_if_needed()
    if is_mistress(user):
      return True, None

    now = time.monotonic()
    last = self.user_last_call.get(user.id)
    elapsed = now - last if last is not None else None

    cooldown = HAREM_COOLDOWN_SECONDS if is_harem else MORTAL_COOLDOWN_SECONDS
    daily_cap = HAREM_DAILY_LIMIT if is_harem else MORTAL_DAILY_LIMIT

    if elapsed is not None and elapsed < cooldown:
      wait_s = math.ceil(cooldown - elapsed)
      if is_harem:
        return False, f"💖 تمهلي **{wait_s} ثانية** فقط يا جميلة."
      return False, f"⚡ انتظر **{wait_s} ثانية** قبل إرسال رسالة أخرى."

    used_today = self.user_daily_counts.get(user.id, 0)
    if used_today >= daily_cap:
      return False, "⚡ انتهت حصتك اليومية من الرسائل."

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
    is_harem: bool = False,
    dry_run: bool = False,
    check_user: bool = True,
    consume_guild: bool = True,
    exempt_from_guild_quota: Optional[bool] = None,
) -> Tuple[bool, Optional[str], bool]:
    """Admit one AI call through the member quota and the guild daily AI quota.

    Returns ``(allowed, refusal_message, guild_quota_charged)``. The caller must pass
    ``guild_quota_charged`` back to :func:`refund_guild_quota` when the provider or delivery
    fails, and only then. Owners/mistresses are exempt from the guild cap.
    """
    if check_user and user is not None:
        kwargs = {"is_harem": is_harem}
        if dry_run:
            kwargs["dry_run"] = True
        allowed, deny_reason = bot.quota.check_user_allowed(user, **kwargs)
        if not allowed:
            return False, deny_reason, False

    exempt = is_mistress(user) if exempt_from_guild_quota is None else bool(exempt_from_guild_quota)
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
        return False, "⚠️ تعذّر التحقق من حصة السيرفر الآن.", False
    if not allowed_g:
        refusal = (
            f"⚠️ وصل السيرفر لحد استهلاك الذكاء الاصطناعي اليومي (`{used_g}`)."
            if used_g else "⚠️ تعذّر التحقق من حصة السيرفر الآن."
        )
        return False, refusal, False
    return True, None, True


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
