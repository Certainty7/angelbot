"""Natural-language command handlers split into single-responsibility stages."""

from datetime import datetime, timedelta, timezone
import io
import random
import re
import time
from typing import Optional

import discord

from angel.config import (
    can_assign_role,
    can_manage_channel,
    can_moderate_member,
    can_read_history,
    has_effective_perm,
    is_mistress,
    logger,
)
from angel.confirmations import (
    CANCELLED,
    CONFIRMED,
    EXPIRED,
    WRONG_CHANNEL,
    queue_confirmation,
    take_confirmation,
)
from angel.media import perform_full_system_and_bot_update, perform_storage_cleanup
from angel.persona import angel_spontaneous_confirm, normalize_arabic_text
from angel.quota import admit_ai_request, refund_guild_quota
from angel.summarize import analyze_channel_history_deep
from angel.text import split_message
from angel.ui import ArtStudioView

from .common import (
    apply_default_channel_overwrite,
    facade_attr,
    parse_arabic_duration_minutes,
    safe_reply_proxy,
)
from .exec_actions import execute_ai_inferred_action
from .targets import (
    _fresh_target,
    _missing_frozen_target,
    resolve_natural_role,
    resolve_natural_target_member,
    resolve_natural_text_channel,
)

_COMPOUND_CMD_SPLIT_RE = re.compile(
    r"\s+(?:وبعدين|ثم|وبعدها|و\s*(?=(?:اقفل|قفل|افتح|امسح|احذف|نظف|اخف|اظهر|شغل|وقف|تخط|ادخل|اخرج|اسحب|اعط|شيل|بند|اطرد|اكتم|فك|ثبت|غير|سمي)))\s*",
    re.IGNORECASE,
)


def _is_bot_msg(msg: discord.Message) -> bool:
    return msg.author.bot


def _is_any_msg(_msg: discord.Message) -> bool:
    return True


def _make_target_msg_check(target_id: int):
    def _is_target_msg(msg: discord.Message, _tid=target_id) -> bool:
        return msg.author.id == _tid

    return _is_target_msg


async def _create_guild_channel(bot, guild: discord.Guild, author, room_name: str, *, is_voice: bool, reason: str) -> tuple:
    if is_voice:
        ch = await guild.create_voice_channel(name=room_name, reason=reason)
        reply = angel_spontaneous_confirm(author, "channel", f"✅ أنشأت الروم الصوتي الجديد: {ch.mention}")
    else:
        ch = await guild.create_text_channel(name=room_name, reason=reason)
        reply = angel_spontaneous_confirm(author, "channel", f"✅ أنشأت الروم الجديد: {ch.mention}")
    bot.last_target_channel[guild.id] = ch.id
    return ch, reply


async def _handle_greeting_fast_path(bot, message, author, guild, mistress: bool, cmd_body: str) -> Optional[bool]:
    if not cmd_body or normalize_arabic_text(cmd_body.lower()) in (
        "هلا", "اهلين", "أهلين", "هاي", "موجودة", "موجوده", "تسمعيني"
    ):
        if message.attachments:
            return False
        if mistress:
            greetings = [
                "هلا بقلبي، قولي وش في خاطرك؟ ✨",
                "عيوني لك، سولفي لي 💖",
                "معك عالخط ياحلوة، وش بغيتي؟ 🪽",
                "هلا والله، اسمعك كلي لك ✨",
            ]
        else:
            greetings = ["نعم؟ اختصر.", "أسمعك، وش عندك؟", "تفضل، وش بغيت؟"]
        if guild:
            bot.active_chat_window[(message.channel.id, author.id)] = time.monotonic()
        await safe_reply_proxy(message, random.choice(greetings))
        return True
    return None


async def _handle_confirmation_reply(bot, message, author, guild, cmd_lower: str) -> bool:
    if not guild:
        return False
    verdict, pending = take_confirmation(
        bot,
        guild_id=guild.id,
        author_id=author.id,
        channel_id=message.channel.id,
        text=cmd_lower,
    )
    if verdict == WRONG_CHANNEL:
        await safe_reply_proxy(message, "⚠️ التأكيد لازم يكون في نفس القناة اللي طُلب فيها الإجراء. ألغيته.")
        return True
    if verdict == CONFIRMED:
        run = (pending or {}).get("run")
        if run is not None:
            try:
                outcome_text = await run(message)
            except Exception as exc:  # noqa: BLE001 - a confirmed action must report, not crash
                logger.warning("confirmed action failed: %s: %s", type(exc).__name__, exc)
                outcome_text = "⚠️ تعذر تنفيذ الإجراء المؤكد. راجعي السجل."
            await safe_reply_proxy(message, outcome_text)
            return True
        # Re-resolve confirmer's CURRENT membership (CWE-863 mitigation).
        confirm_actor = message.author
        if isinstance(message.author, discord.Member):
            try:
                fetched_actor = await guild.fetch_member(author.id)
                if isinstance(fetched_actor, discord.Member):
                    confirm_actor = fetched_actor
            except discord.HTTPException:
                pass
        frozen = pending.get("targets")
        if _missing_frozen_target(guild, frozen):
            bot.pending_confirm.pop((guild.id, author.id), None)
            await safe_reply_proxy(message, "⚠️ الهدف المحدد لم يعد موجوداً، ألغيت الإجراء ولم أمسّ شيئاً.")
            return True
        exec_fn = facade_attr("execute_ai_inferred_action", execute_ai_inferred_action)
        outcome = await exec_fn(
            bot, pending["message"], pending["cmd"], confirmed=True, actor=confirm_actor, frozen_targets=frozen
        )
        if outcome == "executed":
            await safe_reply_proxy(message, "✅ تم تنفيذ الإجراء المؤكد.")
        elif outcome == "blocked":
            await safe_reply_proxy(message, "🚫 ما نفذت الإجراء: الصلاحية أو الرتبة ما تسمح الآن.")
        else:
            await safe_reply_proxy(message, "⚠️ تعذر تنفيذ الإجراء المؤكد. راجعي السجل.")
        return True
    if verdict == EXPIRED:
        await safe_reply_proxy(message, "⌛ انتهت مهلة التأكيد، ما نفذت شيئاً. أطلبي الإجراء من جديد.")
        return True
    if verdict == CANCELLED:
        await safe_reply_proxy(message, "✅ ألغيت الإجراء المعلّق.")
        return True
    return False


async def _handle_pending_room_step(bot, message, author, guild, mistress: bool, cmd_body: str, cmd_lower: str) -> bool:
    pending_key = (guild.id, author.id) if guild else None
    if not (pending_key and pending_key in bot.pending_step):
        return False
    step_data = bot.pending_step.pop(pending_key)
    step_type = step_data["type"] if isinstance(step_data, dict) else str(step_data)
    created_at = step_data.get("created_at") if isinstance(step_data, dict) else time.monotonic()
    if created_at is None:
        created_at = 0.0
    if time.monotonic() - created_at > 90.0:
        return False
    if cmd_lower in ("الغاء", "إلغاء", "كنسل", "cancel"):
        await safe_reply_proxy(message, "✅ تم إلغاء عملية إنشاء الروم.")
        return True
    if not (mistress or (isinstance(author, discord.Member) and author.guild_permissions.manage_channels)):
        await safe_reply_proxy(message, "⚡ لا تملك صلاحية إدارة القنوات في هذا السيرفر.")
        return True
    room_name = re.sub(r"^(?:باسم|بأسم|اسمه|إسمه|سميه|خليه)\s*", "", cmd_body).strip()[:90]
    if not room_name:
        return False
    try:
        _, reply = await _create_guild_channel(
            bot, guild, author, room_name, is_voice=(step_type == "voice"), reason=f"By {author}"
        )
        await safe_reply_proxy(message, reply)
    except Exception:
        await safe_reply_proxy(message, "⚠️ أحتاج لصلاحية `Manage Channels` لإنشاء الروم.")
    return True


async def _handle_memory_style_and_afk(bot, message, author, guild, cmd_body: str, cmd_lower: str) -> bool:
    pin_fact_m = re.match(
        r"^(?:تذكري|احفظي|ثبتي)(?:\s+عندي|\s+عندك|\s+في\s+ذاكرتك|\s+دايما|\s+دائما|\s+دائماً)?(?:\s+ان|\s+أن|\s+اني|\s+أني|\s*:)?\s+(.+)$",
        cmd_body,
        re.IGNORECASE,
    )
    if pin_fact_m and not any(w in cmd_lower for w in ("رسالة", "الرسالة", "الشات", "روم", "قوانين السيرفر", "معرفة السيرفر")):
        fact_str = pin_fact_m.group(1).strip()
        if len(fact_str) >= 3:
            await bot.db.pin_user_fact(author.id, fact_str)
            await safe_reply_proxy(
                message, angel_spontaneous_confirm(author, "channel", f"📌 حفظتها في بالي ومستحيل أنساها: **{fact_str}**")
            )
            return True

    forget_m = re.match(r"^(?:انسي|إنسى|احذفي\s+من\s+ذاكرتك)\s+(?:كلمة|معلومة|سيرة)?\s*(.+)$", cmd_body, re.IGNORECASE)
    if forget_m:
        kw_forget = forget_m.group(1).strip()
        if kw_forget in ("كل شي", "كل شيء", "المحادثة", "السجل", "ذاكرتي"):
            await bot.db.clear_user_memory(message.channel.id, author.id)
            await safe_reply_proxy(message, "🧹 مسحت سجل محادثتنا المؤقت ونبدأ صفحة جديدة.")
        elif guild:
            bot.pending_confirm[(guild.id, author.id)] = {
                "cmd": f"FORGET_KEYWORD|kw={kw_forget[:200]}",
                "message": message,
                "channel_id": message.channel.id,
                "ts": time.monotonic(),
            }
            await safe_reply_proxy(
                message,
                f"⚠️ سيُحذف كل ذكر لـ **({kw_forget[:60]})** من محادثاتك وأرشيف السيرفر وملاحظاتك، "
                "ولا يمكن التراجع. اكتبي **تأكيد** خلال 60 ثانية لتنفيذه، أو أي كلمة أخرى للإلغاء.",
            )
        else:
            await bot.db.forget_user_keyword(author.id, kw_forget)
            await safe_reply_proxy(message, f"🗑️ مسحت أي ذكر لـ **({kw_forget})** من ذاكرتي.")
        return True

    if any(k in cmd_lower for k in ("صفري ذاكرتي", "امسحي ذاكرتي", "امسحي سجل محادثتنا", "نسيتيني")):
        await bot.db.clear_user_memory(message.channel.id, author.id)
        await safe_reply_proxy(message, "🧹 تم تصفير سجل المحادثة المؤقت بنجاح.")
        return True

    style_m = re.search(
        r"(?:خلي|غيري|اضبطي)\s+(?:اسلوبك|أسلوبك|طريقتك|مودك)\s*(?:معي\s+)?(?:الى|إلى|لـ|يكون)?\s*(واقعي|عفوي|طبيعي|مشاكس|مرح|دلع|دلوع|دافئ|حنون|مختصر|مباشر|بارد|حاد)",
        cmd_lower,
    )
    if style_m:
        st_word = style_m.group(1)
        st_map = {
            "واقعي": "realistic", "عفوي": "realistic", "طبيعي": "realistic",
            "مشاكس": "playful", "مرح": "playful", "دلع": "playful", "دلوع": "playful",
            "دافئ": "warm", "حنون": "warm",
            "مختصر": "concise", "مباشر": "concise",
            "بارد": "cold", "حاد": "cold",
        }
        chosen_st = st_map.get(st_word, "realistic")
        await bot.db.set_user_style(author.id, chosen_st)
        await safe_reply_proxy(message, f"🎭 تم! غيرت أسلوبي معكِ إلى نمط **`{chosen_st}`** ({st_word}).")
        return True

    return False


async def _handle_image_generation(bot, message, author, mistress: bool, cmd_body: str, cmd_lower: str) -> bool:
    img_req_match = re.match(
        r"^(?:انشئ|انشئي|أنشئي|ارسم|ارسمي|صمم|صممي|سوي|اعطيني|عطيني|ابغى|ابي)?\s*(?:لي\s+)?(?:صورة|صوره|رسمة|رسمه|لوحة|لوحه)\s+(.+)$",
        cmd_body,
        re.IGNORECASE | re.DOTALL,
    )
    if not (img_req_match and not any(w in cmd_lower for w in ("روم", "قناة", "شات", "رتبة", "افاتار", "افتار", "بروفايل"))):
        return False
    art_prompt = img_req_match.group(1).strip()
    guild = getattr(message, "guild", None)
    allowed, deny_reason, guild_quota_charged = await admit_ai_request(
        bot,
        author,
        guild=guild,
        exempt_from_guild_quota=bool(mistress or is_mistress(author)),
    )
    if not allowed:
        await safe_reply_proxy(message, deny_reason)
        return True
    async with message.channel.typing():
        try:
            img_bytes, _ = await bot.ai.generate_image_bytes(art_prompt, user=author)
            file = discord.File(io.BytesIO(img_bytes), filename="angel_art.png")
            caption = "🎨 هذي الرسمة جهزتها لكِ على ذوقك:" if mistress else "🎨 هذه اللوحة التي طلبتها:"
            await safe_reply_proxy(
                message, content=caption, file=file, view=ArtStudioView(art_prompt, bot, getattr(message.author, "id", 0))
            )
        except Exception as exc:
            if guild_quota_charged and guild is not None:
                await refund_guild_quota(bot.db, guild.id)
            await safe_reply_proxy(message, f"⚠️ {exc}")
    return True


async def _handle_channel_summary_and_system(bot, message, author, guild, mistress: bool, target_user_any, cmd_body: str, cmd_lower: str) -> bool:
    if any(k in cmd_lower for k in ("لخصي", "ملخص", "اقرئي الشات", "اقري الشات", "وش صار في الشات", "ايش صار في الشات", "حللي الشات", "حللي المحادثة", "وش فاتني")):
        if not can_read_history(message.channel, author):
            await safe_reply_proxy(message, "⚠️ تحتاج صلاحية `Read Message History` في هذه القناة لتلخيصها.")
            return True
        now_m = time.monotonic()
        if not mistress:
            last_sum = bot.summarize_cooldowns.get(author.id)
            if last_sum is not None and now_m - last_sum < 120.0:
                await safe_reply_proxy(message, f"⏳ انتظر **{int(120.0 - (now_m - last_sum)) + 1} ثانية** قبل تلخيص آخر.")
                return True
            bot.summarize_cooldowns[author.id] = now_m

        allowed_q, deny_q, guild_quota_charged = await admit_ai_request(
            bot,
            author,
            guild=guild,
            exempt_from_guild_quota=bool(mistress or is_mistress(author)),
        )
        if not allowed_q:
            if not mistress and bot.summarize_cooldowns.get(author.id) == now_m:
                bot.summarize_cooldowns.pop(author.id, None)
            await safe_reply_proxy(message, f"⚠️ {deny_q}")
            return True
        nums = [int(n) for n in re.findall(r"\b(\d+)\b", cmd_lower)]
        limit_msgs = nums[0] if nums else 100
        if not mistress:
            limit_msgs = min(limit_msgs, 200)
        async with message.channel.typing():
            try:
                report = await analyze_channel_history_deep(
                    bot, message.channel, author, limit=limit_msgs, focus_query=cmd_body
                )
            except Exception as exc:
                logger.warning("channel summary failed: %s: %s", type(exc).__name__, exc)
                if guild_quota_charged and guild is not None:
                    await refund_guild_quota(bot.db, guild.id)
                await safe_reply_proxy(message, "⚠️ تعذر تلخيص المحادثة الآن.")
                return True
            for chunk in split_message(report):
                await safe_reply_proxy(message, chunk, untrusted=True)
        return True

    if any(k in cmd_lower for k in ("افتار", "أفتار", "افاتار", "صورة حساب", "صورتي", "افتاري", "avatar")):
        t_u = target_user_any or author
        embed = discord.Embed(title=f"🖼️ {t_u.display_name}", color=0x2B2D31)
        embed.set_image(url=t_u.display_avatar.with_size(1024).url)
        await safe_reply_proxy(message, embed=embed)
        return True

    if any(
        k in cmd_lower
        for k in (
            "حدثي السيرفر", "تحديث السيرفر", "حدثي النظام", "تحديث النظام",
            "حدثي كل شي", "حدثي كل شيء", "حدثي نفسك", "حدثي البوت", "ثبتي التحديثات",
        )
    ):
        if not mistress:
            await safe_reply_proxy(message, "🚫 أمر تحديث نظام السيرفر مخصص للمالك فقط.")
            return True
        await safe_reply_proxy(
            message,
            "🔄 البوت لا يشغّل أوامر إدارية (sudo) بنفسه. سأعرض خطوات التحديث الآمنة وأشغّل تنظيف التخزين فقط. ⏳",
        )
        async with message.channel.typing():
            res = await perform_full_system_and_bot_update()
            st = res["clean_stats"]
            reb_txt = (
                "⚠️ **ملاحظة:** يوجد تحديث لنواة النظام (Kernel) يفضل معه إعادة تشغيل السيرفر."
                if res["reboot_required"]
                else "✅ لا حاجة لإعادة تشغيل السيرفر."
            )
            embed = discord.Embed(
                title="🛠️ تحديث السيرفر: خطوات يدوية آمنة",
                description=(
                    f"{reb_txt}\n\n{res['logs_tail']}\n\n"
                    f"🗑️ **القمامة المحذوفة:** `{st['freed_mb']} MB`\n"
                    f"💾 **المساحة الحرة:** `{st['disk_free_gb']} GB` / `{st['disk_total_gb']} GB`\n"
                    f"🧠 **استهلاك الرام:** `{st['ram_mb']} MB`"
                ),
                color=0xD4AF37,
                timestamp=datetime.now(timezone.utc),
            )
            await safe_reply_proxy(message, embed=embed)
        return True

    if any(
        k in cmd_lower
        for k in (
            "نظفي التخزين", "تنظيف التخزين", "نظفي القمامة", "تنظيف القمامة", "نظفي القمامه",
            "نظفي الكاش", "تنظيف الكاش", "فرغي التخزين", "فرغي الكاش", "نظفي السيرفر من القمامة",
            "نظفي ملفاتك", "امسحي الملفات المؤقتة", "نظفي الذاكرة المؤقتة", "تنظيف شامل",
        )
    ) or cmd_lower in ("تنظيف", "نظفي", "cleanup"):
        if not mistress:
            await safe_reply_proxy(message, "🚫 أمر تنظيف تخزين السيرفر مخصص للمالك فقط.")
            return True
        async with message.channel.typing():
            stats = await perform_storage_cleanup(deep=True)
            freed_str = (
                f"`{stats['freed_mb']} MB` (`{stats['deleted_files']}` ملف مؤقت)"
                if stats["freed_bytes"] >= 1024 * 100
                else f"`{round(stats['freed_bytes'] / 1024.0, 1)} KB` (`{stats['deleted_files']}` ملف مؤقت)"
            )
            embed = discord.Embed(
                title="🧹 تم تنظيف التخزين والملفات المؤقتة بنجاح",
                description="تم مسح جميع الملفات المؤقتة، الكاش، وضغط قاعدة البيانات وتفريغ الرام:",
                color=0xD4AF37 if mistress else 0x2B2D31,
                timestamp=datetime.now(timezone.utc),
            )
            embed.add_field(name="🗑️ القمامة المحذوفة", value=freed_str, inline=True)
            embed.add_field(
                name="🗄️ قاعدة البيانات (SQLite)",
                value=f"`{stats['db_size_kb']} KB` (حُذف `{stats['pruned_rows']}` سجل قديم)",
                inline=True,
            )
            embed.add_field(
                name="💾 المساحة الحرة بالسيرفر",
                value=f"`{stats['disk_free_gb']} GB` / `{stats['disk_total_gb']} GB`",
                inline=True,
            )
            if stats["ram_mb"] > 0:
                embed.add_field(name="🧠 استهلاك الرام الحالي", value=f"`{stats['ram_mb']} MB`", inline=True)
            await safe_reply_proxy(message, embed=embed)
        return True

    if any(k in cmd_lower for k in ("فحص النظام", "شيكي على النظام", "كم البنق", "سرعة اتصالك", "حالة النظام")) or cmd_lower in ("بنق", "ping", "فحص"):
        uptime = datetime.now(timezone.utc) - bot.start_time
        h, rem = divmod(int(uptime.total_seconds()), 3600)
        m, s = divmod(rem, 60)
        embed = discord.Embed(title="🪽 حالة اتصال أنجل", color=0xD4AF37 if mistress else 0x2B2D31)
        embed.add_field(name="⚡ الاستجابة (Ping)", value=f"`{round(bot.latency * 1000)}ms`", inline=True)
        embed.add_field(name="⏱️ مدة التشغيل", value=f"`{h}h {m}m {s}s`", inline=True)
        embed.add_field(name="🧠 المحرك النشط", value=f"`{bot.ai.active_model}`", inline=True)
        await safe_reply_proxy(message, embed=embed)
        return True

    return False


async def _handle_guild_info_and_config(
    bot, message, author, guild: discord.Guild, mistress: bool, target_member: Optional[discord.Member], cmd_body: str, cmd_lower: str
) -> bool:
    if any(k in cmd_lower for k in ("معلومات السيرفر", "احصائيات السيرفر", "كم عدد الاعضاء", "كم عضو بالسيرفر", "serverinfo")):
        embed = discord.Embed(title=f"🏰 {guild.name}", color=0x2B2D31, timestamp=datetime.now(timezone.utc))
        if guild.icon:
            embed.set_thumbnail(url=guild.icon.url)
        embed.add_field(name="👑 المالك", value=f"<@{guild.owner_id}>", inline=True)
        embed.add_field(name="👥 الأعضاء", value=f"`{guild.member_count}`", inline=True)
        embed.add_field(name="🎭 الرتب", value=f"`{len(guild.roles)}`", inline=True)
        embed.add_field(name="📅 التأسيس", value=discord.utils.format_dt(guild.created_at, style="D"), inline=False)
        await safe_reply_proxy(message, embed=embed)
        return True

    can_manage_guild = mistress or (
        isinstance(author, discord.Member) and author.guild_permissions.manage_guild
    )
    if target_member and any(k in cmd_lower for k in ("معلومات عن", "بطاقة عضو", "متى دخل السيرفر", "تاريخ حساب", "userinfo")):
        embed = discord.Embed(title=f"👤 {target_member.display_name}", color=0x2B2D31)
        embed.set_thumbnail(url=target_member.display_avatar.url)
        embed.add_field(name="الحساب", value=f"`{target_member.name}`", inline=True)
        embed.add_field(name="المعرف", value=f"`{target_member.id}`", inline=True)
        embed.add_field(name="تاريخ الحساب", value=discord.utils.format_dt(target_member.created_at, style="R"), inline=True)
        if target_member.joined_at:
            embed.add_field(name="انضم للسيرفر", value=discord.utils.format_dt(target_member.joined_at, style="R"), inline=True)
        await safe_reply_proxy(message, embed=embed)
        return True

    know_m = re.match(
        r"^(?:احفظي|ضيفي|سجلي)\s+في\s+(?:معرفة|قوانين|معلومات)\s+السيرفر\s*(?:عن\s+([^:]+?)\s*:\s*|\s*:\s*|\s+)(.+)$",
        cmd_body,
        re.IGNORECASE | re.DOTALL,
    )
    if know_m and can_manage_guild:
        topic_str = (know_m.group(1) or "معلومة عامة").strip()[:80]
        content_str = know_m.group(2).strip()
        kid = await bot.db.add_knowledge(guild.id, topic_str, content_str, author.id)
        await safe_reply_proxy(message, angel_spontaneous_confirm(author, "channel", f"📚 حفظت القاعدة **`#{kid}`** ({topic_str}) في عقل السيرفر."))
        return True

    if any(w in cmd_lower for w in ("شغلي الحماية", "فعلي الحماية", "وقفي الحماية", "عطلي الحماية", "خلي الحماية تجريبية", "وضع الحماية")):
        if not (mistress or author.guild_permissions.manage_guild):
            await safe_reply_proxy(message, "⚡ لا تملك صلاحية إدارة نظام الحماية.")
            return True
        if any(w in cmd_lower for w in ("وقفي", "عطلي", "الغي", "طفي", "off")):
            gmode = "off"
        elif "تجريبي" in cmd_lower or "dry" in cmd_lower:
            gmode = "dry_run"
        else:
            gmode = "active"
        await bot.db.set_guard_mode(guild.id, gmode)
        bot.guard_modes_cache[guild.id] = gmode
        await safe_reply_proxy(message, angel_spontaneous_confirm(author, "channel", f"🛡️ تم ضبط وضع الحماية (**Angel Guard**) على: **`{gmode}`**."))
        return True

    if any(w in cmd_lower for w in ("لوج الادارة", "لوج الإدارة", "لوق الادارة", "سجل الادارة", "سجل الإدارة", "روم السجلات", "قناة السجلات", "السجلات في", "اللوج في", "لوج هنا", "السجلات هنا", "modlog")):
        if not (mistress or author.guild_permissions.administrator or author.guild_permissions.manage_guild):
            await safe_reply_proxy(message, "⚡ لا تملك صلاحية تعديل إعدادات السجلات.")
            return True
        ch_resolver = facade_attr("resolve_natural_text_channel", resolve_natural_text_channel)
        target_ch = ch_resolver(guild, message, cmd_body)
        if not target_ch:
            for ch in guild.text_channels:
                if "سجلات" in ch.name or "log" in ch.name.lower():
                    target_ch = ch
                    break
        target_ch = target_ch or message.channel
        await bot.db.set_modlog_channel(guild.id, target_ch.id)
        bot.modlog_cache[guild.id] = target_ch.id
        await safe_reply_proxy(message, angel_spontaneous_confirm(author, "channel", f"✅ تم تفعيل سجل الإدارة (ModLog) في {target_ch.mention}."))
        await bot.send_modlog(guild, "✅ تفعيل سجل الإدارة", f"تم ربط سجل الإدارة بهذه القناة بأمر من {author.mention}.")
        return True

    return False


async def _handle_channels_and_roles(
    bot, message, author, guild: discord.Guild, mistress: bool, target_member: Optional[discord.Member], cmd_body: str, cmd_lower: str
) -> bool:
    ch_resolver = facade_attr("resolve_natural_text_channel", resolve_natural_text_channel)
    role_resolver = facade_attr("resolve_natural_role", resolve_natural_role)

    topic_m = re.match(
        r"^(?:خلي|غيري|عدلي|حطي)\s+(?:وصف|توبيك|موضوع)\s+(?:الروم|القناة|الشات)\s*(?:الى|إلى|لـ|:)?\s*(.+)$",
        cmd_body,
        re.IGNORECASE,
    )
    if topic_m:
        ok_ch, deny_ch = can_manage_channel(author, message.channel, guild)
        if not ok_ch:
            await safe_reply_proxy(message, deny_ch)
            return True
        new_topic = topic_m.group(1).strip()[:1024]
        await message.channel.edit(topic=new_topic)
        await safe_reply_proxy(message, angel_spontaneous_confirm(author, "channel", f"✅ حدثت وصف الروم إلى: **{new_topic}**"))
        return True

    if any(k in cmd_lower for k in ("انسخي الروم", "سوي نسخة من الروم", "كرري الروم", "انسخي القناة", "انسخي الشات")):
        target_ch = ch_resolver(guild, message) or message.channel
        ok_ch, deny_ch = can_manage_channel(author, target_ch, guild)
        if not ok_ch:
            await safe_reply_proxy(message, deny_ch)
            return True
        cloned = await target_ch.clone(reason=f"Cloned by {author}")
        bot.last_target_channel[guild.id] = cloned.id
        await safe_reply_proxy(message, angel_spontaneous_confirm(author, "channel", f"✅ نسخت الروم! الروم الجديد: {cloned.mention}"))
        return True

    rename_ch_match = re.search(
        r"(?:غيري|سمي|عدلي|خلي)\s+(?:اسم\s+|الاسم\s+)?(?:(?:الروم|روم|القناة|قناة|الشات|شات)\s*)?(?:<#\d+>\s*)?(?:الى|إلى|لـ|ل|باسم|بأسم)?\s*(.+)$",
        cmd_body,
        re.IGNORECASE,
    )
    if rename_ch_match and (any(w in cmd_lower for w in ("اسم", "الاسم", "الروم", "روم", "القناة", "الشات")) and not target_member):
        raw_new_name = rename_ch_match.group(1).strip()
        new_name = re.sub(r"^<#\d+>\s*(?:الى|إلى|لـ|ل)?\s*", "", raw_new_name).strip().strip("\"'")
        if new_name:
            target_ch = message.channel_mentions[0] if message.channel_mentions else None
            if not target_ch and guild.id in bot.last_target_channel:
                target_ch = guild.get_channel(bot.last_target_channel[guild.id])
            target_ch = target_ch or message.channel
            ok_ch, deny_ch = can_manage_channel(author, target_ch, guild)
            if not ok_ch:
                await safe_reply_proxy(message, deny_ch)
                return True
            try:
                await target_ch.edit(name=new_name)
                bot.last_target_channel[guild.id] = target_ch.id
                await safe_reply_proxy(message, angel_spontaneous_confirm(author, "channel", f"✅ غيرت اسم الروم إلى **{new_name}** ({target_ch.mention})."))
            except Exception as exc:
                await safe_reply_proxy(message, f"⚠️ تعذر تغيير الاسم: {exc}")
            return True

    if any(v in cmd_lower for v in ("انشئ", "انشئي", "أنشئي", "سوي", "اصنعي", "افتحي روم")) and any(
        w in cmd_lower for w in ("روم", "قناة", "قناه", "شات", "غرفة", "غرفه", "فويس", "channel")
    ):
        if not (mistress or author.guild_permissions.manage_channels):
            await safe_reply_proxy(message, "⚡ لا تملك صلاحية إنشاء القنوات.")
            return True
        is_voice = any(vw in cmd_lower for vw in ("صوتي", "فويس", "voice"))
        name_match = re.search(r"(?:باسم|بأسم|اسمه|إسمه|سميه|اسمها|إسمها)\s+([^\n]+)$", cmd_body, re.IGNORECASE)
        if not name_match:
            name_match = re.search(
                r"(?:روم|قناة|قناه|شات|غرفة|غرفه|فويس)\s+(?:جديد|جديدة|صوتي|نصي)?\s*([a-zA-Z0-9_\-\u0600-\u06FF\s]{2,30})$",
                cmd_body,
                re.IGNORECASE,
            )
            if name_match and name_match.group(1).strip() in ("في السيرفر", "جديد في السيرفر", "جديد", "جديدة", "بالسيرفر"):
                name_match = None
        if not name_match:
            bot.pending_step[(guild.id, author.id)] = {"type": "voice" if is_voice else "text", "created_at": time.monotonic()}
            await safe_reply_proxy(message, "✏️ اكتبي اسم الروم الجديد وبسويه لكِ فوراً (أو اكتبي `إلغاء`).")
            return True
        ch_name = name_match.group(1).strip().strip("\"'")
        try:
            _, reply = await _create_guild_channel(
                bot, guild, author, ch_name, is_voice=is_voice, reason=f"Created by {author}"
            )
            await safe_reply_proxy(message, reply)
        except Exception as exc:
            await safe_reply_proxy(message, f"⚠️ تعذر إنشاء الروم: {exc}")
        return True

    if any(v in cmd_lower for v in ("احذفي روم", "امسحي روم", "احذفي قناة", "احذفي الغرفة")):
        target_ch = ch_resolver(guild, message, cmd_body)
        if target_ch is None:
            if not (mistress or author.guild_permissions.manage_channels):
                await safe_reply_proxy(message, "⚡ لا تملك صلاحية حذف القنوات.")
            else:
                await safe_reply_proxy(message, "⚙️ ما لقيت القناة المطلوبة.")
            return True
        ok_ch, deny_ch = can_manage_channel(author, target_ch, guild)
        if not ok_ch:
            await safe_reply_proxy(message, deny_ch)
            return True
        ch_id, ch_name = target_ch.id, target_ch.name

        async def _run_delete_channel(confirm_message, _ch_id=ch_id, _ch_name=ch_name, bot=bot):
            actor = confirm_message.author
            ch = guild.get_channel(_ch_id)
            if ch is None:
                return "⚠️ القناة لم تعد موجودة."
            ok_inner, deny_inner = can_manage_channel(actor, ch, guild)
            if not ok_inner:
                return deny_inner
            await ch.delete(reason=f"Deleted by {actor}")
            await bot.send_modlog(
                guild, "🗑️ حذف قناة", f"**القناة:** `#{_ch_name}`\n**بواسطة:** {actor.mention}"
            )
            return angel_spontaneous_confirm(actor, "channel", f"🗑️ حذفت الروم **`#{_ch_name}`**.")

        await safe_reply_proxy(message, queue_confirmation(
            bot,
            guild_id=guild.id,
            author_id=author.id,
            channel_id=message.channel.id,
            summary=f"حذف القناة #{ch_name}",
            run=_run_delete_channel,
        ))
        return True

    create_role_match = re.search(
        r"(?:انشئي|أنشئي|سوي|اصنعي)\s+رتبة\s+(?:جديدة\s+)?(?:باسم|بأسم|اسمها)?\s*(.+)$",
        cmd_body,
        re.IGNORECASE,
    )
    if create_role_match:
        if not (mistress or author.guild_permissions.manage_roles):
            await safe_reply_proxy(message, "⚡ لا تملك صلاحية إدارة الرتب.")
            return True
        r_name = create_role_match.group(1).strip()
        new_role = await guild.create_role(name=r_name, color=discord.Color.from_rgb(212, 175, 55))
        await safe_reply_proxy(message, angel_spontaneous_confirm(author, "channel", f"✅ أنشأت رتبة {new_role.mention}."))
        return True

    if target_member and (message.role_mentions or any(w in cmd_lower for w in ("رتبة", "رول"))):
        role_hint = re.sub(r"<@!?\d+>", "", cmd_body)
        role_hint = re.sub(r"(?:اعطي|أعطي|امنحي|عطي|اسحبي|شيلي|احذفي|من|الى|إلى|رتبة|رول)", "", role_hint, flags=re.IGNORECASE).strip()
        r_obj = role_resolver(guild, message, role_hint)
        if r_obj:
            if not (mistress or author.guild_permissions.manage_roles):
                await safe_reply_proxy(message, "⚡ لا تملك صلاحية إدارة الرتب.")
                return True
            ok_role, deny_role = can_assign_role(author, r_obj, guild)
            if not ok_role:
                await safe_reply_proxy(message, deny_role)
                return True
            ok_mem, deny_mem = can_moderate_member(author, target_member, guild)
            if not ok_mem:
                await safe_reply_proxy(message, deny_mem)
                return True
            if any(k in cmd_lower for k in ("اعطي", "أعطي", "امنحي", "عطي", "ضيفي")):
                await target_member.add_roles(r_obj)
                await safe_reply_proxy(message, angel_spontaneous_confirm(author, "channel", f"✅ عطيت رتبة {r_obj.mention} لـ {target_member.mention}."))
                return True
            if any(k in cmd_lower for k in ("اسحبي", "شيلي", "احذفي")):
                await target_member.remove_roles(r_obj)
                await safe_reply_proxy(message, angel_spontaneous_confirm(author, "channel", f"✅ سحبت رتبة {r_obj.mention} من {target_member.mention}."))
                return True

    self_nick_m = re.search(r"(?:غيري|عدلي|خلي)\s+لقبي\s+(?:الى|إلى|لـ|ل)?\s*(.+)$", cmd_body, re.IGNORECASE)
    if self_nick_m and isinstance(author, discord.Member):
        if not (mistress or getattr(author.guild_permissions, "change_nickname", False)):
            await safe_reply_proxy(message, "⚡ لا تملك صلاحية تغيير لقبك (`Change Nickname`).")
            return True
        new_nick = self_nick_m.group(1).strip()[:32]
        try:
            await author.edit(nick=new_nick)
            await safe_reply_proxy(message, f"✅ غيرت لقبكِ إلى **{new_nick}**.")
        except Exception:
            await safe_reply_proxy(message, "⚠️ ما أقدر أعدل لقبك لأن رتبتك أعلى من رتبتي.")
        return True

    nick_match = re.search(r"(?:غيري|عدلي)\s+(?:لقب|اسم)\s+(?:<@!?\d+>\s+)?(?:الى|إلى|لـ|ل)\s+(.+)$", cmd_body, re.IGNORECASE)
    if nick_match and target_member:
        if not (mistress or author.guild_permissions.manage_nicknames):
            await safe_reply_proxy(message, "⚡ لا تملك صلاحية تغيير الألقاب.")
            return True
        allowed, why = can_moderate_member(author, target_member, message.guild)
        if not allowed:
            await safe_reply_proxy(message, why)
            return True
        new_nick = nick_match.group(1).strip()[:32]
        try:
            await target_member.edit(nick=new_nick)
            await safe_reply_proxy(message, angel_spontaneous_confirm(author, "channel", f"✅ غيرت لقب {target_member.mention} إلى **{new_nick}**."))
        except Exception:
            await safe_reply_proxy(message, "⚠️ لا أستطيع تعديل لقب هذا العضو لأن رتبته أعلى من رتبتي.")
        return True

    return False


async def _handle_messages_warnings_and_moderation(
    bot, message, author, guild: discord.Guild, mistress: bool, target_member: Optional[discord.Member], cmd_body: str, cmd_lower: str
) -> Optional[bool]:
    """`True` handled, `False` stop routing (a denied pin must not reach later handlers), `None` not mine."""
    if message.reference and message.reference.message_id:
        if any(k in cmd_lower for k in ("ثبتي", "فكي التثبيت", "الغي التثبيت", "شيلي التثبيت")):
            if not has_effective_perm(message.channel, author, manage_messages=True):
                return False
            try:
                ref_m = await message.channel.fetch_message(message.reference.message_id)
                if any(u in cmd_lower for u in ("فكي", "الغي", "شيلي")):
                    await ref_m.unpin()
                    await safe_reply_proxy(message, "📌 شلت تثبيت الرسالة.")
                else:
                    await ref_m.pin()
                    await safe_reply_proxy(message, "📌 ثبتُّ الرسالة في الروم.")
                return True
            except Exception:
                pass

        if any(k in cmd_lower for k in ("احذفي هذي الرسالة", "امسحي هذي الرسالة", "احذفي رسالته", "امسحي رسالته", "طيري هذي الرسالة")) and not re.search(r"\b\d+\b", cmd_lower):
            if not has_effective_perm(message.channel, author, manage_messages=True):
                await safe_reply_proxy(message, "⚡ لا تملك صلاحية مسح الرسائل.")
                return True
            try:
                ref_m = await message.channel.fetch_message(message.reference.message_id)
                await ref_m.delete()
                try:
                    await message.delete()
                except Exception:
                    pass
                await message.channel.send("🗑️ تم حذف الرسالة.", delete_after=3)
                return True
            except Exception:
                pass

    if target_member and any(k in cmd_lower for k in ("امسحي انذارات", "احذفي انذارات", "صفري انذارات", "امسحي تحذيرات", "سامحيه", "شيلي انذارات")):
        if not (mistress or author.guild_permissions.moderate_members):
            await safe_reply_proxy(message, "⚡ لا تملك صلاحية مسح الإنذارات.")
            return True
        ok_target, deny_target = can_moderate_member(author, target_member, guild)
        if not ok_target:
            await safe_reply_proxy(message, deny_target)
            return True

        async def _run_clear(confirm_message, _tid=target_member.id, _mention=target_member.mention, bot=bot):
            actor = confirm_message.author
            if not (is_mistress(actor) or getattr(actor.guild_permissions, "moderate_members", False)):
                return "🚫 ما نفذت المسح: صلاحيتك تغيّرت."
            fresh = await _fresh_target(guild, _tid)
            if fresh is None:
                return "⚠️ العضو لم يعد موجوداً."
            ok_inner, deny_inner = can_moderate_member(actor, fresh, guild)
            if not ok_inner:
                return deny_inner
            cnt = await bot.db.clear_warnings(guild.id, _tid)
            return angel_spontaneous_confirm(actor, "clear_warnings", f"✅ مسحت **{cnt}** إنذارات من سجل {_mention}.")

        await safe_reply_proxy(message, queue_confirmation(
            bot,
            guild_id=guild.id,
            author_id=author.id,
            channel_id=message.channel.id,
            summary=f"مسح إنذارات {target_member.mention}",
            run=_run_clear,
        ))
        return True

    if target_member and any(k in cmd_lower for k in ("كم انذار", "وريني انذارات", "سجل انذارات", "تحذيرات ")):
        if not (mistress or author.guild_permissions.moderate_members):
            await safe_reply_proxy(message, "⚡ لا تملك صلاحية عرض الإنذارات.")
            return True
        records = await bot.db.get_warnings(guild.id, target_member.id)
        if not records:
            await safe_reply_proxy(message, f"✅ سجل {target_member.mention} نظيف وما عليه أي إنذارات.")
            return True
        lines = [f"• `#{r['id']}` — **{r['reason']}** (بواسطة <@{r['moderator_id']}>)" for r in records[:10]]
        embed = discord.Embed(title=f"📋 إنذارات {target_member.display_name} ({len(records)})", description="\n".join(lines), color=0x2B2D31)
        await safe_reply_proxy(message, embed=embed)
        return True

    if target_member and any(k in cmd_lower for k in ("حذري", "حذريه", "انذري", "انذريه", "اعطيه انذار", "اعطيها انذار", "عطيه انذار", "وجهي انذار", "انذار ل", "تحذير ل")):
        if not (mistress or author.guild_permissions.moderate_members):
            await safe_reply_proxy(message, "⚡ لا تملك صلاحية توجيه الإنذارات.")
            return True
        ok_target, deny_target = can_moderate_member(author, target_member, guild)
        if not ok_target:
            await safe_reply_proxy(message, deny_target)
            return True
        rsn_m = re.search(r"(?:بسبب|لان|لأن|السبب|:)\s*(.+)$", cmd_body, re.IGNORECASE)
        rsn = rsn_m.group(1).strip() if rsn_m else "مخالفة قوانين السيرفر"
        total = await bot.db.add_warning(guild.id, target_member.id, author.id, rsn)
        await safe_reply_proxy(
            message,
            angel_spontaneous_confirm(author, "warn", f"⚠️ وجهت إنذاراً إلى {target_member.mention} — **السبب:** {rsn} (إجمالي إنذاراته: `{total}`)."),
        )
        await bot.send_modlog(guild, "⚠️ إنذار عضو", f"**العضو:** {target_member.mention}\n**السبب:** {rsn}\n**بواسطة:** {author.mention}")
        return True

    if any(k in cmd_lower for k in ("فكي الباند", "فك الباند", "فكي الحظر", "فك الحظر", "شيلي الباند", "الغي الحظر", "unban")):
        if not (mistress or author.guild_permissions.ban_members):
            await safe_reply_proxy(message, "⚡ لا تملك صلاحية فك الحظر.")
            return True
        id_m = re.search(r"\b(\d{17,20})\b", cmd_body)
        if id_m:
            uid = int(id_m.group(1))
            try:
                await guild.unban(discord.Object(id=uid), reason=f"Unbanned by {author}")
                await safe_reply_proxy(message, angel_spontaneous_confirm(author, "unban", f"🔓 فكيت الحظر عن الحساب `{uid}`."))
                await bot.send_modlog(guild, "🔓 فك حظر", f"**المعرف:** `{uid}`\n**بواسطة:** {author.mention}")
            except discord.NotFound:
                await safe_reply_proxy(message, "⚠️ هذا الحساب مو موجود في قائمة المحظورين.")
            return True
        target_name_q = re.sub(r"^.*(?:عن|من)\s+", "", cmd_lower).strip()
        if target_name_q:
            try:
                async for ban_entry in guild.bans(limit=200):
                    u = ban_entry.user
                    if target_name_q in u.name.lower() or (u.global_name and target_name_q in u.global_name.lower()):
                        await guild.unban(u, reason=f"Unbanned by {author}")
                        await safe_reply_proxy(message, angel_spontaneous_confirm(author, "unban", f"🔓 فكيت الحظر عن **{u}** (`{u.id}`)."))
                        return True
            except Exception:
                pass
        await safe_reply_proxy(message, "⚠️ اكتبي آيدي الشخص المحظور أو اسمه عشان أفك الباند عنه.")
        return True

    resolver = facade_attr("resolve_natural_target_member", resolve_natural_target_member)
    strict_mod_target = await resolver(bot, message, cmd_body, strict_target=True)

    if strict_mod_target and re.search(
        r"(?:^|\s)(?:فكي\s+الميوت|فك\s+الميوت|فكي\s+الكتم|فك\s+الكتم|شيل\s+الميوت|شيلي\s+الميوت|الغاء\s+الكتم|خليه\s+يتكلم|خليها\s+تتكلم|unmute|untimeout)(?:\s|$)",
        cmd_lower,
    ):
        if not (mistress or author.guild_permissions.moderate_members):
            await safe_reply_proxy(message, "⚡ لا تملك صلاحية فك الكتم.")
            return True
        ok_mod, deny_mod = can_moderate_member(author, strict_mod_target, guild)
        if not ok_mod:
            await safe_reply_proxy(message, deny_mod)
            return True
        try:
            await strict_mod_target.timeout(None, reason=f"Order by {author}")
            await safe_reply_proxy(message, angel_spontaneous_confirm(author, "untimeout", f"🔊 رفعت الكتم عن {strict_mod_target.mention}."))
            await bot.send_modlog(guild, "🔊 رفع الكتم", f"**العضو:** {strict_mod_target.mention}\n**بواسطة:** {author.mention}")
        except Exception:
            await safe_reply_proxy(message, "⚠️ رتبة هذا العضو أعلى من رتبتي.")
        return True

    if strict_mod_target and re.search(
        r"(?:^|\s)(?:ميوت|كتم|اكتمي|اكتميه|اكتميها|اسكتي|أسكتي|سكتي|سكتيه|سكتيها|تايم\s*اوت|صمت|mute|timeout)(?:\s|$)",
        cmd_lower,
    ):
        if not (mistress or author.guild_permissions.moderate_members):
            await safe_reply_proxy(message, "⚡ لا تملك صلاحية كتم الأعضاء.")
            return True
        ok_mod, deny_mod = can_moderate_member(author, strict_mod_target, guild)
        if not ok_mod:
            await safe_reply_proxy(message, deny_mod)
            return True
        minutes = parse_arabic_duration_minutes(cmd_lower, default_mins=10)
        try:
            await strict_mod_target.timeout(timedelta(minutes=minutes), reason=f"Order by {author}")
            await safe_reply_proxy(message, angel_spontaneous_confirm(author, "timeout", f"⏳ كتمت {strict_mod_target.mention} لمدة **{minutes} دقيقة**."))
            await bot.send_modlog(guild, "⏳ كتم عضو", f"**العضو:** {strict_mod_target.mention} (`{minutes}m`)\n**بواسطة:** {author.mention}")
        except Exception:
            await safe_reply_proxy(message, "⚠️ لا أستطيع كتم هذا العضو لأن رتبته أعلى من رتبتي.")
        return True

    if strict_mod_target and re.search(
        r"(?:^|\s)(?:اطردي|اطرديه|اطرديها|طرد|كيك|شوتي|شوتيه|طيري|طيريه|طلعيه\s+برا|انفي|انفيه|kick)(?:\s|$)",
        cmd_lower,
    ):
        if not (mistress or author.guild_permissions.kick_members):
            await safe_reply_proxy(message, "⚡ لا تملك صلاحية الطرد.")
            return True
        ok_mod, deny_mod = can_moderate_member(author, strict_mod_target, guild)
        if not ok_mod:
            await safe_reply_proxy(message, deny_mod)
            return True
        try:
            await strict_mod_target.kick(reason=f"Order by {author}")
            await safe_reply_proxy(message, angel_spontaneous_confirm(author, "kick", f"👢 طردت {strict_mod_target.display_name} من السيرفر."))
            await bot.send_modlog(guild, "👢 طرد عضو", f"**العضو:** {strict_mod_target.mention}\n**بواسطة:** {author.mention}")
        except Exception:
            await safe_reply_proxy(message, "⚠️ لا أستطيع طرد هذا العضو (رتبته أعلى من رتبتي).")
        return True

    if strict_mod_target and re.search(
        r"(?:^|\s)(?:بندي|بنديه|بنديها|احظري|احظريه|احظريها|حظر|بان|باند|ban)(?:\s|$)",
        cmd_lower,
    ):
        if not (mistress or author.guild_permissions.ban_members):
            await safe_reply_proxy(message, "⚡ لا تملك صلاحية الحظر.")
            return True
        ok_mod, deny_mod = can_moderate_member(author, strict_mod_target, guild)
        if not ok_mod:
            await safe_reply_proxy(message, deny_mod)
            return True

        async def _run_ban(confirm_message, _tid=strict_mod_target.id, _name=strict_mod_target.display_name, bot=bot):
            actor = confirm_message.author
            if not (is_mistress(actor) or getattr(actor.guild_permissions, "ban_members", False)):
                return "🚫 ما نفذت الحظر: صلاحيتك تغيّرت."
            target = await _fresh_target(guild, _tid)
            if target is None:
                return "⚠️ العضو لم يعد موجوداً."
            ok_inner, deny_inner = can_moderate_member(actor, target, guild)
            if not ok_inner:
                return deny_inner
            try:
                await target.ban(reason=f"Order by {actor} (confirmed)")
            except Exception:
                return "⚠️ لا أستطيع حظر هذا العضو (رتبته أعلى من رتبتي)."
            await bot.send_modlog(
                guild, "🔨 حظر عضو", f"**العضو:** {target.mention}\n**بواسطة:** {actor.mention}", color=discord.Color.red().value
            )
            return angel_spontaneous_confirm(actor, "ban", f"🔨 حظرت {_name} نهائياً.")

        await safe_reply_proxy(message, queue_confirmation(
            bot,
            guild_id=guild.id,
            author_id=author.id,
            channel_id=message.channel.id,
            summary=f"حظر {strict_mod_target.mention} نهائياً",
            run=_run_ban,
        ))
        return True

    if any(kw in cmd_lower for kw in ("امسحي", "احذفي", "نظفي", "طهري", "فرغي")) and (
        any(w in cmd_lower for w in ("رسالة", "رسائل", "رسايل", "الشات", "الروم", "المحادثة", "شات"))
        or re.search(r"\b\d+\b", cmd_lower)
    ):
        if not has_effective_perm(message.channel, author, manage_messages=True):
            await safe_reply_proxy(message, "⚡ لا تملك صلاحية مسح الرسائل.")
            return True
        text_no_mentions = re.sub(r"<@!?\d+>", "", cmd_lower)
        nums = [int(n) for n in re.findall(r"\b(\d+)\b", text_no_mentions)]
        amount = max(1, min(100, nums[0] if nums else 15))
        bots_only = any(b in cmd_lower for b in ("البوتات", "البوت", "bots"))
        if bots_only:
            check_fn = _is_bot_msg
        elif target_member:
            check_fn = _make_target_msg_check(target_member.id)
        else:
            check_fn = _is_any_msg

        async def _run_purge(confirm_message, _amount=amount, _check=check_fn, _keep=0 if (target_member or bots_only) else 1, bot=bot):
            actor = confirm_message.author
            if not has_effective_perm(confirm_message.channel, actor, manage_messages=True):
                return "🚫 ما نفذت المسح: صلاحيتك تغيّرت."
            try:
                deleted = await confirm_message.channel.purge(limit=_amount + 1, check=_check)
            except Exception:
                return "⚠️ أحتاج لصلاحية `Manage Messages` في هذه القناة."
            count_del = max(1, len(deleted) - _keep)
            await bot.send_modlog(
                guild, "🧹 مسح رسائل", f"**العدد:** `{count_del}` في {confirm_message.channel.mention}\n**بواسطة:** {actor.mention}"
            )
            return angel_spontaneous_confirm(actor, "purge", f"🧹 مسحت **{count_del}** رسالة.")

        scope = " من عضو محدد" if target_member else (" للبوتات" if bots_only else "")
        await safe_reply_proxy(message, queue_confirmation(
            bot,
            guild_id=guild.id,
            author_id=author.id,
            channel_id=message.channel.id,
            summary=f"مسح حتى {amount} رسالة{scope}",
            run=_run_purge,
        ))
        return True

    return None


async def _handle_channel_toggles_and_community(
    bot, message, author, guild: discord.Guild, mistress: bool, cmd_body: str, cmd_lower: str
) -> bool:
    ch_resolver = facade_attr("resolve_natural_text_channel", resolve_natural_text_channel)

    if any(kw in cmd_lower for kw in ("اخفي", "إخفي", "خبي")) and any(
        w in cmd_lower for w in ("الشات", "الروم", "القناة", "شات", "روم")
    ):
        if not (mistress or author.guild_permissions.manage_channels):
            await safe_reply_proxy(message, "⚡ لا تملك صلاحية إدارة القنوات.")
            return True
        target_ch = ch_resolver(guild, message) or message.channel
        if not await apply_default_channel_overwrite(author, guild, message, target_ch, view_channel=False):
            return True
        await safe_reply_proxy(message, angel_spontaneous_confirm(author, "channel", f"🙈 أخفيت {target_ch.mention} عن الأعضاء."))
        await bot.send_modlog(guild, "🙈 إخفاء قناة", f"تم إخفاء {target_ch.mention} بواسطة {author.mention}.")
        return True

    if any(kw in cmd_lower for kw in ("اظهري", "أظهري", "بيني", "افتحي رؤية")) and any(
        w in cmd_lower for w in ("الشات", "الروم", "القناة", "شات", "روم")
    ):
        if not (mistress or author.guild_permissions.manage_channels):
            await safe_reply_proxy(message, "⚡ لا تملك صلاحية إدارة القنوات.")
            return True
        target_ch = ch_resolver(guild, message) or message.channel
        if not await apply_default_channel_overwrite(author, guild, message, target_ch, view_channel=None):
            return True
        await safe_reply_proxy(message, angel_spontaneous_confirm(author, "channel", f"👁️ أظهرت {target_ch.mention} للجميع."))
        await bot.send_modlog(guild, "👁️ إظهار قناة", f"تم إظهار {target_ch.mention} بواسطة {author.mention}.")
        return True

    if any(kw in cmd_lower for kw in ("اقفلي", "قفلي", "اغلقي", "أغلقي", "سكري")) and (
        any(w in cmd_lower for w in ("الشات", "الروم", "القناة", "شات", "روم"))
        or cmd_lower in ("اقفلي", "قفلي", "قفل")
    ):
        if not (mistress or author.guild_permissions.manage_channels):
            await safe_reply_proxy(message, "⚡ لا تملك صلاحية قفل القنوات.")
            return True
        target_ch = ch_resolver(guild, message) or message.channel
        ok_ch, deny_ch = can_manage_channel(author, target_ch, guild)
        if not ok_ch:
            await safe_reply_proxy(message, deny_ch)
            return True
        try:
            await apply_default_channel_overwrite(author, guild, message, target_ch, send_messages=False)
            await safe_reply_proxy(message, angel_spontaneous_confirm(author, "channel", f"🔒 قفلت {target_ch.mention}."))
            await bot.send_modlog(guild, "🔒 قفل قناة", f"تم قفل {target_ch.mention} بواسطة {author.mention}.")
        except Exception:
            await safe_reply_proxy(message, "⚠️ لا أملك صلاحية إدارة القنوات هنا.")
        return True

    if any(kw in cmd_lower for kw in ("افتحي", "فكي قفل")) and (
        any(w in cmd_lower for w in ("الشات", "الروم", "القناة", "شات", "روم"))
        or cmd_lower in ("افتحي", "فكي القفل", "فتح")
    ):
        if not (mistress or author.guild_permissions.manage_channels):
            await safe_reply_proxy(message, "⚡ لا تملك صلاحية فتح القنوات.")
            return True
        target_ch = ch_resolver(guild, message) or message.channel
        ok_ch, deny_ch = can_manage_channel(author, target_ch, guild)
        if not ok_ch:
            await safe_reply_proxy(message, deny_ch)
            return True
        try:
            await apply_default_channel_overwrite(author, guild, message, target_ch, send_messages=None)
            await safe_reply_proxy(message, angel_spontaneous_confirm(author, "channel", f"🔓 فتحت {target_ch.mention}."))
            await bot.send_modlog(guild, "🔓 فتح قناة", f"تم فتح {target_ch.mention} بواسطة {author.mention}.")
        except Exception:
            await safe_reply_proxy(message, "⚠️ لا أملك صلاحية إدارة القنوات هنا.")
        return True

    if any(k in cmd_lower for k in ("سلو مود", "الوضع البطيء", "بطئي الشات", "slowmode")):
        if not (mistress or author.guild_permissions.manage_channels):
            return False
        ok_ch, deny_ch = can_manage_channel(author, message.channel, guild)
        if not ok_ch:
            await safe_reply_proxy(message, deny_ch)
            return True
        nums = [int(n) for n in re.findall(r"\b(\d+)\b", cmd_lower)]
        sec = 0 if any(u in cmd_lower for u in ("الغي", "شيل", "شيلي", "فك", "فكي", "وقفي")) else (nums[0] if nums else 5)
        await message.channel.edit(slowmode_delay=max(0, min(21600, sec)))
        await safe_reply_proxy(
            message,
            angel_spontaneous_confirm(author, "channel", "⚡ ألغيت الوضع البطيء." if sec == 0 else f"🐢 ضبطت الوضع البطيء على **{sec} ثانية**."),
        )
        return True

    ann_m = re.match(r"^(?:اعلني|أعلني|انشري\s+اعلان|انشري\s+إعلان)\s*(?:في\s+<#\d+>\s*)?:?\s*(.+)$", cmd_body, re.IGNORECASE | re.DOTALL)
    if ann_m and (mistress or author.guild_permissions.manage_guild):
        ann_txt = ann_m.group(1).strip()
        dest_ch = ch_resolver(guild, message) or message.channel
        if not has_effective_perm(dest_ch, author, view_channel=True, send_messages=True):
            await safe_reply_proxy(message, "🚫 لا تملك صلاحية عرض هذه القناة والإرسال فيها.")
            return True
        me = getattr(guild, "me", None)
        if me is not None:
            bot_perms = dest_ch.permissions_for(me)
            if not (bot_perms.view_channel and bot_perms.send_messages):
                await safe_reply_proxy(message, "🚫 لا أستطيع الإرسال في تلك القناة (أحتاج صلاحية العرض والإرسال).")
                return True
        embed = discord.Embed(title="📢 إعلان هام", description=ann_txt, color=0xD4AF37 if mistress else 0x2B2D31, timestamp=datetime.now(timezone.utc))
        await dest_ch.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
        if dest_ch.id != message.channel.id:
            await safe_reply_proxy(message, f"✅ نشرت الإعلان في {dest_ch.mention}.")
        return True

    return False


async def try_execute_natural_command(
    bot, message: discord.Message, clean_text: str, _depth: int = 0
) -> bool:
    """Route a natural-language Arabic/English message into validated Discord or bot actions."""
    author = message.author
    guild = message.guild
    mistress = is_mistress(author)

    cmd_body = re.sub(
        r"^(?:يا\s*)?(?:انجل|أنجل|إنجل|نجل|angel)[\s،,.!؟:]*",
        "",
        clean_text.strip(),
        flags=re.IGNORECASE,
    ).strip()

    fast = await _handle_greeting_fast_path(bot, message, author, guild, mistress, cmd_body)
    if fast is not None:
        return fast

    if _depth == 0 and "\n" not in cmd_body:
        sub_cmds = [s.strip() for s in _COMPOUND_CMD_SPLIT_RE.split(cmd_body) if s.strip()]
        if 1 < len(sub_cmds) <= 3:
            router_fn = facade_attr("try_execute_natural_command", try_execute_natural_command)
            any_executed = False
            for sub_c in sub_cmds:
                if await router_fn(bot, message, sub_c, _depth=1):
                    any_executed = True
            if any_executed:
                return True

    cmd_lower = normalize_arabic_text(cmd_body.lower())

    if await _handle_confirmation_reply(bot, message, author, guild, cmd_lower):
        return True
    if await _handle_pending_room_step(bot, message, author, guild, mistress, cmd_body, cmd_lower):
        return True
    if await _handle_memory_style_and_afk(bot, message, author, guild, cmd_body, cmd_lower):
        return True
    if await _handle_image_generation(bot, message, author, mistress, cmd_body, cmd_lower):
        return True

    resolver = facade_attr("resolve_natural_target_member", resolve_natural_target_member)
    target_member: Optional[discord.Member] = await resolver(bot, message, cmd_body)
    raw_mentions = [u for u in message.mentions if not bot.user or u.id != bot.user.id]
    target_user_any: Optional[discord.abc.User] = target_member or (raw_mentions[0] if raw_mentions else None)

    if await _handle_channel_summary_and_system(bot, message, author, guild, mistress, target_user_any, cmd_body, cmd_lower):
        return True

    if not guild:
        return False

    if await _handle_guild_info_and_config(bot, message, author, guild, mistress, target_member, cmd_body, cmd_lower):
        return True
    if await _handle_channels_and_roles(bot, message, author, guild, mistress, target_member, cmd_body, cmd_lower):
        return True
    moderation = await _handle_messages_warnings_and_moderation(bot, message, author, guild, mistress, target_member, cmd_body, cmd_lower)
    if moderation is not None:
        return moderation
    if await _handle_channel_toggles_and_community(bot, message, author, guild, mistress, cmd_body, cmd_lower):
        return True

    return False
