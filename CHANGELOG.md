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
- Kept member memory explicit and opt-in via `/memory`, with `/data delete` erasure backed by a fail-closed opt-out marker and channel-scoped archive recall.

### Reliability and security

- Hardened audio resolution and playback, archive recall and retention, periodic maintenance, and the bounded send queue.
- Tightened request validation, host allowlisting, permission re-checks for confirm/undo actions, and secret scanning.
- Bounded the four-platform media pipeline (TikTok, X, Instagram, Reddit) and the optional lazy music cog with safe outbound HTTP checks, byte caps, temp-file cleanup, and a `MUSIC_ENABLED` kill switch.
