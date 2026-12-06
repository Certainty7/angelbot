# 0005: Lazy Public-API Music Stack With DAVE E2EE Gate

Discord voice playback (`/play`, `/skip`, `/queue`, `/playlist`) loads lazily behind `MUSIC_ENABLED`, prioritizes public SoundCloud search before optional YouTube `yt-dlp` subprocess resolution, tracks guild queue state in pure dataclasses (`GuildQueue`), and blocks playback whenever a DAVE end-to-end encrypted voice channel lacks verified encryption capability.

- **Considered Options:** Eager Lavalink node dependency or unverified silent audio fallback when E2EE handshake fails. An external JVM audio node doubles single-host RAM usage; playing without checking `can_encrypt` outputs silent frames while appearing active.
- **Consequences:** Queue transitions and ranking logic remain unit-testable offline, SoundCloud works with zero cookies or JS runtime overhead, and `PyNaCl` stays pinned to `1.6.2` alongside `davey`.
