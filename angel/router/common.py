"""Shared constants and facade lookup proxies for the natural-language router package."""

import re
import sys
from typing import Any

from angel.config import (
    SOVEREIGN_TOOLS_ENABLED,
    can_manage_channel,
    check_staff_action_permission,
    get_or_fetch_member,
    safe_reply,
)
from angel.persona import normalize_arabic_text

_UNSET = object()

SOVEREIGN_DISABLED_MSG = "🔒 هذه الأداة معطّلة افتراضياً. فعّليها بـ `ENABLE_SOVEREIGN_TOOLS=1` في `.env`."


def facade_attr(name: str, default: Any) -> Any:
    """Resolve attributes through `angel.nl_router` when loaded so test patches apply."""
    facade = sys.modules.get("angel.nl_router")
    if facade is not None and hasattr(facade, name):
        return getattr(facade, name)
    return default


async def safe_reply_proxy(message, *args, **kwargs):
    """Call the active `safe_reply` implementation (honouring `angel.nl_router` patches)."""
    fn = facade_attr("safe_reply", safe_reply)
    return await fn(message, *args, **kwargs)


async def get_or_fetch_member_proxy(guild, user_id: int):
    """Resolve a guild member via `angel.nl_router.get_or_fetch_member` when patched."""
    fn = facade_attr("get_or_fetch_member", get_or_fetch_member)
    return await fn(guild, user_id)


def check_staff_action_permission_proxy(actor, guild, action_name: str) -> bool:
    """Verify staff action permission via `angel.nl_router` when patched."""
    fn = facade_attr("check_staff_action_permission", check_staff_action_permission)
    return fn(actor, guild, action_name)


def sovereign_tools_enabled() -> bool:
    """Return whether sovereign owner tools are enabled on the active facade/config."""
    return bool(facade_attr("SOVEREIGN_TOOLS_ENABLED", SOVEREIGN_TOOLS_ENABLED))


async def apply_default_channel_overwrite(
    author,
    guild,
    message,
    target_ch,
    *,
    send_messages: Any = _UNSET,
    view_channel: Any = _UNSET,
) -> bool:
    """Verify channel management permission and update `@everyone` overwrites."""
    ok_ch, deny_ch = can_manage_channel(author, target_ch, guild)
    if not ok_ch:
        await safe_reply_proxy(message, deny_ch)
        return False
    overwrite = target_ch.overwrites_for(guild.default_role)
    if send_messages is not _UNSET:
        overwrite.send_messages = send_messages
    if view_channel is not _UNSET:
        overwrite.view_channel = view_channel
    await target_ch.set_permissions(guild.default_role, overwrite=overwrite)
    return True


def parse_arabic_duration_minutes(text: str, default_mins: int = 10) -> int:
    """Parse numeric and spoken Arabic time durations into minutes (supports fractions & spoken numbers)."""
    lower = normalize_arabic_text(text.lower())
    text_no_mentions = re.sub(r"<@!?\d+>", "", lower)
    text_no_mentions = re.sub(r"<#\d+>", "", text_no_mentions)
    text_no_mentions = re.sub(r"\b\d{17,20}\b", "", text_no_mentions)

    if "اسبوعين" in lower or "أسبوعين" in lower:
        return 20160
    if "اسبوع" in lower or "أسبوع" in lower or "week" in lower:
        return 10080
    if "يومين" in lower:
        return 2880
    if "نص يوم" in lower or "نصف يوم" in lower:
        return 720
    if "ساعة ونص" in lower or "ساعه ونص" in lower:
        return 90
    if "ساعتين" in lower:
        return 120
    if "نص ساعة" in lower or "نص ساعه" in lower or "نصف ساعة" in lower:
        return 30
    if "ربع ساعة" in lower or "ربع ساعه" in lower:
        return 15
    if "ثلث ساعة" in lower or "ثلث ساعه" in lower:
        return 20
    if "دقيقتين" in lower:
        return 2
    if "خمس دقايق" in lower or "خمس دقائق" in lower:
        return 5
    if "عشر دقايق" in lower or "عشر دقائق" in lower:
        return 10

    nums = [int(n) for n in re.findall(r"\b(\d+)\b", text_no_mentions)]
    val = nums[0] if nums else None

    if any(w in lower for w in ("يوم", "ايام", "أيام", "day")):
        return max(1, min(40320, (val * 1440) if val else 1440))
    if any(w in lower for w in ("ساعة", "ساعه", "ساعات", "hour", "hr")):
        return max(1, min(40320, (val * 60) if val else 60))
    if any(w in lower for w in ("ثانية", "ثانيه", "ثواني", "sec")):
        return 1
    if val is not None:
        return max(1, min(40320, val))
    return default_mins
