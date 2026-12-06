"""Member index upkeep.

Durable personal memory comes only from explicit `/memory pin` notes in
`user_preferences.pinned_facts`, which `/data delete` erases. Nothing about a member is
inferred from their messages: this module only records who spoke in a guild and when.
"""
import time
from typing import Dict

from .cache import BoundedDict
from .registry import get_bot

_last_touch: Dict[tuple, float] = BoundedDict(10000)
TOUCH_COOLDOWN_SECONDS = 30.0


async def touch(guild_id: int, user_id: int, display_name: str, text: str = "") -> None:
  """Update the member index (who talks here and when).

  Topic text is not derived from messages: a keyword index of what someone talks about
  would be a behavioural profile.
  """
  if get_bot() is None:
    return
  now = time.monotonic()
  last_touch = _last_touch.get((guild_id, user_id))
  if last_touch is not None and now - last_touch < TOUCH_COOLDOWN_SECONDS:
    return
  _last_touch[(guild_id, user_id)] = now
  try:
    await get_bot().db.touch_user_index(guild_id, user_id, display_name, "")
  except Exception:
    pass
