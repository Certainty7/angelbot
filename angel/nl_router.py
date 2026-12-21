"""Deterministic Arabic/English chat commands and safe member-level intents.

Model output is never parsed as commands: only this local parser can trigger an action, and
every mutation goes through `ActionService` with its own permission and hierarchy checks.
Destructive actions queue behind the 60-second button/typed confirmation gate; reversible
channel and timeout actions offer a 60-second undo button.
"""
import io
import random
import re
import time
from datetime import timedelta
from typing import Any, Optional

import discord

from angel.actions import ActionService
from angel.config import can_read_history, is_mistress, logger, safe_reply
from angel.persona import normalize_arabic_text
from angel.slash_confirm import (
    CANCELLED,
    CONFIRMED,
    EXPIRED,
    WRONG_CHANNEL,
    ActionConfirmView,
    UndoActionView,
    queue_confirmation,
    take_confirmation,
)
from angel.summarize import analyze_channel_history_deep
from angel.text import ltr, split_message
from angel.ui import ArtStudioView

_WAKE_PREFIX = re.compile(r"^(?:يا\s*)?(?:انجلي|أنجلي|إنجلي|انجل|أنجل|إنجل|نجل|angel)[\s،,.!؟:]*", re.IGNORECASE)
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

# --- Arabic normalization and number/duration parsing ---------------------
_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
_NUMBER_WORDS = {
    "صفر": 0, "واحد": 1, "واحده": 1, "وحده": 1, "اثنين": 2, "اثنان": 2, "ثنتين": 2,
    "ثلاث": 3, "ثلاثه": 3, "اربع": 4, "اربعه": 4, "خمس": 5, "خمسه": 5,
    "ست": 6, "سته": 6, "سبع": 7, "سبعه": 7, "ثمان": 8, "ثمانيه": 8,
    "تسع": 9, "تسعه": 9, "عشر": 10, "عشره": 10, "عشرين": 20, "ثلاثين": 30,
    "اربعين": 40, "خمسين": 50, "ستين": 60, "سبعين": 70, "ثمانين": 80, "تسعين": 90,
    "ميه": 100, "مية": 100, "مايه": 100, "ميتين": 200, "مئتين": 200,
    "خمسميه": 500, "خمسمية": 500, "خمسمايه": 500,
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "twenty": 20, "thirty": 30, "forty": 40,
    "fifty": 50, "hundred": 100, "two hundred": 200, "five hundred": 500,
}
_MENTION_RE = re.compile(r"<@!?(\d+)>")
_ROLE_MENTION_RE = re.compile(r"<@&(\d+)>")
_CHANNEL_MENTION_RE = re.compile(r"<#(\d+)>")
_ID_RE = re.compile(r"\b(\d{15,25})\b")

# Token-aware intent patterns: Arabic word boundaries keep casual words such as
# تعبان / اليابان / اسلوبك / ماسكتم / سكته / سلوك from triggering moderation.
_REMOVE_VERBS = r"(?:فك|فكي|ارفع|ارفعي|رفع|رفعي|الغ|الغي|شيل|شيلي|ازل|ازيلي)"
_DELETE_VERB_RE = re.compile(
    r"(?<!\w)(?:امسح|امسحي|مسح|احذف|احذفي|شيل|شيلي|نظف|نظفي|ازل|ازيلي|clear|delete|clean)(?!\w)"
)
_UNBAN_RE = re.compile(
    r"(?<!\w)unban(?!\w)"
    rf"|(?<!\w){_REMOVE_VERBS}\s+(?:ال)?(?:حظر|باند|بان)(?!\w)"
)
_WARNINGS_NOUN_RE = re.compile(
    r"(?<!\w)(?:ال)?(?:تحذيرات|انذارات|انذاراته|تحذيراته)(?!\w)"
    r"|(?<!\w)(?:warnings|warns)(?!\w)"
)
_WARN_WORD_RE = re.compile(
    r"(?<!\w)(?:حذر|حذري|انذر|انذري|انذار)(?!\w)"
    r"|(?<!\w)warns?(?!\w)"
)
_CLEAR_WARNINGS_RE = re.compile(r"(?<!\w)clear[\s_]+warnings(?!\w)", re.IGNORECASE)
_ROLE_WORD_RE = re.compile(
    r"(?<!\w)(?:(?:ال)?(?:رتبه|رتب)|رول|roles?)(?!\w)"
)
_ROLE_REMOVE_RE = re.compile(
    r"(?<!\w)(?:شل|شيل|شيلي|ازل|ازيلي|احذف|احذفي|اسحب|اسحبي|انزع|انزعي|remove|take)(?!\w)"
)
_ROLE_ADD_RE = re.compile(
    r"(?<!\w)(?:اعط|اعطي|اعطيني|عطي|اضف|اضيفي|منح|امنحي|give|add)(?!\w)"
)
_PURGE_VERB_RE = re.compile(
    r"(?<!\w)(?:امسح|امسحي|مسح|احذف|احذفي|شيل|شيلي|نظف|نظفي|ازل|ازيلي|clean|delete|clear)(?!\w)"
)
_PURGE_OBJECT_RE = re.compile(
    r"(?<!\w)(?:(?:ال)?(?:رسائل|رسايل|رساله|رسالات|مسج|شات)|messages?)(?!\w)"
)
_PURGE_CLEAR_RE = re.compile(r"(?<!\w)purge(?!\w)")
_KICK_RE = re.compile(
    r"(?<!\w)(?:kick|اطرد|اطردي|اطرديه|طرد|طردي|كيك)(?!\w)"
)
_BAN_RE = re.compile(
    r"(?<!\w)(?:ban|احظر|احظري|بند|بندي|بنديه)(?!\w)"
    r"|(?<!\w)(?:ال)?(?:حظر|حظري|باند)(?!\w)"
)
_SLOWMODE_RE = re.compile(
    r"(?<!\w)(?:slow\s*mode|slowmode)(?!\w)"
    r"|(?<!\w)سلو(?:\s*مود)?(?!\w)"
    r"|(?<!\w)(?:ال)?بطي(?:ء)?(?!\w)"
)
_MUSIC_STOP_RE = re.compile(
    r"(?<!\w)(?:stop\s*music|music\s*stop)(?!\w)"
    r"|(?<!\w)(?:ايقاف|ايقافي|وقف|وقفي|اوقف|اوقفي)\s+(?:ال)?(?:موسيقي|اغاني|اغنيه|صوت)(?!\w)"
    r"|(?<!\w)(?:اطلع|اطلعي|اخرج|اخرجي|طلع|طلعي)\s+من\s+(?:ال)?روم(?!\w)"
)
_MUSIC_SKIP_RE = re.compile(r"(?<!\w)(?:تخطي|سكيب|skip)(?!\w)")
_MUSIC_QUEUE_RE = re.compile(
    r"(?<!\w)(?:قائمه\s+التشغيل|قائمه\s+الاغاني|طابور\s+الموسيقي|music\s+queue|queue|playlist)(?!\w)"
)
_OWNER_SILENCE_RE = re.compile(
    r"(?<!\w)(?:اسكتي|صمتي|انصتي)(?!\w)"
    r"|(?<!\w)كتمي\s+(?:نفسك|انجل)(?!\w)"
    r"|(?<!\w)(?:silence\s+angel|angel\s+silence)(?!\w)"
)
_OWNER_UNSILENCE_RE = re.compile(
    r"(?<!\w)(?:تكلمي|unsilence)(?!\w)"
    r"|(?<!\w)ارجعي\s+تكلمي(?!\w)"
    r"|(?<!\w)الغي\s+الكتم\s+عنك(?!\w)"
    r"|(?<!\w)قولي\s+تكلمي(?!\w)"
)
_UNTIMEOUT_RE = re.compile(
    r"(?<!\w)(?:unmute|untimeout|un\s+timeout)(?!\w)"
    rf"|(?<!\w){_REMOVE_VERBS}\s+(?:(?:ال)?(?:كتم|ميوت|تايم\s*اوت|تايموت)|timeout|mute)(?!\w)"
)
_TIMEOUT_RE = re.compile(
    r"(?<!\w)(?:timeout|mute)(?!\w)"
    r"|(?<!\w)(?:ال)?(?:كتم|كتمي|اكتم|اكتمي|اسكت|اسكتي|ميوت|تايموت)(?!\w)"
    r"|(?<!\w)تايم\s*اوت(?!\w)"
)
_CHANNEL_OBJ = r"(?<!\w)(?:(?:ال)?(?:قناه|روم|شات)|channels?)(?!\w)"
_UNLOCK_CHANNEL_RE = re.compile(
    r"(?<!\w)(?:unlock|انلوك)(?!\w)"
    rf"|(?<!\w)(?:افتح|افتحي|فتح|فتحي)(?!\w).*?{_CHANNEL_OBJ}"
    rf"|(?<!\w){_REMOVE_VERBS}\s+(?:ال)?قفل\s+{_CHANNEL_OBJ}"
)
_LOCK_CHANNEL_RE = re.compile(
    r"(?<!\w)lock(?!\w)"
    rf"|(?<!\w)(?:اقفل|اقفلي|قفل|قفلي|سكر|سكري)(?!\w).*?{_CHANNEL_OBJ}"
)


def normalize_command_text(text: str) -> str:
  """Fold alef/teh-marbuta/yaa, diacritics, tatweel and Arabic-Indic digits."""
  out = normalize_arabic_text(text or "").translate(_AR_DIGITS)
  out = out.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ة", "ه").replace("ى", "ي")
  out = re.sub(r"[‌‍]", "", out)
  return re.sub(r"\s+", " ", out).strip()


def _strip_markup(text: str) -> str:
  text = _MENTION_RE.sub(" ", text)
  text = _ROLE_MENTION_RE.sub(" ", text)
  text = _CHANNEL_MENTION_RE.sub(" ", text)
  return re.sub(r"\s+", " ", text).strip()


def _extract_number(text: str) -> Optional[int]:
  clean = _strip_markup(text)
  m = re.search(r"\b(\d{1,4})\b", clean)
  if m:
    return int(m.group(1))
  for word, value in sorted(_NUMBER_WORDS.items(), key=lambda kv: -len(kv[0])):
    if re.search(rf"(?<!\w){re.escape(word)}(?!\w)", clean):
      return value
  return None


def parse_duration_seconds(text: str) -> Optional[int]:
  """Parse Arabic/English durations such as '10 دقايق', 'نص ساعة', '30m'."""
  norm = normalize_command_text(text)
  if re.search(r"(?:نص|نصف)\s*ساعه", norm):
    return 1800
  unit_seconds = {
      "ثانيه": 1, "ثواني": 1, "ثوان": 1, "ثوانى": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1, "s": 1,
      "دقيقه": 60, "دقايق": 60, "دقائق": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60, "m": 60,
      "ساعه": 3600, "ساعات": 3600, "hour": 3600, "hours": 3600, "hr": 3600, "hrs": 3600, "h": 3600,
      "يوم": 86400, "ايام": 86400, "day": 86400, "days": 86400, "d": 86400,
      "اسبوع": 604800, "اسابيع": 604800, "week": 604800, "weeks": 604800, "w": 604800,
  }
  unit_pattern = "|".join(sorted((re.escape(u) for u in unit_seconds), key=len, reverse=True))
  # "10m" / "10 m"
  m = re.search(r"(\d+)\s*(" + unit_pattern + r")(?![a-z])", norm)
  if m:
    return int(m.group(1)) * unit_seconds[m.group(2)]
  # Arabic number words before unit
  word_pattern = "|".join(sorted((re.escape(w) for w in _NUMBER_WORDS if _NUMBER_WORDS[w] > 0), key=len, reverse=True))
  m = re.search(r"(?<!\w)(" + word_pattern + r")\s+(" + unit_pattern + r")(?!\w)", norm)
  if m:
    return _NUMBER_WORDS[m.group(1)] * unit_seconds[m.group(2)]
  # bare unit means one unit
  m = re.search(r"(?<!\w)(" + unit_pattern + r")(?!\w)", norm)
  if m:
    return unit_seconds[m.group(1)]
  return None


def _mentions(message: Any) -> list[int]:
  out = []
  for user in getattr(message, "mentions", None) or []:
    uid = getattr(user, "id", None)
    if uid and uid not in out:
      out.append(uid)
  for match in _MENTION_RE.finditer(str(getattr(message, "content", "") or "")):
    uid = int(match.group(1))
    if uid not in out:
      out.append(uid)
  bot_id = getattr(getattr(message, "_bot_user", None), "id", None)
  if bot_id in out:
    out.remove(bot_id)
  return out


def _mentioned_target_id(message: Any) -> Optional[int]:
  client_user = getattr(getattr(message, "client", None), "user", None)
  bot_id = getattr(client_user, "id", None)
  for user in getattr(message, "mentions", None) or []:
    if getattr(user, "id", None) != bot_id:
      return user.id
  replied = getattr(message, "replied_user", None)
  if replied is None:
    ref = getattr(message, "reference", None)
    resolved = getattr(ref, "resolved", None)
    replied = getattr(resolved, "author", None)
  if replied is not None and getattr(replied, "id", None) != bot_id:
    return replied.id
  for uid in _mentions(message):
    if uid != bot_id:
      return uid
  content = _strip_markup(str(getattr(message, "content", "") or ""))
  m = _ID_RE.search(content)
  return int(m.group(1)) if m else None


def _role_target(message: Any, guild: Any, cmd_body: str, cmd_norm: str) -> Optional[Any]:
  if guild is None:
    return None
  for role in getattr(message, "role_mentions", None) or []:
    return role
  for match in _ROLE_MENTION_RE.finditer(cmd_body):
    role = guild.get_role(int(match.group(1)))
    if role is not None:
      return role
  roles = list(getattr(guild, "roles", []) or [])
  for role in sorted(roles, key=lambda r: -len(str(getattr(r, "name", "")))):
    name = normalize_command_text(str(getattr(role, "name", "")))
    if name and len(name) >= 2 and re.search(rf"(?<!\w){re.escape(name)}(?!\w)", cmd_norm):
      return role
  return None


def _channel_target(message: Any, guild: Any) -> Any:
  content = str(getattr(message, "content", "") or "")
  m = _CHANNEL_MENTION_RE.search(content)
  if m and guild is not None:
    ch = guild.get_channel(int(m.group(1)))
    if ch is not None:
      return ch
  return message.channel


async def _resolve_member(guild: Any, user_id: Optional[int]) -> Optional[Any]:
  if guild is None or user_id is None:
    return None
  member = guild.get_member(int(user_id))
  if member is not None:
    return member
  fetch = getattr(guild, "fetch_member", None)
  if fetch is None:
    return None
  try:
    return await fetch(int(user_id))
  except Exception:  # noqa: BLE001 - member may have left
    return None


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
  view = (pending or {}).get("view")
  if view is not None:
    try:
      view._finish()
    except Exception:  # noqa: BLE001
      pass
  revalidate = (pending or {}).get("revalidate")
  if revalidate is not None:
    try:
      allowed, why = await revalidate()
    except Exception as exc:  # noqa: BLE001
      logger.warning("confirm revalidation failed: %s: %s", type(exc).__name__, exc)
      allowed, why = False, "تعذر التحقق من الصلاحيات الآن، ولم يُنفَّذ أي إجراء."
    if not allowed:
      await safe_reply(message, why or "لم تعد الصلاحية متاحة، ولم يُنفَّذ أي إجراء.")
      return True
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
      await safe_reply(message, f"حفظتها في ذاكرتي: **{fact_str}**", untrusted=True)
      return True
  forget_match = _FORGET_RE.match(cmd_body)
  if forget_match:
    kw_forget = forget_match.group(1).strip()
    if kw_forget in ("كل شي", "كل شيء", "المحادثة", "السجل", "ذاكرتي"):
      await bot.db.clear_user_memory(message.channel.id, author.id)
      await safe_reply(message, "تم مسح سجل محادثتنا المؤقت، وسنبدأ من جديد.")
    elif kw_forget:
      await bot.db.forget_user_keyword(author.id, kw_forget)
      await safe_reply(message, f"تم مسح أي ذكر لـ **({kw_forget})** من ذاكرتي.", untrusted=True)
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


def _has(text: str, *needles: str) -> bool:
  return any(n in text for n in needles)


def parse_action(message: Any, cmd_body: str) -> Optional[dict]:
  """Return a deterministic action descriptor, or None to fall through to chat."""
  raw_norm = normalize_command_text(cmd_body)
  if not raw_norm:
    return None
  norm = _strip_markup(raw_norm)
  content = str(getattr(message, "content", "") or "")
  target_id = _mentioned_target_id(message)
  guild = getattr(message, "guild", None)

  # unban before ban (imperative forms like رفعي/فكي الحظر and الباند included)
  if _UNBAN_RE.search(norm):
    uid = target_id
    if uid is None:
      m = _ID_RE.search(content)
      uid = int(m.group(1)) if m else _extract_number(norm)
    return {"action": "unban", "user_id": uid}

  # warnings listing before warning/clear warnings
  if _WARNINGS_NOUN_RE.search(norm) and not _DELETE_VERB_RE.search(norm):
    return {"action": "warnings", "user_id": target_id}
  if _CLEAR_WARNINGS_RE.search(norm) or (
      _DELETE_VERB_RE.search(norm)
      and (_WARN_WORD_RE.search(norm) or _WARNINGS_NOUN_RE.search(norm))
  ):
    return {"action": "clear_warnings", "user_id": target_id}
  if _WARN_WORD_RE.search(norm) and not _WARNINGS_NOUN_RE.search(norm):
    return {"action": "warn", "user_id": target_id, "reason": _extract_reason(cmd_body)}

  # roles
  if _ROLE_WORD_RE.search(norm):
    role = _role_target(message, guild, cmd_body, raw_norm)
    if _ROLE_REMOVE_RE.search(norm):
      return {"action": "remove_role", "user_id": target_id, "role": role}
    if _ROLE_ADD_RE.search(norm):
      return {"action": "add_role", "user_id": target_id, "role": role}

  # purge
  if _PURGE_CLEAR_RE.search(norm) or (
      _PURGE_VERB_RE.search(norm)
      and _PURGE_OBJECT_RE.search(norm)
      and not _has(norm, "ذاكرتي", "ذاكرتك", "سجل محادثتنا")
  ):
    limit = _extract_number(norm)
    if limit is None:
      limit = 50
    limit = max(1, min(500, int(limit)))
    include_pinned = _has(norm, "مثبته", "مثبته", "pinned", "مع المثبت")
    return {"action": "purge", "user_id": target_id, "limit": limit,
            "include_pinned": include_pinned, "channel": _channel_target(message, guild)}

  if _KICK_RE.search(norm):
    return {"action": "kick", "user_id": target_id, "reason": _extract_reason(cmd_body)}
  if _BAN_RE.search(norm):
    return {"action": "ban", "user_id": target_id, "reason": _extract_reason(cmd_body)}

  # slowmode before lock/unlock channel checks
  if _SLOWMODE_RE.search(norm):
    seconds = parse_duration_seconds(cmd_body)
    cancel = _has(norm, "الغي", "شيل", "اوقف", "بدون", "off", "clear") or bool(
        re.search(r"(?<!\d)0(?!\d)", norm)
    )
    if cancel:
      seconds = 0
    elif seconds is None:
      seconds = 10
    return {"action": "slowmode", "seconds": max(0, min(21600, int(seconds))),
            "channel": _channel_target(message, guild)}

  if _MUSIC_STOP_RE.search(norm) or norm in ("ايقاف", "اوقفي", "وقفي", "stop"):
    return {"action": "music_stop"}
  if _MUSIC_SKIP_RE.search(norm):
    return {"action": "music_skip"}
  if _MUSIC_QUEUE_RE.search(norm) or norm in ("القائمه", "قائمه", "القائمة"):
    return {"action": "music_queue"}
  m_play = re.match(r"^(?:شغل|شغلي|play)\s+(.+)$", cmd_body.strip(), re.DOTALL | re.IGNORECASE)
  if m_play:
    query = m_play.group(1).strip()
    if query and not _has(normalize_command_text(query), "قائمه التشغيل", "playlist"):
      return {"action": "music_play", "query": query}

  # timeout/untimeout
  if _OWNER_SILENCE_RE.search(norm) or norm in ("اسكتي", "انصتي"):
    return {"action": "owner_silence"}
  if _OWNER_UNSILENCE_RE.search(norm):
    return {"action": "owner_unsilence"}
  if _UNTIMEOUT_RE.search(norm):
    return {"action": "untimeout", "user_id": target_id}
  if _TIMEOUT_RE.search(norm):
    seconds = parse_duration_seconds(cmd_body) or 600
    seconds = max(1, min(40320 * 60, int(seconds)))
    return {"action": "timeout", "user_id": target_id, "seconds": seconds,
            "reason": _extract_reason(cmd_body)}

  # lock/unlock channel (unlock first because "unlock" contains "lock")
  if _UNLOCK_CHANNEL_RE.search(norm):
    return {"action": "unlock", "channel": _channel_target(message, guild)}
  if _LOCK_CHANNEL_RE.search(norm):
    return {"action": "lock", "channel": _channel_target(message, guild)}
  return None


def _extract_reason(cmd_body: str) -> str:
  text = _strip_markup(re.sub(r"\s+", " ", (cmd_body or "").strip()))
  parts = text.split(" ", 1)
  if len(parts) < 2:
    return "بدون سبب"
  rest = parts[1].strip()
  return rest[:300] or "بدون سبب"


def _precheck(action: str, service: ActionService, actor: Any, guild: Any, channel: Any,
              member: Any, role: Any) -> tuple[bool, str]:
  checks = {
      "purge": ["manage_messages"],
      "kick": ["kick_members"],
      "ban": ["ban_members"],
      "unban": ["ban_members"],
      "clear_warnings": ["moderate_members"],
      "warnings": ["moderate_members"],
      "warn": ["moderate_members"],
      "timeout": ["moderate_members"],
      "untimeout": ["moderate_members"],
      "remove_role": ["manage_roles"],
      "add_role": ["manage_roles"],
      "lock": ["manage_channels"],
      "unlock": ["manage_channels"],
      "slowmode": ["manage_channels"],
      "owner_silence": [],
      "owner_unsilence": [],
  }
  for perm in checks.get(action, []):
    target_channel = channel if action in ("purge", "lock", "unlock", "slowmode") else None
    if not service.has_perm(actor, guild, perm, target_channel):
      return False, f"عذراً، ما عندك صلاحية `{perm}` لتنفيذ هذا الإجراء."
  if action in ("owner_silence", "owner_unsilence") and not service.is_owner(actor):
    return False, "عذراً، هذا الإجراء خاص بصاحبة البوت فقط."
  if member is not None and role is not None and action in ("add_role", "remove_role"):
    ok, why = service.can_moderate(actor, member, guild)
    if not ok:
      return False, why
    ok, why = service.can_assign(actor, role, guild)
    if not ok:
      return False, why
  elif member is not None and action in (
      "kick", "ban", "clear_warnings", "warn", "timeout", "untimeout", "add_role", "remove_role"
  ):
    ok, why = service.can_moderate(actor, member, guild)
    if not ok:
      return False, why
  return True, ""


async def _music_action(bot, message, parsed: dict) -> Optional[str]:
  cog = bot.get_cog("Music") if hasattr(bot, "get_cog") else None
  engine = getattr(cog, "engine", None)
  guild = getattr(message, "guild", None)
  if engine is None or guild is None:
    return "ميزة الموسيقى غير متاحة الآن."
  action = parsed["action"]
  try:
    if action in ("music_stop", "music_skip"):
      voice = getattr(guild, "voice_client", None)
      voice_ch = getattr(voice, "channel", None) if voice is not None else None
      caller_ch = getattr(getattr(message.author, "voice", None), "channel", None)
      perms = getattr(message.author, "guild_permissions", None)
      can_override = is_mistress(message.author) or bool(
          getattr(perms, "administrator", False)
          or getattr(perms, "manage_channels", False)
          or getattr(perms, "move_members", False)
      )
      if not can_override:
        if voice_ch is not None:
          caller_id = getattr(caller_ch, "id", None)
          voice_id = getattr(voice_ch, "id", None)
          if caller_id is None or caller_id != voice_id:
            return "يجب أن تكون في نفس القناة الصوتية للتحكم بالموسيقى."
        elif caller_ch is None:
          return "ادخل القناة الصوتية أولاً للتحكم بالموسيقى."
    if action == "music_stop":
      await engine.stop(guild)
      return "تم إيقاف الموسيقى."
    if action == "music_skip":
      track = await engine.skip(guild)
      return "تم تخطي المقطع." if track else "لا يوجد مقطع حالي."
    if action == "music_queue":
      state = engine.state(guild.id)
      tracks = list(getattr(state, "tracks", []) or [])
      if not tracks:
        return "قائمة التشغيل فارغة."
      return "قائمة التشغيل:\n" + "\n".join(f"{i + 1}. {getattr(t, 'title', t)}" for i, t in enumerate(tracks[:10]))
    if action == "music_play":
      voice_state = getattr(message.author, "voice", None)
      voice_channel = getattr(voice_state, "channel", None)
      if voice_channel is None:
        return "ادخل القناة الصوتية أولاً للتشغيل."
      track, extra, _total = await engine.resolve_play_plan(parsed["query"], message.author)
      await engine.ensure_connected(voice_channel)
      cancel = getattr(engine, "cancel_pending_leave", None)
      if cancel is not None:
        cancel(guild.id)
      state = engine.state(guild.id)
      if len(getattr(state, "tracks", []) or []) >= 50:
        return "قائمة التشغيل ممتلئة."
      if hasattr(state, "text_channel_id") and getattr(message, "channel", None) is not None:
        try:
          state.text_channel_id = message.channel.id
        except Exception:
          pass
      state.add(track)
      if extra:
        bg = getattr(engine, "enqueue_many_background", None)
        if bg is not None:
          bg(voice_channel, extra, message.author, max_queue=50)
      await engine.start(guild)
      return f"تم تشغيل: **{getattr(track, 'title', parsed['query'])}**"
  except Exception as exc:  # noqa: BLE001
    logger.warning("natural music failed: %s: %s", type(exc).__name__, exc)
    return "تعذر تنفيذ أمر الموسيقى الآن."
  return "لم أفهم أمر الموسيقى."


async def _handle_action(bot, message, actor: Any, guild: Any, mistress: bool,
                         parsed: dict) -> bool:
  action = parsed["action"]
  service = ActionService(bot)
  channel = parsed.get("channel") or message.channel
  user_id = parsed.get("user_id")
  member = await _resolve_member(guild, user_id) if user_id is not None else None

  if action.startswith("music_"):
    await safe_reply(message, await _music_action(bot, message, parsed) or "تعذر.")
    return True

  role = parsed.get("role")
  if action in ("add_role", "remove_role") and role is None:
    await safe_reply(message, "حدد الرتبة المطلوبة (منشن الرتبة أو اسمها).")
    return True

  if action in ("kick", "ban", "warn", "warnings", "clear_warnings", "timeout", "untimeout") and member is None:
    await safe_reply(message, "حدد العضو المطلوب (منشن أو ID أو ردّ على رسالته).")
    return True
  if action in ("add_role", "remove_role") and member is None:
    await safe_reply(message, "حدد العضو المطلوب (منشن أو ID أو ردّ على رسالته).")
    return True
  if action == "unban" and user_id is None:
    await safe_reply(message, "حدد ID العضو المطلوب رفع الحظر عنه.")
    return True

  ok, why = _precheck(action, service, actor, guild, channel, member, role)
  if not ok:
    await safe_reply(message, why)
    return True

  if action in ("owner_silence", "owner_unsilence"):
    from angel import guard
    silent = action == "owner_silence"
    channel_id = getattr(message.channel, "id", 0)
    await guard.set_silent(guild.id if guild else 0, channel_id, silent, getattr(actor, "id", 0))
    await safe_reply(message, "تم كتمي في هذه القناة." if silent else "تم إلغاء الكتم عني في هذه القناة.")
    return True

  # Destructive actions: confirm button + typed confirmation.
  if action in ("purge", "kick", "ban", "unban", "clear_warnings", "remove_role"):
    if action == "purge":
      summary = f"مسح **{parsed['limit']}** رسالة من {getattr(channel, 'mention', channel)}"
      if member is not None:
        summary += f" لعضو **{getattr(member, 'display_name', member)}**"
      if parsed.get("include_pinned"):
        summary += " (مع المثبتة)"
    elif action == "kick":
      summary = f"طرد **{getattr(member, 'display_name', member)}**"
    elif action == "ban":
      summary = f"حظر **{getattr(member, 'display_name', member)}**"
    elif action == "unban":
      summary = f"رفع الحظر عن **{user_id}**"
    elif action == "clear_warnings":
      summary = f"مسح تحذيرات **{getattr(member, 'display_name', member)}**"
    else:
      summary = f"إزالة رتبة **{role}** من **{getattr(member, 'display_name', member)}**"

    async def _fresh_actor(_origin: Any = None) -> Optional[Any]:
      resolved = await _resolve_member(guild, actor.id)
      if resolved is not None:
        return resolved
      if _origin is not None:
        origin_actor = getattr(_origin, "author", None) or getattr(_origin, "user", None)
        if origin_actor is not None and getattr(origin_actor, "id", None) == actor.id and (
            isinstance(origin_actor, discord.Member) or is_mistress(origin_actor)
        ):
          return origin_actor
      return actor if is_mistress(actor) else None

    async def run(_origin: Any) -> str:
      fresh_actor = await _fresh_actor(_origin)
      if fresh_actor is None:
        return "تعذر التحقق من عضويتك وصلاحياتك في السيرفر."
      fresh_member = await _resolve_member(guild, user_id) if user_id is not None else None
      fresh_role = role
      if role is not None and guild is not None:
        getter = getattr(guild, "get_role", None)
        if getter is not None:
          fresh_role = getter(getattr(role, "id", role))
      if action == "purge":
        outcome = await service.purge(
            channel, actor=fresh_actor, guild=guild, limit=parsed["limit"],
            member_id=user_id, include_pinned=parsed.get("include_pinned", False),
        )
      elif action == "kick":
        if fresh_member is None:
          return "العضو لم يعد موجوداً في السيرفر."
        outcome = await service.kick(guild, fresh_member, actor=fresh_actor, reason=parsed.get("reason", "بدون سبب"))
      elif action == "ban":
        if fresh_member is None:
          return "العضو لم يعد موجوداً في السيرفر."
        outcome = await service.ban(guild, fresh_member, actor=fresh_actor, reason=parsed.get("reason", "بدون سبب"))
      elif action == "unban":
        outcome = await service.unban(guild, int(user_id), actor=fresh_actor)
      elif action == "clear_warnings":
        if fresh_member is None:
          return "العضو لم يعد موجوداً في السيرفر."
        outcome = await service.clear_warnings(guild, fresh_member, actor=fresh_actor)
      else:
        if fresh_member is None or fresh_role is None:
          return "العضو أو الرتبة لم تعد موجودة."
        outcome = await service.remove_role(guild, fresh_member, fresh_role, actor=fresh_actor)
      return outcome.message

    async def revalidate() -> tuple[bool, str]:
      fresh_actor = await _fresh_actor()
      if fresh_actor is None:
        return False, "تعذر التحقق من عضويتك وصلاحياتك في السيرفر."
      fresh_member = await _resolve_member(guild, user_id) if user_id is not None else None
      fresh_role = role
      if role is not None and guild is not None:
        getter = getattr(guild, "get_role", None)
        if getter is not None:
          fresh_role = getter(getattr(role, "id", role))
      return _precheck(action, service, fresh_actor, guild, channel, fresh_member, fresh_role)

    guild_id = guild.id if guild else 0
    channel_id = getattr(message.channel, "id", None)
    prompt = queue_confirmation(
        bot, guild_id=guild_id, author_id=actor.id, channel_id=channel_id,
        summary=summary, run=run, revalidate=revalidate,
    )
    pending = getattr(bot, "pending_confirm", None)
    entry = pending.get((guild_id, actor.id)) if isinstance(pending, dict) else None
    nonce = entry.get("nonce") if isinstance(entry, dict) else None
    view = ActionConfirmView(
        bot, guild_id=guild_id, author_id=actor.id, channel_id=channel_id,
        summary=summary, run=run, revalidate=revalidate, nonce=nonce,
    )
    if isinstance(entry, dict):
      entry["view"] = view
    await safe_reply(message, prompt, view=view)
    return True

  # Immediate actions, with undo where reversible.
  outcome = None
  if action == "warn":
    outcome = await service.warn(guild, member, actor=actor, reason=parsed.get("reason", "بدون سبب"))
  elif action == "warnings":
    outcome = await service.warnings(guild, member, actor=actor)
  elif action == "timeout":
    outcome = await service.timeout(
        guild, member, actor=actor, duration=timedelta(seconds=parsed["seconds"]),
        reason=parsed.get("reason", "بدون سبب"),
    )
  elif action == "untimeout":
    outcome = await service.untimeout(guild, member, actor=actor)
  elif action == "add_role":
    outcome = await service.add_role(guild, member, role, actor=actor)
  elif action == "lock":
    outcome = await service.lock(channel, actor=actor, guild=guild)
  elif action == "unlock":
    outcome = await service.unlock(channel, actor=actor, guild=guild)
  elif action == "slowmode":
    outcome = await service.slowmode(channel, actor=actor, guild=guild, seconds=parsed["seconds"])
  if outcome is None:
    return False
  view = None
  if outcome.ok and outcome.undo is not None:
    guild_id = guild.id if guild else 0
    channel_id = getattr(message.channel, "id", None)

    async def undo_revalidate(action=action) -> tuple[bool, str]:
      fresh_actor = await _resolve_member(guild, actor.id)
      if fresh_actor is None:
        if is_mistress(actor):
          fresh_actor = actor
        else:
          return False, "تعذر التحقق من عضويتك وصلاحياتك في السيرفر."
      perm = "moderate_members" if action == "timeout" else "manage_channels"
      ch = channel if action in ("lock", "unlock", "slowmode") else None
      if not service.has_perm(fresh_actor, guild, perm, ch):
        return False, f"عذراً، ما عندك صلاحية `{perm}` لتنفيذ التراجع."
      if action == "timeout":
        fresh = await _resolve_member(guild, user_id)
        if fresh is None:
          return False, "العضو لم يعد موجوداً في السيرفر."
        ok, why = service.can_moderate(fresh_actor, fresh, guild)
        if not ok:
          return False, why
      return True, ""

    view = UndoActionView(
        bot, guild_id=guild_id, author_id=actor.id, channel_id=channel_id,
        undo=outcome.undo, revalidate=undo_revalidate,
    )
  await safe_reply(message, outcome.message, view=view)
  return True


async def _handle_image_generation(bot, message, author, mistress, cmd_body, cmd_lower):
  if any(w in cmd_lower for w in ("روم", "قناة", "شات", "رتبة", "افاتار", "افتار", "بروفايل")):
    return False
  img_match = _IMAGE_RE.match(cmd_body)
  if not img_match:
    return False
  art_prompt = img_match.group(1).strip()
  try:
    async with message.channel.typing():
      img_bytes, _ = await bot.ai.generate_image_bytes(art_prompt, user=author)
      caption = f"تم توليد الصورة: **{ltr(art_prompt)}**"
      image_file = discord.File(io.BytesIO(img_bytes), filename="angel_art.png")
      sent = await safe_reply(
          message, content=caption, file=image_file,
          view=ArtStudioView(art_prompt, bot, getattr(message.author, "id", 0)),
          untrusted=True,
      )
      if sent is None:
        raise RuntimeError("reply delivery failed")
  except Exception as exc:
    logger.warning("image generation failed: %s: %s", type(exc).__name__, exc)
    await safe_reply(message, f"تعذر توليد الصورة: {ltr(str(exc))}")
  return True


async def _handle_channel_summary_and_avatar(bot, message, author, guild, mistress, cmd_body, cmd_lower):
  if any(w in cmd_lower for w in _SUMMARY_WORDS):
    if not can_read_history(message.channel, author):
      await safe_reply(message, f"تحتاج صلاحية {ltr('`Read Message History`')} في هذه القناة لتلخيصها.")
      return True
    nums = [int(n) for n in re.findall(r"\b(\d+)\b", cmd_lower)]
    limit_msgs = nums[0] if nums else 100
    limit_msgs = max(1, min(500, limit_msgs))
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


async def _resolve_unresolved_reference(message: Any) -> None:
  """Fetch a reply target when Discord left `reference.resolved` empty (older messages)."""
  ref = getattr(message, "reference", None)
  if ref is None or getattr(ref, "resolved", None) is not None:
    return
  message_id = getattr(ref, "message_id", None)
  channel = getattr(message, "channel", None)
  fetch = getattr(channel, "fetch_message", None)
  if message_id is None or fetch is None:
    return
  try:
    resolved = await fetch(message_id)
  except Exception:  # noqa: BLE001 - deleted or inaccessible reply target
    return
  if resolved is None:
    return
  try:
    ref.resolved = resolved
  except Exception:  # noqa: BLE001 - immutable reference objects
    pass
  if getattr(message, "replied_user", None) is None:
    try:
      message.replied_user = getattr(resolved, "author", None)
    except Exception:  # noqa: BLE001
      pass


async def try_execute_natural_command(bot, message, clean_text: str, _depth: int = 0) -> bool:
  """Run deterministic chat intents; unknown text falls through to AI chat."""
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
  await _resolve_unresolved_reference(message)
  parsed = parse_action(message, cmd_body)
  if parsed is not None and guild is not None:
    if await _handle_action(bot, message, author, guild, mistress, parsed):
      return True
  if await _handle_image_generation(bot, message, author, mistress, cmd_body, cmd_lower):
    return True
  return await _handle_channel_summary_and_avatar(
      bot, message, author, guild, mistress, cmd_body, cmd_lower,
  )


__all__ = [
    "parse_action",
    "parse_duration_seconds",
    "normalize_command_text",
    "try_execute_natural_command",
]
