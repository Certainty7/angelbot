# Changelog

## 1.1.1 - 2026-12-06

Security hardening of URL handling, code scanning, and issue triage.

### Security

- Instagram media links that only mention `play.google.com` or `apps.apple.com` in their path or query are no longer dropped as app-store links.
- A non-YouTube URL whose path mentions `youtube.com` now reports its real error instead of the YouTube cookie hint.
- URL decisions now compare parsed hostnames, never substrings ([ADR 0006](docs/adr/0006-hostname-checks-not-substrings.md)).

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
