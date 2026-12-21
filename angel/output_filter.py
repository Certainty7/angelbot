"""Deterministic post-filter for model-generated text.

This is not an authorization layer and it cannot make the model truthful. It catches three
cheap, high-signal classes before the text reaches Discord:

  * mass mentions (`@everyone` / `@here`), which the client also disables at the API layer;
  * token-shaped secrets;
  * leftover control tags.

Only the reason is logged, never the text, so private message content does not enter logs.
"""
import re

from .config import logger


def redact_secrets(text: str) -> str:
  """Redact token-shaped strings; used before a summary or log line is shown."""
  out = text or ""
  for pattern in _SECRETS:
    out = pattern.sub("[محجوب]", out)
  return out

_MASS = re.compile(r"@(everyone|here)\b", re.IGNORECASE)
# A model can emit a role mention directly; neutralise it even if the API layer also
# disables role pings.
_ROLE_MENTION = re.compile(r"<@&\d+>")
# User mentions are the same class of hazard: `<@123>` in model output or a video title
# pings a real member under the bot's identity.
_USER_MENTION = re.compile(r"<@!?\d+>")

_SECRETS = (
    # Discord bot token: id.timestamp.hmac
    re.compile(r"\b[A-Za-z0-9_-]{20,30}\.[A-Za-z0-9_-]{6}\.[A-Za-z0-9_-]{25,40}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bgsk_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{30,}\b"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-._~+/]+=*"),
    # KEY=value lines pasted from a .env file. The prefix is bounded so a
    # long token-shaped run cannot trigger quadratic backtracking.
    re.compile(r"(?i)\b[A-Z0-9_]{0,40}(?:TOKEN|SECRET|PASSWORD|API_?KEY)\s*=\s*\S+"),
)

_TAGS_OPEN = re.compile(
    r"\[\s*(?:EXEC|BAN|KICK|TIMEOUT|UNTIMEOUT|PURGE|UNBAN|DELETE_CHANNEL|LOCK|UNLOCK|"
    r"HIDE|UNHIDE|SLOWMODE|ADD_ROLE|REMOVE_ROLE|CREATE_ROLE|NICKNAME|SET_TOPIC|"
    r"CREATE_TEXT|CREATE_VOICE|CLONE_CHANNEL|RENAME_CHANNEL|SET_MODLOG|GUARD_MODE|PIN_FACT)"
    r"\b[^\]]*$",
    re.IGNORECASE | re.MULTILINE,
)

_TAGS = re.compile(
    r"\[\s*(?:EXEC|BAN|KICK|TIMEOUT|UNTIMEOUT|PURGE|UNBAN|DELETE_CHANNEL|LOCK|UNLOCK|"
    r"HIDE|UNHIDE|SLOWMODE|ADD_ROLE|REMOVE_ROLE|CREATE_ROLE|NICKNAME|SET_TOPIC|"
    r"CREATE_TEXT|CREATE_VOICE|CLONE_CHANNEL|RENAME_CHANNEL|SET_MODLOG|GUARD_MODE|PIN_FACT)"
    r"\b[^\]]*\]",
    re.IGNORECASE,
)

def filter_outgoing(text: str, action_status: str = "none") -> str:
  """Return the text with cheap unsafe classes removed.

  `action_status` is kept for callers; stale moderation-claim rewriting was removed because
  deterministic chat actions now run before the model and truthful denials come from code.
  """
  if not text:
    return text

  reasons = []
  out = _MASS.sub(lambda m: m.group(1), text)
  if out != text:
    reasons.append("mass-mention")

  replaced = _ROLE_MENTION.sub("@role", out)
  if replaced != out:
    out = replaced
    reasons.append("role-mention")

  replaced = _USER_MENTION.sub("@user", out)
  if replaced != out:
    out = replaced
    reasons.append("user-mention")

  for pattern in _SECRETS:
    replaced = pattern.sub("[محجوب]", out)
    if replaced != out:
      out = replaced
      reasons.append("secret-shaped")

  replaced = _TAGS.sub("", out)
  if replaced != out:
    out = replaced
    reasons.append("control-tag")

  replaced = _TAGS_OPEN.sub("", out)
  if replaced != out:
    out = replaced
    reasons.append("unclosed-control-tag")

  if reasons:
    logger.warning("output-filter reasons=%s", ",".join(sorted(set(reasons))))
  return out
