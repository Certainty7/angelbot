"""Image generation honours dead/cooling models and passes the requesting user."""

import asyncio
import base64
import unittest
from collections import defaultdict
from unittest.mock import AsyncMock, MagicMock, patch

import discord

from angel.brain import AngelBrainService
from angel import nl_router
from angel.ui import ArtStudioView
from cogs.setup_and_catchup import SetupAndCatchup


class _PostContext:
    def __init__(self, resp):
        self._resp = resp

    async def __aenter__(self):
        return self._resp

    async def __aexit__(self, *exc):
        return False


class _FakeSession:
    def __init__(self):
        self.posts = []

    def post(self, url, **kwargs):
        self.posts.append(url)
        resp = MagicMock()
        resp.status = 200
        resp.json = AsyncMock(return_value={
            "candidates": [{"content": {"parts": [
                {"inlineData": {"data": base64.b64encode(b"image-bytes").decode()}}
            ]}}],
            "usageMetadata": {"promptTokenCount": 1, "candidatesTokenCount": 1},
        })
        return _PostContext(resp)


class ImageGenModelTest(unittest.TestCase):
    def test_image_gen_skips_dead_and_cooling_models(self):
        guard = MagicMock()
        guard.model_usage_stats = defaultdict(int)
        brain = AngelBrainService("key", ["text-model"], guard)
        brain._dead_models.add("m-dead")
        brain._cool("m-cool", 120.0)
        brain._reserve_budget = AsyncMock(return_value=True)
        brain._release_budget = AsyncMock()
        brain._settle_usage = AsyncMock()
        brain.budget_blocked = AsyncMock(return_value=False)
        session = _FakeSession()

        with patch("angel.brain.IMAGE_GEN_MODELS", ["m-dead", "m-cool", "m-ok"]), \
             patch("angel.brain.get_shared_http_session", AsyncMock(return_value=session)):
            data, _prompt = asyncio.run(brain.generate_image_bytes("a cat"))

        self.assertEqual(data, b"image-bytes")
        self.assertEqual(len(session.posts), 1)
        self.assertIn("m-ok", session.posts[0])
        self.assertEqual(brain._reserve_budget.await_count, 1)


class ImageUserPassthroughTest(unittest.TestCase):
    def test_nl_image_generation_passes_user(self):
        bot = MagicMock()
        bot.get_harem_title.return_value = None
        bot.quota.check_user_allowed.return_value = (True, "")
        bot.ai.generate_image_bytes = AsyncMock(return_value=(b"png", "prompt"))
        message = MagicMock()
        message.channel.typing.return_value.__aenter__ = AsyncMock()
        message.channel.typing.return_value.__aexit__ = AsyncMock()
        author = MagicMock()
        author.id = 7

        bot.db.consume_guild_ai_quota = AsyncMock(return_value=(True, 1))
        message.guild = None
        with patch.object(nl_router, "safe_reply", AsyncMock()) as reply:
            handled = asyncio.run(
                nl_router._handle_image_generation(bot, message, author, False, "ارسم صورة قطة", "ارسم صورة قطة")
            )

        self.assertTrue(handled)
        bot.ai.generate_image_bytes.assert_awaited_once_with("قطة", user=author)
        reply.assert_awaited()

    def test_art_studio_regenerate_passes_user_and_suppresses_mentions(self):
        bot = MagicMock()
        bot.get_harem_title.return_value = None
        bot.quota.check_user_allowed.return_value = (True, "")
        bot.ai.generate_image_bytes = AsyncMock(return_value=(b"png", "prompt"))
        view = ArtStudioView("a castle", bot, 7)
        interaction = MagicMock()
        interaction.user.id = 7
        interaction.user = MagicMock()
        interaction.user.id = 7
        interaction.response.defer = AsyncMock()
        interaction.followup.send = AsyncMock()

        with patch("angel.ui.is_mistress", return_value=False):
            asyncio.run(view._regenerate(interaction, "anime", "نسخة"))

        bot.ai.generate_image_bytes.assert_awaited_once()
        self.assertIs(bot.ai.generate_image_bytes.await_args.kwargs["user"], interaction.user)
        sent = interaction.followup.send.await_args.kwargs
        mentions = sent["allowed_mentions"]
        self.assertFalse(mentions.everyone)
        self.assertFalse(mentions.users)
        self.assertFalse(mentions.roles)


class CatchupUserPassthroughTest(unittest.TestCase):
    def test_catchup_passes_user_to_summarize_catchup(self):
        bot = MagicMock()
        bot.db.get_user_prefs = AsyncMock(return_value={})
        bot.db.consume_guild_ai_quota = AsyncMock(return_value=(True, 1))
        bot.quota.check_user_allowed = MagicMock(return_value=(True, None))
        bot.ai.summarize_catchup = AsyncMock(return_value="ملخص")
        cog = SetupAndCatchup(bot)

        message = MagicMock()
        message.author.bot = False
        message.author.id = 7
        message.author.display_name = "member"
        message.content = "hello there"

        async def history(limit=60):
            yield message

        channel = MagicMock(spec=discord.TextChannel)
        channel.history = history
        channel.permissions_for.return_value = MagicMock(read_messages=True, read_message_history=True)

        interaction = MagicMock()
        interaction.guild.id = 1
        interaction.channel = channel
        interaction.user = MagicMock()
        interaction.response.defer = AsyncMock()
        interaction.followup.send = AsyncMock()

        asyncio.run(SetupAndCatchup.catchup_cmd.callback(cog, interaction, 60))

        bot.ai.summarize_catchup.assert_awaited_once()
        self.assertIs(bot.ai.summarize_catchup.await_args.kwargs["user"], interaction.user)


if __name__ == "__main__":
    unittest.main()
