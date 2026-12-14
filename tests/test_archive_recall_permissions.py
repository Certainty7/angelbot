"""archive recall must require Read Message History, not just Read Messages."""

from types import SimpleNamespace
from unittest import mock

import discord

from angel import archive


def _member():
    member = mock.MagicMock(spec=discord.Member)
    member.id = 42
    return member


def _channel(cid, *, read, history):
    channel = mock.MagicMock()
    channel.id = cid
    channel.permissions_for = mock.MagicMock(
        return_value=SimpleNamespace(read_messages=read, read_message_history=history)
    )
    return channel


def test_readable_channels_requires_both_read_messages_and_read_message_history():
    full = _channel(1, read=True, history=True)
    read_only = _channel(2, read=True, history=False)
    history_only = _channel(3, read=False, history=True)
    guild = SimpleNamespace(text_channels=[full, read_only, history_only])

    assert archive._readable_channels(guild, _member()) == {1}


def test_archive_lookup_excludes_channels_without_read_message_history():
    full = _channel(1, read=True, history=True)
    read_only = _channel(2, read=True, history=False)
    guild = SimpleNamespace(id=10, text_channels=[full, read_only])

    bot = mock.MagicMock()
    bot.db.search_archive = mock.AsyncMock(return_value=[])

    with mock.patch.object(archive, "get_bot", return_value=bot):
        import asyncio

        asyncio.run(archive.lookup("انجل متى تكلمنا عن السوني", guild=guild, member=_member()))

    allowed = bot.db.search_archive.await_args.kwargs["allowed_channels"]
    assert allowed == {1}


def test_archive_lookup_returns_none_when_no_channel_grants_history():
    read_only = _channel(2, read=True, history=False)
    guild = SimpleNamespace(id=10, text_channels=[read_only])

    bot = mock.MagicMock()
    bot.db.search_archive = mock.AsyncMock(return_value=[])

    with mock.patch.object(archive, "get_bot", return_value=bot):
        import asyncio

        result = asyncio.run(
            archive.lookup("انجل متى تكلمنا عن السوني", guild=guild, member=_member())
        )

    assert result is None
    bot.db.search_archive.assert_not_awaited()
