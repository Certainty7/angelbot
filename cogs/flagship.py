"""Flagship systems: /knowledge, /guard and /diagnostics.

The knowledge board, the guard switch and the diagnostics report.
"""
import math
import os
import shutil
from datetime import datetime, timezone
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from angel.config import FFMPEG_EXE, is_mistress, logger, require_perm_or_owner
from angel.text import ltr


class Flagship(commands.Cog):
  """`/knowledge`, `/guard`, `/diagnostics`."""

  def __init__(self, bot) -> None:
    self.bot = bot

  @require_perm_or_owner("manage_guild")
  @app_commands.command(name="knowledge", description="إدارة قاعدة معرفة السيرفر (القوانين، الأسئلة الشائعة، الأدلة)")
  @app_commands.describe(
      action="العملية المطلوبة",
      topic="عنوان الموضوع أو السؤال (عند الإضافة)",
      content="المحتوى أو الإجابة المعتمدة (عند الإضافة)",
      entry_id="رقم القاعدة (عند الحذف)",
  )
  @app_commands.choices(
      action=[
          app_commands.Choice(name="إضافة معرفة للسيرفر (Add)", value="add"),
          app_commands.Choice(name="عرض قاعدة المعرفة (List)", value="list"),
          app_commands.Choice(name="حذف قاعدة (Remove)", value="remove"),
      ]
  )
  async def knowledge_cmd(
      self,
      interaction: discord.Interaction,
      action: str,
      topic: Optional[str] = None,
      content: Optional[str] = None,
      entry_id: Optional[int] = None,
  ):
    if not interaction.guild:
      await interaction.response.send_message("يعمل داخل السيرفرات فقط.", ephemeral=True)
      return

    if not (
        is_mistress(interaction.user)
        or (
            isinstance(interaction.user, discord.Member)
            and interaction.user.guild_permissions.manage_guild
        )
    ):
      await interaction.response.send_message("قاعدة المعرفة مخصصة للإدارة فقط.", ephemeral=True)
      return

    if action == "list":
      items = await self.bot.db.get_guild_knowledge(interaction.guild.id)
      if not items:
        await interaction.response.send_message("قاعدة معرفة السيرفر فارغة حالياً.", ephemeral=True)
        return
      lines = [f"• القاعدة {ltr(f'`#{it['id']}`')}: **{it['topic']}** — {it['content'][:180]}" for it in items[:20]]
      # Discord rejects an embed whose description exceeds 4096 characters.
      embed = discord.Embed(title=f"قاعدة معرفة {interaction.guild.name}"[:256],
                            description="\n".join(lines)[:4096], color=0x2B2D31)
      await interaction.response.send_message(embed=embed, ephemeral=True)
      return

    if action == "add":
      if not topic or not content:
        await interaction.response.send_message(f"أدخل العنوان في {ltr('`topic`')} والمحتوى في {ltr('`content`')}.", ephemeral=True)
        return
      kid = await self.bot.db.add_knowledge(interaction.guild.id, topic, content, interaction.user.id)
      await interaction.response.send_message(f"تم حفظ القاعدة {ltr(f'**`#{kid}`**')} ({topic}) في معرفة السيرفر.", ephemeral=True)
    elif action == "remove":
      if not entry_id:
        await interaction.response.send_message(f"حدد رقم القاعدة في {ltr('`entry_id`')}.", ephemeral=True)
        return
      ok = await self.bot.db.delete_knowledge(interaction.guild.id, entry_id)
      await interaction.response.send_message("تم الحذف." if ok else "لا توجد قاعدة بهذا الرقم.", ephemeral=True)


  @require_perm_or_owner("manage_guild")
  @app_commands.command(name="guard", description="إدارة نظام الحماية الذكية ومكافحة السبام (Angel Guard)")
  @app_commands.guild_only()
  @app_commands.describe(mode="وضع الحماية المطلوب")
  @app_commands.choices(
      mode=[
          app_commands.Choice(name="تفعيل الحماية الكاملة", value="active"),
          app_commands.Choice(name="وضع تجريبي يسجل في السجلات بدون عقوبة", value="dry_run"),
          app_commands.Choice(name="إيقاف", value="off"),
      ]
  )
  async def guard_cmd(self, interaction: discord.Interaction, mode: str):
    await self.bot.db.set_guard_mode(interaction.guild.id, mode)
    self.bot.guard_modes_cache[interaction.guild.id] = mode
    labels = {
        "active": "الحماية الفعالة (كشف السبام والروابط المشبوهة مع كتم تلقائي)",
        "dry_run": "الوضع التجريبي (يرسل تنبيهاً في قناة السجلات دون معاقبة العضو)",
        "off": "متوقف",
    }
    await interaction.response.send_message(f"تم ضبط **{ltr('Angel Guard')}** على: {labels.get(mode, mode)}", ephemeral=True)


  @require_perm_or_owner("administrator")
  @app_commands.command(name="diagnostics", description="فحص شامل لصحة النظام والاتصال والنماذج")
  async def diagnostics_cmd(self, interaction: discord.Interaction):
    if not is_mistress(interaction.user):
      await interaction.response.send_message("غير مصرح لك باستخدام هذا الأمر.", ephemeral=True)
      return
    await interaction.response.defer(ephemeral=True, thinking=True)

    api_ok, api_ms, api_msg = await self.bot.ai.check_api_models_health()
    ffmpeg_ok = bool(FFMPEG_EXE and (os.path.exists(FFMPEG_EXE) or shutil.which(FFMPEG_EXE)))
    try:
      db_ok, table_count = await self.bot.db.health_check()
    except Exception as exc:
      logger.warning("diagnostics db check failed: %s: %s", type(exc).__name__, exc)
      db_ok, table_count = False, 0
    latency = self.bot.latency
    latency_text = f"{round(latency * 1000)}ms" if math.isfinite(latency) else "—"
    uptime = datetime.now(timezone.utc) - self.bot.start_time
    h, rem = divmod(int(uptime.total_seconds()), 3600)
    m, s = divmod(rem, 60)

    lat_lines = [
        f"• النموذج {ltr(f'`{mod}`')}: {ltr(f'`{self.bot.quota.model_usage_stats[mod]}`')} طلب (آخر زمن: {ltr(f'`{self.bot.quota.model_latency_ms.get(mod, 0)}ms`')})"
        for mod in self.bot.quota.model_usage_stats
    ] or ["• لا توجد طلبات مسجلة بعد"]

    embed = discord.Embed(title="تشخيص النظام", color=0xD4AF37, timestamp=datetime.now(timezone.utc))
    embed.add_field(name=f"بوابة {ltr('Discord')}", value=f"متصل ({ltr(f'`{latency_text}`')})", inline=True)
    embed.add_field(name="واجهة الذكاء", value=f"{'جاهزة' if api_ok else 'تحتاج فحص'} — {ltr(api_msg[:1024])} ({ltr(f'`{api_ms}ms`')})", inline=True)
    embed.add_field(name="محرك الصوت FFmpeg", value=f"جاهز ({ltr('`48kHz Opus`')})" if ffmpeg_ok else "غير متوفر", inline=True)
    embed.add_field(name=f"قاعدة البيانات {ltr('SQLite')}", value=f"{'متصلة' if db_ok else 'تعذر الفحص'} ({ltr(f'`{table_count}`')} جدولاً)", inline=True)
    embed.add_field(name="مدة التشغيل", value=ltr(f"`{h}h {m}m {s}s`"), inline=True)
    sched_error = self.bot.quota.last_scheduler_error
    embed.add_field(name="حالة المجدول", value=ltr(sched_error[:1024]) if sched_error else "يعمل بدون أخطاء", inline=True)
    embed.add_field(name="إحصاءات المحركات وزمن الاستجابة", value="\n".join(lat_lines)[:1024], inline=False)
    await interaction.followup.send(embed=embed, ephemeral=True)


def install(bot) -> None:
  """Attach this cog's commands to the tree without an event loop (see module docstring)."""
  for command in Flagship(bot).get_app_commands():
    bot.tree.add_command(command)
