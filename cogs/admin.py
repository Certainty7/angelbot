"""Moderation and administration: kick, ban, timeout, warnings, channels, roles, announcements,
modlog and command sync.
"""
from datetime import datetime, timedelta, timezone
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from angel.config import (
    can_assign_role,
    can_manage_channel,
    can_moderate_member,
    has_effective_perm,
    require_perm_or_owner,
    is_mistress,
    logger,
)
from angel.slash_confirm import queue_slash_confirmation
from angel.interactions import (
    _safe_interaction_defer,
    _safe_interaction_reply,
    run_moderation_action,
)
from angel.purge import execute_purge
from angel.text import ltr


class Admin(commands.Cog):
  """Kick/ban/timeout, warnings, channel and role management, announcements, modlog, sync."""

  def __init__(self, bot) -> None:
    self.bot = bot

  @require_perm_or_owner("kick_members")
  @app_commands.command(name="kick", description="طرد عضو من السيرفر")
  @app_commands.describe(member="العضو", reason="السبب")
  async def kick_cmd(self, interaction: discord.Interaction, member: discord.Member, reason: str = "بدون سبب"):
    allowed, why = can_moderate_member(interaction.user, member, interaction.guild)
    if not allowed:
      await interaction.response.send_message(why, ephemeral=True)
      return
    desc = f"**العضو:** {member.mention}\n**السبب:** {reason}"
    embed = discord.Embed(title="تم طرد العضو", description=desc, color=0x2B2D31)
    await run_moderation_action(
        interaction,
        lambda: member.kick(reason=f"By {interaction.user}: {reason}"),
        embed=embed,
        modlog=lambda: self.bot.send_modlog(interaction.guild, "طرد عضو", desc),
    )


  @require_perm_or_owner("ban_members")
  @app_commands.command(name="ban", description="حظر عضو من السيرفر")
  @app_commands.describe(member="العضو", reason="السبب", delete_days="حذف رسائله (0-7 أيام)")
  async def ban_cmd(
      self,
      interaction: discord.Interaction,
      member: discord.Member,
      reason: str = "بدون سبب",
      delete_days: app_commands.Range[int, 0, 7] = 0,
  ):
    allowed, why = can_moderate_member(interaction.user, member, interaction.guild)
    if not allowed:
      await interaction.response.send_message(why, ephemeral=True)
      return
    desc = f"**العضو:** {member.mention}\n**السبب:** {reason}"

    async def _run(confirm_message):
      actor = getattr(confirm_message, "author", None) or confirm_message.user
      if not (is_mistress(actor) or getattr(actor.guild_permissions, "ban_members", False)):
        return "لم يتم تنفيذ الحظر: تغيّرت صلاحياتك."
      target = interaction.guild.get_member(member.id)
      if target is None:
        try:
          target = await interaction.guild.fetch_member(member.id)
        except discord.HTTPException:
          return "لم يعد العضو موجوداً."
      ok, deny = can_moderate_member(actor, target, interaction.guild)
      if not ok:
        return deny
      try:
        await target.ban(reason=f"By {actor}: {reason}", delete_message_days=delete_days)
      except discord.HTTPException:
        return "فشل الحظر ولم يُنفَّذ شيء."
      await self.bot.send_modlog(interaction.guild, "حظر عضو", desc, color=discord.Color.red().value)
      return f"تم حظر {member.mention}."

    await queue_slash_confirmation(interaction, summary=f"حظر {member.mention} — {reason}", run=_run)


  @require_perm_or_owner("ban_members")
  @app_commands.command(name="unban", description="فك الحظر عن مستخدم عبر معرفه")
  @app_commands.describe(user_id="معرف المستخدم ID", reason="السبب")
  async def unban_cmd(self, interaction: discord.Interaction, user_id: str, reason: str = "عفو"):
    if not user_id.isdigit():
      await interaction.response.send_message("أدخل معرف رقمي صحيح.", ephemeral=True)
      return
    await run_moderation_action(
        interaction,
        lambda: interaction.guild.unban(discord.Object(id=int(user_id)), reason=reason),
        content=f"تم فك الحظر عن `{user_id}`.",
        not_found="غير موجود في قائمة الحظر.",
    )


  @require_perm_or_owner("moderate_members")
  @app_commands.command(name="timeout", description="كتم عضو مؤقتاً")
  @app_commands.describe(member="العضو", minutes="الدقائق", reason="السبب")
  async def timeout_cmd(
      self,
      interaction: discord.Interaction,
      member: discord.Member,
      minutes: app_commands.Range[int, 1, 40320],
      reason: str = "بدون سبب",
  ):
    allowed, why = can_moderate_member(interaction.user, member, interaction.guild)
    if not allowed:
      await interaction.response.send_message(why, ephemeral=True)
      return
    await run_moderation_action(
        interaction,
        lambda: member.timeout(timedelta(minutes=minutes), reason=reason),
        content=f"تم كتم {member.mention} لمدة **{minutes} دقيقة**.",
        modlog=lambda: self.bot.send_modlog(interaction.guild, "كتم عضو", f"**العضو:** {member.mention} ({ltr(f'{minutes}m')})\n**السبب:** {reason}"),
    )


  @require_perm_or_owner("moderate_members")
  @app_commands.command(name="untimeout", description="إلغاء الكتم عن عضو")
  @app_commands.describe(member="العضو")
  async def untimeout_cmd(self, interaction: discord.Interaction, member: discord.Member):
    allowed, why = can_moderate_member(interaction.user, member, interaction.guild)
    if not allowed:
      await interaction.response.send_message(why, ephemeral=True)
      return
    await run_moderation_action(
        interaction,
        lambda: member.timeout(None),
        content=f"تم رفع الكتم عن {member.mention}.",
        modlog=lambda: self.bot.send_modlog(interaction.guild, "رفع الكتم", f"**العضو:** {member.mention}"),
    )


  @require_perm_or_owner("manage_messages")
  @app_commands.command(name="purge", description="مسح عدد من الرسائل في القناة")
  @app_commands.describe(amount="العدد (1-500)", member="تحديد عضو (اختياري)", include_pinned="تضمين الرسائل المثبتة؟")
  async def purge_cmd(
      self,
      interaction: discord.Interaction,
      amount: app_commands.Range[int, 1, 500],
      member: Optional[discord.Member] = None,
      include_pinned: bool = False,
  ):
    author_id = member.id if member else None

    async def _run(confirm_message):
      actor = getattr(confirm_message, "author", None) or confirm_message.user
      channel = confirm_message.channel
      if not has_effective_perm(channel, actor, manage_messages=True):
        return "لم يتم المسح: تغيّرت صلاحياتك."
      report = await execute_purge(
          channel,
          limit=amount,
          author_id=author_id,
          include_pinned=include_pinned,
      )
      await self.bot.send_modlog(
          confirm_message.guild,
          "مسح رسائل",
          f"تم مسح `{report.deleted}` رسالة في {channel.mention}."
          + (f"\nتخطي مثبتة: `{report.pinned_skipped}`" if report.pinned_skipped else "")
          + (f"\nفشل: `{report.failed}`" if report.failed else ""),
      )
      return report.summary()

    target = f" ({member.mention})" if member else ""
    pinned_note = " مع المثبتة" if include_pinned else ""
    await queue_slash_confirmation(
        interaction, summary=f"مسح {amount} رسالة{target}{pinned_note}", run=_run
    )


  @require_perm_or_owner("moderate_members")
  @app_commands.command(name="warn", description="توجيه إنذار لعضو")
  @app_commands.describe(member="العضو", reason="السبب")
  async def warn_cmd(self, interaction: discord.Interaction, member: discord.Member, reason: str):
    allowed, why = can_moderate_member(interaction.user, member, interaction.guild)
    if not allowed:
      await interaction.response.send_message(why, ephemeral=True)
      return
    await run_moderation_action(
        interaction,
        lambda: self.bot.db.add_warning(interaction.guild.id, member.id, interaction.user.id, reason),
        content=lambda total: f"تم توجيه إنذار إلى {member.mention} — السبب: **{reason}** (الإجمالي: `{total}`).",
        modlog=lambda: self.bot.send_modlog(interaction.guild, "إنذار عضو", f"**العضو:** {member.mention}\n**السبب:** {reason}"),
    )


  @require_perm_or_owner("moderate_members")
  @app_commands.command(name="warnings", description="عرض إنذارات عضو")
  @app_commands.describe(member="العضو")
  async def warnings_cmd(self, interaction: discord.Interaction, member: discord.Member):
    records = await self.bot.db.get_warnings(interaction.guild.id, member.id)
    if not records:
      await interaction.response.send_message(f"سجل {member.mention} خالٍ من الإنذارات.", ephemeral=True)
      return
    embed = discord.Embed(title=f"إنذارات {member.display_name}"[:256], color=0x2B2D31)
    # Discord rejects an embed whose *aggregate* size passes 6000 characters even when
    # every field is within its own limit: keep a running budget and stop adding fields
    # when it is exhausted instead of losing the whole record list.
    budget = 6000 - len(embed.title or "")
    shown = 0
    for rec in records[:10]:
      field_name = f"#{rec['id']} • {rec['created_at']}"[:256]
      field_value = f"السبب: {str(rec['reason'])[:400]} | المشرف: <@{rec['moderator_id']}>"[:1024]
      cost = len(field_name) + len(field_value)
      if shown and budget - cost < 400:
        embed.set_footer(text=f"اكتفيت بأول {shown} إنذاراً مراعاةً لحجم الرسالة.")
        break
      embed.add_field(name=field_name, value=field_value, inline=False)
      budget -= cost
      shown += 1
    await interaction.response.send_message(embed=embed, ephemeral=True)


  @require_perm_or_owner("moderate_members")
  @app_commands.command(name="clear_warnings", description="مسح إنذارات عضو")
  @app_commands.describe(member="العضو")
  async def clear_warnings_cmd(self, interaction: discord.Interaction, member: discord.Member):
    allowed, why = can_moderate_member(interaction.user, member, interaction.guild)
    if not allowed:
      await interaction.response.send_message(why, ephemeral=True)
      return
    async def _run(confirm_message):
      actor = getattr(confirm_message, "author", None) or confirm_message.user
      if not (is_mistress(actor) or getattr(actor.guild_permissions, "moderate_members", False)):
        return "لم يتم المسح: تغيّرت صلاحياتك."
      target = interaction.guild.get_member(member.id)
      if target is None:
        try:
          target = await interaction.guild.fetch_member(member.id)
        except discord.HTTPException:
          return "لم يعد العضو موجوداً."
      ok, deny = can_moderate_member(actor, target, interaction.guild)
      if not ok:
        return deny
      count = await self.bot.db.clear_warnings(interaction.guild.id, member.id)
      await self.bot.send_modlog(interaction.guild, "مسح إنذارات", f"**العضو:** {member.mention}")
      return f"تم مسح **{count}** إنذار عن {member.mention}."

    await queue_slash_confirmation(interaction, summary=f"مسح إنذارات {member.mention}", run=_run)


  @require_perm_or_owner("manage_channels")
  @app_commands.command(name="lock", description="قفل القناة")
  @app_commands.describe(channel="القناة", reason="السبب")
  async def lock_cmd(
      self,
      interaction: discord.Interaction,
      channel: Optional[discord.TextChannel] = None,
      reason: str = "بأمر الإدارة",
  ):
    target = channel or interaction.channel
    ok_ch, deny_ch = can_manage_channel(interaction.user, target, interaction.guild)
    if not ok_ch:
      await interaction.response.send_message(deny_ch, ephemeral=True)
      return
    overwrite = target.overwrites_for(interaction.guild.default_role)
    overwrite.send_messages = False
    await run_moderation_action(
        interaction,
        lambda: target.set_permissions(interaction.guild.default_role, overwrite=overwrite, reason=reason),
        content=f"تم قفل {target.mention}.",
    )


  @require_perm_or_owner("manage_channels")
  @app_commands.command(name="unlock", description="فتح القناة")
  @app_commands.describe(channel="القناة")
  async def unlock_cmd(self, interaction: discord.Interaction, channel: Optional[discord.TextChannel] = None):
    target = channel or interaction.channel
    ok_ch, deny_ch = can_manage_channel(interaction.user, target, interaction.guild)
    if not ok_ch:
      await interaction.response.send_message(deny_ch, ephemeral=True)
      return
    overwrite = target.overwrites_for(interaction.guild.default_role)
    overwrite.send_messages = None
    await run_moderation_action(
        interaction,
        lambda: target.set_permissions(interaction.guild.default_role, overwrite=overwrite),
        content=f"تم فتح {target.mention}.",
    )


  @require_perm_or_owner("manage_channels")
  @app_commands.command(name="slowmode", description="ضبط الوضع البطيء للقناة")
  @app_commands.describe(seconds="الثواني (0 للإلغاء)")
  async def slowmode_cmd(self, interaction: discord.Interaction, seconds: app_commands.Range[int, 0, 21600]):
    ok_ch, deny_ch = can_manage_channel(interaction.user, interaction.channel, interaction.guild)
    if not ok_ch:
      await interaction.response.send_message(deny_ch, ephemeral=True)
      return
    await run_moderation_action(
        interaction,
        lambda: interaction.channel.edit(slowmode_delay=seconds),
        content="تم إلغاء الوضع البطيء." if seconds == 0 else f"تم ضبط الوضع البطيء على **{seconds} ثانية**.",
    )


  @require_perm_or_owner("manage_roles")
  @app_commands.command(name="add_role", description="منح رتبة لعضو")
  @app_commands.describe(member="العضو", role="الرتبة")
  async def add_role_cmd(self, interaction: discord.Interaction, member: discord.Member, role: discord.Role):
    ok_r, deny_r = can_assign_role(interaction.user, role, interaction.guild)
    if not ok_r:
      await interaction.response.send_message(deny_r, ephemeral=True)
      return
    ok_m, deny_m = can_moderate_member(interaction.user, member, interaction.guild)
    if not ok_m:
      await interaction.response.send_message(deny_m, ephemeral=True)
      return
    await run_moderation_action(
        interaction,
        lambda: member.add_roles(role, reason=f"By {interaction.user}"),
        content=f"تم منح {role.mention} لـ {member.mention}.",
        modlog=lambda: self.bot.send_modlog(interaction.guild, "منح رتبة", f"**العضو:** {member.mention}\n**الرتبة:** {role.mention}\n**بواسطة:** {interaction.user.mention}"),
    )


  @require_perm_or_owner("manage_roles")
  @app_commands.command(name="remove_role", description="سحب رتبة من عضو")
  @app_commands.describe(member="العضو", role="الرتبة")
  async def remove_role_cmd(self, interaction: discord.Interaction, member: discord.Member, role: discord.Role):
    ok_r, deny_r = can_assign_role(interaction.user, role, interaction.guild)
    if not ok_r:
      await interaction.response.send_message(deny_r, ephemeral=True)
      return
    ok_m, deny_m = can_moderate_member(interaction.user, member, interaction.guild)
    if not ok_m:
      await interaction.response.send_message(deny_m, ephemeral=True)
      return
    await run_moderation_action(
        interaction,
        lambda: member.remove_roles(role, reason=f"By {interaction.user}"),
        content=f"تم سحب {role.mention} من {member.mention}.",
        modlog=lambda: self.bot.send_modlog(interaction.guild, "سحب رتبة", f"**العضو:** {member.mention}\n**الرتبة:** {role.mention}\n**بواسطة:** {interaction.user.mention}"),
    )


  @require_perm_or_owner("manage_guild")
  @app_commands.command(name="announce", description="نشر إعلان منسق في قناة")
  @app_commands.describe(channel="القناة", title="العنوان", message="النص", ping_everyone="منشن للجميع؟")
  async def announce_cmd(
      self,
      interaction: discord.Interaction,
      channel: discord.TextChannel,
      title: str,
      message: str,
      ping_everyone: bool = False,
  ):
    # Defer first: permission lookups and the send itself can exceed Discord's 3s ACK window.
    if not await _safe_interaction_defer(interaction, ephemeral=True):
      return
    embed = discord.Embed(
        title=f"{title}"[:256],
        description=str(message)[:4096],
        color=0x2B2D31,
        timestamp=datetime.now(timezone.utc),
    )
    if not has_effective_perm(channel, interaction.user, view_channel=True, send_messages=True):
      await _safe_interaction_reply(
          interaction,
          f"لا تملك صلاحية عرض هذه القناة والإرسال فيها ({ltr('`View Channel`')} + {ltr('`Send Messages`')}).",
          ephemeral=True,
      )
      return
    if ping_everyone:
      # `manage_guild` is not permission to ping the whole server; Discord has its own
      # bit. Guild-level permissions ignore channel overwrites, so the check must use
      # the effective permissions in the *selected* channel (a channel allow counts too).
      perms = channel.permissions_for(interaction.user)
      if not perms.mention_everyone:
        await _safe_interaction_reply(
            interaction,
            f"لا تملك صلاحية منشن الجميع ({ltr('`Mention Everyone`')}) في هذه القناة.",
            ephemeral=True,
        )
        return
    # The announcement is sent by the bot, not the caller: it must actually be able to
    # read and write the target channel, or the send fails with a raw HTTP error.
    me = interaction.guild.me or interaction.client.user
    bot_perms = channel.permissions_for(me)
    if not (bot_perms.view_channel and bot_perms.send_messages):
      await _safe_interaction_reply(
          interaction,
          "لا أستطيع إرسال الإعلان في تلك القناة (أحتاج صلاحية العرض والإرسال فيها).",
          ephemeral=True,
      )
      return
    if ping_everyone and not bot_perms.mention_everyone:
      await _safe_interaction_reply(
          interaction,
          f"أحتاج صلاحية {ltr('`Mention Everyone`')} في تلك القناة لمنشن الجميع.",
          ephemeral=True,
      )
      return
    mentions_cfg = discord.AllowedMentions(everyone=True) if ping_everyone else discord.AllowedMentions.none()
    try:
      await channel.send(
          content="@everyone" if ping_everyone else None,
          embed=embed,
          allowed_mentions=mentions_cfg,
      )
    except discord.Forbidden:
      await _safe_interaction_reply(
          interaction,
          "تعذّر نشر الإعلان: لا أملك صلاحية الإرسال في تلك القناة.",
          ephemeral=True,
      )
      return
    except discord.HTTPException as exc:
      logger.warning("announce send failed: %s: %s", type(exc).__name__, exc)
      await _safe_interaction_reply(
          interaction,
          "تعذّر نشر الإعلان في تلك القناة حالياً، حاول مرة أخرى بعد قليل.",
          ephemeral=True,
      )
      return
    await _safe_interaction_reply(
        interaction, f"تم نشر الإعلان في {channel.mention}.", ephemeral=True
    )


  @require_perm_or_owner("administrator")
  @app_commands.command(name="set_modlog", description="تحديد قناة سجل الإشراف")
  @app_commands.describe(channel="القناة")
  async def set_modlog_cmd(self, interaction: discord.Interaction, channel: Optional[discord.TextChannel] = None):
    await self.bot.db.set_modlog_channel(interaction.guild.id, channel.id if channel else None)
    self.bot.modlog_cache[interaction.guild.id] = channel.id if channel else None
    await interaction.response.send_message(
        f"تم تفعيل السجل في {channel.mention}." if channel else "تم إيقاف السجل.",
        ephemeral=True,
    )


  @require_perm_or_owner("administrator")
  @app_commands.command(name="sync", description="مزامنة وتحديث الأوامر")
  async def sync_cmd(self, interaction: discord.Interaction):
    if not is_mistress(interaction.user):
      await interaction.response.send_message("غير مصرح لك.", ephemeral=True)
      return
    await interaction.response.defer(ephemeral=True)
    synced = await self.bot.sync_all_commands_cleanly()
    if synced is False:
      await interaction.followup.send(
          f"تعذّرت مزامنة الأوامر مع {ltr('Discord')}. لم يتغيّر شيء، حاول مرة أخرى بعد قليل.",
          ephemeral=True,
      )
      return
    try:
      cache = getattr(self.bot, "cache_command_mentions", None)
      if cache is not None:
        cache(await self.bot.tree.fetch_commands())
    except Exception:  # noqa: BLE001 - mention cache must not fail /sync
      pass
    await interaction.followup.send("تمت مزامنة الأوامر.", ephemeral=True)


def install(bot) -> None:
  """Attach this cog's commands to the tree without an event loop (see module docstring).

  Guild-only is applied centrally: 17 administrative commands previously ran in DMs and
  raised raw tracebacks instead of refusing cleanly. `/sync` stays DM-capable
  because it is owner-only and touches no guild state.
  """
  dm_capable = {"sync"}
  for command in Admin(bot).get_app_commands():
    command.guild_only = command.name not in dm_capable
    if command.guild_only:
      # `guild_only` alone leaves the payload's `contexts` field on the tree default,
      # which still permits DM invocation; `contexts` replaced `dm_permission`.
      command.allowed_contexts = app_commands.AppCommandContext(guild=True)
    bot.tree.add_command(command)
