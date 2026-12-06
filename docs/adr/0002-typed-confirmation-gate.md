# 0002: Typed In-Channel Confirmation Gate for Irreversible Actions

Irreversible moderation actions (`PURGE`, `BAN`, `CLEAR_WARNINGS`) and model-proposed state changes queue behind a 60-second in-channel **Confirmation Gate** requiring the same requester to post `تأكيد` in the same channel, freezing target IDs at queue time and re-checking caller permissions and role hierarchy at execution.

- **Considered Options:** Instant execution after natural-language intent detection, or ephemeral Discord button prompts only. Pure text detection risks prompt-injection or ambiguous target resolution; channel-bound confirmation with frozen IDs survives across slash, natural-language, and trigger paths uniformly.
- **Consequences:** Single-target reversible actions (`KICK`, `TIMEOUT`, `LOCK`, warnings, role toggles) stay fast after synchronous permission checks, while destructive actions add one explicit turn in exchange for prompt-injection and mis-target safety.
