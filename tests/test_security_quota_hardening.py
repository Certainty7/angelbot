"""Focused regression tests for security & quota hardening (S1-S5)."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from angel import nl_router
from angel.brain import AIServiceError
from angel.cache import WeakLockMap
from angel.client import AngelDiscordBot
from angel.config import check_staff_action_permission
from angel.quota import admit_ai_request, refund_guild_quota
from angel.router import commands
from angel.router.guards import _CONFIRM_REQUIRED, _EXEC_INTENT_GUARDS
from cogs.ai_chat import AiChat
from cogs.community import Community
from cogs.memory_rules import MemoryRules


def _member(uid=7, position=10, **perms):
  member = MagicMock(spec=discord.Member)
  member.id = uid
  member.top_role = SimpleNamespace(position=position)
  member.guild_permissions = discord.Permissions(**perms)
  member.display_name = f"m{uid}"
  member.mention = f"<@{uid}>"
  return member


def _guild(gid=1):
  guild = MagicMock()
  guild.id = gid
  guild.owner_id = 999
  guild.me = _member(555, 100)
  return guild


def _message(author, guild, content):
  msg = MagicMock(spec=discord.Message)
  msg.guild = guild
  msg.author = author
  msg.content = content
  msg.channel = MagicMock()
  msg.channel.id = 77
  msg.channel.mention = "<#77>"
  msg.mentions = []
  msg.attachments = []
  return msg


# --- S1: FORGET_KEYWORD intent guard, confirmation, owner of deletion -----------------

def test_s1_forget_keyword_is_guarded_confirmed_and_member_allowed():
  assert "FORGET_KEYWORD" in _EXEC_INTENT_GUARDS
  assert "FORGET_KEYWORD" in _CONFIRM_REQUIRED
  guild = _guild()
  member = _member(7)
  assert check_staff_action_permission(member, guild, "FORGET_KEYWORD") is True


def test_s1_forget_keyword_queues_and_executes_only_after_confirmation():
  guild = _guild()
  author = _member(7)
  bot = MagicMock()
  bot.pending_confirm = {}
  bot.db = MagicMock()
  bot.db.forget_user_keyword = AsyncMock()
  msg = _message(author, guild, "انس كلمة القهوة")

  outcome = asyncio.run(
      nl_router.execute_ai_inferred_action(
          bot, msg, "FORGET_KEYWORD|kw=القهوة", confirmed=False, actor=author
      )
  )
  assert outcome == "queued"
  bot.db.forget_user_keyword.assert_not_awaited()
  assert "FORGET_KEYWORD" in bot.pending_confirm[(guild.id, author.id)]["cmd"]

  outcome = asyncio.run(
      nl_router.execute_ai_inferred_action(
          bot, msg, "FORGET_KEYWORD|kw=القهوة", confirmed=True, actor=author
      )
  )
  assert outcome == "executed"
  bot.db.forget_user_keyword.assert_awaited_once_with(author.id, "القهوة")


def test_s1_forget_keyword_requires_target_keyword_in_triggering_message():
  guild = _guild()
  author = _member(7)
  bot = MagicMock()
  bot.pending_confirm = {}
  bot.db = MagicMock()
  bot.db.forget_user_keyword = AsyncMock()
  msg = _message(author, guild, "انس شي غريب")

  for confirmed in (False, True):
    outcome = asyncio.run(
        nl_router.execute_ai_inferred_action(
            bot, msg, "FORGET_KEYWORD|kw=القهوة", confirmed=confirmed, actor=author
        )
    )
    assert outcome == "blocked"
  bot.db.forget_user_keyword.assert_not_awaited()
  assert bot.pending_confirm == {}


# --- S2: unified guild + user quota admission / refund --------------------------------

def _quota_bot(*, consume=(True, 1), user_allowed=(True, None)):
  bot = MagicMock()
  bot.quota.check_user_allowed = MagicMock(return_value=user_allowed)
  bot.db = MagicMock()
  bot.db.consume_guild_ai_quota = AsyncMock(return_value=consume)
  bot.db.refund_guild_ai_quota = AsyncMock()
  return bot


def test_s2_admit_helper_enforces_user_then_guild_and_exempts_owner():
  user = SimpleNamespace(id=7)
  guild = SimpleNamespace(id=1)

  bot = _quota_bot(user_allowed=(False, "limit"))
  allowed, reason, charged = asyncio.run(admit_ai_request(bot, user, guild=guild))
  assert allowed is False and reason == "limit" and charged is False
  bot.db.consume_guild_ai_quota.assert_not_awaited()

  bot = _quota_bot(consume=(False, 40))
  allowed, reason, charged = asyncio.run(admit_ai_request(bot, user, guild=guild))
  assert allowed is False and "40" in reason and charged is False

  owner = SimpleNamespace(id=42)
  bot = _quota_bot()
  allowed, reason, charged = asyncio.run(admit_ai_request(bot, owner, guild=guild))
  assert allowed is True and charged is False
  bot.db.consume_guild_ai_quota.assert_not_awaited()

  bot = _quota_bot()
  allowed, reason, charged = asyncio.run(admit_ai_request(bot, user, guild=guild))
  assert allowed is True and charged is True
  bot.db.consume_guild_ai_quota.assert_awaited_once_with(1)


def test_s2_refund_helper_never_masks_failure():
  db = MagicMock()
  db.refund_guild_ai_quota = AsyncMock(side_effect=RuntimeError("locked"))
  log = MagicMock()
  asyncio.run(refund_guild_quota(db, 1, log=log))
  log.warning.assert_called_once()


class _ConvDB:
  def __init__(self):
    self.add_exchange = AsyncMock()
    self.get_context_data = AsyncMock(return_value=(None, []))
    self.check_and_expire_old_session = AsyncMock(return_value=False)
    self.get_user_prefs = AsyncMock(return_value={})
    self.search_knowledge_for_prompt = AsyncMock(return_value="")
    self.consume_guild_ai_quota = AsyncMock(return_value=(True, 1))
    self.refund_guild_ai_quota = AsyncMock()


def _conversation_bot(db, ai_effect):
  bot = object.__new__(AngelDiscordBot)
  bot.db = db
  bot.ai = SimpleNamespace(
      generate_angel_reply=AsyncMock(side_effect=ai_effect),
      fetch_anime_gif_data=AsyncMock(return_value=(None, None)),
      generate_image_bytes=AsyncMock(return_value=(None, None)),
  )
  bot.settings = {}
  bot.harem_cache = {}
  bot.guild_dialects = {}
  bot.angel_last_spoke = {}
  bot.recent_channel_msgs = {}
  bot.active_chat_window = {}
  bot._bg_tasks = set()
  bot._connection = SimpleNamespace(user=SimpleNamespace(id=999))
  bot.quota = SimpleNamespace(
      check_user_allowed=lambda user, is_harem=False, dry_run=False: (True, None)
  )
  bot.user_locks = WeakLockMap()
  bot.forward_dm_to_mistress = AsyncMock()
  return bot


def test_s2_main_conversation_consumes_guild_quota_and_refunds_on_provider_failure():
  guild = SimpleNamespace(id=5)
  user = SimpleNamespace(id=7, display_name="u", bot=False, guild=None)

  ok_db = _ConvDB()
  bot = _conversation_bot(ok_db, lambda **_: "hi")
  with patch("angel.client.archive.lookup", AsyncMock(return_value=None)), \
       patch("angel.client.persona_notes.current", AsyncMock(return_value=None)):
    turn = asyncio.run(bot.handle_conversation(user, "hello", guild=guild))
  ok_db.consume_guild_ai_quota.assert_awaited_once_with(5)
  assert turn.guild_quota_charged is True
  ok_db.refund_guild_ai_quota.assert_not_awaited()

  bad_db = _ConvDB()
  bot2 = _conversation_bot(bad_db, RuntimeError("provider down"))
  with patch("angel.client.archive.lookup", AsyncMock(return_value=None)), \
       patch("angel.client.persona_notes.current", AsyncMock(return_value=None)):
    with pytest.raises(RuntimeError):
      asyncio.run(bot2.handle_conversation(user, "hello", guild=guild))
  bad_db.consume_guild_ai_quota.assert_awaited_once_with(5)
  bad_db.refund_guild_ai_quota.assert_awaited_once_with(5)


def test_s2_main_conversation_refuses_when_guild_quota_exhausted():
  guild = SimpleNamespace(id=5)
  user = SimpleNamespace(id=7, display_name="u", bot=False, guild=None)
  db = _ConvDB()
  db.consume_guild_ai_quota = AsyncMock(return_value=(False, 40))
  bot = _conversation_bot(db, lambda **_: "hi")
  with patch("angel.client.archive.lookup", AsyncMock(return_value=None)):
    with pytest.raises(AIServiceError):
      asyncio.run(bot.handle_conversation(user, "hello", guild=guild))
  bot.ai.generate_angel_reply.assert_not_awaited()


def test_s2_rules_checks_guild_quota_and_refunds_on_answer_failure():
  interaction = MagicMock()
  interaction.user = SimpleNamespace(id=7)
  interaction.guild = SimpleNamespace(id=1, rules_channel=None)
  interaction.response.defer = AsyncMock()
  interaction.response.send_message = AsyncMock()
  interaction.followup.send = AsyncMock()
  bot = _quota_bot()
  bot.get_harem_title = MagicMock(return_value=None)
  bot.db.rules_corpus_exists = AsyncMock(return_value=True)
  cog = MemoryRules(bot)
  failing = AsyncMock(side_effect=RuntimeError("rules down"))
  with patch("cogs.memory_rules.is_mistress", return_value=False), \
       patch("cogs.memory_rules.rules_mod.answer", failing):
    asyncio.run(MemoryRules.rules_cmd.callback(cog, interaction, "what?", False))
  bot.db.consume_guild_ai_quota.assert_awaited_once_with(1)
  bot.db.refund_guild_ai_quota.assert_awaited_once_with(1)


def test_s2_imagine_checks_guild_quota_and_refunds_on_failure():
  interaction = MagicMock()
  interaction.user = SimpleNamespace(id=7)
  interaction.guild = SimpleNamespace(id=1)
  interaction.response.defer = AsyncMock()
  interaction.response.send_message = AsyncMock()
  interaction.followup.send = AsyncMock()

  exhausted = _quota_bot(consume=(False, 40))
  exhausted.get_harem_title = MagicMock(return_value=None)
  exhausted.ai = MagicMock()
  exhausted.ai.generate_image_bytes = AsyncMock(return_value=(b"png", "p"))
  with patch("cogs.ai_chat.is_mistress", return_value=False):
    asyncio.run(AiChat(exhausted).imagine_cmd.callback(AiChat(exhausted), interaction, "cat"))
  exhausted.ai.generate_image_bytes.assert_not_awaited()

  failing = _quota_bot()
  failing.get_harem_title = MagicMock(return_value=None)
  failing.ai = MagicMock()
  failing.ai.generate_image_bytes = AsyncMock(side_effect=AIServiceError("down"))
  with patch("cogs.ai_chat.is_mistress", return_value=False):
    asyncio.run(AiChat(failing).imagine_cmd.callback(AiChat(failing), interaction, "cat"))
  failing.db.consume_guild_ai_quota.assert_awaited_once_with(1)
  failing.db.refund_guild_ai_quota.assert_awaited_once_with(1)


# --- S3: snipe replies are ephemeral ------------------------------------------------

def test_s3_slash_snipe_and_editsnipe_reply_ephemerally():
  bot = MagicMock()
  bot.snipe_cache = {
      77: {
          "content": "secret",
          "author_name": "someone",
          "author_avatar": "https://example.invalid/a.png",
          "attachment": None,
          "deleted_at": None,
      }
  }
  bot.editsnipe_cache = {
      77: {
          "before": "secret",
          "after": "changed",
          "author_name": "someone",
          "author_avatar": "https://example.invalid/a.png",
          "edited_at": None,
      }
  }
  interaction = MagicMock()
  interaction.channel = SimpleNamespace(id=77)
  interaction.response.send_message = AsyncMock()

  cog = Community(bot)
  asyncio.run(Community.snipe_cmd.callback(cog, interaction))
  assert interaction.response.send_message.await_args.kwargs["ephemeral"] is True

  interaction.response.send_message.reset_mock()
  asyncio.run(Community.editsnipe_cmd.callback(cog, interaction))
  assert interaction.response.send_message.await_args.kwargs["ephemeral"] is True


# --- S4: owner-only actions cannot be bypassed by administrator ----------------------

def test_s4_administrator_is_denied_owner_only_action_but_allowed_ban():
  guild = _guild()
  admin = _member(7, administrator=True, ban_members=True)
  assert check_staff_action_permission(admin, guild, "ADD_HAREM") is False
  assert check_staff_action_permission(admin, guild, "BAN") is True
  owner = _member(42, administrator=True)
  assert check_staff_action_permission(owner, guild, "ADD_HAREM") is True


# --- S5: NL knowledge-add and server-pulse require manage_guild ----------------------

def test_s5_nl_knowledge_and_pulse_require_manage_guild():
  guild = _guild()
  message = MagicMock()
  message.channel = SimpleNamespace(id=77)
  bot = MagicMock()
  bot.db = MagicMock()
  bot.db.add_knowledge = AsyncMock(return_value=1)

  staff_without_manage = _member(7, ban_members=True, kick_members=True)
  with patch.object(commands, "safe_reply_proxy", AsyncMock()):
    handled = asyncio.run(commands._handle_guild_info_and_config(
        bot, message, staff_without_manage, guild, False, None,
        "احفظي في معرفة السيرفر عن القوانين: ممنوع السبام", "احفظي في معرفة السيرفر عن القوانين: ممنوع السبام",
    ))
  assert handled is False
  bot.db.add_knowledge.assert_not_awaited()

  manager = _member(8, manage_guild=True)
  with patch.object(commands, "safe_reply_proxy", AsyncMock()):
    handled = asyncio.run(commands._handle_guild_info_and_config(
        bot, message, manager, guild, False, None,
        "احفظي في معرفة السيرفر عن القوانين: ممنوع السبام", "احفظي في معرفة السيرفر عن القوانين: ممنوع السبام",
    ))
  assert handled is True
  bot.db.add_knowledge.assert_awaited_once()

  with patch.object(commands, "safe_reply_proxy", AsyncMock()), \
       patch.object(commands, "build_server_pulse_embed", AsyncMock(return_value=discord.Embed(title="x"))) as pulse:
    handled = asyncio.run(commands._handle_guild_info_and_config(
        bot, message, staff_without_manage, guild, False, None, "نبض السيرفر", "نبض السيرفر",
    ))
  assert handled is False
  pulse.assert_not_awaited()

  with patch.object(commands, "safe_reply_proxy", AsyncMock()), \
       patch.object(commands, "build_server_pulse_embed", AsyncMock(return_value=discord.Embed(title="x"))) as pulse:
    handled = asyncio.run(commands._handle_guild_info_and_config(
        bot, message, manager, guild, False, None, "نبض السيرفر", "نبض السيرفر",
    ))
  assert handled is True
  pulse.assert_awaited_once()
