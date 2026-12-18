"""Interaction UX: data erasure defers and scrubs caches, setup access keeps owner bypass."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from cogs.memory_rules import MemoryRules
from cogs.setup_and_catchup import SetupAndCatchup, SetupWizardView


class DataDeleteTest(unittest.TestCase):
    def _bot(self):
        bot = MagicMock()
        bot.db.delete_all_user_data = AsyncMock(return_value={})
        bot.last_social_target = {10: 7, 11: 8}
        bot.active_chat_window = {(1, 7): object(), (1, 8): object()}
        bot.pending_step = {(1, 7): object()}
        bot.pending_confirm = {(1, 8): object()}
        bot.recent_channel_msgs = {1: [(7, "secret"), (8, "kept"), "legacy"]}
        bot.user_locks = {7: object(), 8: object()}
        return bot

    def test_data_delete_defers_before_db_and_scrubs_caches(self):
        bot = self._bot()
        order = []
        bot.db.delete_all_user_data = AsyncMock(side_effect=lambda uid: order.append("db") or {})
        interaction = MagicMock()
        interaction.user.id = 7
        interaction.guild.id = 1
        interaction.response.defer = AsyncMock(side_effect=lambda **kw: order.append(("defer", kw)))
        interaction.response.send_message = AsyncMock()
        interaction.followup.send = AsyncMock()

        asyncio.run(MemoryRules.data_cmd.callback(MemoryRules(bot), interaction, "delete", True))

        self.assertEqual(order[0][0], "defer")
        self.assertTrue(order[0][1]["ephemeral"])
        self.assertEqual(order[1], "db")
        self.assertNotIn(10, bot.last_social_target)
        self.assertIn(11, bot.last_social_target)
        self.assertNotIn((1, 7), bot.active_chat_window)
        self.assertIn((1, 8), bot.active_chat_window)
        self.assertNotIn((1, 7), bot.pending_step)
        self.assertIn((1, 8), bot.pending_confirm)
        self.assertEqual(list(bot.recent_channel_msgs[1]), [(8, "kept")])
        self.assertNotIn(7, bot.user_locks)
        self.assertIn(8, bot.user_locks)
        interaction.followup.send.assert_awaited_once()
        self.assertTrue(interaction.followup.send.await_args.kwargs["ephemeral"])


class SetupAccessTest(unittest.TestCase):
    def test_setup_and_wizard_allow_mistress_without_manage_guild(self):
        interaction = MagicMock()
        interaction.user.id = 7
        interaction.user.guild_permissions.manage_guild = False
        interaction.response.send_message = AsyncMock()
        interaction.guild.id = 1

        view = SetupWizardView(
            owner_user_id=7, guild_id=1, save_callback=AsyncMock()
        )
        with patch("cogs.setup_and_catchup.is_mistress", return_value=True):
            self.assertTrue(asyncio.run(view.interaction_check(interaction)))

        with patch("cogs.setup_and_catchup.is_mistress", return_value=False):
            self.assertFalse(asyncio.run(view.interaction_check(interaction)))

        bot = MagicMock()
        bot.db.get_guild_settings = AsyncMock(return_value={})
        cog = SetupAndCatchup(bot)
        with patch("cogs.setup_and_catchup.is_mistress", return_value=True):
            asyncio.run(SetupAndCatchup.setup_cmd.callback(cog, interaction))
        interaction.response.send_message.assert_awaited()


if __name__ == "__main__":
    unittest.main()
