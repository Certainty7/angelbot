# AngelBot Architecture

Package and cogs layout. `bot.py` is the entry point: it constructs the client, installs the
command registry, binds gateway events, and runs. All Discord commands live in `cogs/`. For system
components, request path, data model, and trust boundaries, see
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

```
angelbot/
├── bot.py                  # entry point: quota/db/brain singletons, AngelDiscordBot, events, CLI utils
├── Makefile                # unified check, lint, compile, secrets, and test targets
├── GLOSSARY.md             # ubiquitous domain vocabulary across code and documentation
├── angel/
│   ├── db/                 # modular SQLite layer (__init__, helpers, schema, archive, memory, guild, playlists)
│   ├── config.py           # environment, ffmpeg resolution, .env, constants, permissions, bot registry
│   ├── net.py              # shared aiohttp session, SSRF-safe resolver, bounded stream reader
│   ├── client.py           # AngelDiscordBot: caches, conversation pipeline, background tasks
│   ├── nl_router.py        # safe member-level natural-language intents (single module, no subpackage)
│   ├── persona.py          # persona, style modes, prompt builder, filters
│   ├── quota.py            # passive Gemini usage, latency and error telemetry
│   ├── cost.py             # USD spend breaker + local-day accounting
│   ├── media_pipeline/     # yt-dlp-first fetch helpers (common, maintenance)
│   ├── media.py            # facade re-exporting media resolvers, helpers, and cleanup tasks
│   ├── audio_source.py     # yt-dlp resolve + smart ranking (SoundCloud, YouTube)
│   ├── voice_engine.py     # queue/playback (MusicEngine, GuildQueue), DAVE state
│   ├── images.py           # image & GIF fetch, watermark crop, tag sanitizer
│   ├── brain.py            # Gemini client: replies, GIF pools, ambient chat
│   ├── guard.py            # silence map and scam normalizer
│   ├── interactions.py     # _safe_interaction_reply / _defer shared by cogs
│   ├── text.py             # split_message
│   ├── ui.py               # ArtStudioView for image generation
│   ├── summarize.py        # analyze_channel_history_deep(bot, channel, requester, ...)
│   └── rules.py, sendqueue.py, context_acl.py, downloader.py, archive.py, output_filter.py,
│       cache.py, slash_confirm.py, work_queue.py
├── cogs/                   # 47 commands total: 43 eager (admin 17, community 4, memory_rules 6,
│                           # flagship 3, ai_chat 4, context_menus 3, control 2, media_tools 2,
│                           # setup_and_catchup 2) across 8 categories
│   └── music.py            # 4 lazy commands loaded from setup_hook behind MUSIC_ENABLED
├── deploy/angelbot.service # systemd unit (ExecStartPre runs bot.py --checkpoint-db)
├── docs/                   # command reference, data model, ADRs (docs/adr/), decisions, operations
├── tests/                  # pytest unit/regression suite, quality gates, security probes, docs gates
└── backups/, chat_history.db*  # git-ignored
```

## Command tree

No decorators live in `bot.py`. Each cog exposes `install(bot)` which adds its commands to
`bot.tree`, and `bot.py` calls `install(bot)` at import time so the tree is complete before
`on_ready` syncs it and pytest can inspect it offline. `cogs/music.py` loads lazily
inside `setup_hook` behind `MUSIC_ENABLED` so voice dependency issues cannot block startup.

Context menus live as module-level functions in `cogs/context_menus.py` because `discord.py` does
not permit defining them inside a `Cog` class.

## Client access

Dependencies flow one way (`bot.py` -> `cogs/` and `angel/`), never the reverse:

- `angel/config.py` holds the running client via `install(bot)` and `get_bot()`.
- Shared helpers take `bot` explicitly (`analyze_channel_history_deep`,
  and every entry point in `angel/nl_router.py`).
- Views in `angel/ui.py` receive the client in `__init__`.

## Gates

1. `pytest -q` must pass, including `tests/test_quality_gates.py` and `tests/test_security_probes.py`.
2. `deploy/angelbot.service` invokes `bot.py --checkpoint-db` in `ExecStartPre`.
3. `command-census` compares cog decorator counts against `len(bot.tree.get_commands())` to catch
   unregistered commands.

The command surface is 47 commands in total: 40 eager slash commands + 3 context menus = 43 eager
entries, plus 4 lazy music commands, across 8 categories.

## Known constraints

- `BASE_DIR` resolves to the repository root and drives `DB_PATH`, cookies, and staging paths.
- Romantic GIF gating (`config.ROMANTIC_GIF_ACTIONS` + mistress-only checks) guards model tags
  and `fetch_anime_gif_data`.
- GIF sourcing chains `nekos.best -> purrbot -> otakugifs` with HTTP fetches in `angel/brain.py`
  and `config.GIF_USER_AGENT`, filtering romantic actions against `config.YURI_ANIME_WHITELIST` for the mistress.
- Music uses `/play`, `/skip`, `/queue`, `/playlist` over public APIs with `MUSIC_ENABLED=0` kill
  switch.
