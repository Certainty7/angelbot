"""The Discord client.

Owns the caches, the conversation pipeline and the background tasks. It is a plain `commands.Bot`
subclass that imports what it needs from the package, so bot.py only constructs it and wires the
cogs.
"""
import asyncio
import io
import os
import time
from collections import deque
from .cache import BoundedDefaultDict, BoundedDict, WeakLockMap, channel_buffer, cooldown_map
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple

import discord
from discord import app_commands
from discord.ext import commands, tasks

from angel import archive, sendqueue
from angel.work_queue import BoundedWorkQueue
from angel.brain import AIServiceError, AngelBrainService
from angel.config import (
    KEEP_RECENT_MESSAGES,
    MISTRESS_INT_ID,
    SESSION_TIMEOUT_HOURS,
    SUMMARIZE_THRESHOLD,
    _safe_gc_collect,
    is_mistress,
    logger,
    safe_reply,
)
from angel.db import BotDatabase
from angel.images import parse_ai_special_tags
from angel.media import perform_storage_cleanup
from angel.net import close_shared_http_session
from angel.nl_router import execute_ai_inferred_action
from angel.output_filter import filter_outgoing
from angel.persona import humanize as persona_humanize, humanize_reply, reply_directives, detect_reply_rhythm, trim_emoji
from angel.quota import QuotaGuard, admit_ai_request, refund_guild_quota
from angel.text import plan_reply_delivery

@dataclass
class ConversationTurn:
  """A generated reply plus everything needed to record it *after* Discord accepts it.

  Generation and persistence are separate steps on purpose: the old flow wrote rolling
  memory inside `handle_conversation`, so an HTTP 500 on the send left the database holding
  a reply the user never received.
  """

  text: str
  gif_bytes: Optional[bytes] = None
  gif_url: Optional[str] = None
  image_bytes: Optional[bytes] = None
  session_expired: bool = False
  channel_id: int = 0
  user_id: int = 0
  prompt: str = ""
  exec_cmds: List[str] = field(default_factory=list)
  opt_out: bool = False
  is_dm: bool = False
  message_context: Optional[discord.Message] = None
  context_len: int = 0
  guild_quota_charged: bool = False


async def _generate_conversation_turn(
    client,
    *,
    user,
    prompt,
    media_items,
    ambient_context,
    message_Context,
    cmd,
    effective_channel_id,
    effective_guild,
    effective_member,
    guild_quota_charged,
) -> ConversationTurn:
  async with client.user_locks[user.id]:
    session_expired = await client.db.check_and_expire_old_session(effective_channel_id, user.id, SESSION_TIMEOUT_HOURS)
    summary, messages = await client.db.get_context_data(effective_channel_id, user.id)
    prefs = await client.db.get_user_prefs(user.id)

    # Archive recall is scoped to this guild and to the channels this member can read;
    # a DM gets no archive at all (see archive.lookup).
    knowledge_snippets = await archive.lookup(
        prompt,
        guild=effective_guild,
        member=effective_member,
    )
    if knowledge_snippets:
      knowledge_snippets = "【من أرشيف السيرفر — رسائل حقيقية بتواريخها】\n" + knowledge_snippets
    if effective_guild and prompt:
      _kb = await client.db.search_knowledge_for_prompt(effective_guild.id, prompt)
      knowledge_snippets = ((knowledge_snippets or "") + "\n" + _kb).strip() if _kb else knowledge_snippets

    # Automatic profiling is disabled; explicit /memory pin notes are passed via pinned_prefs.
    profile_facts = []
    allow_romantic = is_mistress(user)

    raw_reply = await client.ai.generate_angel_reply(
        user=user,
        summary=summary,
        recent_messages=messages,
        user_prompt=prompt,
        media_items=media_items,
        ambient_context=ambient_context,
        pinned_prefs=prefs.get("pinned_facts") or None,
        style_mode=prefs.get("style_mode", "realistic"),
        knowledge_snippets=knowledge_snippets,
        profile_facts=profile_facts,
        cmd=cmd,
        rhythm_hint=reply_directives(
            detect_reply_rhythm(prompt),
            client.guild_dialects.get(getattr(effective_guild, "id", 0) or 0),
        ),
    )

    clean_reply, gif_action, image_prompt, exec_cmds = parse_ai_special_tags(
        raw_reply, prompt,
        is_female_tier=is_mistress(user),
        allow_romantic=allow_romantic,
    )
    if not clean_reply:
      # Reaching here means every model returned no visible text after the failover loop
      # above. A confident "تم." hid a failed call; say nothing instead.
      logger.warning("ai-empty after failover cmd=handle_conversation")
      clean_reply = ""
    clean_reply = humanize_reply(clean_reply)
    clean_reply = trim_emoji(persona_humanize(clean_reply, client.settings), 1)

    action_status = "pending" if (exec_cmds and message_Context and message_Context.guild) else "none"
    # The model's prose is generated before the action gate runs, so a claim cannot be
    # verified yet: `pending` replaces it with a promise instead of a false success. The
    # actions themselves run in `commit_turn`, after the reply is delivered.
    clean_reply = filter_outgoing(clean_reply, action_status=action_status)

    gif_bytes: Optional[bytes] = None
    gif_url: Optional[str] = None
    if gif_action:
      gif_bytes, gif_url = await client.ai.fetch_anime_gif_data(
          gif_action, for_female_pair=is_mistress(user), allow_romantic=allow_romantic
      )

    gen_image_bytes: Optional[bytes] = None
    if image_prompt:
      try:
        gen_image_bytes, _ = await client.ai.generate_image_bytes(image_prompt)
      except Exception as img_err:
        logger.warning(f"Image generation error: {img_err}")

    # Nothing is persisted here: the caller commits the turn only after every chunk and
    # file is delivered, so a failed send cannot leave memory holding an unseen reply.
    return ConversationTurn(
        text=clean_reply,
        gif_bytes=gif_bytes,
        gif_url=gif_url,
        image_bytes=gen_image_bytes,
        session_expired=session_expired,
        channel_id=effective_channel_id,
        user_id=user.id,
        prompt=prompt or "",
        exec_cmds=list(exec_cmds or []),
        opt_out=bool(prefs.get("opt_out")),
        is_dm=bool(message_Context is not None and message_Context.guild is None),
        message_context=message_Context,
        context_len=len(messages),
        guild_quota_charged=guild_quota_charged,
    )


class AngelDiscordBot(commands.Bot):

  def __init__(self, db: BotDatabase, ai: AngelBrainService, quota: QuotaGuard):
    intents = discord.Intents.default()
    intents.message_content = True
    # Enable Server Members Intent automatically if ENABLE_MEMBERS_INTENT=1 in .env
    intents.members = (os.getenv("ENABLE_MEMBERS_INTENT", "0").strip().lower() in ("1", "true", "yes"))
    super().__init__(
        command_prefix="!",
        intents=intents,
        help_command=None,
        allowed_mentions=discord.AllowedMentions(
            everyone=False, roles=False, users=True, replied_user=False
        ),
        allowed_installs=app_commands.AppInstallationType(guild=True, user=True),
        allowed_contexts=app_commands.AppCommandContext(
            guild=True, dm_channel=True, private_channel=True
        ),
    )
    self.db = db
    self.ai = ai
    self.quota = quota
    self.user_locks = WeakLockMap()
    self.start_time = datetime.now(timezone.utc)
    self._InitialSyncDone = False

    self.guard_modes_cache: Dict[int, str] = BoundedDict(5000)
    self.modlog_cache: Dict[int, Optional[int]] = BoundedDict(5000)
    self.spam_tracker: Dict[Tuple[int, int], deque] = BoundedDefaultDict(lambda: deque(maxlen=8), maxsize=10000)
    self.pending_step: Dict[Any, Any] = BoundedDict(2000)
    self.last_target_channel: Dict[int, int] = BoundedDict(5000)
    self.last_social_target: Dict[int, int] = BoundedDict(5000)
    self.recent_channel_msgs: Dict[int, deque] = channel_buffer(12)
    self.active_chat_window: Dict[Tuple[int, int], float] = cooldown_map()
    self.social_url_cooldowns: Dict[int, float] = cooldown_map()
    self._bg_tasks: Set[asyncio.Task] = set()
    # One bounded queue for archive and member-index writes: a blocked database must not turn
    # every message into a waiting task, and shutdown must drain instead of cancelling.
    self.work_queue = BoundedWorkQueue("archive", capacity=256)
    # Interaction state: silence map, audit timers
    self.silent_cache: Dict[int, set] = BoundedDict(5000)
    # url hash -> monotonic timestamp, so a re-posted link is not downloaded twice
    self.recent_social_links: Dict[str, float] = BoundedDict(512)
    self.angel_last_spoke: Dict[int, float] = BoundedDict(5000)
    self.guild_dialects: Dict[int, str] = BoundedDict(5000)
    self.social_fixer_cache: Dict[int, bool] = BoundedDict(5000)
    # evolving mood/settings, listening mode, send queue
    self.mood: float = 0.55
    self.settings: Dict[str, float] = {"verbosity": 0.4, "emoji_rate": 0.05, "typo_rate": 0.01, "curiosity": 0.55}
    self.listening: bool = False
    self.sender: Optional[sendqueue.Sender] = None
    # Destructive [EXEC] commands wait here for an explicit "تأكيد" from the same user.
    self.pending_confirm: Dict[Any, Dict[str, Any]] = BoundedDict(2000)
    # /summarize_channel and the natural-language twin share one per-user cooldown.
    self.summarize_cooldowns: Dict[int, float] = cooldown_map()

  async def setup_hook(self):
    await self.db.initialize()
    await self.work_queue.start()
    g_settings = await self.db.get_all_guild_settings_map()
    for gid, srow in g_settings.items():
      self.modlog_cache[gid] = srow.get("modlog_channel_id")
      self.guard_modes_cache[gid] = srow.get("guard_mode") or "off"
      self.guild_dialects[gid] = srow.get("dialect") or "gulf"
      _fixer = srow.get("social_fixer_enabled")
      self.social_fixer_cache[gid] = True if _fixer is None else bool(_fixer)
    # Music is its own cog with its own failure mode, so it can never stop the bot.
    if os.environ.get("MUSIC_ENABLED", "1").strip().lower() not in {"0", "false", "no", "off"}:
      try:
        await self.load_extension("cogs.music")
      except Exception as music_err:  # noqa: BLE001 - a broken voice stack must not block startup
        logger.warning(f"Music cog disabled: {type(music_err).__name__}: {music_err}")
    self.background_scheduler.start()
    self.event_loop_lag_monitor.start()
    try:
      silent_map = await self.db.get_silent_map()
      # Keep the bounded container: assigning a plain dict defeated the cache limit.
      self.silent_cache.clear()
      self.silent_cache.update(silent_map or {})
    except Exception as silence_err:
      logger.warning(f"Silence map init notice: {silence_err}")
    # The budget breaker must keep its handle even when an unrelated row is malformed.
    self.ai.db = self.db
    self.sender = sendqueue.Sender(self, capacity=5, rate_per_sec=0.6)
    self.sender.start()

  async def close(self):
    try:
      self.background_scheduler.cancel()
    except Exception:
      pass
    try:
      self.event_loop_lag_monitor.cancel()
    except Exception:
      pass
    pending = [t for t in self._bg_tasks if not t.done()]
    for task in pending:
      task.cancel()
    try:
      if self.sender is not None:
        await self.sender.stop()
    except Exception:
      pass
    try:
      if pending:
        await asyncio.gather(*pending, return_exceptions=True)
    finally:
      # Drain accepted archive work before the database closes; the queue reports what it
      # could not finish instead of cancelling it silently.
      try:
        unsent = await self.work_queue.drain(timeout=10.0)
        if unsent:
          logger.warning(f"shutdown: {len(unsent)} archive job(s) not persisted: {unsent}")
      except Exception as drain_err:  # noqa: BLE001 - shutdown must continue
        logger.warning(f"archive drain notice: {type(drain_err).__name__}: {drain_err}")
      try:
        await close_shared_http_session()
      finally:
        try:
          await self.db.close()
        finally:
          await super().close()

  async def on_voice_state_update(self, member, before, after):
    """Leave a voice channel once the last human does.

    Without this the bot idled in an empty room forever, holding a voice connection and
    an FFmpeg process.
    """
    if member.bot or self.user is None or member.id == self.user.id:
      return
    guild = member.guild
    voice = guild.voice_client
    if voice is None or voice.channel is None:
      return
    if before.channel is None or before.channel.id != voice.channel.id:
      return
    if after.channel is not None and after.channel.id == voice.channel.id:
      return
    cog = self.get_cog("Music")
    engine = getattr(cog, "engine", None)
    if engine is None:
      return

    async def _leave_if_alone() -> None:
      # A grace period: people switch channels and come back, and a reconnect looks like a
      # leave for a moment.
      await asyncio.sleep(3.0)
      current = guild.voice_client
      if current is None or current.channel is None:
        return
      if any(not m.bot for m in current.channel.members):
        return
      logger.info("music-left-empty guild=%s channel=%s", guild.id, current.channel.id)
      await engine.stop(guild)

    task = asyncio.create_task(_leave_if_alone())
    self._bg_tasks.add(task)
    task.add_done_callback(self._bg_tasks.discard)

  @tasks.loop(seconds=45)
  async def background_scheduler(self):
    # Periodic RAM maintenance: prune stale cooldowns and locks.
    try:
      now_mono = time.monotonic()
      # Prune stale cooldowns and locks to prevent memory creep over days of uptime
      if len(self.user_locks) > 500:
        unlocked = [uid for uid, lk in self.user_locks.items() if not lk.locked()]
        for uid in unlocked[:400]:
          self.user_locks.pop(uid, None)
      if len(self.spam_tracker) > 1000:
        self.spam_tracker.clear()
      # Automatic periodic storage & temp garbage cleanup every 30 minutes (deep every 6 hours)
      last_clean = getattr(self, "_last_auto_cleanup_at", 0.0)
      if now_mono - last_clean >= 1800.0:
        is_deep = (now_mono - getattr(self, "_last_deep_cleanup_at", 0.0)) >= 21600.0
        self._last_auto_cleanup_at = now_mono
        if is_deep:
          self._last_deep_cleanup_at = now_mono
        await perform_storage_cleanup(deep=is_deep)
    except Exception:
      pass

  @background_scheduler.before_loop
  async def before_scheduler(self):
    await self.wait_until_ready()

  @tasks.loop(seconds=30.0)
  async def event_loop_lag_monitor(self):
    """Warn when the asyncio event loop stalls (GIL/CPU contention) instead of silently lagging replies."""
    t0 = time.perf_counter()
    await asyncio.sleep(0.5)
    lag_ms = (time.perf_counter() - t0 - 0.5) * 1000.0
    if lag_ms > 65.0:
      logger.warning(f"EVENT-LOOP-LAG {lag_ms:.1f}ms (CPU contention detected)")

  @event_loop_lag_monitor.before_loop
  async def before_lag_monitor(self):
    await self.wait_until_ready()

  async def sync_all_commands_cleanly(self, clear_guild_dups: bool = False):
    try:
      for guild in self.guilds:
        self.guard_modes_cache[guild.id] = await self.db.get_guard_mode(guild.id)
        if clear_guild_dups:
          self.tree.clear_commands(guild=guild)
          await self.tree.sync(guild=guild)

      await self.tree.sync()
      _safe_gc_collect()
      logger.info("Commands synced cleanly.")
    except Exception as sync_err:
      logger.warning(f"Sync notice: {sync_err}")

  async def on_ready(self):
    if not self._InitialSyncDone:
      self._InitialSyncDone = True
      await self.sync_all_commands_cleanly()

    await self.change_presence(
        activity=discord.Activity(
            type=discord.ActivityType.watching,
            name="Angel 🪽",
        )
    )
    logger.info(
        "Intents: members=%s message_content=%s presences=%s",
        self.intents.members, self.intents.message_content, self.intents.presences,
    )
    logger.info(f"Angel is online as: {self.user} (ID: {self.user.id})")

  async def on_member_join(self, member: discord.Member):
    if member.bot:
      return
    await self.send_modlog(
        member.guild,
        "📥 انضمام عضو جديد",
        f"**العضو:** {member.mention} (`{member.id}`)\n**تاريخ الحساب:** {discord.utils.format_dt(member.created_at, style='R')}",
    )

  async def on_guild_join(self, guild: discord.Guild):
    self.guard_modes_cache[guild.id] = await self.db.get_guard_mode(guild.id)
    try:
      mistress_user = await self.fetch_user(MISTRESS_INT_ID)
      embed = discord.Embed(
          title="🪽 إشعار: دخلتُ سيرفراً جديداً",
          description=(
              f"**السيرفر:** {guild.name}\n"
              f"**المعرف:** `{guild.id}`\n"
              f"**الأعضاء:** `{guild.member_count}`"
          ),
          color=0x2B2D31,
          timestamp=datetime.now(timezone.utc),
      )
      await mistress_user.send(embed=embed)
    except Exception:
      pass

  async def send_modlog(
      self, guild: Optional[discord.Guild], title: str, description: str, color: int = 0x2B2D31
  ):
    if not guild:
      return
    if guild.id not in self.modlog_cache:
      self.modlog_cache[guild.id] = await self.db.get_modlog_channel(guild.id)
    channel_id = self.modlog_cache.get(guild.id)
    if not channel_id:
      return
    channel = guild.get_channel(channel_id)
    if not channel:
      try:
        channel = await guild.fetch_channel(channel_id)
      except Exception:
        channel = None
    if isinstance(channel, discord.abc.Messageable):
      embed = discord.Embed(
          title=title[:256], description=description[:4096], color=color,
          timestamp=datetime.now(timezone.utc),
      )
      try:
        await channel.send(embed=embed)
      except Exception:
        pass

  async def handle_conversation(
      self,
      user: discord.abc.User,
      prompt: str,
      media_items: Optional[List[Tuple[str, str]]] = None,
      ambient_context: Optional[str] = None,
      message_Context: Optional[discord.Message] = None,
      cmd: str = "message",
      channel_id: Optional[int] = None,
      guild: Optional[discord.Guild] = None,
      guild_quota_precharged: bool = False,
  ) -> Tuple[str, Optional[bytes], Optional[str], Optional[bytes], bool]:
    # Rolling memory follows the conversation, so a DM line can never be quoted into a guild
    # prompt. Without a message object (interaction in a DM) the member id is a stable key.
    effective_channel_id = int(
        channel_id
        or getattr(getattr(message_Context, "channel", None), "id", 0)
        or user.id
    )
    effective_guild = guild if guild is not None else getattr(message_Context, "guild", None)
    effective_member = getattr(message_Context, "author", None) or (
        user if isinstance(user, discord.Member) else None
    )
    owns_guild_quota = not guild_quota_precharged
    allowed, deny_reason, guild_quota_charged = await admit_ai_request(
        self,
        user,
        guild=effective_guild,
        consume_guild=owns_guild_quota,
        exempt_from_guild_quota=is_mistress(user),
    )
    if not allowed:
      raise AIServiceError(deny_reason)

    try:
      return await _generate_conversation_turn(
          self,
          user=user,
          prompt=prompt,
          media_items=media_items,
          ambient_context=ambient_context,
          message_Context=message_Context,
          cmd=cmd,
          effective_channel_id=effective_channel_id,
          effective_guild=effective_guild,
          effective_member=effective_member,
          guild_quota_charged=bool(guild_quota_charged and owns_guild_quota),
      )
    except Exception:
      if owns_guild_quota and guild_quota_charged and effective_guild is not None:
        await refund_guild_quota(self.db, effective_guild.id)
      raise

  async def commit_turn(self, turn: ConversationTurn) -> str:
    """Record a delivered turn: actions, rolling memory, ambient state.

    Called only when the caller knows every chunk and file arrived. Returns the aggregate
    action status so callers can log what actually happened.
    """
    action_status = "none"
    context = turn.message_context
    if turn.exec_cmds and context is not None and context.guild is not None:
      statuses = []
      for cmd_str in turn.exec_cmds:
        try:
          statuses.append(await execute_ai_inferred_action(self, context, cmd_str))
        except Exception as act_err:  # noqa: BLE001 - a failed action must not lose the turn
          logger.warning(f"inferred action failed: {type(act_err).__name__}: {act_err}")
          statuses.append("failed")
      for candidate in ("queued", "failed", "executed", "blocked"):
        if candidate in statuses:
          action_status = candidate
          break

    if not turn.opt_out:
      await self.db.add_exchange(turn.channel_id, turn.user_id, turn.prompt or "[صورة]", turn.text)

    if context is not None and context.guild is not None:
      self.angel_last_spoke[context.channel.id] = time.monotonic()
      bot_id = self.user.id if self.user else 0
      buffer = self.recent_channel_msgs.setdefault(context.channel.id, deque(maxlen=40))
      buffer.append((bot_id, f"Angel: {turn.text[:120]}"))

    if turn.context_len + 2 >= SUMMARIZE_THRESHOLD:
      bg_t = asyncio.create_task(self._background_summarize_user(turn.user_id, turn.channel_id))
      self._bg_tasks.add(bg_t)
      bg_t.add_done_callback(self._bg_tasks.discard)

    return action_status

  async def deliver_turn(self, message: discord.Message, turn: ConversationTurn) -> bool:
    """Send every chunk and file, then commit. A failure anywhere commits nothing."""
    delivery = plan_reply_delivery(turn.text, turn.gif_bytes, turn.gif_url, turn.image_bytes)
    if delivery is None:
      return False
    first_chunk, rest_chunks, has_files, use_gif_url = delivery

    files_to_send: List[discord.File] = []
    if has_files:
      if turn.image_bytes:
        files_to_send.append(discord.File(io.BytesIO(turn.image_bytes), filename="angel_art.png"))
      if turn.gif_bytes:
        files_to_send.append(discord.File(io.BytesIO(turn.gif_bytes), filename="angel_reaction.gif"))

    gif_embed = None
    if use_gif_url and turn.gif_url:
      gif_embed = discord.Embed(color=0x2B2D31)
      gif_embed.set_image(url=turn.gif_url)

    sent = await safe_reply(
        message, content=first_chunk, embed=gif_embed, files=files_to_send, untrusted=True
    )
    if sent is None:
      logger.warning("delivery failed: first chunk not accepted; turn not persisted")
      if turn.guild_quota_charged and getattr(message, "guild", None) is not None:
        turn.guild_quota_charged = False
        await refund_guild_quota(self.db, message.guild.id)
      return False
    for chunk in rest_chunks:
      try:
        await message.channel.send(
            content=chunk, allowed_mentions=discord.AllowedMentions.none()
        )
      except Exception as chunk_err:  # noqa: BLE001 - partial delivery must not be recorded
        logger.warning(
            f"delivery failed mid-turn: {type(chunk_err).__name__}: {chunk_err}; "
            f"turn not persisted"
        )
        if turn.guild_quota_charged and getattr(message, "guild", None) is not None:
          turn.guild_quota_charged = False
          await refund_guild_quota(self.db, message.guild.id)
        return False

    await self.commit_turn(turn)
    return True

  async def _background_summarize_user(self, user_id: int, channel_id: int):
    try:
      async with self.user_locks[user_id]:
        summary, updated_messages = await self.db.get_context_data(channel_id, user_id)
        if len(updated_messages) >= SUMMARIZE_THRESHOLD:
          to_summarize = updated_messages[:-KEEP_RECENT_MESSAGES]
          if to_summarize:
            new_summary = await self.ai.summarize_messages(summary, to_summarize)
            max_id = int(to_summarize[-1]["id"])
            await self.db.apply_summary_and_prune(channel_id, user_id, new_summary, max_id)
    except Exception as exc:
      logger.warning("background summarize skipped: %s: %s", type(exc).__name__, exc)
