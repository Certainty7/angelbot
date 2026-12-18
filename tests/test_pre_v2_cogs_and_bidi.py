"""Regression tests for pre-v2 cog fixes (F-03, F-05, F-06, F-15) and Bi-Di isolation."""
import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock

import discord

from angel.config import MISTRESS_INT_ID
from angel.text import ltr


def _catchup_interaction(bot, messages):
    async def history(limit=60):
        for message in messages:
            yield message

    channel = MagicMock(spec=discord.TextChannel)
    channel.history = history
    channel.permissions_for.return_value = MagicMock(
        read_messages=True, read_message_history=True
    )
    interaction = MagicMock()
    interaction.guild.id = 1
    interaction.channel = channel
    interaction.user = MagicMock()
    interaction.user.id = 42
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


def _message(index: int):
    message = MagicMock()
    message.author.bot = False
    message.author.id = 1000 + index
    message.author.display_name = f"user{index}"
    # Newest-first history: caller passes messages in that order.
    message.content = f"MARKER_{index} " + ("x" * 280)
    return message


class CatchupFixesTest(unittest.TestCase):
    def _bot(self):
        bot = MagicMock()
        bot.db.get_user_prefs = AsyncMock(return_value={})
        bot.db.consume_guild_ai_quota = AsyncMock(return_value=(True, 1))
        bot.quota.check_user_allowed = MagicMock(return_value=(True, None))
        bot.ai.summarize_catchup = AsyncMock(return_value="ملخص")
        return bot

    def test_newest_messages_survive_the_character_cap(self):
        from cogs.setup_and_catchup import SetupAndCatchup

        bot = self._bot()
        cog = SetupAndCatchup(bot)
        # 80 messages of ~300 chars > 15,000: history yields index 0 (newest) first.
        messages = [_message(i) for i in range(80)]
        interaction = _catchup_interaction(bot, messages)

        asyncio.run(SetupAndCatchup.catchup_cmd.callback(cog, interaction, 150))

        payload = bot.ai.summarize_catchup.await_args.args[0]
        self.assertIn("MARKER_0", payload, "the newest message was dropped by the cap")
        self.assertIn("MARKER_1", payload)
        self.assertNotIn("MARKER_79", payload, "oldest messages should be dropped first")
        self.assertGreater(
            payload.index("MARKER_0"),
            payload.index("MARKER_1"),
            "lines must be restored to chronological order after capping newest-first",
        )

    def test_catchup_enforces_member_quota(self):
        from cogs.setup_and_catchup import SetupAndCatchup

        bot = self._bot()
        refusal = "انتهت حصتك اليومية من الرسائل."
        bot.quota.check_user_allowed = MagicMock(return_value=(False, refusal))
        cog = SetupAndCatchup(bot)
        interaction = _catchup_interaction(bot, [_message(0)])

        asyncio.run(SetupAndCatchup.catchup_cmd.callback(cog, interaction, 60))

        bot.quota.check_user_allowed.assert_called_once_with(interaction.user)
        bot.ai.summarize_catchup.assert_not_awaited()
        interaction.followup.send.assert_awaited_once()
        self.assertEqual(interaction.followup.send.await_args.args[0], refusal)


class SyncFailureTest(unittest.TestCase):
    def _run_sync(self, synced_value):
        from cogs.admin import Admin

        bot = MagicMock()
        bot.sync_all_commands_cleanly = AsyncMock(return_value=synced_value)
        cog = Admin(bot)
        interaction = MagicMock()
        interaction.user.id = MISTRESS_INT_ID
        interaction.response.defer = AsyncMock()
        interaction.followup.send = AsyncMock()

        asyncio.run(Admin.sync_cmd.callback(cog, interaction))
        return interaction

    def test_sync_reports_failure_when_sync_returns_false(self):
        interaction = self._run_sync(False)
        interaction.followup.send.assert_awaited_once()
        reply = interaction.followup.send.await_args.args[0]
        self.assertIn("تعذّرت", reply)
        self.assertIn("Discord", reply)
        self.assertEqual(interaction.followup.send.await_args.kwargs.get("ephemeral"), True)

    def test_sync_reports_success_for_true_or_none(self):
        for value in (True, None):
            with self.subTest(value=value):
                interaction = self._run_sync(value)
                self.assertEqual(interaction.followup.send.await_args.args[0], "تمت مزامنة الأوامر.")


class DataCommandKeysTest(unittest.TestCase):
    def _cog(self, delete_result):
        from cogs.memory_rules import MemoryRules

        bot = MagicMock()
        bot.db.count_user_data = AsyncMock(
            return_value={
                "server_messages": 4, "messages": 5, "user_memory": 6, "pinned_facts": 2,
                "ambient_log": 99, "dm_logs": 88, "user_profile": 77,
                "_failed_tables": [],
            }
        )
        bot.db.get_user_prefs = AsyncMock(return_value={"pinned_facts": "أحب القهوة\nأعمل مساءً"})
        bot.db.delete_all_user_data = AsyncMock(return_value=delete_result)
        bot.last_social_target = {}
        bot.active_chat_window = {}
        bot.pending_step = {}
        bot.pending_confirm = {}
        bot.recent_channel_msgs = {}
        bot.user_locks = MagicMock()
        bot.user_locks.pop = MagicMock()
        cog = MemoryRules(bot)
        interaction = MagicMock()
        interaction.user.id = 42
        interaction.guild.id = 1
        interaction.response.send_message = AsyncMock()
        interaction.response.defer = AsyncMock()
        interaction.followup.send = AsyncMock()
        return cog, bot, interaction

    def test_view_shows_real_v2_keys_without_stale_legacy_fields(self):
        from cogs.memory_rules import MemoryRules

        cog, _bot, interaction = self._cog({})
        asyncio.run(
            MemoryRules.data_cmd.callback(cog, interaction, action="view")
        )
        embed = interaction.response.send_message.call_args.kwargs["embed"]
        fields = {field.name: field.value for field in embed.fields}
        self.assertEqual(fields["رسائل مؤرشفة"], "`4`")
        self.assertEqual(fields["رسائل محادثة البوت"], "`5`")
        self.assertEqual(fields["ذاكرة المستخدم"], "`6`")
        self.assertEqual(fields["ملاحظات محفوظة"], "`2`")
        dumped = " ".join(f"{name} {value}" for name, value in fields.items())
        for stale in ("ملاحظات محيطة", "ambient_log", "dm_logs", "user_profile", "`99`", "`88`", "`77`"):
            self.assertNotIn(stale, dumped)
        self.assertNotIn("رسالة خاصة", dumped)

    def test_delete_receipt_uses_real_keys_and_reports_legacy_only_when_present(self):
        from cogs.memory_rules import MemoryRules

        result = {
            "server_messages": 4, "messages": 5, "user_memory": 6, "pinned_facts": 2,
            "legacy": 3, "ambient_log": 99, "dm_logs": 88, "user_profile": 77,
            "_failed_tables": [],
        }
        cog, _bot, interaction = self._cog(result)
        asyncio.run(
            MemoryRules.data_cmd.callback(cog, interaction, action="delete", confirm=True)
        )
        receipt = interaction.followup.send.await_args.args[0]
        for expected in ("`4`", "`5`", "`6`", "`2`", "3", "سجل قديم"):
            self.assertIn(expected, receipt)
        for stale in ("ambient_log", "dm_logs", "user_profile", "رسالة خاصة"):
            self.assertNotIn(stale, receipt)

        cog, _bot, interaction = self._cog({**result, "legacy": 0})
        asyncio.run(
            MemoryRules.data_cmd.callback(cog, interaction, action="delete", confirm=True)
        )
        receipt = interaction.followup.send.await_args.args[0]
        self.assertNotIn("سجل قديم", receipt)


class LtrHelperTest(unittest.TestCase):
    def test_ltr_wraps_with_unicode_isolates_and_preserves_text(self):
        text = "Read Message History"
        wrapped = ltr(text)
        self.assertEqual(wrapped, "\u2066Read Message History\u2069")
        self.assertTrue(wrapped.startswith("\u2066"))
        self.assertTrue(wrapped.endswith("\u2069"))
        self.assertEqual(wrapped[1:-1], text)
        self.assertEqual(ltr(""), "\u2066\u2069")
        self.assertEqual(ltr(ltr("x")), "\u2066\u2066x\u2069\u2069")


if __name__ == "__main__":
    unittest.main()
