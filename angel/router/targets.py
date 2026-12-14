"""Immutable target resolution and confirmation-freeze helpers for router actions."""

import re
from typing import Dict, Optional

import discord

from angel.persona import normalize_arabic_text

from .common import facade_attr, get_or_fetch_member_proxy

# A pending action must carry the identity it was queued for. These sets decide
# which target each action class freezes; an action with no target records that explicitly.
_MEMBER_TARGETED = {
    "KICK", "BAN", "TIMEOUT", "UNTIMEOUT", "WARN", "CLEAR_WARNINGS", "NICKNAME",
    "ADD_ROLE", "REMOVE_ROLE", "MOVE_TO_ME", "DISCONNECT_VOICE", "VOICE_MUTE",
    "VOICE_UNMUTE", "VOICE_DEAFEN", "VOICE_UNDEAFEN",
}
_ROLE_TARGETED = {"ADD_ROLE", "REMOVE_ROLE", "AUTOROLE"}
_CHANNEL_TARGETED = {
    "RENAME_CHANNEL", "DELETE_CHANNEL", "CLONE_CHANNEL", "SET_TOPIC", "SET_MODLOG",
    "LOCK", "UNLOCK", "HIDE", "UNHIDE", "SLOWMODE", "PURGE",
}


async def resolve_natural_target_member(
    bot, message: discord.Message, clean_text: str = "", strict_target: bool = False
) -> Optional[discord.Member]:
    """Resolve target member from mentions, reply reference, numeric ID, or fuzzy match."""
    guild = message.guild
    if not guild:
        return None

    # 1. Explicit @mentions
    targets = [u for u in message.mentions if u.id != (bot.user.id if bot.user else 0)]
    if targets:
        first = targets[0]
        bot.last_social_target[message.channel.id] = first.id
        if isinstance(first, discord.Member):
            return first
        return await get_or_fetch_member_proxy(guild, first.id)

    # 2. Referenced / Replied-to message author
    if message.reference and message.reference.message_id:
        ref_msg = message.reference.resolved
        if not isinstance(ref_msg, discord.Message):
            try:
                ref_msg = await message.channel.fetch_message(message.reference.message_id)
            except Exception:
                ref_msg = None
        if isinstance(ref_msg, discord.Message) and ref_msg.author and not ref_msg.author.bot:
            if isinstance(ref_msg.author, discord.Member):
                return ref_msg.author
            return await get_or_fetch_member_proxy(guild, ref_msg.author.id)

    # 3. Explicit numeric User ID (17-20 digits)
    id_match = re.search(r"\b(\d{17,20})\b", clean_text or message.content)
    if id_match:
        uid = int(id_match.group(1))
        if not bot.user or uid != bot.user.id:
            return await get_or_fetch_member_proxy(guild, uid)

    if strict_target:
        return None

    # 4. Fuzzy match against active voice channel members & cached guild members
    if clean_text:
        candidate_pool: Dict[int, discord.Member] = {}
        for m in guild.members:
            if not m.bot:
                candidate_pool[m.id] = m
        for vc in guild.voice_channels:
            for m in vc.members:
                if not m.bot:
                    candidate_pool[m.id] = m
        norm_txt = normalize_arabic_text(clean_text.lower())
        for m in candidate_pool.values():
            dname = normalize_arabic_text(m.display_name.lower())
            uname = m.name.lower()
            if len(dname) >= 3 and dname in norm_txt:
                bot.last_social_target[message.channel.id] = m.id
                return m
            if len(uname) >= 3 and uname in norm_txt:
                bot.last_social_target[message.channel.id] = m.id
                return m

        # 5. Pronoun / Contextual Target Fallback
        if any(p in norm_txt for p in ("اعطيها", "عطيها", "اعطيه", "عطيه", "بوسيها", "احضنيها", "ضميها", "اللي معنا", "معانا", "لها ")):
            last_tid = bot.last_social_target.get(message.channel.id)
            if last_tid and last_tid != message.author.id:
                resolved_last = await get_or_fetch_member_proxy(guild, last_tid)
                if resolved_last:
                    return resolved_last

    return None


def resolve_natural_role(guild: discord.Guild, message: discord.Message, query_hint: str = "") -> Optional[discord.Role]:
    """Resolve a role from @role mentions or fuzzy role name search in guild.roles."""
    if message.role_mentions:
        return message.role_mentions[0]
    hint = normalize_arabic_text(query_hint.strip().lower()).strip("\"'«»")
    if not hint:
        return None
    assignable = [r for r in guild.roles if r != guild.default_role and not r.managed]
    for r in assignable:
        if normalize_arabic_text(r.name.lower()) == hint:
            return r
    best = None
    for r in assignable:
        r_norm = normalize_arabic_text(r.name.lower())
        if hint in r_norm or (len(r_norm) >= 3 and r_norm in hint):
            if best is None or len(r_norm) > len(best[0]):
                best = (r_norm, r)
    if best:
        return best[1]
    return None


def resolve_natural_text_channel(
    guild: discord.Guild, message: discord.Message, query_hint: str = ""
) -> Optional[discord.TextChannel]:
    """Resolve a TextChannel from #channel mentions or channel name search."""
    for ch in message.channel_mentions:
        if isinstance(ch, discord.TextChannel):
            return ch
    hint = normalize_arabic_text(query_hint.strip().lower()).lstrip("#").strip()
    if hint:
        best = None
        for ch in guild.text_channels:
            c_norm = normalize_arabic_text(ch.name.lower())
            if c_norm == hint:
                return ch
            # Longest candidate wins instead of first guild order.
            if len(c_norm) >= 3 and c_norm in hint and (best is None or len(c_norm) > len(best[0])):
                best = (c_norm, ch)
        if best:
            return best[1]
    return None


async def _freeze_action_targets(bot, guild, message, action_name: str, params: Dict[str, str]) -> Dict[str, int]:
    """Resolve every target once, at queue time, and keep only its immutable id.

    Confirmation re-resolves *by id*; it never re-reads `last_target_channel`, mentions or any
    other mutable state, so the human approves exactly the object that was described.
    """
    frozen: Dict[str, int] = {}
    if action_name in _MEMBER_TARGETED:
        resolver = facade_attr("resolve_natural_target_member", resolve_natural_target_member)
        member = await resolver(
            bot, message, message.content or "", strict_target=action_name in ("KICK", "BAN", "TIMEOUT")
        )
        if member is not None:
            frozen["member"] = member.id
    if action_name in _ROLE_TARGETED:
        role_resolver = facade_attr("resolve_natural_role", resolve_natural_role)
        role = role_resolver(guild, message, params.get("role", ""))
        if role is not None:
            frozen["role"] = role.id
    if action_name in _CHANNEL_TARGETED:
        ch_resolver = facade_attr("resolve_natural_text_channel", resolve_natural_text_channel)
        channel = ch_resolver(guild, message, params.get("name", ""))
        if channel is None and action_name in ("RENAME_CHANNEL", "DELETE_CHANNEL"):
            cached = bot.last_target_channel.get(guild.id)
            channel = guild.get_channel(cached) if cached else None
        if channel is None and action_name in ("CLONE_CHANNEL", "SET_MODLOG", "SET_TOPIC", "LOCK", "UNLOCK", "HIDE", "UNHIDE", "SLOWMODE", "PURGE"):
            channel = message.channel
        if channel is not None:
            frozen["channel"] = channel.id
    if action_name == "UNBAN":
        uid = params.get("user_id") or ""
        if not uid.isdigit():
            match = re.search(r"\b(\d{17,20})\b", message.content or "")
            uid = match.group(1) if match else ""
        if uid.isdigit():
            frozen["user"] = int(uid)
    return frozen


def _frozen_channel(guild, frozen, params, message, *, fallback=None):
    """Resolve the frozen channel id; None when it disappeared (the caller refuses)."""
    if frozen is not None:
        cid = frozen.get("channel")
        return guild.get_channel(cid) if cid else None
    ch_resolver = facade_attr("resolve_natural_text_channel", resolve_natural_text_channel)
    return ch_resolver(guild, message, params.get("name", "")) or fallback


def _frozen_role(guild, frozen, params, message):
    if frozen is not None:
        rid = frozen.get("role")
        return guild.get_role(rid) if rid else None
    role_resolver = facade_attr("resolve_natural_role", resolve_natural_role)
    return role_resolver(guild, message, params.get("role", ""))


async def _frozen_member(guild, frozen):
    mid = frozen.get("member") if frozen else None
    if not mid:
        return None
    member = guild.get_member(mid)
    if member is not None:
        return member
    try:
        return await guild.fetch_member(mid)
    except discord.HTTPException:
        return None


def _missing_frozen_target(guild, frozen) -> bool:
    """True when a queued target no longer exists, so the confirmation must fail closed."""
    if not isinstance(frozen, dict):
        return False
    if frozen.get("member") and guild.get_member(frozen["member"]) is None:
        return True
    if frozen.get("role") and guild.get_role(frozen["role"]) is None:
        return True
    if frozen.get("channel") and guild.get_channel(frozen["channel"]) is None:
        return True
    return False


async def _fresh_target(guild, member_id: int):
    """Re-resolve the target when the confirmation arrives, so a stale snapshot cannot act."""
    member = guild.get_member(member_id)
    if member is not None:
        return member
    try:
        return await guild.fetch_member(member_id)
    except discord.HTTPException:
        return None
