"""Modular natural-language routing package behind the `angel.nl_router` facade."""

from .commands import _COMPOUND_CMD_SPLIT_RE, try_execute_natural_command
from .common import parse_arabic_duration_minutes
from .exec_actions import execute_ai_inferred_action
from .guards import (
    _CANCEL_WORDS,
    _CONFIRM_REQUIRED,
    _CONFIRM_TTL,
    _CONFIRM_WORDS,
    _EXEC_INTENT_GUARDS,
    _ActionBlocked,
)
from .targets import (
    _CHANNEL_TARGETED,
    _MEMBER_TARGETED,
    _ROLE_TARGETED,
    _freeze_action_targets,
    _fresh_target,
    _frozen_channel,
    _frozen_member,
    _frozen_role,
    _missing_frozen_target,
    resolve_natural_role,
    resolve_natural_target_member,
    resolve_natural_text_channel,
)
from .triggers import try_execute_custom_action_trigger

__all__ = [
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
    "execute_ai_inferred_action",
    "parse_arabic_duration_minutes",
    "resolve_natural_role",
    "resolve_natural_target_member",
    "resolve_natural_text_channel",
    "try_execute_custom_action_trigger",
    "try_execute_natural_command",
]
