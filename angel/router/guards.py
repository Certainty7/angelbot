"""Intent guards, confirmation policy constants, and blocking exceptions for router actions."""

from typing import Dict, Tuple

_EXEC_INTENT_GUARDS: Dict[str, Tuple[str, ...]] = {
    "PIN_FACT": ("تذكر", "احفظ", "ثبت", "pin", "remember"),
    "FORGET_KEYWORD": ("انس", "إنس", "انسي", "إنسي", "احذف", "امسح", "forget"),
    "SET_MODLOG": ("سجل", "لوج", "لوق", "modlog"),
    "GUARD_MODE": ("حماي", "سبام", "guard"),
    "AUTOROLE": ("تلقائي", "جدد", "autorole"),
    "ADD_ROLE": ("اعط", "أعط", "امنح", "رتب", "رول", "role"),
    "REMOVE_ROLE": ("اسحب", "شيل", "احذف", "رتب", "رول", "role"),
    "CREATE_ROLE": ("انشئ", "أنشئ", "سوي", "اصنع", "رتب", "رول"),
    "NICKNAME": ("لقب", "اسم", "سمي", "غير", "عدل", "nick"),
    "MOVE_TO_ME": ("اسحب", "إسحب", "انقل", "ودي", "جيب", "هات", "فويس", "عندي", "معي"),
    "DISCONNECT_VOICE": ("طلع", "افصل", "نزل", "اخرج", "فويس", "صوتي"),
    "VOICE_MUTE": ("اكتم", "ميوت", "مايك", "فويس", "صوت"),
    "VOICE_UNMUTE": ("فك", "شيل", "ميوت", "مايك", "فويس"),
    "VOICE_DEAFEN": ("صمم", "سماع", "ديفن", "فويس"),
    "VOICE_UNDEAFEN": ("فك", "شيل", "سماع", "ديفن"),
    "RENAME_CHANNEL": ("غير", "سمي", "عدل", "خلي", "اسم", "روم", "قنا"),
    "CREATE_TEXT": ("انشئ", "أنشئ", "سوي", "اصنع", "افتح", "روم", "قنا", "شات"),
    "CREATE_VOICE": ("انشئ", "أنشئ", "سوي", "اصنع", "افتح", "فويس", "صوتي", "روم"),
    "DELETE_CHANNEL": ("احذف", "امسح", "طير", "روم", "قنا", "غرف"),
    "CLONE_CHANNEL": ("انسخ", "نسخ", "كرر", "روم", "قنا", "شات"),
    "SET_TOPIC": ("وصف", "توبيك", "موضوع", "روم", "قنا", "شات"),
    "LOCK": ("اقفل", "قفل", "اغلق", "أغلق", "سكر", "lock"),
    "UNLOCK": ("افتح", "فك", "بطل", "unlock"),
    "HIDE": ("اخف", "إخف", "خب", "hide"),
    "UNHIDE": ("اظهر", "أظهر", "بين", "افتح", "unhide", "show"),
    "SLOWMODE": ("سلو", "بطيء", "بطئ", "slow"),
    "PURGE": ("امسح", "احذف", "نظف", "طهر", "مسح", "حذف", "purge", "clear"),
    "KICK": ("اطرد", "طرد", "كيك", "شوت", "طير", "انف", "kick"),
    "BAN": ("احظر", "حظر", "بند", "بان", "طير", "ban"),
    "UNBAN": ("فك", "شيل", "الغي", "حظر", "بان", "باند", "unban"),
    "TIMEOUT": ("اكتم", "كتم", "ميوت", "سكت", "تايم", "صمت", "mute", "timeout"),
    "UNTIMEOUT": ("فك", "شيل", "الغي", "كتم", "ميوت", "يتكلم", "unmute", "untimeout"),
    "WARN": ("حذر", "انذر", "أنذر", "تحذير", "انذار", "إنذار", "warn"),
    "CLEAR_WARNINGS": ("امسح", "احذف", "صفر", "سامح", "انذار", "تحذير"),
}

# Model-proposed actions that change or destroy something need a human "تأكيد" in between.
# The intent keyword alone is a word filter; this adds a second confirmation layer.
_CONFIRM_REQUIRED = {
    "BAN", "KICK", "PURGE", "DELETE_CHANNEL",
    "ADD_ROLE", "REMOVE_ROLE", "CREATE_ROLE", "NICKNAME", "UNBAN",
    # State-changing actions that used to run immediately.
    "TIMEOUT", "UNTIMEOUT", "CLEAR_WARNINGS", "SET_MODLOG", "AUTOROLE",
    "HIDE", "UNHIDE", "LOCK", "UNLOCK", "SLOWMODE", "RENAME_CHANNEL",
    "CREATE_TEXT", "CREATE_VOICE", "CLONE_CHANNEL", "SET_TOPIC",
    "FORGET_KEYWORD",
}
_CONFIRM_TTL = 60.0
# Bare "نفذ" and "لا" were triggers: both are ordinary Arabic words.
_CONFIRM_WORDS = ("تأكيد", "تاكيد", "confirm", "نفذي")
_CANCEL_WORDS = ("الغاء", "إلغاء", "كنسل", "cancel")


class _ActionBlocked(Exception):
    """A hierarchy or resolution check refused the action; nothing was executed."""
