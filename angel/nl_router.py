"""Natural-language command router facade.

`try_execute_natural_command` and its helpers turn a plain message ("انجل اطردي فلان", "انجل شغلي
...") into a real action. The client is an explicit first parameter, so bot.py and the cogs can call
the router without an import cycle.
"""

from typing import Dict, Optional

import discord

# Patchable facade bindings read dynamically by `angel.router.common.facade_attr`.
from angel.config import (  # noqa: F401
    SOVEREIGN_TOOLS_ENABLED,
    check_staff_action_permission,
    get_or_fetch_member,
    safe_reply,
)
from angel.router import (  # noqa: F401
    _CANCEL_WORDS,
    _CHANNEL_TARGETED,
    _COMPOUND_CMD_SPLIT_RE,
    _CONFIRM_REQUIRED,
    _CONFIRM_TTL,
    _CONFIRM_WORDS,
    _EXEC_INTENT_GUARDS,
    _MEMBER_TARGETED,
    _ROLE_TARGETED,
    _ActionBlocked,
    _freeze_action_targets,
    _fresh_target,
    _frozen_channel,
    _frozen_member,
    _frozen_role,
    _missing_frozen_target,
    execute_ai_inferred_action as _execute_ai_inferred_action,
    parse_arabic_duration_minutes,
    resolve_natural_role,
    resolve_natural_target_member as _resolve_natural_target_member,
    resolve_natural_text_channel,
    try_execute_custom_action_trigger as _try_execute_custom_action_trigger,
    try_execute_natural_command as _try_execute_natural_command,
)


async def resolve_natural_target_member(
    bot, message: discord.Message, clean_text: str = "", strict_target: bool = False
) -> Optional[discord.Member]:
    """Resolve target member from mentions, reply reference, ID, or contextual match."""
    return await _resolve_natural_target_member(bot, message, clean_text, strict_target=strict_target)


async def execute_ai_inferred_action(
    bot,
    message: discord.Message,
    cmd_str: str,
    confirmed: bool = False,
    actor: Optional[discord.Member] = None,
    frozen_targets: Optional[Dict[str, int]] = None,
):
    """Run one model-proposed action with confirmation, intent guards, and current authority."""
    return await _execute_ai_inferred_action(
        bot,
        message,
        cmd_str,
        confirmed=confirmed,
        actor=actor,
        frozen_targets=frozen_targets,
    )


async def try_execute_custom_action_trigger(bot, message: discord.Message) -> bool:
    """Match and run custom server action triggers configured for this guild."""
    return await _try_execute_custom_action_trigger(bot, message)


async def try_execute_natural_command(
    bot, message: discord.Message, clean_text: str, _depth: int = 0
) -> bool:
    """Route a natural-language command into the appropriate server, moderation, or utility handler."""
    return await _try_execute_natural_command(bot, message, clean_text, _depth=_depth)


__all__ = [
    "SOVEREIGN_TOOLS_ENABLED",
    "_ActionBlocked",
    "_CANCEL_WORDS",
    "_CHANNEL_TARGETED",
    "_COMPOUND_CMD_SPLIT_RE",
    "_CONFIRM_REQUIRED",
    "_CONFIRM_TTL",
    "_CONFIRM_WORDS",
    "_EXEC_INTENT_GUARDS",
    "_MEMBER_TARGETED",
    "_ROLE_TARGETED",
    "_freeze_action_targets",
    "_fresh_target",
    "_frozen_channel",
    "_frozen_member",
    "_frozen_role",
    "_missing_frozen_target",
    "check_staff_action_permission",
    "execute_ai_inferred_action",
    "get_or_fetch_member",
    "parse_arabic_duration_minutes",
    "resolve_natural_role",
    "resolve_natural_target_member",
    "resolve_natural_text_channel",
    "safe_reply",
    "try_execute_custom_action_trigger",
    "try_execute_natural_command",
]
