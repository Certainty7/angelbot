"""Regression tests for the 2026 P1/P2 security hardening fixes."""

from collections import deque
import types
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import discord

from angel import actions, audio_source, events, images, nl_router, slash_confirm
from angel.config import _ALLOWED_OWNER_IDS
from angel.media_pipeline.common import _mp4_transcode_argv
from cogs.memory_rules import MemoryRules


def _owner_id() -> int:
  return next(iter(_ALLOWED_OWNER_IDS), 1)


def _member(uid: int, *, voice_ch_id=None, position=10, **perms):
  member = MagicMock(spec=discord.Member)
  member.id = uid
  member.bot = False
  member.display_name = f"m{uid}"
  member.mention = f"<@{uid}>"
  member.guild_permissions = discord.Permissions(**perms)
  member.top_role = types.SimpleNamespace(position=position)
  member.top_role.__ge__ = lambda other: member.top_role.position >= other.position
  member.voice = types.SimpleNamespace(
      channel=types.SimpleNamespace(id=voice_ch_id) if voice_ch_id is not None else None
  )
  return member


class _Role:
  def __init__(self, position: int):
    self.position = position

  def __ge__(self, other):
    return self.position >= other.position

  def __gt__(self, other):
    return self.position > other.position

  def __lt__(self, other):
    return self.position < other.position

  def __le__(self, other):
    return self.position <= other.position


def _role_member(uid: int, *, voice_ch_id=None, position=10, **perms):
  member = _member(uid, voice_ch_id=voice_ch_id, position=position, **perms)
  member.top_role = _Role(position)
  return member


class _Interaction:
  def __init__(self, user_id: int):
    self.user = types.SimpleNamespace(id=user_id)
    self.message = types.SimpleNamespace(edit=AsyncMock())
    self.response = types.SimpleNamespace(
        send_message=AsyncMock(),
        defer=AsyncMock(),
    )
    self.followup = types.SimpleNamespace(send=AsyncMock())


class MusicVoiceGuardTests(unittest.IsolatedAsyncioTestCase):
  def _make_bot(self):
    engine = MagicMock()
    engine.stop = AsyncMock()
    engine.skip = AsyncMock(return_value=types.SimpleNamespace(title="t"))
    cog = types.SimpleNamespace(engine=engine)
    bot = MagicMock()
    bot.get_cog.return_value = cog
    return bot, engine

  def _make_message(self, author, bot_voice_ch_id=100):
    guild = types.SimpleNamespace(
        id=1,
        voice_client=(
            types.SimpleNamespace(channel=types.SimpleNamespace(id=bot_voice_ch_id))
            if bot_voice_ch_id is not None
            else None
        ),
    )
    return types.SimpleNamespace(author=author, guild=guild)

  async def test_other_channel_or_no_voice_blocked_for_stop_and_skip(self):
    bot, engine = self._make_bot()
    for caller in (_member(10, voice_ch_id=None), _member(11, voice_ch_id=200)):
      msg = self._make_message(caller, bot_voice_ch_id=100)
      for action in ("music_stop", "music_skip"):
        out = await nl_router._music_action(bot, msg, {"action": action})
        self.assertIn("القناة الصوتية", out)
    engine.stop.assert_not_awaited()
    engine.skip.assert_not_awaited()

  async def test_disconnected_bot_blocks_caller_outside_voice(self):
    bot, engine = self._make_bot()
    msg = self._make_message(_member(10, voice_ch_id=None), bot_voice_ch_id=None)
    await nl_router._music_action(bot, msg, {"action": "music_stop"})
    await nl_router._music_action(bot, msg, {"action": "music_skip"})
    engine.stop.assert_not_awaited()
    engine.skip.assert_not_awaited()

  async def test_same_channel_allowed(self):
    bot, engine = self._make_bot()
    msg = self._make_message(_member(10, voice_ch_id=100), bot_voice_ch_id=100)
    await nl_router._music_action(bot, msg, {"action": "music_stop"})
    await nl_router._music_action(bot, msg, {"action": "music_skip"})
    engine.stop.assert_awaited_once()
    engine.skip.assert_awaited_once()

  async def test_privileged_callers_override_voice_check(self):
    privileged = (
        _member(12, voice_ch_id=None, manage_channels=True),
        _member(13, voice_ch_id=200, move_members=True),
        _member(_owner_id(), voice_ch_id=None),
    )
    for caller in privileged:
      bot, engine = self._make_bot()
      msg = self._make_message(caller, bot_voice_ch_id=100)
      await nl_router._music_action(bot, msg, {"action": "music_stop"})
      await nl_router._music_action(bot, msg, {"action": "music_skip"})
      engine.stop.assert_awaited_once()
      engine.skip.assert_awaited_once()


class ConfirmationNonceTests(unittest.IsolatedAsyncioTestCase):
  async def test_stale_view_cannot_pop_or_execute_newer_pending_action(self):
    bot = types.SimpleNamespace(pending_confirm={})
    run_old = AsyncMock(return_value="old")
    run_new = AsyncMock(return_value="new")

    slash_confirm.queue_confirmation(
        bot, guild_id=1, author_id=7, channel_id=5, summary="old", run=run_old,
    )
    old_nonce = bot.pending_confirm[(1, 7)]["nonce"]
    self.assertRegex(old_nonce, r"^[0-9a-f]{12}$")
    old_view = slash_confirm.ActionConfirmView(
        bot, guild_id=1, author_id=7, channel_id=5, summary="old", run=run_old, nonce=old_nonce,
    )
    self.assertTrue(old_view.confirm_button.custom_id.endswith(f":{old_nonce}"))
    self.assertTrue(old_view.cancel_button.custom_id.endswith(f":{old_nonce}"))

    slash_confirm.queue_confirmation(
        bot, guild_id=1, author_id=7, channel_id=5, summary="new", run=run_new,
    )
    new_nonce = bot.pending_confirm[(1, 7)]["nonce"]
    self.assertNotEqual(old_nonce, new_nonce)
    new_view = slash_confirm.ActionConfirmView(
        bot, guild_id=1, author_id=7, channel_id=5, summary="new", run=run_new, nonce=new_nonce,
    )

    # Stale confirm, expired confirm, and cancel must leave the newer pending entry intact.
    stale_inter = _Interaction(7)
    await old_view._confirm(stale_inter)
    run_old.assert_not_awaited()
    run_new.assert_not_awaited()
    self.assertEqual(bot.pending_confirm[(1, 7)]["nonce"], new_nonce)

    expired_old = slash_confirm.ActionConfirmView(
        bot, guild_id=1, author_id=7, channel_id=5, summary="old", run=run_old,
        nonce=old_nonce, now=0.0,
    )
    await expired_old._confirm(_Interaction(7))
    self.assertEqual(bot.pending_confirm[(1, 7)]["nonce"], new_nonce)

    cancel_old = slash_confirm.ActionConfirmView(
        bot, guild_id=1, author_id=7, channel_id=5, summary="old", run=run_old, nonce=old_nonce,
    )
    await cancel_old._cancel(_Interaction(7))
    self.assertEqual(bot.pending_confirm[(1, 7)]["nonce"], new_nonce)

    # The matching new view confirms and executes once.
    await new_view._confirm(_Interaction(7))
    run_new.assert_awaited_once()
    self.assertNotIn((1, 7), bot.pending_confirm)

  async def test_take_confirmation_rejects_wrong_nonce_without_popping(self):
    bot = types.SimpleNamespace(pending_confirm={})
    slash_confirm.queue_confirmation(
        bot, guild_id=1, author_id=7, channel_id=5, summary="act", run=AsyncMock(),
    )
    verdict, pending = slash_confirm.take_confirmation(
        bot, guild_id=1, author_id=7, channel_id=5, text="تأكيد", expected_nonce="000000000000",
    )
    self.assertEqual((verdict, pending), (slash_confirm.NONE, None))
    self.assertIn((1, 7), bot.pending_confirm)

  async def test_nl_router_attaches_matching_nonce_to_view(self):
    actor = _role_member(7, position=50, ban_members=True)
    target = _role_member(8, position=10)
    guild = types.SimpleNamespace(
        id=1, owner_id=999, me=_role_member(555, position=100, ban_members=True),
        get_member=lambda uid: actor if uid == 7 else (target if uid == 8 else None),
        fetch_member=AsyncMock(return_value=target),
    )
    bot = types.SimpleNamespace(pending_confirm={})
    msg = types.SimpleNamespace(guild=guild, channel=types.SimpleNamespace(id=9), author=actor)
    with patch.object(nl_router, "safe_reply", new=AsyncMock()) as reply:
      await nl_router._handle_action(
          bot, msg, actor, guild, False, {"action": "ban", "user_id": 8, "reason": "test"},
      )
    entry = bot.pending_confirm[(1, 7)]
    view = reply.await_args.kwargs["view"]
    self.assertEqual(view.nonce, entry["nonce"])
    self.assertTrue(view.confirm_button.custom_id.endswith(f":{entry['nonce']}"))


class RevalidateAndToctouTests(unittest.IsolatedAsyncioTestCase):
  async def test_typed_confirmation_runs_revalidate_and_blocks_on_denial_or_error(self):
    guild = types.SimpleNamespace(id=1)
    channel = types.SimpleNamespace(id=5)
    author = _role_member(7, position=50, ban_members=True)
    msg = types.SimpleNamespace(guild=guild, channel=channel, author=author)

    for revalidate in (
        AsyncMock(return_value=(False, "denied")),
        AsyncMock(side_effect=RuntimeError("boom")),
    ):
      bot = types.SimpleNamespace(pending_confirm={})
      run = AsyncMock(return_value="should not run")
      slash_confirm.queue_confirmation(
          bot, guild_id=1, author_id=7, channel_id=5, summary="ban",
          run=run, revalidate=revalidate,
      )
      with patch.object(nl_router, "safe_reply", new=AsyncMock()) as reply:
        handled = await nl_router._handle_confirmation_reply(bot, msg, author, guild, "تأكيد")
      self.assertTrue(handled)
      revalidate.assert_awaited_once()
      run.assert_not_awaited()
      reply.assert_awaited_once()

  async def test_nl_action_reresolves_actor_in_revalidate_run_and_undo(self):
    stale_actor = _role_member(7, position=50, ban_members=True, moderate_members=True)
    demoted_actor = _role_member(7, position=5, ban_members=False, moderate_members=False)
    target = _role_member(8, position=10)
    target.timeout = AsyncMock()
    current_actor = {"m": stale_actor}
    guild = types.SimpleNamespace(
        id=1, owner_id=999, me=_role_member(555, position=100, ban_members=True, moderate_members=True),
        ban=AsyncMock(),
        get_member=lambda uid: current_actor["m"] if uid == 7 else (target if uid == 8 else None),
        fetch_member=AsyncMock(return_value=target),
    )
    bot = types.SimpleNamespace(pending_confirm={}, send_modlog=AsyncMock())
    msg = types.SimpleNamespace(guild=guild, channel=types.SimpleNamespace(id=9), author=stale_actor)

    with patch.object(nl_router, "safe_reply", new=AsyncMock()):
      await nl_router._handle_action(
          bot, msg, stale_actor, guild, False, {"action": "ban", "user_id": 8, "reason": "x"},
      )
    entry = bot.pending_confirm[(1, 7)]
    current_actor["m"] = demoted_actor

    allowed, _why = await entry["revalidate"]()
    self.assertFalse(allowed)
    outcome = await entry["run"](types.SimpleNamespace(author=demoted_actor))
    guild.ban.assert_not_awaited()
    self.assertIn("صلاحية", outcome)

    # Also verify undo_revalidate re-resolves actor.
    current_actor["m"] = stale_actor
    with patch.object(nl_router, "safe_reply", new=AsyncMock()) as reply:
      await nl_router._handle_action(
          bot, msg, stale_actor, guild, False,
          {"action": "timeout", "user_id": 8, "seconds": 60, "reason": "x"},
      )
    undo_view = reply.await_args.kwargs["view"]
    current_actor["m"] = demoted_actor
    ok, _why = await undo_view.revalidate()
    self.assertFalse(ok)


class VisionOptOutTests(unittest.IsolatedAsyncioTestCase):
  def _make_ref_msg(self, author_id: int):
    att = types.SimpleNamespace(
        content_type="image/png", filename="a.png", url="https://example.com/a.png",
    )
    ref = MagicMock(spec=discord.Message)
    ref.author = types.SimpleNamespace(id=author_id)
    ref.attachments = [att]
    ref.embeds = []
    msg = MagicMock(spec=discord.Message)
    msg.attachments = []
    msg.embeds = []
    msg.reference = types.SimpleNamespace(message_id=99, resolved=ref)
    return msg

  async def test_opted_out_and_db_failure_skip_replied_media(self):
    msg = self._make_ref_msg(42)
    opted_out_db = types.SimpleNamespace(get_user_prefs=AsyncMock(return_value={"opt_out": 1}))
    broken_db = types.SimpleNamespace(get_user_prefs=AsyncMock(side_effect=RuntimeError("db down")))
    with patch.object(images, "download_media_as_base64", new=AsyncMock(return_value=("image/png", "abc"))) as dl:
      self.assertEqual(await images.extract_message_media(msg, db=opted_out_db), [])
      self.assertEqual(await images.extract_message_media(msg, db=broken_db), [])
      dl.assert_not_awaited()

  async def test_non_opted_out_replied_media_is_extracted(self):
    msg = self._make_ref_msg(42)
    db = types.SimpleNamespace(get_user_prefs=AsyncMock(return_value={"opt_out": 0}))
    with patch.object(images, "download_media_as_base64", new=AsyncMock(return_value=("image/png", "abc"))) as dl:
      self.assertEqual(await images.extract_message_media(msg, db=db), [("image/png", "abc")])
      dl.assert_awaited_once_with("https://example.com/a.png")

  async def test_events_on_message_passes_db_to_extract_message_media(self):
    bot = MagicMock()
    bot.db = types.SimpleNamespace(get_user_prefs=AsyncMock(return_value={"opt_out": 0}))
    bot.user = types.SimpleNamespace(id=555)
    bot.pending_step = {}
    bot.pending_confirm = {}
    bot.active_chat_window = {}
    bot.guard_modes_cache = {}
    bot.social_fixer_cache = {}
    bot.recent_social_links = {}
    bot.recent_channel_msgs = {1: deque(maxlen=20)}
    bot.handle_conversation = AsyncMock(return_value=types.SimpleNamespace())
    bot.deliver_turn = AsyncMock(return_value=True)
    msg = MagicMock(spec=discord.Message)
    msg.author = _member(7)
    msg.guild = None
    msg.channel = MagicMock(spec=discord.DMChannel)
    msg.channel.id = 1
    msg.channel.typing = MagicMock(return_value=AsyncMock(__aenter__=AsyncMock(), __aexit__=AsyncMock()))
    msg.content = "شوفي"
    msg.mentions = []
    msg.reference = None
    with patch.object(events, "get_bot", return_value=bot), \
         patch.object(events, "try_execute_natural_command", new=AsyncMock(return_value=False)), \
         patch.object(events, "extract_message_media", new=AsyncMock(return_value=[])) as extract:
      await events.on_message(msg)
    extract.assert_awaited_once_with(msg, db=bot.db)


class P2SecurityPolishTests(unittest.IsolatedAsyncioTestCase):
  def test_ffmpeg_transcode_argv_restricts_protocol_whitelist(self):
    argv = _mp4_transcode_argv("/tmp/in.mp4", "/tmp/out.mp4", 1024)
    idx = argv.index("-i")
    self.assertEqual(argv[idx - 2 : idx], ["-protocol_whitelist", "file,pipe"])

  async def test_memory_forget_rejects_whitespace_only_text(self):
    bot = MagicMock()
    bot.db.forget_user_keyword = AsyncMock()
    cog = MemoryRules(bot)
    interaction = MagicMock()
    interaction.user = _member(7)
    interaction.response.send_message = AsyncMock()
    await cog.memory_cmd.callback(cog, interaction, action="forget", text="   ", confirm=True)
    bot.db.forget_user_keyword.assert_not_awaited()
    interaction.response.send_message.assert_awaited_once()

  async def test_guard_runs_before_music_shortcut_and_matches_discord_com_invite(self):
    self.assertIsNotNone(events.SUSPICIOUS_LINK_REGEX.search("https://discord.com/invite/scam123"))
    bot = MagicMock()
    bot.db.get_user_prefs = AsyncMock(return_value={"opt_out": 0})
    bot.db.log_server_message = AsyncMock()
    bot.work_queue = MagicMock()
    bot.guard_modes_cache = {1: "active"}
    bot.spam_tracker = {(1, 7): deque(maxlen=10)}
    bot.send_modlog = AsyncMock()
    bot._bg_tasks = set()
    msg = MagicMock(spec=discord.Message)
    msg.id = 10
    msg.guild = types.SimpleNamespace(id=1)
    msg.channel = types.SimpleNamespace(id=2, mention="<#2>")
    msg.author = _member(7)
    msg.author.timeout = AsyncMock()
    msg.content = "انجل شغلي https://discord.com/invite/scam123"
    msg.delete = AsyncMock()
    msg.add_reaction = AsyncMock()
    with patch.object(events, "get_bot", return_value=bot), \
         patch.object(events, "parse_play_request", return_value="scam") as parse_play:
      await events.on_message(msg)
    msg.delete.assert_awaited_once()
    msg.author.timeout.assert_awaited_once()
    parse_play.assert_not_called()
    msg.add_reaction.assert_not_awaited()

  async def test_ban_protects_mistress_and_handles_discord_object(self):
    svc = actions.ActionService()
    actor = _role_member(7, position=50, ban_members=True)
    guild = types.SimpleNamespace(id=1, owner_id=999, me=_role_member(555, position=100, ban_members=True), ban=AsyncMock())

    owner_id = _owner_id()
    for target in (MagicMock(spec=discord.User, id=owner_id), discord.Object(id=owner_id)):
      res = await svc.ban(guild, target, actor=actor)
      self.assertFalse(res.ok)
    guild.ban.assert_not_awaited()

    plain_obj = discord.Object(id=123456)
    res = await svc.ban(guild, plain_obj, actor=actor)
    self.assertTrue(res.ok)
    self.assertIn("123456", res.message)
    guild.ban.assert_awaited_once()

  def test_safe_ffmpeg_headers_strips_crlf(self):
    safe = audio_source._safe_ffmpeg_headers({
        "User-Agent": "UA\r\nCookie: secret=1",
        "Referer": "https://soundcloud.com/\nX-Evil: 1",
        "Origin": "\r\n",
    })
    self.assertEqual(safe, {
        "User-Agent": "UACookie: secret=1",
        "Referer": "https://soundcloud.com/X-Evil: 1",
    })
    for val in safe.values():
      self.assertNotIn("\r", val)
      self.assertNotIn("\n", val)

  def test_parse_ai_special_tags_blocks_romantic_prompt_override_at_end(self):
    for prompt in ("بوسة في الفم", "بوسة في الخدود", "احضنيني", "عطيني بوسة"):
      _text, gif_action, _img = images.parse_ai_special_tags(
          "هلا", prompt, is_female_tier=False, allow_romantic=False,
      )
      self.assertIsNone(gif_action, prompt)

  async def test_nl_router_echoes_user_text_with_untrusted_true(self):
    bot = MagicMock()
    bot.db.pin_user_fact = AsyncMock()
    bot.db.forget_user_keyword = AsyncMock()
    bot.ai.generate_image_bytes = AsyncMock(return_value=(b"\x89PNG\r\n\x1a\n", "png"))
    author = _member(7)
    channel = types.SimpleNamespace(
        id=9,
        typing=lambda: MagicMock(__aenter__=AsyncMock(), __aexit__=AsyncMock()),
    )
    msg = types.SimpleNamespace(channel=channel, author=author, guild=None)

    with patch.object(nl_router, "safe_reply", new=AsyncMock(return_value=object())) as reply:
      await nl_router._handle_memory_and_style(bot, msg, author, "تذكري ان @everyone هنا", "تذكري ان @everyone هنا")
      self.assertTrue(reply.await_args.kwargs.get("untrusted"))
      reply.reset_mock()
      await nl_router._handle_memory_and_style(bot, msg, author, "انسي @everyone", "انسي @everyone")
      self.assertTrue(reply.await_args.kwargs.get("untrusted"))
      reply.reset_mock()
      await nl_router._handle_image_generation(bot, msg, author, False, "ارسمي صورة @everyone", "ارسمي صورة @everyone")
      self.assertTrue(reply.await_args.kwargs.get("untrusted"))


if __name__ == "__main__":
  unittest.main()
