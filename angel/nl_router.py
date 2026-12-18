"""Safe member-level natural-language intents.

Moderation, admin, channel/role mutation, and model-suggested actions are slash-only
and never reachable from chat text. This module keeps only greeting, personal memory,
image generation, and channel summary/avatar requests, with their quota and ACL gates.
"""
import io
import random
import re
import time

import discord

from angel.config import can_read_history, is_mistress, logger, safe_reply
from angel.persona import normalize_arabic_text
from angel.quota import admit_ai_request, refund_guild_quota, refund_member_quota
from angel.slash_confirm import (
    CANCELLED,
    CONFIRMED,
    EXPIRED,
    WRONG_CHANNEL,
    take_confirmation,
)
from angel.summarize import analyze_channel_history_deep
from angel.text import ltr, split_message
from angel.ui import ArtStudioView

_WAKE_PREFIX = re.compile(r"^(?:يا\s*)?(?:انجل|أنجل|إنجل|نجل|angel)[\s،,.!؟:]*", re.IGNORECASE)
_GREETINGS = ("هلا", "اهلين", "أهلين", "هاي", "موجودة", "موجوده", "تسمعيني")
_PIN_RE = re.compile(
    r"^(?:تذكري|احفظي|ثبتي)"
    r"(?:\s+عندي|\s+عندك|\s+في\s+ذاكرتك|\s+دايما|\s+دائما|\s+دائماً)?"
    r"(?:\s+ان|\s+أن|\s+اني|\s+أني|\s*:)?\s+(.+)$",
    re.DOTALL,
)
_FORGET_RE = re.compile(
    r"^(?:انسي|إنسى|احذفي\s+من\s+ذاكرتك)\s+(?:كلمة|معلومة|سيرة)?\s*(.+)$",
    re.DOTALL,
)
_CLEAR_PHRASES = ("صفري ذاكرتي", "امسحي ذاكرتي", "امسحي سجل محادثتنا", "نسيتيني")
_STYLE_RE = re.compile(
    r"(?:خلي|غيري|اضبطي)\s+(?:اسلوبك|أسلوبك|طريقتك|مودك)\s*"
    r"(?:معي\s+)?(?:الى|إلى|لـ|يكون)?\s*"
    r"(واقعي|عفوي|طبيعي|مشاكس|مرح|دلع|دلوع|دافئ|حنون|مختصر|مباشر|بارد|حاد)"
)
_STYLE_MAP = {
    "واقعي": ("realistic", "واقعي وهادئ"),
    "عفوي": ("realistic", "عفوي"),
    "طبيعي": ("realistic", "طبيعي"),
    "مشاكس": ("playful", "مشاكس"),
    "مرح": ("playful", "مرح"),
    "دلع": ("playful", "دلوع"),
    "دلوع": ("playful", "دلوع"),
    "دافئ": ("warm", "دافئ"),
    "حنون": ("warm", "حنون"),
    "مختصر": ("concise", "مختصر"),
    "مباشر": ("concise", "مباشر"),
    "بارد": ("cold", "بارد"),
    "حاد": ("cold", "حاد"),
}
_IMAGE_RE = re.compile(
    r"^(?:انشئ|انشئي|أنشئي|ارسم|ارسمي|صمم|صممي|سوي|اعطيني|عطيني|ابغى|ابي)?"
    r"\s*(?:لي\s+)?(?:صورة|صوره|رسمة|رسمه|لوحة|لوحه)\s+(.+)$",
    re.DOTALL | re.IGNORECASE,
)
_SUMMARY_WORDS = (
    "لخصي", "ملخص", "اقرئي الشات", "اقري الشات", "وش صار في الشات",
    "ايش صار في الشات", "حللي الشات", "حللي المحادثة", "وش فاتني",
)
_AVATAR_WORDS = ("افتار", "أفتار", "افاتار", "صورة حساب", "صورتي", "افتاري", "avatar")


async def _handle_greeting_fast_path(bot, message, author, guild, mistress, cmd_body):
  lowered = normalize_arabic_text(cmd_body.lower())
  if cmd_body and lowered not in _GREETINGS:
    return None
  if getattr(message, "attachments", None):
    return False
  greetings = (
      ["هلا، وش في خاطرك؟", "أنا هني، سولفي لي.",
       "معك، وش بغيتي؟", "هلا والله، اسمعك."]
      if mistress
      else ["نعم؟ اختصر.", "أسمعك، وش عندك؟", "تفضل، وش بغيت؟"]
  )
  if guild:
    bot.active_chat_window[(message.channel.id, author.id)] = time.monotonic()
  await safe_reply(message, random.choice(greetings))
  return True


async def _handle_confirmation_reply(bot, message, author, guild, cmd_lower):
  if not guild:
    return False
  verdict, pending = take_confirmation(
      bot, guild_id=guild.id, author_id=author.id,
      channel_id=message.channel.id, text=cmd_lower,
  )
  if verdict == WRONG_CHANNEL:
    await safe_reply(message, "يجب تأكيد الإجراء في القناة نفسها التي طُلب فيها. تم إلغاؤه.")
    return True
  if verdict == EXPIRED:
    await safe_reply(message, "انتهت مهلة التأكيد، ولم يتم تنفيذ أي إجراء. أعد طلب الإجراء.")
    return True
  if verdict == CANCELLED:
    await safe_reply(message, "ألغيت الإجراء المعلّق.")
    return True
  if verdict != CONFIRMED:
    return False
  run = (pending or {}).get("run")
  if run is None:
    await safe_reply(message, "هذا التأكيد لم يعد مرتبطاً بإجراء صالح.")
    return True
  try:
    outcome = await run(message)
  except Exception as exc:
    logger.warning("Confirmed action failed: %s: %s", type(exc).__name__, exc)
    outcome = "تعذر تنفيذ الإجراء المؤكد. راجع السجل."
  await safe_reply(message, outcome)
  return True


async def _handle_memory_and_style(bot, message, author, cmd_body, cmd_lower):
  pin_match = _PIN_RE.match(cmd_body)
  if pin_match:
    fact_str = pin_match.group(1).strip()
    if len(fact_str) >= 3 and not any(
        w in fact_str for w in ("رسالة", "الرسالة", "الشات", "روم", "قوانين السيرفر", "معرفة السيرفر")
    ):
      await bot.db.pin_user_fact(author.id, fact_str)
      await safe_reply(message, f"حفظتها في ذاكرتي: **{fact_str}**")
      return True
  forget_match = _FORGET_RE.match(cmd_body)
  if forget_match:
    kw_forget = forget_match.group(1).strip()
    if kw_forget in ("كل شي", "كل شيء", "المحادثة", "السجل", "ذاكرتي"):
      await bot.db.clear_user_memory(message.channel.id, author.id)
      await safe_reply(message, "تم مسح سجل محادثتنا المؤقت، وسنبدأ من جديد.")
    elif kw_forget:
      await bot.db.forget_user_keyword(author.id, kw_forget)
      await safe_reply(message, f"تم مسح أي ذكر لـ **({kw_forget})** من ذاكرتي.")
    return True
  if any(p in cmd_lower for p in _CLEAR_PHRASES):
    await bot.db.clear_user_memory(message.channel.id, author.id)
    await safe_reply(message, "تم مسح سجل المحادثة المؤقت.")
    return True
  style_match = _STYLE_RE.search(cmd_lower)
  if style_match:
    chosen_st, st_word = _STYLE_MAP[style_match.group(1)]
    await bot.db.set_user_style(author.id, chosen_st)
    await safe_reply(message, f"تم تغيير أسلوب حديثي معك إلى **{st_word}**.")
    return True
  return False


async def _handle_image_generation(bot, message, author, mistress, cmd_body, cmd_lower):
  if any(w in cmd_lower for w in ("روم", "قناة", "شات", "رتبة", "افاتار", "افتار", "بروفايل")):
    return False
  img_match = _IMAGE_RE.match(cmd_body)
  if not img_match:
    return False
  art_prompt = img_match.group(1).strip()
  guild = getattr(message, "guild", None)
  allowed, deny_reason, charged = await admit_ai_request(
      bot, author, guild=guild,
      exempt_from_guild_quota=bool(mistress or is_mistress(author)),
  )
  if not allowed:
    await safe_reply(message, deny_reason)
    return True
  try:
    async with message.channel.typing():
      img_bytes, _ = await bot.ai.generate_image_bytes(art_prompt, user=author)
      caption = f"تم توليد الصورة: **{ltr(art_prompt)}**"
      image_file = discord.File(io.BytesIO(img_bytes), filename="angel_art.png")
      sent = await safe_reply(
          message, content=caption, file=image_file,
          view=ArtStudioView(art_prompt, bot, getattr(message.author, "id", 0)),
      )
      if sent is None:
        raise RuntimeError("reply delivery failed")
  except Exception as exc:
    logger.warning("image generation failed: %s: %s", type(exc).__name__, exc)
    if charged and guild is not None and getattr(guild, "id", None) is not None:
      await refund_guild_quota(bot.db, guild.id)
    await refund_member_quota(bot.quota, author, log=logger)
    await safe_reply(message, f"تعذر توليد الصورة: {ltr(str(exc))}")
  return True


async def _handle_channel_summary_and_avatar(bot, message, author, guild, mistress, cmd_body, cmd_lower):
  if any(w in cmd_lower for w in _SUMMARY_WORDS):
    if not can_read_history(message.channel, author):
      await safe_reply(message, f"تحتاج صلاحية {ltr('`Read Message History`')} في هذه القناة لتلخيصها.")
      return True
    now_m = time.monotonic()
    if not mistress:
      last_sum = bot.summarize_cooldowns.get(author.id)
      if last_sum is not None and now_m - last_sum < 120.0:
        await safe_reply(message, f"انتظر **{int(120.0 - (now_m - last_sum)) + 1} ثانية** قبل تلخيص آخر.")
        return True
      bot.summarize_cooldowns[author.id] = now_m
    allowed, deny_q, charged = await admit_ai_request(
        bot, author, guild=guild,
        exempt_from_guild_quota=bool(mistress or is_mistress(author)),
    )
    if not allowed:
      if not mistress and bot.summarize_cooldowns.get(author.id) == now_m:
        bot.summarize_cooldowns.pop(author.id, None)
      await safe_reply(message, deny_q)
      return True
    nums = [int(n) for n in re.findall(r"\b(\d+)\b", cmd_lower)]
    limit_msgs = nums[0] if nums else 100
    if not mistress:
      limit_msgs = min(limit_msgs, 200)
    async with message.channel.typing():
      try:
        report = await analyze_channel_history_deep(
            bot, message.channel, author, limit=limit_msgs, focus_query=cmd_body,
        )
        for chunk in split_message(report):
          sent = await safe_reply(message, chunk, untrusted=True)
          if sent is None:
            raise RuntimeError("reply delivery failed")
      except Exception as exc:
        logger.warning("channel summary failed: %s: %s", type(exc).__name__, exc)
        if charged and guild is not None and getattr(guild, "id", None) is not None:
          await refund_guild_quota(bot.db, guild.id)
        await refund_member_quota(bot.quota, author, log=logger)
        await safe_reply(message, "تعذر تلخيص المحادثة الآن.")
        return True
    return True
  if any(w in cmd_lower for w in _AVATAR_WORDS):
    target = author
    for mentioned in getattr(message, "mentions", None) or []:
      if getattr(mentioned, "id", None) != getattr(getattr(bot, "user", None), "id", None):
        target = mentioned
        break
    avatar = getattr(target, "display_avatar", None)
    if avatar is not None:
      avatar = avatar.with_size(1024) if hasattr(avatar, "with_size") else avatar
      embed = discord.Embed(title=f"{getattr(target, 'display_name', '')}", color=0x2B2D31)
      embed.set_image(url=avatar.url)
      await safe_reply(message, embed=embed)
      return True
  return False


async def try_execute_natural_command(bot, message, clean_text: str, _depth: int = 0) -> bool:
  """Run only safe member-level chat intents; unknown text falls through to AI chat."""
  author = message.author
  guild = getattr(message, "guild", None)
  mistress = is_mistress(author)
  cmd_body = _WAKE_PREFIX.sub("", (clean_text or "").strip(), count=1).strip()
  handled = await _handle_greeting_fast_path(bot, message, author, guild, mistress, cmd_body)
  if handled is not None:
    return handled
  cmd_lower = normalize_arabic_text(cmd_body.lower())
  if await _handle_confirmation_reply(bot, message, author, guild, cmd_lower):
    return True
  if await _handle_memory_and_style(bot, message, author, cmd_body, cmd_lower):
    return True
  if await _handle_image_generation(bot, message, author, mistress, cmd_body, cmd_lower):
    return True
  return await _handle_channel_summary_and_avatar(
      bot, message, author, guild, mistress, cmd_body, cmd_lower,
  )


__all__ = ["try_execute_natural_command"]
