"""Owner controls and the tiered /help.

/silence keeps a silent cache plus a DB flag; /help has three tiers, with the staff and owner
sections shown only to staff or the owner.
"""
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from angel import guard
from angel.config import is_mistress, is_server_staff
from angel.interactions import _safe_interaction_reply


class Control(commands.Cog):
  """`/silence`, `/help`."""

  def __init__(self, bot) -> None:
    self.bot = bot

  @app_commands.command(name="silence", description="منع أنجل من الكلام في قناة أو السيرفر كله (للمالك فقط)")
  @app_commands.guild_only()
  @app_commands.describe(mode="on = صامتة، off = تتكلم", channel="اتركها فارغة لكتم السيرفر كله")
  @app_commands.choices(mode=[
      app_commands.Choice(name="🔇 on — اسكتي", value="on"),
      app_commands.Choice(name="🔊 off — تكلمي", value="off"),
  ])
  async def silence_cmd(
      self,
      interaction: discord.Interaction,
      mode: app_commands.Choice[str],
      channel: Optional[discord.TextChannel] = None,
  ):
    if not is_mistress(interaction.user):
      await _safe_interaction_reply(interaction, "🚫 هذا الأمر لصاحبتي فقط.", ephemeral=True)
      return
    target_id = channel.id if channel else 0
    silent = (mode.value == "on")
    await guard.set_silent(interaction.guild.id, target_id, silent, interaction.user.id)
    scope = channel.mention if channel else "كل السيرفر"
    if silent:
      await _safe_interaction_reply(interaction, f"🔇 تم. أنجل صامتة الآن في {scope} (لن ترد ولن تبدأ أي حديث).", ephemeral=True)
    else:
      await _safe_interaction_reply(interaction, f"🔊 رجعت أنجل تتكلم في {scope}.", ephemeral=True)


  @app_commands.command(name="help", description="عرض قائمة الأوامر المتاحة")
  async def help_cmd(self, interaction: discord.Interaction):
    mistress = is_mistress(interaction.user)
    staff = is_server_staff(interaction.user, interaction.guild)

    if mistress:
      title = "👑 لوحة الأوامر الخاصة بكِ"
      intro = "جميع الأوامر الخاصة، الصوتية، الإنتاجية، والإدارية:"
      color = 0xD4AF37
    elif staff:
      title = "🪽 قائمة الأوامر (الإشراف والأعضاء)"
      intro = "الأوامر المتاحة بحسب صلاحياتك في السيرفر:"
      color = 0x2B2D31
    else:
      title = "🪽 الأوامر المتاحة"
      intro = "الأوامر العامة المتاحة للاستخدام:"
      color = 0x2B2D31

    embed = discord.Embed(title=title, description=intro, color=color)

    embed.add_field(
        name="🚀 ابدأ من هنا",
        value=(
            "• `انجل شغلي <اسم أغنية أو رابط>` — تشغيل موسيقى\n"
            "• `انجل متى تكلمنا عن …؟` — تبحث في أرشيف السيرفر\n"
            "• `انجل وش تعرفين عني؟` — تعرض ما تعرفه عنك باقتباس وتاريخ\n"
            "• `/memory` — خزنة الذاكرة (عرض/تثبيت/نسيان)\n"
            "• `/play` • `/skip` • `/queue` • `/playlist` — أدوات الموسيقى"
        ),
        inline=False,
    )

    if mistress:
      embed.add_field(
          name="👑 الأوامر السرية الخاصة (تظهر لكِ وحدكِ فقط)",
          value=(
              "• `/diagnostics` — تشخيص النظام والاتصال والنماذج\n"
              "• `/budget` — ميزانية استهلاك النماذج\n"
              "• `/silence` — كتم أنجل في قناة أو السيرفر كله\n"
              "• **أوامر الشات المباشرة (بمناداة `انجل` فقط):**\n"
              "  `انجل اسحبي @شخص لعندي` | `انجل خلي السجلات في #السجلات` | `انجل شغلي ...` | `انجل صفي الصوت`"
          ),
          inline=False,
      )

    embed.add_field(
        name="✨ الذاكرة، الصوتيات، والفيديو",
        value=(
            "• `/memory` — خزنة الذاكرة (عرض، تثبيت تفضيل دائم، نسيان معلومة)\n"
            "• `/clear_history` • `/data` • `/rules` • `/mood` • `/admin_note`\n"
            "• `/fix` • `/chat` • `/imagine` • `/translate` • `/summarize_channel` • `/cleanup`\n"
            "• **أوامر النقر بالزر الأيمن على أي رسالة (Apps):** `تلخيص الرسالة` • `ترجمة وتحليل` • `اقتراح رد ومهام`"
        ),
        inline=False,
    )
    embed.add_field(
        name="🌟 أدوات عامة",
        value=(
            "• `/userinfo` • `/avatar` • `/serverinfo` • `/ping`\n"
            "• اسأليها مباشرة: `انجل وش تعرفين عني` — تجيبك من ملفها عنك بمقتطف وتاريخه"
        ),
        inline=False,
    )

    if staff or mistress:
      embed.add_field(
          name="🛡️ إدارة السيرفر والمعرفة (للمشرفين فقط)",
          value=(
              "• `/guard` • `/knowledge`\n"
              "• `/kick` • `/ban` • `/unban` • `/timeout` • `/untimeout` • `/purge`\n"
              "• `/warn` • `/warnings` • `/clear_warnings` • `/lock` • `/unlock` • `/slowmode`\n"
              "• `/add_role` • `/remove_role` • `/announce` • `/set_modlog` • `/sync`"
          ),
          inline=False,
      )

    await interaction.response.send_message(embed=embed, ephemeral=True)



def install(bot) -> None:
  """Attach this cog's commands to the tree without an event loop (see module docstring)."""
  for command in Control(bot).get_app_commands():
    bot.tree.add_command(command)
