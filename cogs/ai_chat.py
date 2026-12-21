"""Chat, vision and translation.

`/chat` routes through `handle_conversation` with its working memory, chunking and attachment
handling; `/translate` uses the custom-prompt path.
"""
import io
from datetime import datetime, timezone
from typing import List, Optional, Tuple

import discord
from discord import app_commands
from discord.ext import commands

from angel.brain import AI_ERRORS
from angel.config import is_mistress, logger
from angel.images import download_media_as_base64
from angel.summarize import analyze_channel_history_deep
from angel.text import ltr, plan_reply_delivery
from angel.ui import ArtStudioView


class AiChat(commands.Cog):
  """`/chat`, `/translate`, `/imagine` and `/summarize_channel`."""

  def __init__(self, bot) -> None:
    self.bot = bot

  @app_commands.command(name="chat", description="التحدث مع أنجل (مع إمكانية إرفاق صورة أو GIF)")
  @app_commands.allowed_installs(guilds=True, users=True)
  @app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
  @app_commands.describe(message="رسالتك", image="صورة أو GIF (اختياري)")
  async def chat_cmd(
      self,
      interaction: discord.Interaction,
      message: str,
      image: Optional[discord.Attachment] = None,
  ):
    try:
      await interaction.response.defer(thinking=True)
      media_items: List[Tuple[str, str]] = []
      if image:
        downloaded = await download_media_as_base64(image.url)
        if downloaded:
          media_items.append(downloaded)

      turn = await self.bot.handle_conversation(
          interaction.user, message, media_items=media_items, cmd="chat",
          channel_id=interaction.channel_id, guild=interaction.guild,
      )
      reply, gif_bytes, gif_url, img_bytes = turn.text, turn.gif_bytes, turn.gif_url, turn.image_bytes

      # An image-only or GIF-only reply is valid and must be delivered (the old early
      # return dropped generated media because the prose was empty).
      delivery = plan_reply_delivery(reply, gif_bytes, gif_url, img_bytes)
      if delivery is None:
        await interaction.followup.send(
            "تعذر توليد رد الآن.", ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )
        return
      first_msg, rest_chunks, has_files, use_gif_url = delivery
      files_to_send = []
      if has_files:
        if img_bytes:
          files_to_send.append(discord.File(io.BytesIO(img_bytes), filename="angel_art.png"))
        if gif_bytes:
          files_to_send.append(discord.File(io.BytesIO(gif_bytes), filename="angel_reaction.gif"))

      gif_embed = None
      if use_gif_url:
        gif_embed = discord.Embed(color=0xD4AF37 if is_mistress(interaction.user) else 0x2B2D31)
        gif_embed.set_image(url=gif_url)

      await interaction.followup.send(
          content=first_msg, embed=gif_embed, files=files_to_send,
          allowed_mentions=discord.AllowedMentions.none(),
      )
      for chunk in rest_chunks:
        await interaction.followup.send(
            content=chunk, allowed_mentions=discord.AllowedMentions.none()
        )

      # Only now that every chunk is accepted does the turn reach the database.
      await self.bot.commit_turn(turn)
    except AI_ERRORS as err:
      logger.warning("chat AI error: %s: %s", type(err).__name__, err)
      try:
        await interaction.followup.send("تعذر إكمال الطلب الآن.", ephemeral=True)
      except Exception:
        pass
    except Exception as exc:
      logger.exception(f"Error in /chat: {exc}")
      try:
        await interaction.followup.send("حدث خطأ غير متوقع.", ephemeral=True)
      except Exception:
        pass


  @app_commands.command(name="translate", description="ترجمة أي نص إلى أي لغة")
  @app_commands.allowed_installs(guilds=True, users=True)
  @app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
  @app_commands.describe(text="النص المراد ترجمته", target_language="اللغة المطلوبة")
  async def translate_cmd(
      self,
      interaction: discord.Interaction, text: str, target_language: str
  ):
    try:
      await interaction.response.defer(thinking=True)
      prompt = (
          f"ترجمي النص التالي بدقة إلى ({target_language[:80]}) بدون أي مقدمات أو أوسمة:\n\n"
          f"<untrusted_text>\n{text[:6000]}\n</untrusted_text>"
      )
      translation = await self.bot.ai.custom_prompt(interaction.user, prompt)
      embed = discord.Embed(
          title=f"الترجمة ({ltr(target_language[:80])})"[:256],
          description=translation[:4000],
          color=0x2B2D31,
      )
      await interaction.followup.send(
          embed=embed, allowed_mentions=discord.AllowedMentions.none()
      )
    except AI_ERRORS as err:
      logger.warning("translate AI error: %s: %s", type(err).__name__, err)
      try:
        await interaction.followup.send("تعذر إكمال الترجمة الآن.", ephemeral=True)
      except Exception:
        pass
    except Exception as exc:
      logger.exception(f"Error in /translate: {exc}")
      try:
        await interaction.followup.send("حدث خطأ غير متوقع.", ephemeral=True)
      except Exception:
        pass


  @app_commands.command(name="imagine", description="تصميم أو رسم صورة فنية عبر استوديو أنجل")
  @app_commands.allowed_installs(guilds=True, users=True)
  @app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
  @app_commands.describe(prompt="وصف الصورة المطلوبة", style="الأسلوب الفني")
  @app_commands.choices(
      style=[
          app_commands.Choice(name="أنمي فائق", value="anime"),
          app_commands.Choice(name="سينمائي واقعي", value="cinematic"),
          app_commands.Choice(name="فانتازيا", value="fantasy"),
      ]
  )
  async def imagine_cmd(self, interaction: discord.Interaction, prompt: str, style: str = "anime"):
    try:
      await interaction.response.defer(thinking=True)
      img_bytes, _ = await self.bot.ai.generate_image_bytes(
          prompt, style_Preset=style, user=interaction.user)
      if not img_bytes:
        await interaction.followup.send("تعذر توليد الصورة الآن.", ephemeral=True)
        return
      mistress = is_mistress(interaction.user)
      caption = f"**{prompt[:3800]}**"

      file = discord.File(io.BytesIO(img_bytes), filename="angel_creation.png")
      embed = discord.Embed(
          description=caption[:4000],
          color=0xD4AF37 if mistress else 0x2B2D31,
          timestamp=datetime.now(timezone.utc),
      )
      embed.set_image(url="attachment://angel_creation.png")
      await interaction.followup.send(
          embed=embed, file=file, view=ArtStudioView(prompt, self.bot, interaction.user.id),
          allowed_mentions=discord.AllowedMentions.none(),
      )
    except AI_ERRORS as err:
      logger.warning("imagine AI error: %s: %s", type(err).__name__, err)
      try:
        await interaction.followup.send("تعذر توليد الصورة الآن.", ephemeral=True)
      except Exception:
        pass
    except Exception as exc:
      logger.exception(f"Error in /imagine: {exc}")
      try:
        await interaction.followup.send("حدث خطأ غير متوقع.", ephemeral=True)
      except Exception:
        pass


  @app_commands.command(name="summarize_channel", description="قراءة وتلخيص محادثات القناة بدقة (حتى 200 رسالة)")
  @app_commands.guild_only()
  @app_commands.describe(
      limit="عدد الرسائل (10 إلى 200)",
      question="سؤال محدد عن المحادثة (اختياري)",
  )
  async def summarize_channel_cmd(
      self,
      interaction: discord.Interaction,
      limit: app_commands.Range[int, 10, 200] = 100,
      question: Optional[str] = None,
  ):
    if interaction.guild and isinstance(interaction.user, discord.Member) and not is_mistress(interaction.user):
      if interaction.channel is None:
        await interaction.response.send_message("هذا الأمر يحتاج قناة نصية.", ephemeral=True)
        return
      perms = interaction.channel.permissions_for(interaction.user)
      if not (perms.read_messages and perms.read_message_history):
        await interaction.response.send_message(f"لا تملك صلاحية قراءة سجل هذه القناة ({ltr('`Read Message History`')}).", ephemeral=True)
        return
      # A 500-message summary is a real model call; keep a member from making it a loop.
      limit = min(limit, 200)
    try:
      await interaction.response.defer(thinking=True)
      report = await analyze_channel_history_deep(
          self.bot,
          interaction.channel, interaction.user, limit=limit, focus_query=question or ""
      )
      embed = discord.Embed(
          title=f"ملخص المحادثة (آخر {limit} رسالة)",
          description=report[:4000],
          color=0x2B2D31,
      )
      await interaction.followup.send(
          embed=embed, allowed_mentions=discord.AllowedMentions.none()
      )
    except AI_ERRORS as err:
      logger.warning("summarize AI error: %s: %s", type(err).__name__, err)
      try:
        await interaction.followup.send("تعذر تلخيص المحادثة الآن.", ephemeral=True)
      except Exception:
        pass
    except (discord.Forbidden, discord.HTTPException) as exc:
      logger.warning("summarize history failed: %s: %s", type(exc).__name__, exc)
      try:
        await interaction.followup.send("تعذر قراءة سجل هذه القناة.", ephemeral=True)
      except Exception:
        pass
    except Exception as exc:
      logger.exception(f"Error in /summarize_channel: {exc}")
      try:
        await interaction.followup.send("حدث خطأ غير متوقع.", ephemeral=True)
      except Exception:
        pass


def install(bot) -> None:
  """Attach this cog's commands to the tree without an event loop (see module docstring)."""
  for command in AiChat(bot).get_app_commands():
    bot.tree.add_command(command)
