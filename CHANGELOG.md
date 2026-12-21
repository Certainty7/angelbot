# Changelog

## 2.1.0 - 2026-12-21

Feature release focused on smart moderation, daily usability, and a tighter public surface.

### Moderation and commands

- Added a smart purge engine that clears up to 500 messages, keeps pinned messages by default, supports member-scoped purges, and batch-deletes safely within Discord rate limits.
- Added deterministic Arabic and English natural-language moderation. Destructive actions queue behind a 60-second author-only Confirm button or typed `تأكيد` in the same channel; reversible timeout and channel actions offer a 60-second author-only `تراجع` undo button. Model output never triggers commands.
- Removed the daily quota walls and `/budget`; the bot now ships 47 commands across 8 categories, including the 4 lazy music commands.

### Models and experience

- Made Gemini 4 Helium (`gemini-4-helium`) the default model, with configurable thinking level and fallback chain.
- Rebuilt `/help` as a mobile-first clickable dashboard with category selection, permission-aware entries, and a dedicated chat-commands view.
- Refreshed the README and documentation, with updated dark and light architecture diagrams.

### Reliability and security

- Hardened audio resolution and playback, archive recall and retention, periodic maintenance, and the bounded send queue.
- Tightened request validation, host allowlisting, permission re-checks for confirm/undo actions, and secret scanning.

## 2.0.1 - 2026-12-20

Stabilization release for v2.0: quota refunds, safer audio and startup paths, tighter confirmation and persona guards, schema and retention cleanup, refreshed architecture diagrams, dependency updates, and a lighter website built on native Preact.

### Reliability and security

- Refund guild and member quotas when AI work fails, validate direct YouTube and SoundCloud audio hosts against the ADR-0007 allowlist, run startup database migrations without blocking the event loop, and drain the send queue's dead-letter records.
- Require explicit cancel words and reject guild-less confirmations, tighten persona probe matching, skip bot messages when indexing rules, evict deleted messages from ambient context, retain usage logs for 90 days, and drop the obsolete `user_memory_fts` table.
- Keep the HeroDemo `/ban` preview in sync and align GLOSSARY and DATA_MODEL with the current schema.

### Documentation and website

- Add light and dark AngelBot-themed architecture diagrams to both READMEs.

### Dependencies

- Update `yt-dlp` to 2026.12.12, `davey` to 0.1.7, and `@playwright/test` to 1.66.0.
- Drop `lucide-react` and the `@preact/compat` layer from the website, migrating to native Preact and inline SVG icons for a smaller JS bundle.

## 2.0.0 - 2026-12-18

AngelBot v2: a leaner, easier-to-audit bot with a streamlined command surface, a consolidated database schema, a simpler media and language pipeline, unified Arabic copy, and a rebuilt bilingual website.

### Simplification and architecture

- Cut more than 11,800 net lines across the codebase and reduced the command surface from 71 to 48 commands: 45 slash commands and 3 context menus across 10 categories.
- Consolidated the SQLite schema from 32 tables to 12 core tables plus 3 FTS5 indexes, with a non-destructive, idempotent v1.1.3 migration and an explicit `--cleanup-legacy-tables` operator CLI flag.
- Simplified the media pipeline to be `yt-dlp`-first with a safe photo fallback while preserving SSRF guards, byte budgets and process-tree isolation.
- Collapsed the natural-language router to safe member-only intents, removed `[EXEC]`, and restricted moderation to slash commands while keeping the `ANGEL_OWNER_ID` runtime bypass in `require_perm_or_owner`.

### Security and reliability

- Hardened `/data delete` with per-user legacy erasure, enforced opt-out on reads and during migration, and added a newest-first `/catchup` cap with a per-member quota.
- Made `/sync` report errors honestly, scoped YouTube search cookies to YouTube targets, and hardened maintenance and shutdown paths.

### Website and Arabic copy

- Unified natural Arabic copy across the bot and website and added Discord Arabic Bi-Di isolation through `angel.text.ltr`.
- Rebuilt the website with bilingual `/terms/` and `/ar/terms/` pages, RFC 9116 `security.txt`, strict SHA-256 CSP, JSON-LD structured data, maskable PWA icons, and Lighthouse scores of 100 across all 8 audits.

## 1.1.3 - 2026-12-15

Security and quota hardening for keyword deletion, snipe privacy and owner-only actions, reliability fixes for voice playback, memory prompts and queue shutdown, and clearer developer documentation.

### Security

- Forgetting a keyword now needs an explicit intent keyword, the target keyword in the triggering message and a confirmation, so a passing mention can no longer delete a rule.
- Every AI entry point shares one quota gate (`admit_ai_request` / `refund_guild_quota`): main chat, `/imagine`, `/rules`, autonomy, `/chat`, context menus, summaries, `/translate` and catch-up, with the guild quota refunded when the provider or delivery fails.
- `/snipe` and `/editsnipe` reply ephemerally, and their natural-language twins no longer republish deleted or edited content in public channels.
- Owner-only actions such as `ADD_HAREM` are evaluated before the administrator bypass, so a guild administrator can no longer trigger them.
- Natural-language knowledge-add and server-pulse now require `manage_guild`, matching their slash commands.

### Fixes and improvements

- Voice auto-advance survives an `Already playing audio` race, re-queues the track it popped and keeps the rest of the queue intact.
- `get_context_data` caps rolling prompt rows at 50, and background summarisation failures log at `WARNING`.
- `BoundedWorkQueue.drain` cancels and awaits its worker on timeout, so shutdown no longer races a running worker.
- `/rank` and the natural-language rank card share one `xp_for_next_level` formula, so both show the same progress.
- `tools/metrics.py` runs standalone from the repository root without `PYTHONPATH`.

### Project

- Rewrote `README.md` and `README.ar.md` as concise developer guides, including installing dependencies before the self-test and restart steps.
- Fixed three moderate `css-what` Dependabot alerts through a `website/package.json` override (0 vulnerabilities).
- Aligned permission and retention documentation in `docs/COMMANDS.md`, `docs/DATA_MODEL.md`, `docs/MEMORY.md`, `docs/ARCHITECTURE.md` and `SECURITY.md`.
- `tests/website/site.spec.ts` now reads the command count from `website/src/data/commands.json` instead of a hard-coded number.

## 1.1.2 - 2026-12-14

Security hardening of memory scoping, fetches, command authority, archive recall and media processes, with bug fixes and dependency updates.

### Security

- Rolling memory and `/chat` now key off the guild and channel the request came from, so DM lines never reach guild prompts, and `/chat` enforces the guild's daily AI quota.
- Direct `aiohttp` calls now follow the same SSRF-safe redirect policy as the shared fetcher, including image generation fallbacks.
- Natural-language actions, `[EXEC]`, `/announce` and `/purge` now check channel-level permissions and re-verify the caller and the pinned confirmation target at execution time.
- Archive recall now requires `read_message_history` alongside read access, and the context menus honour the author's opt-out, the guild quota and untrusted-text sanitization.
- Sovereign DM tools now require `ENABLE_SOVEREIGN_TOOLS`, and the DM log is never posted in a channel when the owner's DMs are closed.
- YouTube cookies are only attached to vetted YouTube targets, and `yt-dlp` runs in its own process group so a timeout kills the whole tree.

### Fixes and improvements

- `read_bounded_stream` no longer rejects capped bodies nor corrupts reads whose `Content-Length` is understated.
- `MusicEngine.stop()` serializes with playback, and a failed looped track no longer leaves playback stuck.
- Image generation honours the dead-model and cooldown lists and the owner budget override.
- `/playlist load` matches names case-insensitively, and saved playlists keep every track through the v6 migration.
- `server_messages` rows are pruned after 365 days by periodic maintenance, and the database switches to `auto_vacuum = INCREMENTAL` (v7).
- Cache cleanup and harem refreshes keep bounded cache types, and FFmpeg work uses weak semaphores.
- Slow `/data delete` and ticket creation defer their interactions, snipe caches are erased with the data, and ended giveaways show a clear state.
- Guild AI quota is refunded when a provider call fails, and redundant counter writes are gone.
- The Docker `/tmp` tmpfs has more headroom, and `/autonomy status` shows the configured timezone.

### Project

- The requirements self-test compares pins with PEP 440 semantics, so `2026.12.6` and `2026.12.06` count as equal.
- Updated `astro` to 7.5.0, `yt-dlp-ejs` to 0.9.0 and `yt-dlp` to 2026.12.6.

## 1.1.1 - 2026-12-06

Security hardening of URL handling, code scanning, and issue triage.

### Security

- Instagram media links that only mention `play.google.com` or `apps.apple.com` in their path or query are no longer dropped as app-store links.
- A non-YouTube URL whose path mentions `youtube.com` now reports its real error instead of the YouTube cookie hint.
- URL decisions now compare parsed hostnames, never substrings (ADR 0006).

### Project

- GitHub code scanning (CodeQL) runs on every push and pull request.
- New issues open through a form and start as `needs-triage`; the triage states are documented in `CONTRIBUTING.md`.

## 1.1.0 - 2026-12-06

Modular architecture decomposition, developer tooling, Mermaid diagrams with real screenshots, and dependency updates.

### Architecture and modularity

- Decomposed the natural-language command router into focused sub-modules for intent guards, frozen confirmation targets, action execution, custom triggers, and command stage handlers while preserving the top-level facade and monkeypatch seams.
- Split the monolithic media extractor module into dedicated platform sub-modules (Instagram, TikTok, X/Twitter, shared pipeline helpers, and storage maintenance) behind the existing facade interface.
- Added the ubiquitous domain glossary and five architectural decision records covering SQLite WAL storage, confirmation-gate design, layered client injection, SSRF-safe media pipelines, and the public-API music stack.

### Developer workflow and operations

- Added a unified task Makefile (`check`, `lint`, `compile`, `test`, `gate`, `probes`, `secrets`, `website-data`) alongside a root configuration file for consistent editor formatting.
- Resolved static lint findings across runtime modules and regression tests so repository-wide linting passes cleanly.

### Fixes and cleanup

- Removed the unused keyword-recall path (`angel.memory.recall`, its intent and keyword helpers, the profile-fact search and prune queries, and `tools/recall_probe.py`). No runtime code read it; the conversation prompt uses the scoped archive and pinned notes only.
- The offline self-test now checks pinned notes (append, 15-note cap, forget) instead of the removed helpers, and runs 49 checks.
- A confirmed slowmode change whose channel was deleted in the meantime now reports as blocked instead of failed.
- Command catalogue: Arabic labels for the setup and catch-up category, translated role descriptions, neutral owner wording, and an "Owner-only commands" section name that no longer collides with the owner category. `capture_census.py` re-captures the runtime command census the catalogue is tested against.

### Documentation and visual polish

- Replaced the hand-drawn SVG figures with Mermaid architecture and message-pipeline diagrams in English, real screenshots of the website, and trimmed output from an actual deploy-gate run.
- The website pipeline diagram now follows the page language: English pages read left to right with English labels, and the Arabic footnote no longer runs off the edge of the canvas.
- English pages share an English social card, rendered from an editable HTML source beside the Arabic one.
- Fixed the hero logo on the Arabic home page, which sat off-centre because a logical inset was combined with a physical translate under right-to-left layout.
- Added facade compatibility tests and documented the developer workflow, domain glossary, and ADRs in English and Arabic.
- Replaced the comparison table with facts checked against each project's repository or site, and added `docs/LANDSCAPE.md` with the sources.
- Updated repository workflow and website build dependencies via reviewed Dependabot upgrades (`actions/setup-node`, `davey`, `astro`, and `@playwright/test`).

## 1.0.0 - 2026-12-06

Initial public release of AngelBot for Python 3.12 with its companion bilingual Astro documentation site.

### Core and architecture

- Built a single-process Discord bot runtime with modular SQLite storage backed by WAL mode and FTS5 full-text search across schema, archive, memory, and community domains.
- Added a 50-check offline startup gate alongside static safety checks covering package imports, schema migrations, FTS5 triggers, command registration, and subprocess safety.
- Configured free-tier Gemini model fallback with daily USD spend tracking, automatic rate-limit cooldown, and rate-limited channel autonomy within configurable quiet hours.

### Moderation and privacy

- Implemented a uniform 60-second in-channel confirmation gate across slash commands, natural language requests, custom triggers, and model-proposed actions for irreversible moderation (`purge`, `ban`, `clear_warnings`), re-checking caller permissions and role hierarchy at execution time.
- Scoped server message archive recall strictly to channels readable by the requester while keeping direct messages isolated from guild search.
- Provided explicit member-controlled memory (`/memory pin`, `/memory forget`, `/data view`, `/data delete`) with SQL-level opt-out enforcement across all write paths.

### Media and voice

- Added bounded social media link resolution for TikTok, X, Instagram, and Reddit with `yt-dlp` fallback, automatic temp-file cleanup, magic-byte image validation, and SSRF-safe DNS and redirect checks.
- Integrated lazy-loaded Discord voice playback (`/play`, `/skip`, `/queue`, `/playlist`) with DAVE E2EE readiness verification and SoundCloud/YouTube support.

### Community and documentation

- Included server moderation, XP and rank cards, reputation, giveaways, ticket panels, polls, AFK status, snipe/editsnipe, sticky messages, autorole, and auto-replies across 71 commands.
- Published bilingual English and Arabic documentation, architectural guides, security policy, and an automated build pipeline generating the website catalogue and invite permissions directly from source.
