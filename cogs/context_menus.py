"""Message context menus.

discord.py does not allow a `context_menu` inside a Cog, so these stay module-level functions and
`install(bot)` adds them to the tree. The client is reached through `interaction.client`.
"""
import discord
from discord import app_commands

from angel.brain import AI_ERRORS
from angel.config import is_mistress, logger
from angel.guard import is_silent
from angel.persona import sanitize_untrusted_context
from angel.quota import admit_ai_request, refund_guild_quota, refund_member_quota


async def _is_author_opted_out(bot, message: discord.Message) -> bool:
  """True when the message author opted out; DB failures fail closed."""
  try:
    prefs = await bot.db.get_user_prefs(message.author.id)
    return bool(prefs.get("opt_out"))
  except Exception:
    return True


def _untrusted(label: str, text: str) -> str:
  safe_text = sanitize_untrusted_context((text or "")[:6000]) or ""
  return f"{label}\n<untrusted_message>\n{safe_text}\n</untrusted_message>"


async def _run_context_menu(
    interaction: discord.Interaction,
    message: discord.Message,
    *,
    embed_title: str,
    build_prompt,
    empty_msg: str,
    error_msg: str,
    log_name: str,
) -> None:
  """One runner for all three menus: silence, opt-out, quota, sanitize, refund."""
  if interaction.guild and is_silent(interaction.guild_id, interaction.channel_id):
    await interaction.response.send_message("أنجل صامتة في هذه القناة.", ephemeral=True)
    return

  text = (message.content or "").strip()
  if not text or not (sanitize_untrusted_context(text[:6000]) or ""):
    await interaction.response.send_message(empty_msg, ephemeral=True)
    return

  if await _is_author_opted_out(interaction.client, message):
    await interaction.response.send_message(
        "لا يمكنني معالجة هذه الرسالة لأن صاحبها عطّل معالجة بياناته.", ephemeral=True
    )
    return

  allowed, deny_reason, guild_quota_consumed = await admit_ai_request(
      interaction.client,
      interaction.user,
      guild=interaction.guild,
      exempt_from_guild_quota=is_mistress(interaction.user),
  )
  if not allowed:
    await interaction.response.send_message(deny_reason, ephemeral=True)
    return

  member_quota_refunded = False

  async def _refund_quota() -> None:
    nonlocal guild_quota_consumed, member_quota_refunded
    if guild_quota_consumed and interaction.guild:
      guild_quota_consumed = False
      await refund_guild_quota(interaction.client.db, interaction.guild.id, log=logger)
    if not member_quota_refunded:
      member_quota_refunded = True
      await refund_member_quota(interaction.client.quota, interaction.user, log=logger)

  try:
    prompt = build_prompt(text, message)
    await interaction.response.defer(ephemeral=True, thinking=True)
    res = await interaction.client.ai.custom_prompt(interaction.user, prompt)
    embed = discord.Embed(title=embed_title, description=res[:4000], color=0x2B2D31)
    await interaction.followup.send(
        embed=embed, ephemeral=True, allowed_mentions=discord.AllowedMentions.none()
    )
  except AI_ERRORS as err:
    await _refund_quota()
    logger.warning("context-menu %s failed: %s: %s", log_name, type(err).__name__, err)
    try:
      await interaction.followup.send(error_msg, ephemeral=True)
    except Exception:
      pass
  except Exception as err:
    await _refund_quota()
    logger.warning("context-menu %s crashed: %s: %s", log_name, type(err).__name__, err)
    try:
      await interaction.followup.send(error_msg, ephemeral=True)
    except Exception:
      pass


@app_commands.context_menu(name="تلخيص الرسالة")
@app_commands.allowed_installs(guilds=True, users=True)
@app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
async def _summarize(interaction: discord.Interaction, message: discord.Message):
  await _run_context_menu(
      interaction,
      message,
      embed_title="ملخص الرسالة",
      build_prompt=lambda text, _m: _untrusted(
          "لخّصي هذه الرسالة بوضوح واختصار في نقاط مركزة:", text
      ),
      empty_msg="هذه الرسالة لا تحتوي على نص لتلخيصه.",
      error_msg="تعذر تلخيص الرسالة الآن.",
      log_name="summarize",
  )


@app_commands.context_menu(name="ترجمة وتحليل")
@app_commands.allowed_installs(guilds=True, users=True)
@app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
async def _translate(interaction: discord.Interaction, message: discord.Message):
  await _run_context_menu(
      interaction,
      message,
      embed_title="ترجمة وتحليل الرسالة",
      build_prompt=lambda text, _m: _untrusted(
          "ترجمي هذه الرسالة إلى العربية الفصحى الواضحة واشرحي المقصود منها باختصار:", text
      ),
      empty_msg="هذه الرسالة لا تحتوي على نص.",
      error_msg="تعذر تحليل الرسالة الآن.",
      log_name="translate",
  )


@app_commands.context_menu(name="اقتراح رد ومهام")
@app_commands.allowed_installs(guilds=True, users=True)
@app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
async def _suggest(interaction: discord.Interaction, message: discord.Message):
  def _build(text, msg):
    safe_author = sanitize_untrusted_context(
        getattr(msg.author, "display_name", "") or ""
    ) or "عضو"
    return _untrusted(f"بناءً على هذه الرسالة من ({safe_author}):", text) + (
        "\n\n1. اقترحي ردّين مناسبين (رد دبلوماسي هادئ، ورد مختصر حازم).\n"
        "2. استخرجي أي مهمة مطلوبة في الرسالة إن وجدت."
    )

  await _run_context_menu(
      interaction,
      message,
      embed_title="اقتراح رد واستخراج مهام",
      build_prompt=_build,
      empty_msg="هذه الرسالة لا تحتوي على نص.",
      error_msg="تعذر اقتراح رد الآن.",
      log_name="suggest",
  )


def install(bot) -> None:
  """Add the three context menus to the tree (they cannot live in a Cog)."""
  for command in (_summarize, _translate, _suggest):
    bot.tree.add_command(command)
