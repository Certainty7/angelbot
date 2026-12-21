"""Owner controls and the tiered /help.

/silence keeps a silent cache plus a DB flag; /help has three tiers, with the staff and owner
sections shown only to staff or the owner.
"""
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from angel import guard
from angel.config import is_mistress
from angel.interactions import _safe_interaction_reply


class Control(commands.Cog):
  """`/silence`, `/help`."""

  def __init__(self, bot) -> None:
    self.bot = bot

  @app_commands.command(name="silence", description="منع أنجل من الكلام في قناة أو السيرفر كله، للمالك فقط")
  @app_commands.guild_only()
  @app_commands.describe(mode="on = صامتة، off = تتكلم", channel="اتركها فارغة لكتم السيرفر كله")
  @app_commands.choices(mode=[
      app_commands.Choice(name="on — صامتة", value="on"),
      app_commands.Choice(name="off — تتحدث", value="off"),
  ])
  async def silence_cmd(
      self,
      interaction: discord.Interaction,
      mode: app_commands.Choice[str],
      channel: Optional[discord.TextChannel] = None,
  ):
    if not is_mistress(interaction.user):
      await _safe_interaction_reply(interaction, "هذا الأمر للمالك فقط.", ephemeral=True)
      return
    target_id = channel.id if channel else 0
    silent = (mode.value == "on")
    await guard.set_silent(interaction.guild.id, target_id, silent, interaction.user.id)
    scope = channel.mention if channel else "كل السيرفر"
    if silent:
      await _safe_interaction_reply(interaction, f"تم. أنجل صامتة الآن في {scope}، لا ترد ولا تبدأ أي حديث.", ephemeral=True)
    else:
      await _safe_interaction_reply(interaction, f"عادت أنجل تتحدث في {scope}.", ephemeral=True)


  @app_commands.command(name="help", description="عرض قائمة الأوامر المتاحة")
  async def help_cmd(self, interaction: discord.Interaction):
    view = HelpView(
        interaction.user, interaction.guild, interaction.channel, bot=interaction.client
    )
    embed = build_help_embed(None, interaction.user, interaction.guild, interaction.channel)
    await interaction.response.send_message(embed=embed, view=view, ephemeral=True)


_CHAT_COMMAND_GROUPS = (
    ("الإشراف والقنوات", (
        "انجل سكري الشات",
        "انجل افتحي الشات",
        "انجل احذفي 50 رسالة",
        "انجل اعطيه ميوت 10 دقايق",
        "انجل فكي الميوت عنه",
        "انجل بنديه",
        "انجل فكي الباند عن 123456789012345678",
    )),
    ("الإنذارات والرتب", (
        "انجل انذري @عضو السبب",
        "انجل اعرضي انذارات @عضو",
        "انجل امسحي انذارات @عضو",
        "انجل اعطي @عضو رتبة اسم",
        "انجل اسحبي الرتبة من @عضو",
    )),
    ("الموسيقى", (
        "انجل شغلي أغنية",
        "انجل وقفي الصوت",
        "انجل تخطي",
        "انجل القائمة",
    )),
)


def _command_mention(bot, name: str) -> str:
  mentions = getattr(bot, "command_mentions", None) or {}
  return mentions.get(name) or f"\u2066/{name}\u2069"


def _chat_commands_embed() -> discord.Embed:
  embed = discord.Embed(
      title="أوامر الشات المباشرة",
      description="اكتبي أو اكتب «انجل» ثم الطلب بلغة عادية.",
      color=0xD4AF37,
  )
  for title, examples in _CHAT_COMMAND_GROUPS:
    embed.add_field(
        name=title,
        value="\n".join(f"\u2067• {example}\u2069" for example in examples),
        inline=False,
    )
  embed.set_footer(
      text="الإجراءات الحساسة تطلب تأكيداً بالزر أو بكلمة تأكيد خلال 60 ثانية، وبعضها يوفر زر تراجع."
  )
  return embed


def _category_embed(category_id, actor, guild, channel=None, bot=None):
  from angel.command_catalog import CATEGORIES, entries_for
  cat = next((c for c in CATEGORIES if c[0] == category_id), None)
  label = cat[2] if cat else category_id
  embed = discord.Embed(title=f"أوامر {label}", color=0x2B2D31)
  rows = [e for e in entries_for(actor, guild, channel) if e.category == category_id]
  if not rows:
    embed.description = "لا توجد أوامر متاحة لك في هذه المجموعة."
    return embed
  lines = []
  for e in rows:
    if e.name in ("تلخيص الرسالة", "ترجمة وتحليل", "اقتراح رد ومهام"):
      mention = e.name
    else:
      mention = _command_mention(bot, e.name)
    lines.append(f"\u2067• {mention}\n↳ {e.summary}\u2069")
  embed.description = "\n\n".join(lines)[:4000]
  return embed


def build_help_embed(category_id, actor, guild, channel=None):
  from angel.command_catalog import CATEGORIES, entries_for
  visible = entries_for(actor, guild, channel)
  lines = ["اختر قسماً من القائمة أدناه، أو اضغط «أوامر الشات المباشرة».", ""]
  for cid, _en, ar in CATEGORIES:
    count = sum(1 for e in visible if e.category == cid)
    if count:
      lines.append(f"• **{ar}** — {count} أوامر")
  embed = discord.Embed(
      title="دليل أوامر أنجل",
      description="\n".join(lines),
      color=0xD4AF37,
  )
  embed.set_footer(text="الأوامر غير المتاحة لك أو للمالك لا تظهر هنا.")
  return embed


class HelpView(discord.ui.View):

  def __init__(self, actor, guild, channel, bot=None):
    super().__init__(timeout=300)
    self.actor = actor
    self.guild = guild
    self.channel = channel
    self.bot = bot
    from angel.command_catalog import CATEGORIES, entries_for
    visible = entries_for(actor, guild, channel)
    options = []
    for cid, _en, ar in CATEGORIES:
      count = sum(1 for e in visible if e.category == cid)
      if count:
        options.append(
            discord.SelectOption(label=ar[:100], value=cid, description=f"{count} أوامر")
        )
    options.append(discord.SelectOption(label="أوامر الشات المباشرة", value="chat_commands"))
    select = discord.ui.Select(placeholder="اختر قسماً أو أوامر الشات", options=options, row=0)
    select.callback = self._pick
    self.add_item(select)

    chat_button = discord.ui.Button(
        label="أوامر الشات المباشرة", style=discord.ButtonStyle.primary, row=1
    )
    chat_button.callback = self._show_chat
    self.add_item(chat_button)
    home_button = discord.ui.Button(
        label="الرئيسية", style=discord.ButtonStyle.secondary, row=1
    )
    home_button.callback = self._show_home
    self.add_item(home_button)

  async def interaction_check(self, interaction: discord.Interaction) -> bool:
    return getattr(interaction.user, "id", None) == getattr(self.actor, "id", None)

  async def _show_chat(self, interaction: discord.Interaction):
    await interaction.response.edit_message(embed=_chat_commands_embed(), view=self)

  async def _show_home(self, interaction: discord.Interaction):
    embed = build_help_embed(None, self.actor, self.guild, self.channel)
    await interaction.response.edit_message(embed=embed, view=self)

  async def _pick(self, interaction: discord.Interaction):
    value = interaction.data["values"][0]
    if value == "chat_commands":
      embed = _chat_commands_embed()
    else:
      embed = _category_embed(value, self.actor, self.guild, self.channel, self.bot)
    await interaction.response.edit_message(embed=embed, view=self)




def install(bot) -> None:
  """Attach this cog's commands to the tree without an event loop (see module docstring)."""
  for command in Control(bot).get_app_commands():
    bot.tree.add_command(command)
