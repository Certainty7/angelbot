# Known issues

Open operational limitations and platform constraints. Severity levels: **Critical** = data loss or
full compromise; **High** = privilege bypass, silent failure, or unbootable install; **Medium** =
wrong behaviour with a workaround; **Low** = cosmetic or tooling.

## Open

### KI-001 — Live Discord voice and DAVE require a human listener
- **Severity:** High (unverified without live voice)
- **Component:** `angel/voice_engine.py`, `cogs/music.py`
- **Details:** The DAVE encryption gate, decoded-byte monitor, and channel-ownership checks are
  verified offline with unit tests. Audible playback over a real encrypted voice channel requires a
  live guild test with a second listener in the room (`docs/LIVE_VERIFICATION.md` §1).

### KI-002 — YouTube extraction depends on host tooling
- **Severity:** Medium
- **Component:** `angel/audio_source.py`, `angel/downloader.py`, `Dockerfile`
- **Details:** YouTube resolution requires Deno 2.9+ and occasionally fresh cookies. The Docker image
  ships Deno 2.9.8; bare-metal installs must provide it or set `MUSIC_YOUTUBE=0` to use SoundCloud
  only.

### KI-003 — Nightly backups remain local to the host
- **Severity:** Medium
- **Component:** `scripts/backup_db.sh`, `deploy/angelbot-backup.timer`
- **Details:** Backups write verified SQLite snapshots to `ANGEL_BACKUP_DIR` with `14`-day rotation
  and `0600` permissions, with no off-host replication configured by default.

### KI-004 — Pinned memory is user-scoped across guilds
- **Severity:** Low
- **Component:** `angel/db/memory.py`, `cogs/memory_rules.py`
- **Details:** A note pinned via `/memory pin` follows the member across servers where Angel is
  present, whereas `server_messages` archive recall stays strictly isolated per guild and channel.

### KI-005 — User quota is admitted before guild daily ceiling checks
- **Severity:** Low
- **Component:** `angel/quota.py`, `angel/nl_router.py`, `cogs/ai_chat.py`
- **Details:** Cooldown and per-user daily admission happen before checking the guild daily AI cap so
  probing past a guild cap cannot bypass per-user rate limits.

### KI-006 — Model output filter is heuristic
- **Severity:** Low
- **Component:** `angel/brain.py`, `angel/output_filter.py`
- **Details:** The outgoing filter strips `@everyone`, secret-shaped tokens, control tags, and
  unconfirmed moderation claims. Models cannot mutate Discord state; moderation/admin operations are slash-only with `angel/authz.py`
  and `angel/slash_confirm.py`.
