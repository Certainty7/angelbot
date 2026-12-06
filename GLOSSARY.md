# AngelBot Domain Glossary

AngelBot is a single-host, Arabic-first Discord companion and moderation bot backed by SQLite FTS5 and a static Astro documentation site. These domain terms name the security boundaries, memory stores, and operational gates consistently across code, tests, and documentation.

## Language

**Confirmation Gate**:
A 60-second in-channel approval hold placed in front of any irreversible moderation action, requiring the originating caller to type `تأكيد` in the same channel before re-validating permissions, role hierarchy, and frozen target IDs.
_Avoid_: Soft confirm, prompt check

**Pinned Memory**:
Durable per-member notes explicitly authored through `/memory pin` and read back across conversations until removed with `/memory forget` or erased by `/data delete`.
_Avoid_: User profile, dossier, extracted facts

**Archive Recall**:
Full-text search over `server_messages` via SQLite FTS5, filtered strictly to channels readable by the requesting member and never spanning direct messages or other guilds.
_Avoid_: Chat memory, history dump

**Channel-Scoped Rolling Memory**:
Short-term conversation window (`messages` and `user_summaries`) partitioned by `(channel_id, user_id)` so direct-message turns never leak into public guild replies.
_Avoid_: Global context, user history

**Opt-Out Tombstone**:
A persistent `opt_out = 1` flag retained on an emptied `user_preferences` row after `/data delete` so background tasks, XP awards, AFK writes, and archiving refuse new writes at the SQL layer.
_Avoid_: Hard delete, block flag

**Safe Resolver**:
Connect-time hostname and address validator (`SafeAsyncResolver`) paired with manual hop-by-hop redirect checking to reject loopback, private RFC1918, link-local, and cloud metadata destinations on all outbound HTTP requests.
_Avoid_: SSRF filter, URL sanitizer

**Model Chain**:
Ordered fallback sequence of Gemini model IDs governed by a per-day USD spend breaker and UTC/Pacific midnight rate-limit cooldown tracking.
_Avoid_: AI client, LLM router

**Deploy Gate**:
Offline verification runner executed before service startup and in CI to verify imports, SQLite schema, FTS5 triggers, **Command Census**, authorization policies, and subprocess hygiene with zero network access.
_Avoid_: Smoke test, health script

**Command Census**:
Runtime verification comparing the live Discord application command tree (registered slash commands and context menus plus lazy music commands) against documentation and authorization policies.
_Avoid_: Command count, manifest check

**Sovereign Tools**:
Owner-exclusive administrative operations (such as bot DM sends and cross-server inspection) disabled by default behind an explicit configuration toggle and runtime **MISTRESS / Owner ID** gate.
_Avoid_: Admin commands, superuser mode

**Harem Gate**:
Allow-list permission check restricting romantic persona responses and GIF categories exclusively to owner-curated members while keeping public channels strictly platonic.
_Avoid_: Romance toggle, allowlist

**Catalog Generator**:
Build-time Python AST inspector that parses command registration, invite permission masks, and bilingual release notes into deterministic JSON artifacts consumed by the static Astro site.
_Avoid_: Docs scraper, changelog script
