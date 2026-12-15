"""Execution dispatcher for structured AI-inferred actions after intent and confirmation gates."""

from datetime import timedelta
import re
import time
from typing import Dict, Optional

import discord

from angel.config import (
    can_assign_role,
    can_manage_channel,
    can_moderate_member,
    has_effective_perm,
    logger,
)
from angel.persona import normalize_arabic_text

from .common import (
    apply_default_channel_overwrite,
    check_staff_action_permission_proxy,
    facade_attr,
    safe_reply_proxy,
)
from .guards import _CONFIRM_REQUIRED, _CONFIRM_TTL, _EXEC_INTENT_GUARDS, _ActionBlocked
from .targets import (
    _freeze_action_targets,
    _frozen_channel,
    _frozen_member,
    _frozen_role,
    resolve_natural_target_member,
)

_CHANNEL_OVERWRITE_PERMS = {
    "LOCK": {"send_messages": False},
    "UNLOCK": {"send_messages": None},
    "HIDE": {"view_channel": False},
    "UNHIDE": {"view_channel": None},
}


async def _dispatch_action_body(
    bot,
    message: discord.Message,
    guild: discord.Guild,
    author,
    actor,
    action_name: str,
    params: Dict[str, str],
    frozen_targets: Optional[Dict[str, int]],
    target_member: Optional[discord.Member],
) -> str:
    """Run the validated body of a structured action; raises `_ActionBlocked` on denial."""

    if action_name in _CHANNEL_OVERWRITE_PERMS:
        target_ch = _frozen_channel(guild, frozen_targets, params, message, fallback=message.channel)
        if target_ch is None:
            raise _ActionBlocked
        ok = await apply_default_channel_overwrite(
            actor, guild, message, target_ch, **_CHANNEL_OVERWRITE_PERMS[action_name]
        )
        return "executed" if ok else "blocked"

    if action_name == "SET_MODLOG":
        target_ch = _frozen_channel(guild, frozen_targets, params, message, fallback=message.channel)
        if target_ch is None:
            raise _ActionBlocked
        await bot.db.set_modlog_channel(guild.id, target_ch.id)
        bot.modlog_cache[guild.id] = target_ch.id
    elif action_name == "GUARD_MODE":
        gmode = params.get("mode", "active").lower()
        if gmode not in ("active", "dry_run", "off"):
            gmode = "active"
        await bot.db.set_guard_mode(guild.id, gmode)
        bot.guard_modes_cache[guild.id] = gmode
    elif action_name == "KICK":
        if not (target_member and can_moderate_member(actor, target_member, guild)[0]):
            raise _ActionBlocked
        await target_member.kick(reason=f"AI Order by {author}")
        await bot.send_modlog(guild, "👢 طرد عضو", f"**العضو:** {target_member.mention}\n**بواسطة:** {author.mention}")
    elif action_name == "BAN":
        if not (target_member and can_moderate_member(actor, target_member, guild)[0]):
            raise _ActionBlocked
        await target_member.ban(reason=f"AI Order by {author}")
        await bot.send_modlog(
            guild, "🔨 حظر عضو", f"**العضو:** {target_member.mention}\n**بواسطة:** {author.mention}",
            color=discord.Color.red().value,
        )
    elif action_name == "TIMEOUT":
        if not (target_member and can_moderate_member(actor, target_member, guild)[0]):
            raise _ActionBlocked
        mins = max(1, min(40320, int(params.get("minutes", "15"))))
        await target_member.timeout(timedelta(minutes=mins), reason=f"AI Order by {author}")
        await bot.send_modlog(
            guild, "⏳ كتم عضو", f"**العضو:** {target_member.mention} (`{mins}m`)\n**بواسطة:** {author.mention}"
        )
    elif action_name == "UNTIMEOUT":
        if not (target_member and can_moderate_member(actor, target_member, guild)[0]):
            raise _ActionBlocked
        await target_member.timeout(None, reason=f"AI Order by {author}")
    elif action_name == "WARN":
        if not (target_member and can_moderate_member(actor, target_member, guild)[0]):
            raise _ActionBlocked
        rsn = params.get("reason", "توجيه إداري")
        await bot.db.add_warning(guild.id, target_member.id, author.id, rsn)
    elif action_name == "CLEAR_WARNINGS":
        if not (target_member and can_moderate_member(actor, target_member, guild)[0]):
            raise _ActionBlocked
        await bot.db.clear_warnings(guild.id, target_member.id)
    elif action_name == "UNBAN":
        uid_str = params.get("user_id") or ""
        if not uid_str:
            m_id = re.search(r"\b(\d{17,20})\b", message.content or "")
            if m_id:
                uid_str = m_id.group(1)
        if frozen_targets is not None and frozen_targets.get("user"):
            uid_str = str(frozen_targets["user"])
        if uid_str.isdigit():
            await guild.unban(discord.Object(id=int(uid_str)), reason=f"AI Order by {author}")
    elif action_name == "AUTOROLE":
        r_obj = _frozen_role(guild, frozen_targets, params, message)
        if not (r_obj and can_assign_role(actor, r_obj, guild)[0]):
            raise _ActionBlocked
        await bot.db.set_autorole(guild.id, r_obj.id)
        bot.autorole_cache[guild.id] = r_obj.id
    elif action_name == "DELETE_CHANNEL":
        target_ch = _frozen_channel(guild, frozen_targets, params, message)
        if target_ch is None:
            raise _ActionBlocked
        ok_ch, deny_ch = can_manage_channel(actor, target_ch, guild)
        if not ok_ch:
            await safe_reply_proxy(message, deny_ch)
            return "blocked"
        await target_ch.delete(reason=f"AI Order by {author}")
    elif action_name == "RENAME_CHANNEL":
        new_name = params.get("name")
        if new_name:
            target_ch = _frozen_channel(guild, frozen_targets, params, message, fallback=message.channel)
            if target_ch is None:
                raise _ActionBlocked
            ok_ch, deny_ch = can_manage_channel(actor, target_ch, guild)
            if not ok_ch:
                await safe_reply_proxy(message, deny_ch)
                return "blocked"
            await target_ch.edit(name=new_name)
    elif action_name == "CLONE_CHANNEL":
        target_ch = _frozen_channel(guild, frozen_targets, params, message, fallback=message.channel)
        if target_ch is None:
            raise _ActionBlocked
        ok_ch, deny_ch = can_manage_channel(actor, target_ch, guild)
        if not ok_ch:
            await safe_reply_proxy(message, deny_ch)
            return "blocked"
        cloned = await target_ch.clone(reason=f"Cloned by {author}")
        bot.last_target_channel[guild.id] = cloned.id
    elif action_name == "SET_TOPIC":
        topic_txt = params.get("topic") or params.get("name")
        topic_ch = _frozen_channel(guild, frozen_targets, params, message, fallback=message.channel)
        if topic_txt and topic_ch is not None and isinstance(topic_ch, discord.TextChannel):
            ok_ch, deny_ch = can_manage_channel(actor, topic_ch, guild)
            if not ok_ch:
                await safe_reply_proxy(message, deny_ch)
                return "blocked"
            await topic_ch.edit(topic=topic_txt[:1024])
    elif action_name == "CREATE_TEXT":
        name = params.get("name")
        if name:
            ch = await guild.create_text_channel(name=name)
            bot.last_target_channel[guild.id] = ch.id
    elif action_name == "CREATE_VOICE":
        name = params.get("name")
        if name:
            ch = await guild.create_voice_channel(name=name)
            bot.last_target_channel[guild.id] = ch.id
    elif action_name in ("ADD_ROLE", "REMOVE_ROLE"):
        r_obj = _frozen_role(guild, frozen_targets, params, message)
        if not (
            r_obj and target_member and can_assign_role(actor, r_obj, guild)[0]
            and can_moderate_member(actor, target_member, guild)[0]
        ):
            raise _ActionBlocked
        if action_name == "ADD_ROLE":
            await target_member.add_roles(r_obj)
        else:
            await target_member.remove_roles(r_obj)
    elif action_name == "CREATE_ROLE":
        r_name = params.get("name")
        if r_name:
            await guild.create_role(name=r_name, color=discord.Color.from_rgb(212, 175, 55))
    elif action_name == "NICKNAME":
        new_nick = params.get("name", "")[:32]
        t_mem = target_member or (author if isinstance(author, discord.Member) else None)
        if not (t_mem and new_nick and can_moderate_member(actor, t_mem, guild)[0]):
            raise _ActionBlocked
        await t_mem.edit(nick=new_nick)
    elif action_name == "SLOWMODE":
        slow_ch = _frozen_channel(guild, frozen_targets, params, message, fallback=message.channel)
        if slow_ch is None:
            raise _ActionBlocked
        ok_ch, deny_ch = can_manage_channel(actor, slow_ch, guild)
        if not ok_ch:
            await safe_reply_proxy(message, deny_ch)
            return "blocked"
        sec = max(0, min(21600, int(params.get("seconds", "5"))))
        await slow_ch.edit(slowmode_delay=sec)
    elif action_name == "PURGE":
        val = max(1, min(100, int(params.get("value", "15"))))
        purge_ch = _frozen_channel(guild, frozen_targets, params, message, fallback=message.channel)
        if purge_ch is None:
            raise _ActionBlocked
        if not has_effective_perm(purge_ch, actor, manage_messages=True):
            raise _ActionBlocked
        await purge_ch.purge(limit=val + 1)
    elif action_name == "FORGET_KEYWORD":
        kw_forget = (params.get("kw") or "").strip()
        if not kw_forget:
            raise _ActionBlocked
        await bot.db.forget_user_keyword(actor.id, kw_forget)
    else:
        logger.warning(f"AI inferred action has no handler: {action_name}")
        return "failed"
    return "executed"


async def execute_ai_inferred_action(
    bot,
    message: discord.Message,
    cmd_str: str,
    confirmed: bool = False,
    actor: Optional[discord.Member] = None,
    frozen_targets: Optional[Dict[str, int]] = None,
) -> str:
    """Run one model-proposed action under CURRENT `actor` authority and frozen confirmation targets."""
    guild = message.guild
    author = message.author
    actor = actor or author
    if not guild:
        return "none"

    parts = [p.strip() for p in cmd_str.split("|")]
    action_name = parts[0].upper()
    params: Dict[str, str] = {}
    for p in parts[1:]:
        if "=" in p:
            k, v = p.split("=", 1)
            params[k.strip().lower()] = v.strip()

    norm_msg = normalize_arabic_text((message.content or "").lower())

    if action_name == "PIN_FACT":
        required = _EXEC_INTENT_GUARDS.get("PIN_FACT", ())
        if not any(kw in norm_msg for kw in required):
            logger.warning("Blocked unverified AI action PIN_FACT (intent keyword missing).")
            return "blocked"
        fact_val = params.get("fact") or ""
        if fact_val:
            await bot.db.pin_user_fact(author.id, fact_val)
        return "executed"

    if not check_staff_action_permission_proxy(actor, guild, action_name):
        return "blocked"
    required_kws = _EXEC_INTENT_GUARDS.get(action_name)
    if not confirmed and required_kws and not any(kw in norm_msg for kw in required_kws):
        logger.warning(f"Blocked unverified AI action {action_name} (intent keyword missing in current message).")
        return "blocked"

    if action_name == "FORGET_KEYWORD":
        kw_forget = (params.get("kw") or "").strip()
        norm_kw = normalize_arabic_text(kw_forget.lower())
        if not kw_forget or not norm_kw or norm_kw not in norm_msg:
            logger.warning("Blocked unverified AI action FORGET_KEYWORD (target keyword missing from message).")
            return "blocked"

    if not confirmed and action_name in _CONFIRM_REQUIRED:
        now_c = time.monotonic()
        for _key, _val in list(bot.pending_confirm.items()):
            _ts = _val.get("ts")
            if _ts is None or now_c - _ts > _CONFIRM_TTL:
                bot.pending_confirm.pop(_key, None)
        bot.pending_confirm[(guild.id, author.id)] = {
            "cmd": cmd_str,
            "message": message,
            "channel_id": message.channel.id,
            "ts": time.monotonic(),
            "targets": await _freeze_action_targets(bot, guild, message, action_name, params),
        }
        await safe_reply_proxy(
            message,
            f"⚠️ إجراء **{action_name}** جاهز. اكتب **تأكيد** خلال 60 ثانية لتنفيذه، أو أي كلمة أخرى للإلغاء.",
        )
        return "queued"

    if frozen_targets is not None:
        target_member = await _frozen_member(guild, frozen_targets)
    else:
        resolver = facade_attr("resolve_natural_target_member", resolve_natural_target_member)
        target_member = await resolver(
            bot, message, message.content or "",
            strict_target=action_name in ("KICK", "BAN", "TIMEOUT"),
        )

    try:
        return await _dispatch_action_body(
            bot, message, guild, author, actor, action_name, params, frozen_targets, target_member
        )
    except _ActionBlocked:
        logger.warning(f"AI inferred action blocked by authorization ({action_name})")
        return "blocked"
    except Exception as exc:
        logger.warning(f"AI inferred action warning ({action_name}): {exc}")
        return "failed"
