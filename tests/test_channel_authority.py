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


class WarningHierarchyTest(unittest.TestCase):
    """Part one: NL warnings answer to the same hierarchy guard as the slash command."""

    def _run(self, content, *, author_position, target_position):
        async def _go():
            guild = _guild()
            author = _member(AUTHOR_ID, position=author_position, moderate_members=True)
            target = _member(TARGET_ID, position=target_position)
            channel = _channel(77, guild)
            message = _message(author, channel, content, mentions=[target])
            bot = _bot()
            sent = []
            with mock.patch.object(
                nl_router, "safe_reply", AsyncMock(side_effect=lambda m, *a, **k: sent.append(a[0] if a else k.get("content")))
            ):
                handled = await nl_router.try_execute_natural_command(bot, message, content)
            return handled, sent, bot

        return asyncio.run(_go())

    def test_warning_a_higher_ranked_member_is_refused(self):
        handled, sent, bot = self._run(
            "انجل حذري <@7> بسبب سبام", author_position=5, target_position=10
        )
        self.assertTrue(handled)
        bot.db.add_warning.assert_not_called()
        self.assertTrue(any("رتب" in str(line) for line in sent), sent)

    def test_warning_an_equal_ranked_member_is_refused(self):
        _handled, _sent, bot = self._run(
            "انجل حذري <@7> بسبب سبام", author_position=10, target_position=10
        )
        bot.db.add_warning.assert_not_called()

    def test_warning_a_lower_ranked_member_still_works(self):
        _handled, _sent, bot = self._run(
            "انجل حذري <@7> بسبب سبام", author_position=20, target_position=10
        )
        bot.db.add_warning.assert_awaited_once()

    def test_clearing_warnings_of_a_higher_ranked_member_is_refused(self):
        _handled, sent, bot = self._run(
            "انجل امسحي انذارات <@7>", author_position=5, target_position=10
        )
        self.assertEqual(bot.pending_confirm, {})
        bot.db.clear_warnings.assert_not_called()
        self.assertTrue(any("رتب" in str(line) for line in sent), sent)

    def test_clearing_warnings_of_a_lower_ranked_member_is_queued(self):
        _handled, _sent, bot = self._run(
            "انجل امسحي انذارات <@7>", author_position=20, target_position=10
        )
        self.assertEqual(len(bot.pending_confirm), 1)
        bot.db.clear_warnings.assert_not_called()


class TargetChannelAuthorityTest(unittest.TestCase):
    """Part two: a channel mutation is authorized against the channel it changes."""

    def _run(self, content, *, author_manage, bot_manage=True, include_target=True, invocation_manage=True):
        async def _go():
            guild = _guild()
            author = _member(AUTHOR_ID, position=20, manage_channels=True)
            invocation = _channel(77, guild, author_manage=invocation_manage)
            target = _channel(88, guild, author_manage=author_manage, bot_manage=bot_manage)
            guild.text_channels = [invocation, target]
            message = _message(
                author,
                invocation,
                content,
                channel_mentions=[target] if include_target else [],
            )
            bot = _bot()
            sent = []
            with mock.patch.object(
                nl_router, "safe_reply", AsyncMock(side_effect=lambda m, *a, **k: sent.append(a[0] if a else k.get("content")))
            ):
                handled = await nl_router.try_execute_natural_command(bot, message, content)
            return handled, sent, target, invocation

        return asyncio.run(_go())

    def test_lock_in_a_channel_where_the_caller_is_denied_is_refused(self):
        handled, sent, target, _invocation = self._run("انجل اقفلي الشات", author_manage=False)
        self.assertTrue(handled)
        target.set_permissions.assert_not_called()
        self.assertTrue(any("صلاحية" in str(line) for line in sent), sent)

    def test_hide_in_a_channel_where_the_caller_is_denied_is_refused(self):
        _handled, _sent, target, _invocation = self._run("انجل اخفي الشات", author_manage=False)
        target.set_permissions.assert_not_called()

    def test_lock_in_a_channel_where_the_bot_is_denied_is_refused(self):
        _handled, sent, target, _invocation = self._run(
            "انجل اقفلي الشات", author_manage=True, bot_manage=False
        )
        target.set_permissions.assert_not_called()
        self.assertTrue(any("صلاحية" in str(line) for line in sent), sent)

    def test_lock_in_a_permitted_channel_still_works(self):
        _handled, _sent, target, _invocation = self._run("انجل اقفلي الشات", author_manage=True)
        target.set_permissions.assert_awaited_once()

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
        bot.db.set_sticky = AsyncMock()
        bot.db.remove_sticky = AsyncMock()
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


class NlChannelMutationOverwriteTest(_ChannelAuthorityBase):
    def _run_mutation(self, content, *, author_manage, invocation_manage=True):
        async def _go():
            author = _member(AUTHOR_ID, position=20, manage_channels=True)
            allowed = self._channel(77, None, author_manage=invocation_manage)
            target = self._channel(88, None, author_manage=author_manage)
            self._guild([allowed, target])
            message = _message(author, allowed, content, channel_mentions=[target])
            bot = self._bot()
            sent = []
            with mock.patch.object(
                nl_router, "safe_reply",
                AsyncMock(side_effect=lambda m, *a, **k: sent.append(a[0] if a else k.get("content"))),
            ):
                handled = await nl_router.try_execute_natural_command(bot, message, content)
            return handled, sent, target, bot

        return asyncio.run(_go())

    def test_nl_channel_mutations_respect_channel_overwrites(self):
        cases = [
            ("انجل خلي وصف الروم جديد", "edit", False),
            ("انجل انسخي الروم", "clone", True),
            ("انجل غيري اسم الروم الى جديد", "edit", True),
        ]
        for content, method, invocation_manage in cases:
            with self.subTest(content=content):
                handled, sent, target, _bot = self._run_mutation(
                    content, author_manage=False, invocation_manage=invocation_manage
                )
                self.assertTrue(handled)
                getattr(target, method).assert_not_called()
                self.assertTrue(any("صلاحية" in str(line) for line in sent), sent)

    def test_nl_delete_channel_refused_without_requiring_confirmation_queue(self):
        handled, sent, target, bot = self._run_mutation("انجل احذفي روم", author_manage=False)
        self.assertTrue(handled)
        target.delete.assert_not_called()
        self.assertEqual(bot.pending_confirm, {})
        self.assertTrue(any("صلاحية" in str(line) for line in sent), sent)


class NlMessageChannelManageTest(_ChannelAuthorityBase):
    def test_nl_message_actions_respect_channel_manage_messages(self):
        async def _go():
            author = _member(AUTHOR_ID, position=20, manage_messages=True)
            invocation = self._channel(77, None, author_messages=False)
            self._guild([invocation])
            bot = self._bot()

            async def _route(content, *, reference=None):
                message = _message(author, invocation, content)
                if reference is not None:
                    message.reference = reference
                sent = []
                with mock.patch.object(
                    nl_router, "safe_reply",
                    AsyncMock(side_effect=lambda m, *a, **k: sent.append(a[0] if a else k.get("content"))),
                ):
                    handled = await nl_router.try_execute_natural_command(bot, message, content)
                return handled, sent

            # sticky add
            await _route("انجل ثبتي رسالة ثابتة: مرحبا")
            invocation.send.assert_not_called()

            # sticky remove
            await _route("انجل شيلي الرسالة المثبتة بالشات")
            bot.db.remove_sticky.assert_not_called()

            # delete referenced message
            handled, _ = await _route(
                "انجل احذفي هذي الرسالة", reference=MagicMock(message_id=99)
            )
            self.assertTrue(handled)
            invocation.fetch_message.return_value.delete.assert_not_called()

            # purge queue
            handled, _ = await _route("انجل امسحي 10 رسائل")
            self.assertTrue(handled)
            return bot

        bot = asyncio.run(_go())
        self.assertEqual(bot.pending_confirm, {})

    def test_nl_purge_confirm_respects_channel_overwrite(self):
        async def _go():
            author = _member(AUTHOR_ID, position=20, manage_messages=True)
            invocation = self._channel(77, None, author_messages=True)
            self._guild([invocation])
            bot = self._bot()

            async def _route(content):
                message = _message(author, invocation, content)
                with mock.patch.object(nl_router, "safe_reply", AsyncMock()):
                    return await nl_router.try_execute_natural_command(bot, message, content)

            await _route("انجل امسحي 10 رسائل")
            self.assertEqual(len(bot.pending_confirm), 1)
            invocation.permissions_for = MagicMock(
                side_effect=lambda member: (
                    discord.Permissions.none() if member.id == AUTHOR_ID else discord.Permissions.all()
                )
            )
            await _route("تأكيد")
            return invocation

        invocation = asyncio.run(_go())
        invocation.purge.assert_not_called()


class NlSelfNicknamePermissionTest(_ChannelAuthorityBase):
    def _run(self, *, change_nickname):
        async def _go():
            author = _member(AUTHOR_ID, position=10, change_nickname=change_nickname)
            author.edit = AsyncMock()
            invocation = self._channel(77, None)
            self._guild([invocation])
            message = _message(author, invocation, "انجل غيري لقبي الى ملك")
            bot = self._bot()
            sent = []
            with mock.patch.object(
                nl_router, "safe_reply",
                AsyncMock(side_effect=lambda m, *a, **k: sent.append(a[0] if a else k.get("content"))),
            ):
                handled = await nl_router.try_execute_natural_command(bot, message, message.content)
            return handled, sent, author

        return asyncio.run(_go())

    def test_nl_self_nickname_requires_change_nickname_permission(self):
        handled, sent, author = self._run(change_nickname=False)
        self.assertTrue(handled)
        author.edit.assert_not_called()
        self.assertTrue(any("لقب" in str(line) or "صلاحية" in str(line) for line in sent), sent)

        handled, _sent, author = self._run(change_nickname=True)
        self.assertTrue(handled)
        author.edit.assert_awaited_once()


class NlAnnounceCallerAccessTest(_ChannelAuthorityBase):
    def _run(self, *, view=True, send=True):
        async def _go():
            author = _member(AUTHOR_ID, position=20, manage_guild=True)
            invocation = self._channel(77, None)
            secret = self._channel(88, None)
            secret.permissions_for = MagicMock(
                side_effect=lambda member: (
                    discord.Permissions(view_channel=view, send_messages=send)
                    if member.id == AUTHOR_ID else discord.Permissions.all()
                )
            )
            self._guild([invocation, secret])
            message = _message(
                author, invocation, "انجل اعلني في <#88>: مرحبا", channel_mentions=[secret]
            )
            bot = self._bot()
            sent = []
            with mock.patch.object(
                nl_router, "safe_reply",
                AsyncMock(side_effect=lambda m, *a, **k: sent.append(a[0] if a else k.get("content"))),
            ):
                handled = await nl_router.try_execute_natural_command(bot, message, message.content)
            return handled, sent, secret

        return asyncio.run(_go())

    def test_nl_announce_requires_caller_view_and_send_in_target_channel(self):
        for view, send in ((False, True), (True, False)):
            with self.subTest(view=view, send=send):
                handled, sent, secret = self._run(view=view, send=send)
                self.assertTrue(handled)
                secret.send.assert_not_called()
                self.assertTrue(any("صلاحية" in str(line) for line in sent), sent)

    def test_nl_announce_sends_when_caller_can_view_and_send(self):
        handled, _sent, secret = self._run(view=True, send=True)
        self.assertTrue(handled)
        secret.send.assert_awaited_once()


class NlClearWarningsRecheckTest(_ChannelAuthorityBase):
    def test_nl_clear_warnings_rechecks_hierarchy_at_confirm_time(self):
        async def _go():
            author = _member(AUTHOR_ID, position=20, moderate_members=True)
            target = _member(TARGET_ID, position=10)
            invocation = self._channel(77, None)
            guild = self._guild([invocation])
            guild.get_member = MagicMock(return_value=target)
            guild.fetch_member = AsyncMock(return_value=target)
            bot = self._bot()
            bot.db.clear_warnings = AsyncMock(return_value=2)

            queue_msg = _message(author, invocation, "انجل امسحي انذارات <@7>", mentions=[target])
            with mock.patch.object(nl_router, "safe_reply", AsyncMock()):
                await nl_router.try_execute_natural_command(bot, queue_msg, queue_msg.content)
            self.assertEqual(len(bot.pending_confirm), 1)

            target.top_role.position = 50
            confirm_msg = _message(author, invocation, "تأكيد")
            with mock.patch.object(nl_router, "safe_reply", AsyncMock()):
                await nl_router.try_execute_natural_command(bot, confirm_msg, "تأكيد")
            return bot

        bot = asyncio.run(_go())
        bot.db.clear_warnings.assert_not_called()


class TriggerPurgeAuthorityTest(_ChannelAuthorityBase):
    def _setup(self):
        author = _member(AUTHOR_ID, position=20, manage_messages=True)
        invocation = self._channel(77, None, author_messages=True)
        guild = self._guild([invocation])
        bot = self._bot()
        bot.action_triggers_cache[guild.id] = {
            "مسح": {"phrase": "مسح", "action_type": "purge", "param_value": 5, "custom_reply": ""}
        }
        return author, invocation, guild, bot

    def test_trigger_purge_queue_respects_channel_overwrite(self):
        async def _go():
            author, invocation, guild, bot = self._setup()
            invocation.permissions_for = MagicMock(
                side_effect=lambda member: (
                    discord.Permissions.none() if member.id == AUTHOR_ID else discord.Permissions.all()
                )
            )
            message = _message(author, invocation, "مسح")
            with mock.patch.object(nl_router, "safe_reply", AsyncMock()), \
                 mock.patch.object(nl_router, "check_staff_action_permission", return_value=True):
                handled = await nl_router.try_execute_custom_action_trigger(bot, message)
            return handled, bot, invocation

        handled, bot, invocation = asyncio.run(_go())
        self.assertTrue(handled)
        self.assertEqual(bot.pending_confirm, {})
        invocation.purge.assert_not_called()

    def test_trigger_purge_confirm_respects_channel_overwrite(self):
        async def _go():
            author, invocation, guild, bot = self._setup()
            message = _message(author, invocation, "مسح")
            with mock.patch.object(nl_router, "safe_reply", AsyncMock()), \
                 mock.patch.object(nl_router, "check_staff_action_permission", return_value=True):
                await nl_router.try_execute_custom_action_trigger(bot, message)
            self.assertEqual(len(bot.pending_confirm), 1)
            invocation.permissions_for = MagicMock(
                side_effect=lambda member: (
                    discord.Permissions.none() if member.id == AUTHOR_ID else discord.Permissions.all()
                )
            )
            confirm = _message(author, invocation, "تأكيد")
            with mock.patch.object(nl_router, "safe_reply", AsyncMock()), \
                 mock.patch.object(nl_router, "check_staff_action_permission", return_value=True):
                await nl_router.try_execute_natural_command(bot, confirm, "تأكيد")
            return invocation

        invocation = asyncio.run(_go())
        invocation.purge.assert_not_called()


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
