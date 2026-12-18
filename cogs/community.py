"""Lightweight community utilities: server info, user cards, avatars and ping."""
import math
from datetime import datetime, timezone
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands


class Community(commands.Cog):
  """`/serverinfo`, `/userinfo`, `/avatar`, `/ping`."""

  def __init__(self, bot) -> None:
    self.bot = bot

  @app_commands.command(name="serverinfo", description="عرض معلومات السيرفر")
  @app_commands.guild_only()
  async def serverinfo_cmd(self, interaction: discord.Interaction):
    guild = interaction.guild
    embed = discord.Embed(title=f"🏰 {guild.name}"[:256], color=0x2B2D31, timestamp=datetime.now(timezone.utc))
    if guild.icon:
      embed.set_thumbnail(url=guild.icon.url)
    embed.add_field(name="المالك", value=f"<@{guild.owner_id}>", inline=True)
    embed.add_field(name="الأعضاء", value=str(guild.member_count), inline=True)
    embed.add_field(name="الرتب", value=str(len(guild.roles)), inline=True)
    embed.add_field(name="تاريخ التأسيس", value=discord.utils.format_dt(guild.created_at, style="D"), inline=False)
    await interaction.response.send_message(embed=embed)


  @app_commands.command(name="userinfo", description="عرض بطاقة معلومات عضو")
  @app_commands.describe(member="اختر العضو")
  async def userinfo_cmd(self, interaction: discord.Interaction, member: Optional[discord.Member] = None):
    target = member or interaction.user
    embed = discord.Embed(title=f"👤 {target.display_name}"[:256], color=0x2B2D31)
    embed.set_thumbnail(url=target.display_avatar.url)
    embed.add_field(name="الحساب", value=f"`{target.name}`", inline=True)
    embed.add_field(name="المعرف", value=f"`{target.id}`", inline=True)
    embed.add_field(name="تاريخ الحساب", value=discord.utils.format_dt(target.created_at, style="R"), inline=True)
    if isinstance(target, discord.Member) and target.joined_at:
      embed.add_field(name="انضم للسيرفر", value=discord.utils.format_dt(target.joined_at, style="R"), inline=True)
    await interaction.response.send_message(embed=embed)


  @app_commands.command(name="avatar", description="عرض الصورة الشخصية لعضو")
  @app_commands.allowed_installs(guilds=True, users=True)
  @app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
  @app_commands.describe(member="اختر العضو")
  async def avatar_cmd(self, interaction: discord.Interaction, member: Optional[discord.User] = None):
    target = member or interaction.user
    embed = discord.Embed(title=f"🖼️ {target.display_name}", color=0x2B2D31)
    embed.set_image(url=target.display_avatar.with_size(1024).url)
    await interaction.response.send_message(embed=embed)


  @app_commands.command(name="ping", description="فحص سرعة الاستجابة")
  async def ping_cmd(self, interaction: discord.Interaction):
    uptime = datetime.now(timezone.utc) - self.bot.start_time
    h, rem = divmod(int(uptime.total_seconds()), 3600)
    m, s = divmod(rem, 60)
    latency = self.bot.latency
    latency_text = f"{round(latency * 1000)}ms" if math.isfinite(latency) else "—"
    embed = discord.Embed(title="🪽 Angel", color=0x2B2D31)
    embed.add_field(name="الاستجابة", value=f"`{latency_text}`", inline=True)
    embed.add_field(name="مدة التواجد", value=f"`{h}h {m}m {s}s`", inline=True)
    await interaction.response.send_message(embed=embed)


def install(bot) -> None:
  """Attach this cog's commands to the tree without an event loop (see module docstring)."""
  for command in Community(bot).get_app_commands():
    bot.tree.add_command(command)
