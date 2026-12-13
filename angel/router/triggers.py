"""Guild-defined custom action trigger matching and execution."""

from datetime import timedelta
import re

import discord

from angel.config import can_moderate_member, has_effective_perm, is_mistress, logger
from angel.confirmations import queue_confirmation
from angel.persona import angel_spontaneous_confirm

from .common import (
    apply_default_channel_overwrite,
    check_staff_action_permission_proxy,
    facade_attr,
    safe_reply_proxy,
)
from .targets import _fresh_target, resolve_natural_target_member


async def _record_trigger_usage(bot, guild_id: int, phrase: str) -> None:
    """Count a trigger only after it is authorized and actually fires."""
    await bot.db.increment_trigger_usage(guild_id, phrase)
    if phrase in bot.action_triggers_cache.get(guild_id, {}):
        bot.action_triggers_cache[guild_id][phrase]["usage_count"] = (
            bot.action_triggers_cache[guild_id][phrase].get("usage_count", 0) + 1
        )


async def try_execute_custom_action_trigger(bot, message: discord.Message) -> bool:
    """Match a message against configured guild triggers and run or queue the bound action."""
    guild = message.guild
    if not guild:
        return False

    if guild.id not in bot.action_triggers_cache:
        bot.action_triggers_cache[guild.id] = await bot.db.get_action_triggers(guild.id)

    triggers = bot.action_triggers_cache.get(guild.id, {})
    if not triggers:
        return False

    content_no_mentions = re.sub(r"<@!?\d+>", "", message.content).strip().lower()
    full_lower = message.content.strip().lower()

    def _phrase_hit(text: str, phrase: str) -> bool:
        # Word boundaries: Arabic letters are \w, keeping triggers from matching inside longer words.
        return re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text) is not None

    matched_cfg = None
    for phrase, cfg in triggers.items():
        if _phrase_hit(content_no_mentions, phrase) or _phrase_hit(full_lower, phrase):
            matched_cfg = cfg
            break

    if not matched_cfg:
        return False

    author = message.author
    mistress = is_mistress(author)
    act = matched_cfg["action_type"]
    pval = int(matched_cfg.get("param_value") or 15)
    custom_reply = (matched_cfg.get("custom_reply") or "").strip()

    if act == "reply":
        if custom_reply:
            await _record_trigger_usage(bot, guild.id, matched_cfg["phrase"])
            await safe_reply_proxy(message, custom_reply)
            return True
        return False

    if not check_staff_action_permission_proxy(author, guild, act):
        return False

    strict_req = act in ("kick", "ban", "timeout")
    resolver = facade_attr("resolve_natural_target_member", resolve_natural_target_member)
    target_member = await resolver(bot, message, message.content or "", strict_target=strict_req)

    # Count usage only for a trigger that got past permission and target resolution and is
    # about to execute, never for one that was refused or could not be matched.
    await _record_trigger_usage(bot, guild.id, matched_cfg["phrase"])

    try:
        if act in ("kick", "ban", "timeout", "untimeout", "warn") and target_member:
            ok_mod, deny_mod = can_moderate_member(author, target_member, guild)
            if not ok_mod:
                await safe_reply_proxy(message, deny_mod)
                return True

        if act == "kick" and target_member:
            await target_member.kick(reason=f"Trigger ({matched_cfg['phrase']}) by {author}")
            await safe_reply_proxy(
                message, custom_reply or angel_spontaneous_confirm(author, "kick", f"👢 تم طرد {target_member.mention}.")
            )
            await bot.send_modlog(
                guild, "👢 طرد عبر اختصار", f"**العضو:** {target_member.mention}\n**بواسطة:** {author.mention}"
            )
            return True

        if act == "ban" and target_member:
            async def _run_trigger_ban(confirm_message, _tid=target_member.id, _reply=custom_reply, bot=bot):
                actor = confirm_message.author
                if not (is_mistress(actor) or getattr(actor.guild_permissions, "ban_members", False)):
                    return "🚫 ما نفذت الحظر: صلاحيتك تغيّرت."
                target = await _fresh_target(guild, _tid)
                if target is None:
                    return "⚠️ العضو لم يعد موجوداً."
                ok_mod, deny_mod = can_moderate_member(actor, target, guild)
                if not ok_mod:
                    return deny_mod
                try:
                    await target.ban(reason=f"Trigger ({matched_cfg['phrase']}) by {actor} (confirmed)")
                except Exception:
                    return "⚠️ لا أستطيع حظر هذا العضو (رتبته أعلى من رتبتي)."
                await bot.send_modlog(
                    guild,
                    "🔨 حظر عبر اختصار",
                    f"**العضو:** {target.mention}\n**بواسطة:** {actor.mention}",
                    color=discord.Color.red().value,
                )
                return _reply or angel_spontaneous_confirm(actor, "ban", f"🔨 تم حظر {target.mention}.")

            await safe_reply_proxy(message, queue_confirmation(
                bot,
                guild_id=guild.id,
                author_id=author.id,
                channel_id=message.channel.id,
                summary=f"حظر {target_member.mention} عبر الاختصار «{matched_cfg['phrase']}»",
                run=_run_trigger_ban,
            ))
            return True

        if act == "timeout" and target_member:
            await target_member.timeout(timedelta(minutes=max(1, pval)), reason=f"Trigger by {author}")
            await safe_reply_proxy(
                message,
                custom_reply or angel_spontaneous_confirm(
                    author, "timeout", f"⏳ تم كتم {target_member.mention} لمدة **{pval} دقيقة**."
                ),
            )
            await bot.send_modlog(
                guild,
                "⏳ كتم عبر اختصار",
                f"**العضو:** {target_member.mention} (`{pval}m`)\n**بواسطة:** {author.mention}",
            )
            return True

        if act == "untimeout" and target_member:
            await target_member.timeout(None, reason=f"Trigger by {author}")
            await safe_reply_proxy(
                message,
                custom_reply or angel_spontaneous_confirm(author, "untimeout", f"🔊 تم رفع الكتم عن {target_member.mention}."),
            )
            return True

        if act == "warn" and target_member:
            total = await bot.db.add_warning(guild.id, target_member.id, author.id, matched_cfg["phrase"])
            await safe_reply_proxy(
                message,
                custom_reply or angel_spontaneous_confirm(
                    author, "warn", f"⚠️ تم توجيه إنذار إلى {target_member.mention} (الإجمالي: `{total}`)."
                ),
            )
            return True

        if act == "add_harem" and mistress and target_member:
            await bot.db.add_harem_member(target_member.id, target_member.display_name, custom_reply or "الحريم")
            await bot.refresh_harem_cache()
            await safe_reply_proxy(message, f"💖 تم ضم {target_member.mention} إلى قائمة الحريم.")
            return True

        if act == "purge":
            if not has_effective_perm(message.channel, author, manage_messages=True):
                await safe_reply_proxy(message, "⚡ لا تملك صلاحية مسح الرسائل في هذه القناة.")
                return True

            async def _run_trigger_purge(confirm_message, _limit=max(1, min(100, pval)), _reply=custom_reply, bot=bot):
                actor = confirm_message.author
                if not has_effective_perm(confirm_message.channel, actor, manage_messages=True):
                    return "🚫 ما نفذت المسح: صلاحيتك تغيّرت."
                try:
                    deleted = await confirm_message.channel.purge(limit=_limit + 1)
                except Exception:
                    return "⚠️ أحتاج لصلاحية `Manage Messages` في هذه القناة."
                return _reply or f"🧹 تم مسح **{max(1, len(deleted)-1)}** رسالة."

            await safe_reply_proxy(message, queue_confirmation(
                bot,
                guild_id=guild.id,
                author_id=author.id,
                channel_id=message.channel.id,
                summary=f"مسح {max(1, min(100, pval))} رسالة عبر الاختصار «{matched_cfg['phrase']}»",
                run=_run_trigger_purge,
            ))
            return True

        if act in ("lock", "unlock"):
            val = False if act == "lock" else None
            if not await apply_default_channel_overwrite(author, guild, message, message.channel, send_messages=val):
                return True
            default_txt = "🔒 تم قفل القناة." if act == "lock" else "🔓 تم فتح القناة."
            await safe_reply_proxy(message, custom_reply or angel_spontaneous_confirm(author, "channel", default_txt))
            return True
    except Exception as exc:
        logger.warning(f"Custom trigger execution error: {exc}")
        await safe_reply_proxy(message, "⚠️ تعذر تنفيذ الاختصار؛ تأكد من صلاحيات البوت وترتيب الرتب.")
        return True

    return False
