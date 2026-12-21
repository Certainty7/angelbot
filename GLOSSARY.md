# AngelBot Domain Glossary

AngelBot is a single-host, Arabic-first Discord companion and moderation bot backed by SQLite FTS5. These domain terms name the security boundaries, memory stores, and operational gates consistently across code, tests, and documentation.

## Language

**Bot Owner**:
The single numeric Discord user identified by `ANGEL_OWNER_ID` who holds owner-only permissions and configuration authority; startup fails without it.
_Avoid_: Mistress, Admin bypass

**Confirmation Gate**:
A 60-second approval hold placed in front of destructive moderation actions. The originating caller confirms with an author-only Discord button or by typing `تأكيد` in the same channel, and permissions, role hierarchy, and frozen target IDs are re-validated before execution; reversible actions also get an author-only `تراجع` button.
_Avoid_: Soft confirm, prompt check

**Pinned Memory**:
Durable per-member notes explicitly authored through `/memory pin` and read back across conversations until removed with `/memory forget` or erased by `/data delete`.
_Avoid_: User profile, dossier, extracted facts

**Archive Recall**:
Full-text search over `server_messages` via SQLite FTS5, filtered strictly to channels readable by the requesting member and never spanning direct messages or other guilds.
_Avoid_: Chat memory, history dump

**Channel-Scoped Rolling Memory**:
Short-term conversation window (`messages` and `user_memory` rows with `kind='summary'`) partitioned by `(channel_id, user_id)` so direct-message turns never leak into public guild replies.
_Avoid_: Global context, user history

**Opt-Out Tombstone**:
A persistent `opt_out:<id>` key in `state` retained after `/data delete` and enforced on both reads and writes so background tasks and archiving refuse new data for that member.
_Avoid_: Hard delete, block flag

**Safe Resolver**:
Connect-time hostname and address validator (`SafeAsyncResolver`) paired with manual hop-by-hop redirect checking to reject loopback, private RFC1918, link-local, and cloud metadata destinations on all outbound HTTP requests.
_Avoid_: SSRF filter, URL sanitizer

**Model Chain**:
Ordered fallback sequence of Gemini model IDs (defaulting to `gemini-4-helium`) with Helium `thinkingLevel` / Gemini 3 `thinkingBudget` configuration, fast timeouts, key rotation, and Pacific-midnight 429 cooldowns. Usage is recorded as non-blocking telemetry only.
_Avoid_: AI client, LLM router

**Deterministic NL Router**:
An allowlisted Arabic/English intent parser that maps chat phrases to the shared `ActionService` without ever interpreting model output as commands; unknown text stays conversational.
_Avoid_: Model command parser, AI moderator

**Deploy Gate**:
The unified pytest quality gates and CI checks covering imports, SQLite schema, FTS5 triggers, **Command Census**, authorization policies, and subprocess hygiene.
_Avoid_: Smoke test, health script

**Command Census**:
Runtime verification comparing the live Discord application command tree (registered slash commands and context menus plus lazy music commands) against documentation and authorization policies.
_Avoid_: Command count, manifest check

**Evergreen Documentation**:
Repository-level guides and READMEs kept free of hardcoded release numbers so version history lives solely in `CHANGELOG.md` and GitHub Releases.
_Avoid_: Release-pinned README, versioned docs
