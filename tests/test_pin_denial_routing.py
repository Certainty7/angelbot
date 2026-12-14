"""A pin request the member may not make must end routing, not fall through to later handlers.

Before the router split, the denied pin branch returned `False` from the router itself. After
the split it returned `False` from a helper, which the router read as "not mine" and passed on:
a reply such as "انجل سوي تصويت ثبتي ولا لا" from a member without `manage_messages` then
posted a server poll.
"""

import asyncio
import unittest
from unittest import mock
from unittest.mock import AsyncMock, MagicMock

import discord

from angel import nl_router


def _member(*, manage_messages: bool):
    member = MagicMock(spec=discord.Member)
    member.id = 7
    member.guild_permissions = discord.Permissions(manage_messages=manage_messages)
    member.display_name = "m7"
    member.mention = "<@7>"
    member.bot = False
    return member


def _reply_message(author, content):
    channel = MagicMock()
    channel.id = 77
    channel.guild = MagicMock(id=1)
    channel.send = AsyncMock()
    channel.fetch_message = AsyncMock(return_value=MagicMock(pin=AsyncMock(), unpin=AsyncMock()))
    channel.permissions_for = lambda member: author.guild_permissions
    message = MagicMock(spec=discord.Message)
    message.guild = channel.guild
    message.author = author
    message.content = content
    message.channel = channel
    message.mentions = []
    message.reference = MagicMock(message_id=99)
    return message


def _bot():
    bot = MagicMock()
    bot.user = MagicMock(id=555)
    bot.last_social_target = {}
    bot.last_target_channel = {}
    return bot


def _route(content, *, manage_messages):
    message = _reply_message(_member(manage_messages=manage_messages), content)
    with mock.patch.object(nl_router, "safe_reply", new=AsyncMock()) as reply:
        handled = asyncio.run(nl_router.try_execute_natural_command(_bot(), message, content))
    return handled, message, reply


class PinDenialRoutingTest(unittest.TestCase):
    def test_denied_pin_with_a_poll_word_posts_nothing(self):
        handled, message, reply = _route("انجل سوي تصويت ثبتي ولا لا", manage_messages=False)

        self.assertFalse(handled)
        message.channel.send.assert_not_awaited()
        reply.assert_not_awaited()

    def test_permitted_pin_still_pins_the_referenced_message(self):
        handled, message, _ = _route("انجل ثبتي", manage_messages=True)

        self.assertTrue(handled)
        message.channel.fetch_message.assert_any_await(99)
        message.channel.fetch_message.return_value.pin.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()


class PinChannelOverwriteTest(unittest.TestCase):
    def test_channel_overwrite_deny_blocks_pin_and_stops_routing(self):
        message = _reply_message(_member(manage_messages=True), "انجل سوي تصويت ثبتي ولا لا")
        message.channel.guild = message.guild
        message.channel.permissions_for = lambda member: discord.Permissions(
            manage_messages=False
        )
        with mock.patch.object(nl_router, "safe_reply", new=AsyncMock()) as reply:
            handled = asyncio.run(nl_router.try_execute_natural_command(_bot(), message, message.content))

        self.assertFalse(handled)
        message.channel.send.assert_not_awaited()
        message.channel.fetch_message.return_value.pin.assert_not_awaited()
        reply.assert_not_awaited()
