"""Focused invariants for the v2.1 overhaul seams."""
import asyncio
import types
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import discord

from angel import command_catalog
from angel.actions import ActionService
from angel.brain import AngelBrainService
from angel.nl_router import parse_action, parse_duration_seconds
from angel.purge import execute_purge
from angel.quota import QuotaGuard


class _Author:
  def __init__(self, uid=1):
    self.id = uid


class _Msg:
  def __init__(self, uid, created_at, *, author=1, pinned=False):
    self.id = uid
    self.created_at = created_at
    self.author = _Author(author)
    self.pinned = pinned
    self.deleted = False

  async def delete(self):
    self.deleted = True


class _Channel:
  def __init__(self, messages, *, fail_bulk=False):
    self.messages = messages
    self.bulk_calls = []
    self.fail_bulk = fail_bulk
    self.mention = "#test"
    self.id = 42

  async def history(self, limit=None, before=None):
    for msg in self.messages:
      yield msg

  async def delete_messages(self, chunk):
    self.bulk_calls.append(list(chunk))
    if self.fail_bulk:
      raise discord.HTTPException(mock.MagicMock(status=400), "bad")
    for msg in chunk:
      msg.deleted = True


class PurgeEngineTests(unittest.IsolatedAsyncioTestCase):
  async def test_bulk_pinned_old_and_fallback(self):
    now = datetime.now(timezone.utc)
    recent = [_Msg(i, now - timedelta(minutes=1)) for i in range(5)]
    pinned = _Msg(90, now, pinned=True)
    old = _Msg(91, now - timedelta(days=15))
    channel = _Channel([*recent, pinned, old], fail_bulk=True)
    with mock.patch("angel.purge.asyncio.sleep", new=mock.AsyncMock()) as sleep:
      report = await execute_purge(channel, limit=10)
    self.assertEqual(report.deleted, 6)
    self.assertEqual(report.old_deleted, 1)
    self.assertEqual(report.pinned_skipped, 1)
    self.assertEqual(report.failed, 0)
    self.assertTrue(all(m.deleted for m in [*recent, old]))
    self.assertFalse(pinned.deleted)
    self.assertTrue(channel.bulk_calls)
    self.assertTrue(sleep.await_count >= 1)

  async def test_scan_cap_and_include_pinned(self):
    now = datetime.now(timezone.utc)
    msgs = [_Msg(i, now, pinned=True) for i in range(3)]
    channel = _Channel(msgs)
    with mock.patch("angel.purge.asyncio.sleep", new=mock.AsyncMock()):
      report = await execute_purge(channel, limit=3, include_pinned=True)
    self.assertEqual(report.deleted, 3)
    self.assertEqual(report.pinned_skipped, 0)


class ActionServiceTests(unittest.IsolatedAsyncioTestCase):
  async def test_owner_cannot_bypass_target_protection(self):
    service = ActionService()
    guild = mock.MagicMock()
    guild.owner_id = 2
    guild.me = None
    target = mock.MagicMock(spec=discord.Member)
    target.id = 2
    target.top_role = mock.MagicMock()
    actor = mock.MagicMock(spec=discord.Member)
    actor.id = 1
    with mock.patch("angel.config.is_mistress", side_effect=lambda u: getattr(u, "id", None) == 1):
      ok, _ = service.can_moderate(actor, target, guild)
    self.assertFalse(ok)

  async def test_warn_uses_db_signature(self):
    bot = mock.MagicMock()
    bot.db.add_warning = mock.AsyncMock(return_value=1)
    bot.send_modlog = mock.AsyncMock()
    service = ActionService(bot)
    guild = mock.MagicMock(id=9)
    guild.get_member.return_value = None
    member = mock.MagicMock(spec=discord.Member)
    member.id = 5
    member.display_name = "M"
    actor = mock.MagicMock(spec=discord.Member)
    actor.id = 1
    actor.guild_permissions = discord.Permissions(moderate_members=True)
    with mock.patch.object(service, "has_perm", return_value=True), mock.patch.object(
        service, "can_moderate", return_value=(True, "")
    ):
      out = await service.warn(guild, member, actor=actor, reason="سبب")
    self.assertTrue(out.ok)
    bot.db.add_warning.assert_awaited_once_with(9, 5, 1, "سبب")


class DeterministicParserTests(unittest.TestCase):
  def _message(self, content):
    return types.SimpleNamespace(
        content=content, mentions=[], role_mentions=[], guild=None,
        channel=types.SimpleNamespace(id=1), reference=None,
    )

  def test_arabic_actions_and_durations(self):
    self.assertEqual(parse_duration_seconds("٥ دقايق"), 300)
    self.assertEqual(parse_action(self._message("امسحي ٥٠ رسالة"), "امسحي ٥٠ رسالة")["action"], "purge")
    self.assertEqual(
        parse_action(self._message("امسحي انذارات <@123456789012345678>"), "امسحي انذارات <@123456789012345678>")["action"],
        "clear_warnings",
    )
    self.assertEqual(parse_action(self._message("اقفلي القناة"), "اقفلي القناة")["action"], "lock")
    self.assertEqual(parse_action(self._message("شغلي أغنية"), "شغلي أغنية")["action"], "music_play")


class HeliumAndCatalogTests(unittest.TestCase):
  def test_thinking_config_and_catalog_invariants(self):
    brain = AngelBrainService("key", ["gemini-4-helium", "gemini-3-flash-preview"], QuotaGuard())
    self.assertIn("thinkingLevel", brain._thinking_config("gemini-4-helium"))
    self.assertIn("thinkingBudget", brain._thinking_config("gemini-3-flash-preview"))
    self.assertIsNone(brain._thinking_config("gemini-nano-banana-2.1"))
    self.assertEqual(len(command_catalog.COMMANDS), 47)
    self.assertEqual(len(command_catalog.CATEGORIES), 8)
    self.assertEqual(len(set(command_catalog.COMMANDS)), 47)


class ArabicNlRouterV21Tests(unittest.TestCase):
  def _message(self, content):
    return types.SimpleNamespace(
        content=content, mentions=[], role_mentions=[], guild=None,
        channel=types.SimpleNamespace(id=1), reference=None,
    )

  def _action(self, content):
    parsed = parse_action(self._message(content), content)
    return parsed["action"] if parsed else None

  def test_lock_unlock_chat_and_channel_phrases(self):
    for phrase in ("انجل سكري الشات", "انجل اقفلي الشات", "سكري القناة", "اقفلي الروم"):
      with self.subTest(phrase=phrase):
        self.assertEqual(self._action(phrase), "lock")
    for phrase in ("انجل افتحي الشات", "انجل فكي قفل الشات", "افتحي القناة", "افتحي الروم"):
      with self.subTest(phrase=phrase):
        self.assertEqual(self._action(phrase), "unlock")

  def test_timeout_and_untimeout_mute_phrases(self):
    self.assertEqual(self._action("انجل اعطيه ميوت"), "timeout")
    parsed = parse_action(self._message("انجل عطيه ميوت 10 دقايق"), "انجل عطيه ميوت 10 دقايق")
    self.assertEqual(parsed["action"], "timeout")
    self.assertEqual(parsed["seconds"], 600)
    for phrase in ("انجل فكي الميوت", "انجل شيلي الميوت عنه"):
      with self.subTest(phrase=phrase):
        self.assertEqual(self._action(phrase), "untimeout")

  def test_ban_unban_bind_phrases(self):
    for phrase in ("انجل بنديه", "انجل بندي @فلان", "انجل احظر @فلان"):
      with self.subTest(phrase=phrase):
        self.assertEqual(self._action(phrase), "ban")
    parsed = parse_action(
        self._message("انجل فكي الباند عن 123456789012345678"),
        "انجل فكي الباند عن 123456789012345678",
    )
    self.assertEqual(parsed["action"], "unban")
    self.assertEqual(parsed["user_id"], 123456789012345678)

  def test_purge_delete_pull_clean_phrases(self):
    parsed = parse_action(self._message("انجل شيلي اخر 20 رسالة"), "انجل شيلي اخر 20 رسالة")
    self.assertEqual(parsed["action"], "purge")
    self.assertEqual(parsed["limit"], 20)
    for phrase in ("انجل احذفي الرسائل", "انجل نظفي الشات", "انجل شيلي الشات"):
      with self.subTest(phrase=phrase):
        self.assertEqual(self._action(phrase), "purge")

  def test_music_stop_phrases(self):
    for phrase in (
        "انجل وقفي الصوت", "انجل وقف الصوت",
        "انجل اطلعي من الروم", "انجل اخرجي من الروم",
        "انجل وقفي الاغنيه", "انجل اوقفي الاغنيه",
    ):
      with self.subTest(phrase=phrase):
        self.assertEqual(self._action(phrase), "music_stop")

  def test_casual_arabic_never_false_triggers_moderation(self):
    for phrase in (
        "انا تعبان اليوم",
        "اسلوبك حلو في الكلام عن اليابان",
        "ماسكتم شي اليوم؟",
        "سكته قلبيه",
        "سلوك الناس",
    ):
      with self.subTest(phrase=phrase):
        self.assertIsNone(parse_action(self._message(phrase), phrase))


class AsyncReplyResolutionTests(unittest.IsolatedAsyncioTestCase):
  async def test_uncached_reference_is_fetched_before_handle_action(self):
    from angel import nl_router

    fetched = types.SimpleNamespace(author=types.SimpleNamespace(id=555))
    channel = types.SimpleNamespace(id=7, fetch_message=mock.AsyncMock(return_value=fetched))
    ref = types.SimpleNamespace(message_id=99, resolved=None)
    message = types.SimpleNamespace(
        content="انجل بنديه", author=types.SimpleNamespace(id=3),
        guild=types.SimpleNamespace(id=8), channel=channel,
        mentions=[], role_mentions=[], reference=ref, attachments=[],
    )
    handle = mock.AsyncMock(return_value=True)
    with mock.patch.object(nl_router, "is_mistress", return_value=False), \
        mock.patch.object(nl_router, "_handle_confirmation_reply", mock.AsyncMock(return_value=False)), \
        mock.patch.object(nl_router, "_handle_memory_and_style", mock.AsyncMock(return_value=False)), \
        mock.patch.object(nl_router, "_handle_action", handle):
      handled = await nl_router.try_execute_natural_command(types.SimpleNamespace(), message, "انجل بنديه")
    self.assertTrue(handled)
    channel.fetch_message.assert_awaited_once_with(99)
    self.assertIs(ref.resolved, fetched)
    self.assertEqual(handle.await_args.args[5], {"action": "ban", "user_id": 555, "reason": "بدون سبب"})

  async def test_fetch_failure_is_swallowed_and_target_stays_missing(self):
    from angel import nl_router

    channel = types.SimpleNamespace(
        id=7, fetch_message=mock.AsyncMock(side_effect=RuntimeError("deleted")),
    )
    ref = types.SimpleNamespace(message_id=99, resolved=None)
    message = types.SimpleNamespace(
        content="انجل بنديه", author=types.SimpleNamespace(id=3),
        guild=types.SimpleNamespace(id=8), channel=channel,
        mentions=[], role_mentions=[], reference=ref, attachments=[],
    )
    handle = mock.AsyncMock(return_value=True)
    with mock.patch.object(nl_router, "is_mistress", return_value=False), \
        mock.patch.object(nl_router, "_handle_confirmation_reply", mock.AsyncMock(return_value=False)), \
        mock.patch.object(nl_router, "_handle_memory_and_style", mock.AsyncMock(return_value=False)), \
        mock.patch.object(nl_router, "_handle_action", handle):
      handled = await nl_router.try_execute_natural_command(types.SimpleNamespace(), message, "انجل بنديه")
    self.assertTrue(handled)
    self.assertEqual(handle.await_args.args[5]["user_id"], None)


class HelpDashboardTests(unittest.TestCase):
  def setUp(self):
    self.actor = types.SimpleNamespace(id=5, guild_permissions=discord.Permissions.none())
    self.guild = types.SimpleNamespace(id=9)
    self.channel = types.SimpleNamespace(id=11)

  def test_overview_is_compact_and_only_lists_visible_categories(self):
    from cogs.control import build_help_embed

    with mock.patch("angel.config.is_mistress", return_value=False):
      visible = command_catalog.entries_for(self.actor, self.guild, self.channel)
      embed = build_help_embed(None, self.actor, self.guild, self.channel)
    self.assertEqual(embed.title, "دليل أوامر أنجل")
    self.assertIn(
        "اختر قسماً من القائمة أدناه، أو اضغط «أوامر الشات المباشرة».",
        embed.description,
    )
    self.assertNotIn("الإشراف", embed.description)
    self.assertNotIn("انجل امسحي", embed.description)
    self.assertNotIn("`", embed.description)
    self.assertEqual(embed.fields, [])
    ai_count = sum(1 for e in visible if e.category == "ai")
    self.assertIn(f"• **الشات والذكاء الاصطناعي** — {ai_count} أوامر", embed.description)
    self.assertLess(len(embed.description.splitlines()), 12)

  def test_channel_is_passed_to_entries_for_not_guild_twice(self):
    from cogs.control import HelpView, build_help_embed

    bot = types.SimpleNamespace(command_mentions={})
    with mock.patch("angel.config.is_mistress", return_value=False), \
        mock.patch("angel.command_catalog.entries_for", wraps=command_catalog.entries_for) as spy:
      build_help_embed(None, self.actor, self.guild, self.channel)
      HelpView(self.actor, self.guild, self.channel, bot=bot)
      for call in spy.call_args_list:
        self.assertEqual(call.args, (self.actor, self.guild, self.channel))

  def test_view_controls_are_author_only_and_mobile_ordered(self):
    from cogs.control import HelpView

    bot = types.SimpleNamespace(command_mentions={})
    with mock.patch("angel.config.is_mistress", return_value=False):
      visible = command_catalog.entries_for(self.actor, self.guild, self.channel)
      view = HelpView(self.actor, self.guild, self.channel, bot=bot)
    self.assertEqual(view.timeout, 300)
    selects = [c for c in view.children if isinstance(c, discord.ui.Select)]
    buttons = [c for c in view.children if isinstance(c, discord.ui.Button)]
    self.assertEqual(len(selects), 1)
    self.assertEqual(len(buttons), 2)
    self.assertEqual(selects[0].row, 0)
    values = [o.value for o in selects[0].options]
    visible_cats = {e.category for e in visible}
    expected = [cid for cid, _en, _ar in command_catalog.CATEGORIES if cid in visible_cats]
    self.assertEqual(values, [*expected, "chat_commands"])
    self.assertNotIn("moderation", values)
    self.assertEqual(buttons[0].label, "أوامر الشات المباشرة")
    self.assertEqual(buttons[0].style, discord.ButtonStyle.primary)
    self.assertEqual(buttons[0].row, 1)
    self.assertEqual(buttons[1].label, "الرئيسية")
    self.assertEqual(buttons[1].style, discord.ButtonStyle.secondary)
    self.assertEqual(buttons[1].row, 1)
    other = types.SimpleNamespace(user=types.SimpleNamespace(id=999))
    same = types.SimpleNamespace(user=types.SimpleNamespace(id=self.actor.id))
    self.assertFalse(asyncio.run(view.interaction_check(other)))
    self.assertTrue(asyncio.run(view.interaction_check(same)))

  def test_category_embed_uses_command_mention_pills_and_fallback(self):
    from cogs.control import _category_embed

    bot = types.SimpleNamespace(command_mentions={"chat": "</chat:123456789>"})
    with mock.patch("angel.config.is_mistress", return_value=False):
      visible = command_catalog.entries_for(self.actor, self.guild, self.channel)
      embed = _category_embed("ai", self.actor, self.guild, self.channel, bot)
    ai_rows = [e for e in visible if e.category == "ai"]
    self.assertIn("\u2067• </chat:123456789>\n↳ حديث مباشر مع أنجل\u2069", embed.description)
    self.assertIn("\u2066/translate\u2069", embed.description)
    self.assertEqual(embed.description.count("\u2067• "), len(ai_rows))
    self.assertEqual(embed.description.count("\n↳ "), len(ai_rows))

  def test_chat_commands_embed_has_real_arabic_examples(self):
    from cogs.control import _chat_commands_embed

    embed = _chat_commands_embed()
    text = embed.description + "\n" + "\n".join(field.value for field in embed.fields)
    for example in (
        "انجل سكري الشات", "انجل احذفي 50 رسالة", "انجل اعطيه ميوت 10 دقايق",
        "انجل بنديه", "انجل شغلي أغنية", "انجل وقفي الصوت",
    ):
      with self.subTest(example=example):
        self.assertIn(example, text)


class CommandMentionCacheTests(unittest.IsolatedAsyncioTestCase):
  async def test_sync_populates_command_mentions_and_fetch_fallback(self):
    from angel import client as client_module
    from angel.client import AngelDiscordBot

    bot = types.SimpleNamespace(
        guilds=[], guard_modes_cache={},
        db=types.SimpleNamespace(get_guard_mode=mock.AsyncMock()),
        tree=mock.MagicMock(), command_mentions={},
    )
    bot.cache_command_mentions = lambda commands: AngelDiscordBot.cache_command_mentions(bot, commands)
    bot.tree.sync = mock.AsyncMock(
        return_value=[types.SimpleNamespace(name="help", id=42), types.SimpleNamespace(name="ban", id=43)]
    )
    with mock.patch.object(client_module, "_safe_gc_collect"):
      self.assertTrue(await AngelDiscordBot.sync_all_commands_cleanly(bot))
    self.assertEqual(bot.command_mentions["help"], "</help:42>")
    self.assertEqual(bot.command_mentions["ban"], "</ban:43>")

    bot.tree.sync = mock.AsyncMock(return_value=[])
    bot.tree.fetch_commands = mock.AsyncMock(return_value=[types.SimpleNamespace(name="play", id=9)])
    with mock.patch.object(client_module, "_safe_gc_collect"):
      self.assertTrue(await AngelDiscordBot.sync_all_commands_cleanly(bot))
    self.assertEqual(bot.command_mentions["play"], "</play:9>")

  async def test_admin_sync_refreshes_command_mentions(self):
    from cogs.admin import Admin

    bot = mock.MagicMock()
    bot.sync_all_commands_cleanly = mock.AsyncMock(return_value=True)
    bot.tree.fetch_commands = mock.AsyncMock(return_value=[types.SimpleNamespace(name="help", id=77)])
    cached = []
    bot.cache_command_mentions = lambda commands: cached.extend(
        (command.name, command.id) for command in commands
    )
    cog = Admin(bot)
    interaction = mock.MagicMock()
    interaction.response.defer = mock.AsyncMock()
    interaction.followup.send = mock.AsyncMock()
    interaction.user = types.SimpleNamespace(id=1)
    with mock.patch("cogs.admin.is_mistress", return_value=True):
      await Admin.sync_cmd.callback(cog, interaction)
    self.assertEqual(cached, [("help", 77)])


if __name__ == "__main__":
  unittest.main()
