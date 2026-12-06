# Changelog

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
