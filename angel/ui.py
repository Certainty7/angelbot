"""Interactive views shared by bot.py and the cogs.

The views take the client explicitly, so a cog can build one without importing the entry module.
"""
import io
from datetime import datetime, timezone

import discord

from angel.config import is_mistress, logger
from angel.quota import admit_ai_request, refund_guild_quota, refund_member_quota


class ArtStudioView(discord.ui.View):

  def __init__(self, prompt: str, bot, author_id: int) -> None:
    super().__init__(timeout=600)
    # 4096 is the generation bound: a regeneration button must hold the whole prompt the
    # first call used. The embed description is where the display limit is enforced.
    self.prompt = (prompt or "")[:4096]
    self.bot = bot
    self.author_id = author_id

  async def _regenerate(self, interaction: discord.Interaction, style_preset: str, label_ar: str):
    if interaction.user.id != self.author_id:
      await interaction.response.send_message(
          "هذه اللوحة لصاحب الطلب الأصلي فقط.", ephemeral=True
      )
      return
    allowed, deny_reason, guild_quota_charged = await admit_ai_request(
        self.bot,
        interaction.user,
        guild=interaction.guild,
        exempt_from_guild_quota=is_mistress(interaction.user),
    )
    if not allowed:
      await interaction.response.send_message(deny_reason, ephemeral=True)
      return
    member_quota_charged = not is_mistress(interaction.user)

    async def _refund_failed() -> None:
      nonlocal guild_quota_charged, member_quota_charged
      if guild_quota_charged and interaction.guild is not None:
        guild_quota_charged = False
        await refund_guild_quota(self.bot.db, interaction.guild.id, log=logger)
      if member_quota_charged:
        member_quota_charged = False
        await refund_member_quota(self.bot.quota, interaction.user, log=logger)

    try:
      await interaction.response.defer(thinking=True)
      img_bytes, _ = await self.bot.ai.generate_image_bytes(
          self.prompt, style_Preset=style_preset, user=interaction.user
      )
      if not img_bytes:
        await _refund_failed()
        await interaction.followup.send("تعذر توليد الصورة الآن.", ephemeral=True)
        return
      file = discord.File(io.BytesIO(img_bytes), filename="angel_studio.png")
      embed = discord.Embed(
          description=f"**{self.prompt}** (`{label_ar}`)"[:4096],
          color=0xD4AF37 if is_mistress(interaction.user) else 0x2B2D31,
          timestamp=datetime.now(timezone.utc),
      )
      embed.set_image(url="attachment://angel_studio.png")
      await interaction.followup.send(
          embed=embed,
          file=file,
          view=ArtStudioView(self.prompt, self.bot, self.author_id),
          allowed_mentions=discord.AllowedMentions.none(),
      )
    except Exception as exc:
      await _refund_failed()
      logger.warning("art studio regeneration failed: %s: %s", type(exc).__name__, exc)
      try:
        await interaction.followup.send("تعذر توليد الصورة الآن.", ephemeral=True)
      except Exception:
        pass

  @discord.ui.button(label="نسخة أخرى", style=discord.ButtonStyle.primary)
  async def reroll_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
    await self._regenerate(interaction, "anime", "نسخة جديدة")

  @discord.ui.button(label="أسلوب أنمي فائق", style=discord.ButtonStyle.secondary)
  async def anime_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
    await self._regenerate(interaction, "anime", "أنمي فائق")

  @discord.ui.button(label="إضاءة سينمائية", style=discord.ButtonStyle.secondary)
  async def cinematic_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
    await self._regenerate(interaction, "cinematic", "سينمائي")
