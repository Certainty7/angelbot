"""Typed, expiring confirmation gate for irreversible slash commands.

Ban, purge, and warning erasure queue through `queue_slash_confirmation` and run
only after the requester presses the author-only confirm button or types `تأكيد`
in the same channel within 60 seconds.
Every slash run closure re-checks permissions and re-resolves its target.
"""
import time
import uuid
from typing import Any, Awaitable, Callable, Dict, Optional, Tuple

import discord

from angel.config import logger

CONFIRM_TTL = 60.0
# Bare "نفذ" and "لا" were triggers once; both are ordinary Arabic words.
CONFIRM_WORDS = ("تأكيد", "تاكيد", "confirm", "نفذي")
CANCEL_WORDS = ("الغاء", "إلغاء", "كنسل", "cancel")
NONE = "none"
EXPIRED = "expired"
WRONG_CHANNEL = "wrong_channel"
CONFIRMED = "confirmed"
CANCELLED = "cancelled"


def confirmation_prompt(summary: str) -> str:
  """The single prompt wording, so no surface can promise a different window."""
  return (
      f"{summary}\n"
      "هذا الإجراء لا يمكن التراجع عنه. اضغط **تأكيد** أو اكتب **تأكيد** خلال 60 ثانية لتنفيذه، "
      "وللإلغاء اضغط **إلغاء** أو اكتب **إلغاء** / **cancel**."
  )


def _disable_view(view: Any) -> None:
  if view is None:
    return
  try:
    for child in getattr(view, "children", []):
      if hasattr(child, "disabled"):
        child.disabled = True
  except Exception:  # noqa: BLE001 - best effort
    pass


async def _edit_resolved_view(interaction: Any, view: Any) -> None:
  _disable_view(view)
  message = getattr(interaction, "message", None)
  editor = getattr(message, "edit", None)
  if editor is None:
    return
  try:
    await editor(view=view)
  except Exception:  # noqa: BLE001 - message may be gone
    pass


class ActionConfirmView(discord.ui.View):
  """Button confirmation with the same 60-second, author-only gate as typed words."""

  def __init__(
      self,
      bot,
      *,
      guild_id: int,
      author_id: int,
      channel_id: int,
      summary: str,
      run: Callable[[Any], Awaitable[str]],
      revalidate: Optional[Callable[[], Awaitable[Tuple[bool, str]]]] = None,
      now: Optional[float] = None,
      timeout: float = CONFIRM_TTL,
      nonce: Optional[str] = None,
  ) -> None:
    super().__init__(timeout=timeout)
    self.bot = bot
    self.guild_id = guild_id
    self.author_id = author_id
    self.channel_id = channel_id
    self.summary = summary
    self.run_action = run
    self.revalidate = revalidate
    self.nonce = nonce or uuid.uuid4().hex[:12]
    self.resolved = False
    self.expires_at = (time.monotonic() if now is None else now) + CONFIRM_TTL
    self.confirm_button = discord.ui.Button(
        label="تأكيد", style=discord.ButtonStyle.success,
        custom_id=f"action:confirm:{guild_id}:{author_id}:{self.nonce}",
    )
    self.cancel_button = discord.ui.Button(
        label="إلغاء", style=discord.ButtonStyle.secondary,
        custom_id=f"action:cancel:{guild_id}:{author_id}:{self.nonce}",
    )
    self.confirm_button.callback = self._confirm
    self.cancel_button.callback = self._cancel
    self.add_item(self.confirm_button)
    self.add_item(self.cancel_button)

  def _finish(self) -> None:
    self.resolved = True
    _disable_view(self)
    self.stop()

  async def interaction_check(self, interaction: discord.Interaction) -> bool:
    if getattr(interaction.user, "id", None) != self.author_id:
      await interaction.response.send_message(
          "هذا الإجراء لصاحب الطلب الأصلي فقط.", ephemeral=True,
      )
      return False
    return True

  async def _confirm(self, interaction: discord.Interaction) -> None:
    if self.resolved:
      await interaction.response.send_message("تم البت في هذا الطلب مسبقاً.", ephemeral=True)
      return
    if time.monotonic() > self.expires_at:
      self._finish()
      verdict = take_confirmation(
          self.bot, guild_id=self.guild_id, author_id=self.author_id,
          channel_id=self.channel_id, text="تأكيد", expected_nonce=self.nonce,
      )[0]
      await interaction.response.send_message(
          "انتهت مهلة التأكيد، ولم يتم تنفيذ أي إجراء. أعد طلب الإجراء.", ephemeral=True,
      )
      await _edit_resolved_view(interaction, self)
      return
    verdict, pending = take_confirmation(
        self.bot, guild_id=self.guild_id, author_id=self.author_id,
        channel_id=self.channel_id, text="تأكيد", expected_nonce=self.nonce,
    )
    if verdict != CONFIRMED:
      self._finish()
      message = {
          EXPIRED: "انتهت مهلة التأكيد، ولم يتم تنفيذ أي إجراء. أعد طلب الإجراء.",
          WRONG_CHANNEL: "يجب تأكيد الإجراء في القناة نفسها التي طُلب فيها.",
      }.get(verdict, "هذا التأكيد لم يعد مرتبطاً بإجراء صالح.")
      await interaction.response.send_message(message, ephemeral=True)
      await _edit_resolved_view(interaction, self)
      return
    self._finish()
    await interaction.response.defer()
    check = getattr(self, "revalidate", None) or (pending or {}).get("revalidate")
    if check is not None:
      try:
        allowed, why = await check()
      except Exception as exc:  # noqa: BLE001
        logger.warning("confirm revalidation failed: %s: %s", type(exc).__name__, exc)
        allowed, why = False, "تعذر التحقق من الصلاحيات الآن، ولم يُنفَّذ أي إجراء."
      if not allowed:
        await interaction.followup.send(why or "لم تعد الصلاحية متاحة، ولم يُنفَّذ أي إجراء.")
        await _edit_resolved_view(interaction, self)
        return
    try:
      outcome = await self.run_action(interaction)
    except Exception as exc:  # noqa: BLE001
      logger.warning("Confirmed action failed: %s: %s", type(exc).__name__, exc)
      outcome = "تعذر تنفيذ الإجراء المؤكد. راجع السجل."
    await interaction.followup.send(outcome or "تم تنفيذ الإجراء.")
    await _edit_resolved_view(interaction, self)

  async def _cancel(self, interaction: discord.Interaction) -> None:
    if self.resolved:
      await interaction.response.send_message("تم البت في هذا الطلب مسبقاً.", ephemeral=True)
      return
    self._finish()
    bot = self.bot
    pending = getattr(bot, "pending_confirm", None)
    if isinstance(pending, dict):
      current = pending.get((self.guild_id, self.author_id))
      if isinstance(current, dict) and current.get("nonce") == self.nonce:
        pending.pop((self.guild_id, self.author_id), None)
    await interaction.response.send_message("ألغيت الإجراء المعلّق.", ephemeral=True)
    await _edit_resolved_view(interaction, self)


class UndoActionView(discord.ui.View):
  """A single 60-second, author-only undo button for instantly reversible actions."""

  def __init__(
      self,
      bot,
      *,
      guild_id: int,
      author_id: int,
      channel_id: int,
      undo: Callable[[], Awaitable[str]],
      revalidate: Optional[Callable[[], Awaitable[Tuple[bool, str]]]] = None,
      now: Optional[float] = None,
      timeout: float = CONFIRM_TTL,
      label: str = "تراجع",
  ) -> None:
    super().__init__(timeout=timeout)
    self.bot = bot
    self.guild_id = guild_id
    self.author_id = author_id
    self.channel_id = channel_id
    self.undo_action = undo
    self.revalidate = revalidate
    self.resolved = False
    self.expires_at = (time.monotonic() if now is None else now) + CONFIRM_TTL
    self.undo_button = discord.ui.Button(
        label=label, style=discord.ButtonStyle.secondary,
        custom_id=f"action:undo:{guild_id}:{author_id}",
    )
    self.undo_button.callback = self._undo
    self.add_item(self.undo_button)

  def _finish(self) -> None:
    self.resolved = True
    _disable_view(self)
    self.stop()

  async def interaction_check(self, interaction: discord.Interaction) -> bool:
    if getattr(interaction.user, "id", None) != self.author_id:
      await interaction.response.send_message(
          "هذا الزر لصاحب الطلب الأصلي فقط.", ephemeral=True,
      )
      return False
    return True

  async def _undo(self, interaction: discord.Interaction) -> None:
    if self.resolved:
      await interaction.response.send_message("تم استخدام التراجع مسبقاً.", ephemeral=True)
      return
    if time.monotonic() > self.expires_at:
      self._finish()
      await interaction.response.send_message("انتهت مهلة التراجع.", ephemeral=True)
      await _edit_resolved_view(interaction, self)
      return
    self._finish()
    await interaction.response.defer()
    if self.revalidate is not None:
      try:
        allowed, why = await self.revalidate()
      except Exception as exc:  # noqa: BLE001
        logger.warning("undo revalidation failed: %s: %s", type(exc).__name__, exc)
        allowed, why = False, "تعذر التحقق من الصلاحيات الآن."
      if not allowed:
        await interaction.followup.send(why or "لم تعد الصلاحية متاحة.")
        await _edit_resolved_view(interaction, self)
        return
    try:
      outcome = await self.undo_action()
    except Exception as exc:  # noqa: BLE001
      logger.warning("Undo failed: %s: %s", type(exc).__name__, exc)
      outcome = "تعذر تنفيذ التراجع. راجع السجل."
    await interaction.followup.send(outcome or "تم التراجع.")
    await _edit_resolved_view(interaction, self)


def queue_confirmation(
    bot,
    *,
    guild_id: int,
    author_id: int,
    channel_id: int,
    summary: str,
    run: Callable[[discord.Message], Awaitable[str]],
    now: Optional[float] = None,
    revalidate: Optional[Callable[[], Awaitable[Tuple[bool, str]]]] = None,
) -> str:
  """Store the pending action and return the prompt to send."""
  stamp = time.monotonic() if now is None else now
  _sweep(bot, stamp)
  bot.pending_confirm[(guild_id, author_id)] = {
      "summary": summary,
      "channel_id": channel_id,
      "ts": stamp,
      "run": run,
      "revalidate": revalidate,
      "nonce": uuid.uuid4().hex[:12],
  }
  return confirmation_prompt(summary)


def take_confirmation(
    bot,
    *,
    guild_id: int,
    author_id: int,
    channel_id: int,
    text: str,
    now: Optional[float] = None,
    expected_nonce: Optional[str] = None,
) -> Tuple[str, Optional[Dict[str, Any]]]:
  """Decide what the message means for the pending action; pop it when it decides."""
  key = (guild_id, author_id)
  pending = bot.pending_confirm.get(key)
  if not isinstance(pending, dict):
    return NONE, None
  if expected_nonce is not None and pending.get("nonce") != expected_nonce:
    # A stale button prompt must never pop or execute a newer pending action.
    return NONE, None
  stamp = time.monotonic() if now is None else now
  created = pending.get("ts")
  if not isinstance(created, (int, float)) or stamp - created > CONFIRM_TTL:
    bot.pending_confirm.pop(key, None)
    return EXPIRED, pending
  if pending.get("channel_id") and pending["channel_id"] != channel_id:
    # A confirmation typed in another channel is not consent for this one.
    bot.pending_confirm.pop(key, None)
    return WRONG_CHANNEL, pending
  lowered = (text or "").strip().lower()
  if lowered in CONFIRM_WORDS:
    bot.pending_confirm.pop(key, None)
    return CONFIRMED, pending
  if lowered in CANCEL_WORDS:
    bot.pending_confirm.pop(key, None)
    return CANCELLED, pending
  return NONE, pending


def _sweep(bot, now: float) -> None:
  """Drop expired entries so a dead request cannot be confirmed later."""
  if not isinstance(bot.pending_confirm, dict):
    return
  for key, value in list(bot.pending_confirm.items()):
    stamp = value.get("ts") if isinstance(value, dict) else None
    if not isinstance(stamp, (int, float)) or now - stamp > CONFIRM_TTL:
      bot.pending_confirm.pop(key, None)


async def queue_slash_confirmation(interaction, *, summary: str, run, revalidate=None) -> bool:
  """Acknowledge the slash interaction, queue, and show buttons plus the typed prompt."""
  from angel.interactions import _safe_interaction_defer, _safe_interaction_reply
  if not await _safe_interaction_defer(interaction, ephemeral=False):
    return False
  channel_id = getattr(interaction, "channel_id", None)
  if channel_id is None:
    channel_id = getattr(getattr(interaction, "channel", None), "id", None)
  guild_id = interaction.guild.id if interaction.guild else 0
  author_id = interaction.user.id
  prompt = queue_confirmation(
      interaction.client,
      guild_id=guild_id,
      author_id=author_id,
      channel_id=channel_id,
      summary=summary,
      run=run,
      revalidate=revalidate,
  )
  pending = getattr(interaction.client, "pending_confirm", None)
  entry = pending.get((guild_id, author_id)) if isinstance(pending, dict) else None
  nonce = entry.get("nonce") if isinstance(entry, dict) else None
  view = ActionConfirmView(
      interaction.client,
      guild_id=guild_id,
      author_id=author_id,
      channel_id=channel_id,
      summary=summary,
      run=run,
      revalidate=revalidate,
      nonce=nonce,
  )
  if isinstance(entry, dict):
    entry["view"] = view
  await _safe_interaction_reply(interaction, prompt, ephemeral=False, view=view)
  return True
