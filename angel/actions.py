"""Shared moderation and channel action service.

One authorization seam serves both slash commands and the deterministic natural-language
router. Every mutation re-resolves its target by id and re-checks permissions before running.
"""
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Optional

import discord

from angel.config import (
    can_assign_role,
    can_manage_channel,
    can_moderate_member,
    has_effective_perm,
    is_mistress,
    logger,
)
from angel.purge import execute_purge


@dataclass
class ActionOutcome:
  ok: bool
  message: str
  undo: Any = None
  undo_label: str = "تراجع"


class ActionService:
  """Authorization and execution for member/channel actions."""

  def __init__(self, bot: Any = None) -> None:
    self.bot = bot

  # --- authorization seam -------------------------------------------------
  def is_owner(self, actor: Any) -> bool:
    return is_mistress(actor)

  def has_perm(self, actor: Any, guild: Optional[discord.Guild], perm: str,
               channel: Optional[Any] = None) -> bool:
    if is_mistress(actor):
      return True
    if not guild:
      return False
    if (
        channel is not None
        and isinstance(actor, discord.Member)
        and hasattr(channel, "permissions_for")
    ):
      try:
        return has_effective_perm(channel, actor, **{perm: True})
      except TypeError:
        pass
    perms = getattr(actor, "guild_permissions", None)
    return bool(getattr(perms, perm, False) or getattr(perms, "administrator", False))

  def can_moderate(self, actor: Any, target: Any,
                   guild: Optional[discord.Guild]) -> tuple[bool, str]:
    ok, why = can_moderate_member(actor, target, guild)
    if not ok:
      return False, why or "عذراً، لا يمكنك تنفيذ هذا الإجراء على هذا العضو."
    return True, ""

  def can_manage(self, actor: Any, channel: Any,
                 guild: Optional[discord.Guild]) -> tuple[bool, str]:
    ok, why = can_manage_channel(actor, channel, guild)
    if not ok:
      return False, why or "عذراً، تحتاج صلاحية إدارة القنوات لتنفيذ هذا الإجراء."
    return True, ""

  def can_assign(self, actor: Any, role: Any,
                 guild: Optional[discord.Guild]) -> tuple[bool, str]:
    ok, why = can_assign_role(actor, role, guild)
    if not ok:
      return False, why or "عذراً، لا يمكنك إدارة هذه الرتبة (الصلاحية أو الترتيب غير كافٍ)."
    return True, ""

  async def modlog(self, guild: Optional[discord.Guild], title: str,
                   description: str, color: int = 0x2B2D31) -> None:
    if self.bot is None or guild is None:
      return
    sender = getattr(self.bot, "send_modlog", None)
    if sender is None:
      return
    try:
      await sender(guild, title, description, color)
    except Exception as exc:  # noqa: BLE001 - modlog is best effort
      logger.warning("modlog failed: %s: %s", type(exc).__name__, exc)

  # --- actions ------------------------------------------------------------
  async def purge(self, channel: Any, *, actor: Any, guild: Optional[discord.Guild],
                  limit: int, member_id: Optional[int] = None,
                  include_pinned: bool = False) -> ActionOutcome:
    allowed, why = (True, "")
    if not self.has_perm(actor, guild, "manage_messages", channel):
      allowed, why = False, "عذراً، تحتاج صلاحية إدارة الرسائل لهذا الإجراء."
    if not allowed:
      return ActionOutcome(False, why)
    report = await execute_purge(
        channel, limit=limit, author_id=member_id, include_pinned=include_pinned,
    )
    await self.modlog(
        guild, "مسح رسائل",
        f"المشرف: {getattr(actor, 'mention', actor)}\nالقناة: {getattr(channel, 'mention', channel)}\n"
        f"عدد الرسائل: {report.deleted}"
        + (f"\nالعضو: <@{member_id}>" if member_id else ""),
    )
    return ActionOutcome(True, report.summary())

  async def kick(self, guild: discord.Guild, member: Any, *, actor: Any,
                 reason: str = "بدون سبب") -> ActionOutcome:
    if not self.has_perm(actor, guild, "kick_members"):
      return ActionOutcome(False, "عذراً، تحتاج صلاحية طرد الأعضاء.")
    ok, why = self.can_moderate(actor, member, guild)
    if not ok:
      return ActionOutcome(False, why)
    await member.kick(reason=reason)
    await self.modlog(guild, "طرد عضو", f"العضو: {member}\nالمشرف: {actor}\nالسبب: {reason}")
    return ActionOutcome(True, f"تم طرد **{getattr(member, 'display_name', member)}**.")

  async def ban(self, guild: discord.Guild, user: Any, *, actor: Any,
                reason: str = "بدون سبب", delete_days: int = 0) -> ActionOutcome:
    if not self.has_perm(actor, guild, "ban_members"):
      return ActionOutcome(False, "عذراً، تحتاج صلاحية حظر الأعضاء.")
    if is_mistress(user):
      return ActionOutcome(False, "لا يمكن تطبيق أي إجراء عقابي على مالك البوت.")
    if not (isinstance(user, (discord.User, discord.Object)) and not isinstance(user, discord.Member)):
      ok, why = self.can_moderate(actor, user, guild)
      if not ok:
        return ActionOutcome(False, why)
    await guild.ban(user, reason=reason, delete_message_days=delete_days)
    await self.modlog(guild, "حظر عضو", f"العضو: {user}\nالمشرف: {actor}\nالسبب: {reason}")
    label = getattr(user, "display_name", None) or getattr(user, "id", user)
    return ActionOutcome(True, f"تم حظر **{label}**.")

  async def unban(self, guild: discord.Guild, user_id: int, *, actor: Any,
                  reason: str = "بدون سبب") -> ActionOutcome:
    if not self.has_perm(actor, guild, "ban_members"):
      return ActionOutcome(False, "عذراً، تحتاج صلاحية حظر الأعضاء.")
    user = discord.Object(id=int(user_id))
    await guild.unban(user, reason=reason)
    await self.modlog(guild, "رفع حظر", f"المعرف: {user_id}\nالمشرف: {actor}\nالسبب: {reason}")
    return ActionOutcome(True, f"تم رفع الحظر عن **{user_id}**.")

  async def timeout(self, guild: discord.Guild, member: Any, *, actor: Any,
                    duration: timedelta, reason: str = "بدون سبب") -> ActionOutcome:
    if not self.has_perm(actor, guild, "moderate_members"):
      return ActionOutcome(False, "عذراً، تحتاج صلاحية كتم الأعضاء.")
    ok, why = self.can_moderate(actor, member, guild)
    if not ok:
      return ActionOutcome(False, why)
    await member.timeout(duration, reason=reason)
    await self.modlog(guild, "كتم مؤقت", f"العضو: {member}\nالمشرف: {actor}\nالسبب: {reason}")

    async def undo() -> str:
      await member.timeout(None, reason="تراجع")
      return f"تم رفع الكتم عن **{getattr(member, 'display_name', member)}**."

    return ActionOutcome(True, f"تم كتم **{getattr(member, 'display_name', member)}** مؤقتاً.", undo)

  async def untimeout(self, guild: discord.Guild, member: Any, *, actor: Any,
                      reason: str = "بدون سبب") -> ActionOutcome:
    if not self.has_perm(actor, guild, "moderate_members"):
      return ActionOutcome(False, "عذراً، تحتاج صلاحية كتم الأعضاء.")
    ok, why = self.can_moderate(actor, member, guild)
    if not ok:
      return ActionOutcome(False, why)
    await member.timeout(None, reason=reason)
    await self.modlog(guild, "رفع كتم", f"العضو: {member}\nالمشرف: {actor}")
    return ActionOutcome(True, f"تم رفع الكتم عن **{getattr(member, 'display_name', member)}**.")

  async def warn(self, guild: discord.Guild, member: Any, *, actor: Any,
                 reason: str = "بدون سبب") -> ActionOutcome:
    if not self.has_perm(actor, guild, "moderate_members"):
      return ActionOutcome(False, "عذراً، تحتاج صلاحية تحذير الأعضاء.")
    ok, why = self.can_moderate(actor, member, guild)
    if not ok:
      return ActionOutcome(False, why)
    await self.bot.db.add_warning(guild.id, member.id, actor.id, reason)
    await self.modlog(guild, "تحذير عضو", f"العضو: {member}\nالمشرف: {actor}\nالسبب: {reason}")
    return ActionOutcome(True, f"تم تحذير **{getattr(member, 'display_name', member)}**: {reason}")

  async def warnings(self, guild: discord.Guild, member: Any, *, actor: Any) -> ActionOutcome:
    if not self.has_perm(actor, guild, "moderate_members"):
      return ActionOutcome(False, "عذراً، تحتاج صلاحية عرض التحذيرات.")
    rows = await self.bot.db.get_warnings(guild.id, member.id)
    if not rows:
      return ActionOutcome(True, f"لا توجد تحذيرات على **{getattr(member, 'display_name', member)}**.")
    lines = [f"{i + 1}. {r.get('reason', '')}" for i, r in enumerate(rows[:10])]
    return ActionOutcome(True, f"تحذيرات **{getattr(member, 'display_name', member)}**:\n" + "\n".join(lines))

  async def clear_warnings(self, guild: discord.Guild, member: Any, *, actor: Any) -> ActionOutcome:
    if not self.has_perm(actor, guild, "moderate_members"):
      return ActionOutcome(False, "عذراً، تحتاج صلاحية مسح التحذيرات.")
    ok, why = self.can_moderate(actor, member, guild)
    if not ok:
      return ActionOutcome(False, why)
    await self.bot.db.clear_warnings(guild.id, member.id)
    await self.modlog(guild, "مسح تحذيرات", f"العضو: {member}\nالمشرف: {actor}")
    return ActionOutcome(True, f"تم مسح تحذيرات **{getattr(member, 'display_name', member)}**.")

  async def lock(self, channel: Any, *, actor: Any, guild: Optional[discord.Guild],
                 reason: str = "بدون سبب") -> ActionOutcome:
    ok, why = self.can_manage(actor, channel, guild)
    if not ok:
      return ActionOutcome(False, why)
    guild = guild or getattr(channel, "guild", None)
    default_role = getattr(guild, "default_role", None)
    if default_role is None:
      return ActionOutcome(False, "تعذر العثور على رتبة @everyone.")
    overwrite = channel.overwrites_for(default_role)
    previous = overwrite.send_messages
    overwrite.send_messages = False
    await channel.set_permissions(default_role, overwrite=overwrite, reason=reason)
    await self.modlog(guild, "قفل قناة", f"القناة: {channel}\nالمشرف: {actor}\nالسبب: {reason}")

    async def undo() -> str:
      ow = channel.overwrites_for(default_role)
      ow.send_messages = previous
      await channel.set_permissions(default_role, overwrite=ow, reason="تراجع")
      return f"تم فتح **{getattr(channel, 'mention', channel)}**."

    return ActionOutcome(True, f"تم قفل **{getattr(channel, 'mention', channel)}**.", undo)

  async def unlock(self, channel: Any, *, actor: Any, guild: Optional[discord.Guild],
                   reason: str = "بدون سبب") -> ActionOutcome:
    ok, why = self.can_manage(actor, channel, guild)
    if not ok:
      return ActionOutcome(False, why)
    guild = guild or getattr(channel, "guild", None)
    default_role = getattr(guild, "default_role", None)
    if default_role is None:
      return ActionOutcome(False, "تعذر العثور على رتبة @everyone.")
    overwrite = channel.overwrites_for(default_role)
    previous = overwrite.send_messages
    overwrite.send_messages = None
    await channel.set_permissions(default_role, overwrite=overwrite, reason=reason)
    await self.modlog(guild, "فتح قناة", f"القناة: {channel}\nالمشرف: {actor}\nالسبب: {reason}")

    async def undo() -> str:
      ow = channel.overwrites_for(default_role)
      ow.send_messages = previous
      await channel.set_permissions(default_role, overwrite=ow, reason="تراجع")
      return f"تم إعادة قفل **{getattr(channel, 'mention', channel)}**."

    return ActionOutcome(True, f"تم فتح **{getattr(channel, 'mention', channel)}**.", undo)

  async def slowmode(self, channel: Any, *, actor: Any, guild: Optional[discord.Guild],
                     seconds: int, reason: str = "بدون سبب") -> ActionOutcome:
    ok, why = self.can_manage(actor, channel, guild)
    if not ok:
      return ActionOutcome(False, why)
    seconds = max(0, min(21600, int(seconds)))
    previous = int(getattr(channel, "slowmode_delay", 0) or 0)
    await channel.edit(slowmode_delay=seconds, reason=reason)
    await self.modlog(guild, "الوضع البطيء", f"القناة: {channel}\nالمشرف: {actor}\nالثواني: {seconds}")
    text = ("تم إلغاء الوضع البطيء." if seconds == 0
            else f"تم ضبط الوضع البطيء على **{seconds}** ثانية.")

    async def undo() -> str:
      await channel.edit(slowmode_delay=previous, reason="تراجع")
      return ("تمت إعادة الوضع البطيء السابق." if previous
              else "تم إلغاء الوضع البطيء.")

    return ActionOutcome(True, text, undo)

  async def add_role(self, guild: discord.Guild, member: Any, role: Any, *,
                     actor: Any) -> ActionOutcome:
    if not self.has_perm(actor, guild, "manage_roles"):
      return ActionOutcome(False, "عذراً، تحتاج صلاحية إدارة الرتب.")
    ok, why = self.can_assign(actor, role, guild)
    if not ok:
      return ActionOutcome(False, why)
    ok, why = self.can_moderate(actor, member, guild)
    if not ok:
      return ActionOutcome(False, why)
    await member.add_roles(role, reason="طلب إداري")
    await self.modlog(guild, "إضافة رتبة", f"العضو: {member}\nالرتبة: {role}\nالمشرف: {actor}")
    return ActionOutcome(True, f"تم إعطاء **{getattr(member, 'display_name', member)}** رتبة **{role}**.")

  async def remove_role(self, guild: discord.Guild, member: Any, role: Any, *,
                        actor: Any) -> ActionOutcome:
    if not self.has_perm(actor, guild, "manage_roles"):
      return ActionOutcome(False, "عذراً، تحتاج صلاحية إدارة الرتب.")
    ok, why = self.can_assign(actor, role, guild)
    if not ok:
      return ActionOutcome(False, why)
    ok, why = self.can_moderate(actor, member, guild)
    if not ok:
      return ActionOutcome(False, why)
    await member.remove_roles(role, reason="طلب إداري")
    await self.modlog(guild, "إزالة رتبة", f"العضو: {member}\nالرتبة: {role}\nالمشرف: {actor}")
    return ActionOutcome(True, f"تمت إزالة رتبة **{role}** من **{getattr(member, 'display_name', member)}**.")
