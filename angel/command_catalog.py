"""Shared catalogue of every command the bot registers, grouped into eight Arabic categories.

Used by `/help` so the command catalogue and the dashboard never drift apart.
"""
from dataclasses import dataclass

# (id, English label, Arabic label) in display order.
CATEGORIES = (
    ("ai", "Chat & AI", "الشات والذكاء الاصطناعي"),
    ("moderation", "Moderation", "الإشراف"),
    ("channels", "Channels & Roles", "القنوات والرتب"),
    ("music", "Music", "الموسيقى"),
    ("memory", "Memory & Privacy", "الذاكرة والخصوصية"),
    ("security", "Security & Knowledge", "الحماية والمعرفة"),
    ("info", "General Info", "المعلومات العامة"),
    ("control", "Control & Setup", "التحكم والإعداد"),
)

OWNER_ONLY = frozenset({"sync", "diagnostics", "mood", "silence", "cleanup"})

# name -> (category id, permission attribute or None, one-line Arabic summary)
COMMANDS = {
    "chat": ("ai", None, "حديث مباشر مع أنجل"),
    "translate": ("ai", None, "ترجمة نص"),
    "imagine": ("ai", None, "توليد صورة"),
    "summarize_channel": ("ai", None, "تلخيص آخر رسائل القناة"),
    "تلخيص الرسالة": ("ai", None, "تلخيص رسالة عبر قائمة السياق"),
    "ترجمة وتحليل": ("ai", None, "ترجمة رسالة وتحليلها"),
    "اقتراح رد ومهام": ("ai", None, "اقتراح رد ومهام من رسالة"),
    "kick": ("moderation", "kick_members", "طرد عضو"),
    "ban": ("moderation", "ban_members", "حظر عضو"),
    "unban": ("moderation", "ban_members", "رفع الحظر عن عضو"),
    "timeout": ("moderation", "moderate_members", "كتم عضو مؤقتاً"),
    "untimeout": ("moderation", "moderate_members", "رفع الكتم المؤقت"),
    "purge": ("moderation", "manage_messages", "مسح رسائل"),
    "warn": ("moderation", "moderate_members", "تسجيل إنذار"),
    "warnings": ("moderation", "moderate_members", "عرض إنذارات عضو"),
    "clear_warnings": ("moderation", "moderate_members", "مسح إنذارات عضو"),
    "announce": ("moderation", "manage_guild", "نشر إعلان"),
    "set_modlog": ("moderation", "administrator", "تحديد قناة سجل الإشراف"),
    "lock": ("channels", "manage_channels", "قفل قناة"),
    "unlock": ("channels", "manage_channels", "فتح قناة"),
    "slowmode": ("channels", "manage_channels", "ضبط الوضع البطيء"),
    "add_role": ("channels", "manage_roles", "منح رتبة"),
    "remove_role": ("channels", "manage_roles", "سحب رتبة"),
    "play": ("music", None, "تشغيل مقطع صوتي"),
    "skip": ("music", None, "تخطي المقطع الحالي"),
    "queue": ("music", None, "عرض قائمة التشغيل"),
    "playlist": ("music", None, "إدارة قائمة التشغيل"),
    "memory": ("memory", None, "إدارة الذاكرة والأسلوب"),
    "clear_history": ("memory", None, "مسح سجل المحادثة"),
    "data": ("memory", None, "عرض بياناتك أو حذفها"),
    "admin_note": ("memory", None, "ملاحظة إدارية خاصة"),
    "guard": ("security", "manage_guild", "تشغيل الحماية"),
    "knowledge": ("security", "manage_guild", "إدارة قاعدة المعرفة"),
    "rules": ("security", None, "عرض قوانين السيرفر"),
    "diagnostics": ("security", "administrator", "تقرير تشخيصي للمالك"),
    "serverinfo": ("info", None, "معلومات السيرفر"),
    "userinfo": ("info", None, "معلومات عضو"),
    "avatar": ("info", None, "صورة عضو"),
    "ping": ("info", None, "سرعة الاستجابة"),
    "help": ("info", None, "دليل الأوامر"),
    "fix": ("info", "manage_messages", "إصلاح النص"),
    "sync": ("control", "administrator", "مزامنة أوامر السلاش"),
    "silence": ("control", None, "كتم أنجل للمالك فقط"),
    "mood": ("control", None, "مزاج أنجل للمالك فقط"),
    "cleanup": ("control", None, "تنظيف الملفات للمالك فقط"),
    "setup": ("control", "manage_guild", "معالج إعداد السيرفر"),
    "catchup": ("control", "manage_guild", "ملخص ما فاتك"),
}


@dataclass(frozen=True)
class CatalogEntry:
    name: str
    category: str
    permission: str | None
    summary: str


def entries_for(actor=None, guild=None, channel=None) -> list[CatalogEntry]:
    """Return only the commands the caller may use, owner bypass included."""
    from angel.config import is_mistress

    owner = is_mistress(actor)
    result = []
    for name, (cat, perm, summary) in COMMANDS.items():
        if name in OWNER_ONLY:
            if owner:
                result.append(CatalogEntry(name, cat, perm, summary))
            continue
        if perm and not owner:
            if guild is not None and getattr(actor, "guild_permissions", None) is not None:
                if not getattr(actor.guild_permissions, perm, False) and not getattr(
                    actor.guild_permissions, "administrator", False
                ):
                    continue
            elif actor is not None:
                continue
        result.append(CatalogEntry(name, cat, perm, summary))
    return result
