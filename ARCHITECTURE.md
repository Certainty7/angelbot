# AngelBot Architecture

Package and cogs layout. `bot.py` is the entry point: it constructs the client, installs the
command registry, binds gateway events, and runs. All Discord commands live in `cogs/`. For hosting,
static website pipeline, and trust boundaries, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

```
angelbot/
├── bot.py                  # entry point: quota/db/brain singletons, AngelDiscordBot, events, CLI utils
├── Makefile                # unified check, lint, compile, probe, diagram, and test targets
├── GLOSSARY.md             # ubiquitous domain vocabulary across code and documentation
├── angel/
│   ├── db/                 # modular SQLite layer (helpers, schema, archive, memory, community)
│   ├── database.py         # backward-compatible facade re-exporting BotDatabase & query helpers
│   ├── config.py           # environment, ffmpeg resolution, .env, constants, permissions
│   ├── net.py              # shared aiohttp session, SSRF-safe resolver, bounded stream reader
│   ├── registry.py         # install(bot) once, get_bot() everywhere else
│   ├── client.py           # AngelDiscordBot: caches, conversation pipeline, background tasks
│   ├── router/             # modular natural-language router (guards, targets, exec_actions, triggers, commands)
│   ├── nl_router.py        # facade re-exporting router symbols & 4 explicit-bot entry points
│   ├── persona.py          # persona, style modes, prompt builder, filters
│   ├── quota.py            # Gemini quota/latency tracker
│   ├── cost.py             # USD spend breaker + local-day accounting
│   ├── media_pipeline/     # platform extractors (instagram, tiktok, x_twitter, maintenance, common)
│   ├── media.py            # facade re-exporting media resolvers, helpers, and cleanup tasks
│   ├── audio_source.py     # yt-dlp resolve + smart ranking (SoundCloud, YouTube)
│   ├── voice_engine.py     # queue/playback (MusicEngine, GuildQueue), DAVE state
│   ├── images.py           # image & GIF fetch, watermark crop, tag sanitizer
│   ├── brain.py            # Gemini client: replies, GIF pools, ambient chat
│   ├── guard.py            # harem-only romance gate, silence map, refusal lines
│   ├── memory.py           # per-user facts, recall, member index
│   ├── autonomy.py         # self-initiated conversations (rate-limited, quiet hours)
│   ├── interactions.py     # _safe_interaction_reply / _defer shared by cogs
│   ├── text.py             # split_message
│   ├── ui.py               # persisted views (tickets, giveaway, control centre, art studio)
│   ├── dashboard.py        # build_server_pulse_embed(bot, guild)
│   ├── summarize.py        # analyze_channel_history_deep(bot, channel, requester, ...)
│   └── rules.py, scoring.py, triage.py, evolution.py, sendqueue.py, context_acl.py, downloader.py,
│       archive.py, output_filter.py, persona_notes.py, authz.py, cache.py, confirmations.py,
│       work_queue.py
├── cogs/                   # command surface: admin 17, community 11, memory_rules 7, owner 6,
│                           # flagship 6, ai_chat 4, context_menus 3, control 3, productivity 2,
│                           # fun_gif 2, media_tools 2, xp_profile 2, setup_and_catchup 2 = 67 eager
│   └── music.py            # 4 lazy commands loaded from setup_hook behind MUSIC_ENABLED
├── tools/
│   ├── selftest.py         # offline gate (50 checks); run before commit/restart
│   ├── gate_checks.py      # static & behavioural checks imported by selftest
│   ├── security_probe.py   # authorization/injection probe
│   ├── recall_probe.py     # Arabic recall probe on a temp DB copy
│   ├── metrics.py          # runtime/journal metrics snapshot
│   ├── design/             # SVG figure generators for docs/screenshots/
│   └── website-data-generator/  # AST-based JSON generator for website/src/data/
├── deploy/angelbot.service # systemd unit (ExecStartPre runs selftest)
├── docs/                   # command reference, data model, ADRs (docs/adr/), decisions, operations
├── tests/                  # pytest unit/regression suite + website Playwright suite
└── backups/, chat_history.db*  # git-ignored
```

## Command tree

No decorators live in `bot.py`. Each cog exposes `install(bot)` which adds its commands to
`bot.tree`, and `bot.py` calls `install(bot)` at import time so the tree is complete before
`on_ready` syncs it and `tools/selftest.py` can inspect it offline. `cogs/music.py` loads lazily
inside `setup_hook` behind `MUSIC_ENABLED` so voice dependency issues cannot block startup.

Context menus live as module-level functions in `cogs/context_menus.py` because `discord.py` does
not permit defining them inside a `Cog` class.

## Client access

Dependencies flow one way (`bot.py` -> `cogs/` and `angel/`), never the reverse:

- `angel/registry.py` holds the running client via `install(bot)` and `get_bot()`.
- Shared helpers take `bot` explicitly (`build_server_pulse_embed`, `analyze_channel_history_deep`,
  and every entry point in `angel/nl_router.py`).
- Views in `angel/ui.py` receive the client in `__init__`.

## Gates

1. `python tools/selftest.py` must pass all offline checks (`50/50 checks passed`).
2. `deploy/angelbot.service` invokes `selftest.py` in `ExecStartPre`.
3. `command-census` compares cog decorator counts against `len(bot.tree.get_commands())` to catch
   unregistered commands.

## Known constraints

- `BASE_DIR` resolves to the repository root and drives `DB_PATH`, cookies, and staging paths.
- Romantic GIF gating (`config.ROMANTIC_GIF_ACTIONS` + `guard.romantic_allowed()`) guards `/gif`,
  natural language, model tags, and `fetch_anime_gif_data`.
- Autonomy caps live in `angel/autonomy.py` (`4/h`, `30/day`, quiet hours in `ANGEL_TIMEZONE`,
  20 min per channel, 6 h per member).
- GIF sourcing chains `nekos.best -> purrbot -> otakugifs` with `config.GIF_USER_AGENT` and
  `gif_pool`, filtering harem actions against `config.YURI_ANIME_WHITELIST`.
- Music uses `/play`, `/skip`, `/queue`, `/playlist` over public APIs with `MUSIC_ENABLED=0` kill
  switch.
