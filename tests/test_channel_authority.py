"""the alternate moderation paths must use the shared guards.

Two gaps: the natural-language warning commands never called `can_moderate_member`, so a
lower-ranked moderator could warn — or erase the warnings of — someone above them; and every
channel mutation authorized against the channel the command was typed in, so a caller denied
`manage_channels` in the target could still lock or hide it.

The invariant under test: a refusal leaves Discord untouched, and the allowed case still works.
"""

import asyncio
import unittest
from types import SimpleNamespace
from unittest import mock
from unittest.mock import AsyncMock, MagicMock

import discord

from angel import nl_router
from cogs.admin import Admin

AUTHOR_ID = 5
BOT_ID = 555
TARGET_ID = 7
GUILD_ID = 1


class _Role:
    def __init__(self, position):
        self.position = position
        self.id = position
        self.managed = False

    def __ge__(self, other):
        return self.position >= other.position

    def __gt__(self, other):
        return self.position > other.position


def _member(uid, position=10, **perms):
    member = MagicMock(spec=discord.Member)
    member.id = uid
    member.bot = False
    member.top_role = _Role(position)
    member.guild_permissions = discord.Permissions(**perms)
    member.display_name = f"m{uid}"
    member.name = f"m{uid}"
    member.nickname = None
    member.mention = f"<@{uid}>"
    return member


def _channel(cid, guild, *, author_manage=False, bot_manage=True):
    channel = MagicMock(spec=discord.TextChannel)
    channel.id = cid
    channel.name = f"ch{cid}"
    channel.guild = guild
    channel.mention = f"<#{cid}>"
    perms = {
        AUTHOR_ID: discord.Permissions(manage_channels=author_manage),
        BOT_ID: discord.Permissions(manage_channels=bot_manage),
    }
    channel.permissions_for = MagicMock(
        side_effect=lambda member: perms.get(getattr(member, "id", None), discord.Permissions.none())
    )
    channel.set_permissions = AsyncMock()
    channel.edit = AsyncMock()
    channel.clone = AsyncMock(return_value=channel)
    channel.purge = AsyncMock(return_value=[])
    channel.overwrites_for = MagicMock(
        return_value=SimpleNamespace(send_messages=True, view_channel=True)
    )
    return channel


def _guild(author_position=10):
    guild = MagicMock(spec=discord.Guild)
    guild.id = GUILD_ID
    guild.owner_id = 999
    guild.me = _member(BOT_ID, position=50, manage_channels=True)
    guild.default_role = MagicMock(id=GUILD_ID)
    guild.get_member = MagicMock(return_value=None)
    guild.fetch_member = AsyncMock(return_value=None)
    guild.roles = []
    guild.emojis = []
    guild.stickers = []
    guild.voice_channels = []
    guild.text_channels = []
    guild.self_role = None
    return guild


def _message(author, channel, content, mentions=(), channel_mentions=()):
    message = MagicMock(spec=discord.Message)
    message.guild = channel.guild
    message.author = author
    message.content = content
    message.channel = channel
    message.mentions = list(mentions)
    message.channel_mentions = list(channel_mentions)
    message.role_mentions = []
    message.embeds = []
    message.reference = None
    message.attachments = []
    message.id = 1000
    return message


def _bot():
    bot = MagicMock()
    bot.user = MagicMock(id=BOT_ID)
    bot.pending_confirm = {}
    bot.action_triggers_cache = {}
    bot.last_social_target = {}
    bot.last_target_channel = {}
    bot.db = MagicMock()
    bot.db.add_warning = AsyncMock(return_value=1)
    bot.db.clear_warnings = AsyncMock(return_value=2)
    bot.db.get_warnings = AsyncMock(return_value=[])
    bot.send_modlog = AsyncMock()
    return bot


def _replies():
    return []




class TargetChannelAuthorityTest(unittest.TestCase):
    """Part two: a channel mutation is authorized against the channel it changes."""






    def test_slash_lock_refuses_a_target_channel_it_cannot_manage(self):
        async def _go():
            guild = _guild()
            author = _member(AUTHOR_ID, position=20, manage_channels=True)
            invocation = _channel(77, guild, author_manage=True)
            target = _channel(88, guild, author_manage=False)
            bot = _bot()
            interaction = MagicMock()
            interaction.guild = guild
            interaction.user = author
            interaction.channel = invocation
            interaction.channel_id = invocation.id
            interaction.client = bot
            interaction.response.send_message = AsyncMock()
            interaction.followup.send = AsyncMock()
            cog = Admin(bot)
            await Admin.lock_cmd.callback(cog, interaction, target, "اختبار")
            return target, interaction

        target, interaction = asyncio.run(_go())
        target.set_permissions.assert_not_called()
        interaction.response.send_message.assert_awaited()
        self.assertFalse(interaction.response.defer.called)


if __name__ == "__main__":
    unittest.main()



class _ChannelAuthorityBase(unittest.TestCase):
    """Helpers for channel-effective permission checks on NL message actions."""

    def _channel(self, cid, guild, *, author_manage=True, author_messages=True, bot=True):
        channel = MagicMock(spec=discord.TextChannel)
        channel.id = cid
        channel.name = f"ch{cid}"
        channel.guild = guild
        channel.mention = f"<#{cid}>"
        perms = {
            AUTHOR_ID: discord.Permissions(
                manage_channels=author_manage, manage_messages=author_messages,
                view_channel=True, send_messages=True,
            ),
            BOT_ID: discord.Permissions.all() if bot else discord.Permissions.none(),
        }
        channel.permissions_for = MagicMock(
            side_effect=lambda member: perms.get(getattr(member, "id", None), discord.Permissions.none())
        )
        channel.send = AsyncMock()
        channel.edit = AsyncMock()
        channel.set_permissions = AsyncMock()
        channel.clone = AsyncMock(return_value=channel)
        channel.purge = AsyncMock(return_value=[])
        channel.delete = AsyncMock()
        channel.fetch_message = AsyncMock(return_value=MagicMock(
            pin=AsyncMock(), unpin=AsyncMock(), delete=AsyncMock()
        ))
        channel.overwrites_for = MagicMock(
            return_value=SimpleNamespace(send_messages=True, view_channel=True)
        )
        return channel

    def _guild(self, channels):
        guild = _guild()
        guild.text_channels = list(channels)
        guild.get_channel = MagicMock(side_effect=lambda cid: {c.id: c for c in channels}.get(cid))
        for c in channels:
            c.guild = guild
        return guild

    def _bot(self):
        bot = _bot()
        bot.stickies_cache = {}
        bot.db.get_action_triggers = AsyncMock(return_value={})
        bot.db.increment_trigger_usage = AsyncMock()
        return bot

    def _route(self, bot, message, content):
        sent = []

        async def _go():
            with mock.patch.object(
                nl_router, "safe_reply",
                AsyncMock(side_effect=lambda m, *a, **k: sent.append(a[0] if a else k.get("content"))),
            ):
                return await nl_router.try_execute_natural_command(bot, message, content)

        return asyncio.run(_go()), sent












class SlashPurgeChannelOverwriteTest(_ChannelAuthorityBase):
    def test_slash_purge_confirmation_respects_channel_overwrite(self):
        async def _go():
            from cogs.admin import Admin

            author = _member(AUTHOR_ID, position=20, manage_messages=True)
            invocation = self._channel(77, None, author_messages=True)
            guild = self._guild([invocation])
            bot = self._bot()
            interaction = MagicMock()
            interaction.guild = guild
            interaction.user = author
            interaction.channel = invocation
            interaction.channel_id = invocation.id
            interaction.client = bot
            interaction.response.defer = AsyncMock()
            interaction.response.send_message = AsyncMock()
            interaction.followup.send = AsyncMock()
            cog = Admin(bot)
            await Admin.purge_cmd.callback(cog, interaction, 5, None)
            self.assertEqual(len(bot.pending_confirm), 1)

            invocation.permissions_for = MagicMock(
                side_effect=lambda member: (
                    discord.Permissions.none() if member.id == AUTHOR_ID else discord.Permissions.all()
                )
            )
            confirm = _message(author, invocation, "تأكيد")
            with mock.patch.object(nl_router, "safe_reply", AsyncMock()):
                await nl_router.try_execute_natural_command(bot, confirm, "تأكيد")
            return invocation

        invocation = asyncio.run(_go())
        invocation.purge.assert_not_called()


class SlashClearWarningsRecheckTest(_ChannelAuthorityBase):
    def test_slash_clear_warnings_rechecks_hierarchy_at_confirm_time(self):
        async def _go():
            from cogs.admin import Admin

            author = _member(AUTHOR_ID, position=20, moderate_members=True)
            target = _member(TARGET_ID, position=10)
            invocation = self._channel(77, None)
            guild = self._guild([invocation])
            guild.get_member = MagicMock(return_value=target)
            guild.fetch_member = AsyncMock(return_value=target)
            bot = self._bot()
            bot.db.clear_warnings = AsyncMock(return_value=2)
            interaction = MagicMock()
            interaction.guild = guild
            interaction.user = author
            interaction.channel = invocation
            interaction.channel_id = invocation.id
            interaction.client = bot
            interaction.response.defer = AsyncMock()
            interaction.response.send_message = AsyncMock()
            interaction.followup.send = AsyncMock()
            cog = Admin(bot)
            await Admin.clear_warnings_cmd.callback(cog, interaction, target)
            self.assertEqual(len(bot.pending_confirm), 1)

            target.top_role.position = 50
            confirm = _message(author, invocation, "تأكيد")
            with mock.patch.object(nl_router, "safe_reply", AsyncMock()):
                await nl_router.try_execute_natural_command(bot, confirm, "تأكيد")
            return bot

        bot = asyncio.run(_go())
        bot.db.clear_warnings.assert_not_called()
