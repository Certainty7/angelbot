"""Interaction UX: erasure defers and scrubs caches, tickets defer, giveaways end cleanly."""

import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import discord

from angel import ui
from angel.database import BotDatabase
from angel.ui import GiveawayJoinView, TicketPanelView
from cogs.memory_rules import MemoryRules
from cogs.setup_and_catchup import SetupAndCatchup, SetupWizardView


class DataDeleteTest(unittest.TestCase):
    def _bot(self):
        bot = MagicMock()
        bot.db.delete_all_user_data = AsyncMock(return_value={})
        bot.recent_speakers = {}
        bot.last_social_target = {}
        bot.active_chat_window = {}
        bot.pending_step = {}
        bot.pending_confirm = {}
        bot.afk_cache = {}
        bot.harem_cache = {7: {"custom_title": "x"}}
        bot.recent_channel_msgs = {}
        bot.user_locks = {}
        bot.snipe_cache = {10: {"author_id": 7, "content": "gone"}, 11: {"author_id": 8, "content": "keep"}}
        bot.editsnipe_cache = {12: {"author_id": 7}, 13: {"author_id": 8}}
        return bot

    def test_data_delete_defers_before_db_and_scrubs_snipe_caches(self):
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
        self.assertNotIn(10, bot.snipe_cache)
        self.assertIn(11, bot.snipe_cache)
        self.assertNotIn(12, bot.editsnipe_cache)
        self.assertIn(13, bot.editsnipe_cache)
        interaction.followup.send.assert_awaited_once()
        self.assertTrue(interaction.followup.send.await_args.kwargs["ephemeral"])

    def test_on_message_delete_and_edit_store_author_id(self):
        source = (Path(__file__).resolve().parent.parent / "bot.py").read_text(encoding="utf-8")
        self.assertIn('"author_id": message.author.id', source)
        self.assertIn('"author_id": before.author.id', source)


class TicketDeferTest(unittest.TestCase):
    class _RecordingLock:
        def __init__(self, order):
            self.order = order

        async def __aenter__(self):
            self.order.append("lock")

        async def __aexit__(self, *exc):
            return False

    def _interaction(self):
        interaction = MagicMock()
        interaction.user.id = 7
        interaction.user.display_name = "member"
        interaction.user.mention = "<@7>"
        interaction.response.is_done.return_value = False
        interaction.response.defer = AsyncMock()
        interaction.followup.send = AsyncMock()
        interaction.response.send_message = AsyncMock()
        return interaction

    def _guild(self):
        guild = MagicMock()
        guild.id = 1
        guild.text_channels = []
        guild.default_role = MagicMock()
        guild.me = MagicMock()
        return guild

    def test_ticket_panel_defers_before_channel_creation_and_uses_followup(self):
        bot = MagicMock()
        view = TicketPanelView(bot)
        interaction = self._interaction()
        guild = self._guild()
        interaction.guild = guild
        order = []
        bot.user_locks = {(1, 7): self._RecordingLock(order)}
        ticket = MagicMock()
        ticket.mention = "<#50>"
        ticket.send = AsyncMock()
        interaction.response.defer = AsyncMock(side_effect=lambda **kw: order.append("defer"))
        guild.create_text_channel = AsyncMock(side_effect=lambda **kw: order.append("create") or ticket)

        with patch.object(ui, "get_or_fetch_member", AsyncMock(return_value=None)):
            asyncio.run(TicketPanelView.open_ticket(view, interaction, MagicMock()))

        self.assertEqual(order[:3], ["defer", "lock", "create"])
        interaction.followup.send.assert_awaited()
        self.assertTrue(interaction.followup.send.await_args.kwargs["ephemeral"])

    def test_ticket_panel_forbidden_uses_followup(self):
        bot = MagicMock()
        view = TicketPanelView(bot)
        interaction = self._interaction()
        guild = self._guild()
        interaction.guild = guild
        bot.user_locks = {(1, 7): self._RecordingLock([])}
        guild.create_text_channel = AsyncMock(side_effect=discord.Forbidden(MagicMock(), "no"))

        with patch.object(ui, "get_or_fetch_member", AsyncMock(return_value=None)):
            asyncio.run(TicketPanelView.open_ticket(view, interaction, MagicMock()))

        interaction.followup.send.assert_awaited()
        self.assertTrue(interaction.followup.send.await_args.kwargs["ephemeral"])


class GiveawayTest(unittest.TestCase):
    def _db(self):
        return BotDatabase(Path(tempfile.mkdtemp(prefix="angel_gw_")) / "db.sqlite")

    def test_toggle_giveaway_participant_returns_none_when_ended(self):
        async def run():
            db = self._db()
            await db.initialize()
            try:
                await db.create_giveaway(1, 2, 3, "prize", 1, "2030-01-01T00:00:00+00:00")
                joined = await db.toggle_giveaway_participant(1, 7)
                left = await db.toggle_giveaway_participant(1, 7)
                await db.mark_giveaway_ended(1)
                ended = await db.toggle_giveaway_participant(1, 7)
                missing = await db.toggle_giveaway_participant(999, 7)
                return joined, left, ended, missing
            finally:
                await db.close()

        self.assertEqual(asyncio.run(run()), ((True, 1), (False, 0), (None, 0), (None, 0)))

    def test_giveaway_join_view_shows_ended_message(self):
        db = MagicMock()
        db.toggle_giveaway_participant = AsyncMock(return_value=(None, 0))
        view = GiveawayJoinView(db)
        interaction = MagicMock()
        interaction.message.id = 1
        interaction.user.id = 7
        interaction.response.send_message = AsyncMock()

        asyncio.run(GiveawayJoinView.enter_giveaway(view, interaction, MagicMock()))

        message = interaction.response.send_message.await_args.args[0]
        self.assertIn("انتهى", message)
        self.assertNotIn("تم إلغاء مشاركتك", message)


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
