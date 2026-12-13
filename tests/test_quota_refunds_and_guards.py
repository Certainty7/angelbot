"""Guild AI quota is refunded on provider failures and only spent when it can be used."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import discord

from angel.brain import AIServiceError
from angel.router import commands
from cogs.ai_chat import AiChat
from cogs.memory_rules import MemoryRules
from angel.router import triggers


def _bot():
    bot = MagicMock()
    bot.quota.check_user_allowed = MagicMock(return_value=(True, ""))
    bot.get_harem_title = MagicMock(return_value=None)
    bot.db.consume_guild_ai_quota = AsyncMock(return_value=(True, 1))
    bot.db.refund_guild_ai_quota = AsyncMock()
    bot.summarize_cooldowns = {}
    return bot


def _interaction(*, guild=True, member=False):
    interaction = MagicMock()
    interaction.guild = MagicMock(id=1) if guild else None
    interaction.user = MagicMock(spec=discord.Member) if member else MagicMock()
    interaction.user.id = 7
    interaction.response.send_message = AsyncMock()
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


class TranslateRefundTest(unittest.TestCase):
    def _run(self, exc, *, mistress=False, guild=True):
        bot = _bot()
        bot.ai.custom_prompt = AsyncMock(side_effect=exc)
        interaction = _interaction(guild=guild)
        with patch("cogs.ai_chat.is_mistress", return_value=mistress):
            asyncio.run(AiChat.translate_cmd.callback(AiChat(bot), interaction, "hello", "French"))
        return bot

    def test_translate_refunds_guild_quota_on_ai_error_and_unexpected_error(self):
        for error in (AIServiceError("down"), RuntimeError("boom")):
            bot = self._run(error)
            bot.db.refund_guild_ai_quota.assert_awaited_once_with(1)

    def test_translate_does_not_refund_for_mistress_or_dm(self):
        for kwargs in ({"mistress": True}, {"guild": False}):
            bot = self._run(AIServiceError("down"), **kwargs)
            bot.db.consume_guild_ai_quota.assert_not_awaited()
            bot.db.refund_guild_ai_quota.assert_not_awaited()

    def test_translate_refunds_when_defer_itself_fails(self):
        bot = _bot()
        bot.ai.custom_prompt = AsyncMock()
        interaction = _interaction(guild=True)
        interaction.response.defer = AsyncMock(side_effect=RuntimeError("expired"))
        with patch("cogs.ai_chat.is_mistress", return_value=False):
            asyncio.run(AiChat.translate_cmd.callback(AiChat(bot), interaction, "hello", "French"))
        bot.db.refund_guild_ai_quota.assert_awaited_once_with(1)

    def test_refund_helper_logs_instead_of_raising(self):
        bot = _bot()
        bot.db.refund_guild_ai_quota = AsyncMock(side_effect=RuntimeError("locked"))
        with patch("cogs.ai_chat.logger") as log:
            asyncio.run(AiChat(bot)._refund_guild_quota(1))
        log.warning.assert_called_once()


class SummarizeRefundTest(unittest.TestCase):
    def _run(self, exc):
        bot = _bot()
        interaction = _interaction(member=True)
        interaction.channel = MagicMock()
        interaction.channel.permissions_for.return_value = MagicMock(
            read_messages=True, read_message_history=True
        )
        with patch("cogs.ai_chat.is_mistress", return_value=False), \
             patch("cogs.ai_chat.analyze_channel_history_deep", AsyncMock(side_effect=exc)):
            asyncio.run(AiChat.summarize_channel_cmd.callback(AiChat(bot), interaction, 50))
        return bot

    def test_summarize_channel_refunds_guild_quota_on_ai_and_discord_errors(self):
        for error in (AIServiceError("down"), discord.Forbidden(MagicMock(), "no")):
            bot = self._run(error)
            bot.db.refund_guild_ai_quota.assert_awaited_once_with(1)

    def test_summarize_channel_refunds_when_defer_itself_fails(self):
        bot = _bot()
        interaction = _interaction(member=True)
        interaction.channel = MagicMock()
        interaction.channel.permissions_for.return_value = MagicMock(
            read_messages=True, read_message_history=True
        )
        interaction.response.defer = AsyncMock(side_effect=RuntimeError("expired"))
        with patch("cogs.ai_chat.is_mistress", return_value=False):
            asyncio.run(AiChat.summarize_channel_cmd.callback(AiChat(bot), interaction, 50))
        bot.db.refund_guild_ai_quota.assert_awaited_once_with(1)


class NaturalLanguageSummaryRefundTest(unittest.TestCase):
    def test_nl_channel_summary_refunds_guild_quota_on_failure(self):
        bot = _bot()
        message = MagicMock()
        message.channel.id = 5
        message.channel.typing.return_value.__aenter__ = AsyncMock()
        message.channel.typing.return_value.__aexit__ = AsyncMock()
        guild = MagicMock(id=1)
        author = MagicMock(id=7)

        with patch.object(commands, "can_read_history", return_value=True), \
             patch.object(commands, "safe_reply_proxy", AsyncMock()) as reply, \
             patch.object(commands, "analyze_channel_history_deep",
                          AsyncMock(side_effect=AIServiceError("down"))):
            handled = asyncio.run(commands._handle_channel_summary_and_system(
                bot, message, author, guild, False, None, "لخصي الشات", "لخصي الشات"
            ))

        self.assertTrue(handled)
        bot.db.refund_guild_ai_quota.assert_awaited_once_with(1)
        reply.assert_awaited()
        self.assertIn("تعذر تلخيص", reply.await_args.args[1])


class RulesGuardTest(unittest.TestCase):
    def _cog(self, *, is_staff=False, has_corpus=True, rules_channel=None):
        bot = _bot()
        bot.db.rules_corpus_exists = AsyncMock(return_value=has_corpus)
        bot.db.search_rules = AsyncMock()
        interaction = _interaction(member=True)
        interaction.user.guild_permissions.manage_guild = is_staff
        interaction.guild.rules_channel = rules_channel
        cog = MemoryRules(bot)
        answer = AsyncMock(return_value="rules text")
        with patch("cogs.memory_rules.is_mistress", return_value=False), \
             patch("cogs.memory_rules.rules_mod.answer", answer), \
             patch("cogs.memory_rules.rules_mod.index_channel", AsyncMock()):
            asyncio.run(MemoryRules.rules_cmd.callback(cog, interaction, "what?", False))
        return bot, interaction, answer

    def test_unauthorized_refresh_spends_no_quota_or_dead_search(self):
        bot = _bot()
        bot.db.rules_corpus_exists = AsyncMock(return_value=True)
        bot.db.search_rules = AsyncMock()
        interaction = _interaction(member=True)
        interaction.user.guild_permissions.manage_guild = False
        interaction.guild.rules_channel = None
        cog = MemoryRules(bot)
        with patch("cogs.memory_rules.is_mistress", return_value=False):
            asyncio.run(MemoryRules.rules_cmd.callback(cog, interaction, "what?", True))
        bot.quota.check_user_allowed.assert_not_called()
        bot.db.search_rules.assert_not_awaited()
        interaction.response.send_message.assert_awaited()

    def test_empty_corpus_spends_no_quota_or_dead_search(self):
        bot, interaction, answer = self._cog(is_staff=False, has_corpus=False, rules_channel=None)
        bot.quota.check_user_allowed.assert_not_called()
        bot.db.search_rules.assert_not_awaited()
        answer.assert_not_awaited()

    def test_valid_corpus_checks_quota_once_and_never_calls_search_rules(self):
        bot, interaction, answer = self._cog(is_staff=False, has_corpus=True)
        bot.quota.check_user_allowed.assert_called_once()
        bot.db.search_rules.assert_not_awaited()
        answer.assert_awaited_once()


class TriggerUsageGuardTest(unittest.TestCase):
    def _message(self, content):
        message = MagicMock()
        message.content = content
        message.guild = MagicMock(id=1)
        message.author = MagicMock(id=7)
        return message

    def _bot(self, phrase, act, reply=""):
        bot = MagicMock()
        bot.action_triggers_cache = {1: {phrase: {
            "phrase": phrase, "action_type": act, "custom_reply": reply,
            "param_value": 15, "usage_count": 0,
        }}}
        bot.db.increment_trigger_usage = AsyncMock()
        return bot

    def test_triggers_do_not_increment_usage_for_unauthorized_member(self):
        bot = self._bot("طرد", "kick")
        message = self._message("طرد")
        with patch.object(triggers, "check_staff_action_permission_proxy", return_value=False):
            result = asyncio.run(triggers.try_execute_custom_action_trigger(bot, message))
        self.assertFalse(result)
        bot.db.increment_trigger_usage.assert_not_awaited()
        self.assertEqual(bot.action_triggers_cache[1]["طرد"]["usage_count"], 0)

    def test_triggers_increment_usage_for_authorized_staff_and_nonempty_reply(self):
        bot = self._bot("تحذير", "warn")
        message = self._message("تحذير")
        with patch.object(triggers, "check_staff_action_permission_proxy", return_value=True), \
             patch.object(triggers, "resolve_natural_target_member", AsyncMock(return_value=None)):
            asyncio.run(triggers.try_execute_custom_action_trigger(bot, message))
        bot.db.increment_trigger_usage.assert_awaited_once()

        reply_bot = self._bot("مرحبا", "reply", reply="هلا")
        with patch.object(triggers, "safe_reply_proxy", AsyncMock()):
            result = asyncio.run(triggers.try_execute_custom_action_trigger(reply_bot, self._message("مرحبا")))
        self.assertTrue(result)
        reply_bot.db.increment_trigger_usage.assert_awaited_once()

    def test_triggers_increment_usage_after_target_resolution(self):
        bot = self._bot("تحذير", "warn")
        message = self._message("تحذير")

        async def resolver(*args, **kwargs):
            bot.db.increment_trigger_usage.assert_not_awaited()
            return None

        with patch.object(triggers, "check_staff_action_permission_proxy", return_value=True), \
             patch.object(triggers, "resolve_natural_target_member", resolver):
            asyncio.run(triggers.try_execute_custom_action_trigger(bot, message))
        bot.db.increment_trigger_usage.assert_awaited_once()

    def test_empty_reply_trigger_does_not_increment(self):
        bot = self._bot("مرحبا", "reply", reply="")
        result = asyncio.run(triggers.try_execute_custom_action_trigger(bot, self._message("مرحبا")))
        self.assertFalse(result)
        bot.db.increment_trigger_usage.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
