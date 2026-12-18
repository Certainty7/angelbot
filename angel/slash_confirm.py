"""Typed, expiring confirmation gate for irreversible slash commands.

Ban, purge, and warning erasure queue through `queue_slash_confirmation` and run
only after the requester types `تأكيد` in the same channel within 60 seconds.
Every slash run closure re-checks permissions and re-resolves its target.
"""
import time
from typing import Any, Awaitable, Callable, Dict, Optional, Tuple

import discord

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
      "هذا الإجراء لا يمكن التراجع عنه. اكتب **تأكيد** خلال 60 ثانية لتنفيذه، "
      "وللإلغاء اكتب **إلغاء** أو **cancel**."
  )


def queue_confirmation(
    bot,
    *,
    guild_id: int,
    author_id: int,
    channel_id: int,
    summary: str,
    run: Callable[[discord.Message], Awaitable[str]],
    now: Optional[float] = None,
) -> str:
  """Store the pending action and return the prompt to send."""
  stamp = time.monotonic() if now is None else now
  _sweep(bot, stamp)
  bot.pending_confirm[(guild_id, author_id)] = {
      "summary": summary,
      "channel_id": channel_id,
      "ts": stamp,
      "run": run,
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
) -> Tuple[str, Optional[Dict[str, Any]]]:
  """Decide what the message means for the pending action; pop it when it decides."""
  key = (guild_id, author_id)
  pending = bot.pending_confirm.get(key)
  if not isinstance(pending, dict):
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


async def queue_slash_confirmation(interaction, *, summary: str, run) -> bool:
  """Acknowledge the slash interaction, then queue and show the typed prompt."""
  from angel.interactions import _safe_interaction_defer, _safe_interaction_reply
  if not await _safe_interaction_defer(interaction, ephemeral=False):
    return False
  channel_id = getattr(interaction, "channel_id", None)
  if channel_id is None:
    channel_id = getattr(getattr(interaction, "channel", None), "id", None)
  prompt = queue_confirmation(
      interaction.client,
      guild_id=interaction.guild.id if interaction.guild else 0,
      author_id=interaction.user.id,
      channel_id=channel_id,
      summary=summary,
      run=run,
  )
  await _safe_interaction_reply(interaction, prompt, ephemeral=False)
  return True
