"""AI quota gates.

`/translate` used to be a free, unlimited model call; the test drives the real command
callback and asserts the model is never reached once the quota refuses.
"""
import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock

import discord

from cogs.ai_chat import AiChat


def _member(uid=7):
    member = MagicMock(spec=discord.Member)
    member.id = uid
    member.display_name = "member"
    return member


def _interaction(member):
    interaction = MagicMock()
    interaction.user = member
    interaction.guild = MagicMock()
    interaction.guild.id = 1
    interaction.response.send_message = AsyncMock()
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


def _bot(allowed=True, reason=None):
    bot = MagicMock()
    bot.quota.check_user_allowed = MagicMock(return_value=(allowed, reason))
    bot.ai.custom_prompt = AsyncMock(return_value="translated")
    bot.db.consume_guild_ai_quota = AsyncMock(return_value=(True, 1))
    bot.get_harem_title = MagicMock(return_value=None)
    return bot


class TranslateQuotaTest(unittest.TestCase):
    def test_a_refused_user_never_reaches_the_model(self):
        cog = AiChat(_bot(allowed=False, reason="انتهت حصتك اليومية"))
        interaction = _interaction(_member())
        asyncio.run(
            AiChat.translate_cmd.callback(cog, interaction, "hello", "Arabic")
        )
        interaction.response.send_message.assert_awaited()
        cog.bot.ai.custom_prompt.assert_not_awaited()

    def test_the_guild_cap_is_consumed_before_the_call(self):
        bot = _bot()
        bot.db.consume_guild_ai_quota = AsyncMock(return_value=(False, 40))
        cog = AiChat(bot)
        interaction = _interaction(_member())
        asyncio.run(
            AiChat.translate_cmd.callback(cog, interaction, "hello", "Arabic")
        )
        bot.db.consume_guild_ai_quota.assert_awaited_once()
        bot.ai.custom_prompt.assert_not_awaited()

    def test_an_allowed_user_reaches_the_model(self):
        bot = _bot()
        cog = AiChat(bot)
        interaction = _interaction(_member())
        asyncio.run(
            AiChat.translate_cmd.callback(cog, interaction, "hello", "Arabic")
        )
        bot.ai.custom_prompt.assert_awaited_once()
        interaction.followup.send.assert_awaited_once()


class GuildQuotaTest(unittest.TestCase):
    def test_the_daily_cap_is_enforced_per_guild(self):
        from angel.database import BotDatabase
        import os
        import tempfile

        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        db = BotDatabase(path)

        async def _run():
            await db.initialize()
            outcomes = [await db.consume_guild_ai_quota(1) for _ in range(42)]
            return outcomes

        try:
            outcomes = asyncio.run(_run())
        finally:
            asyncio.run(db.close())
            os.unlink(path)

        self.assertTrue(all(allowed for allowed, _used in outcomes[:40]))
        self.assertFalse(outcomes[40][0], "the 41st call must be refused")
        self.assertEqual(outcomes[40][1], 40)


if __name__ == "__main__":
    unittest.main()


class ChatQuotaAndScopeTest(unittest.TestCase):
    def _chat_interaction(self, *, guild=True, owner=False):
        interaction = _interaction(_member(42 if owner else 7))
        interaction.channel_id = 777
        interaction.guild = MagicMock() if guild else None
        if guild:
            interaction.guild.id = 1
        return interaction

    def _chat_bot(self):
        bot = _bot()
        turn = MagicMock()
        turn.text = "hi"
        turn.gif_bytes = None
        turn.gif_url = None
        turn.image_bytes = None
        bot.handle_conversation = AsyncMock(return_value=turn)
        bot.commit_turn = AsyncMock(return_value="none")
        bot.db.refund_guild_ai_quota = AsyncMock()
        bot.get_harem_title = MagicMock(return_value=None)
        return bot

    def test_chat_passes_channel_id_and_guild_to_handle_conversation(self):
        bot = self._chat_bot()
        cog = AiChat(bot)
        interaction = self._chat_interaction()

        asyncio.run(AiChat.chat_cmd.callback(cog, interaction, "hello"))

        kwargs = bot.handle_conversation.await_args.kwargs
        self.assertEqual(kwargs["channel_id"], 777)
        self.assertIs(kwargs["guild"], interaction.guild)

    def test_chat_refuses_when_guild_quota_exhausted(self):
        bot = self._chat_bot()
        bot.db.consume_guild_ai_quota = AsyncMock(return_value=(False, 40))
        cog = AiChat(bot)
        interaction = self._chat_interaction()

        asyncio.run(AiChat.chat_cmd.callback(cog, interaction, "hello"))

        interaction.response.send_message.assert_awaited()
        self.assertTrue(interaction.response.send_message.await_args.kwargs.get("ephemeral"))
        bot.handle_conversation.assert_not_awaited()

    def test_chat_refunds_guild_quota_on_ai_error(self):
        from angel.brain import AIServiceError

        bot = self._chat_bot()
        bot.handle_conversation = AsyncMock(side_effect=AIServiceError("fail"))
        cog = AiChat(bot)
        interaction = self._chat_interaction()

        asyncio.run(AiChat.chat_cmd.callback(cog, interaction, "hello"))

        bot.db.consume_guild_ai_quota.assert_awaited_once_with(1)
        bot.db.refund_guild_ai_quota.assert_awaited_once_with(1)

    def test_chat_skips_guild_quota_in_dm_and_for_owner(self):
        for guild, owner in ((False, False), (True, True)):
            with self.subTest(guild=guild, owner=owner):
                bot = self._chat_bot()
                cog = AiChat(bot)
                interaction = self._chat_interaction(guild=guild, owner=owner)

                asyncio.run(AiChat.chat_cmd.callback(cog, interaction, "hello"))

                bot.db.consume_guild_ai_quota.assert_not_awaited()
