# Landscape

Where Angel sits among Discord bots that server owners actually choose between. Checked on
2026-12-06; re-check the figures before quoting them.

## Compared projects

| | Angel | Red-DiscordBot | YAGPDB | ProBot |
|---|---|---|---|---|
| Source | MIT | GPL-3.0 | MIT | Closed source |
| Language | Python 3.12 | Python | Go | Not published |
| How it runs | One self-hosted process | Self-hosted, plugin framework | Public hosted instance, or self-hosted | Hosted service only |
| Storage | One SQLite file (WAL, FTS5) | JSON files by default, or PostgreSQL | PostgreSQL and Redis | Not published |
| Arabic | Arabic-first replies and safe natural-language chat intents | Not a project goal | Not a project goal | Arabic interface; markets itself as the leading Arabic bot |

## Facts and sources

- **Red-DiscordBot** is a modular, self-hosted Python bot licensed GPL-3.0
  ([repository](https://github.com/Cog-Creators/Red-DiscordBot), 5,781 stars on 2026-12-06). It stores
  data with a JSON backend or a PostgreSQL backend installed as `Red-DiscordBot[postgres]`
  ([update guide](https://docs.discord.red/en/stable/update_red.html)).
- **YAGPDB** is written in Go and licensed MIT ([repository](https://github.com/botlabs-gg/yagpdb),
  1,453 stars on 2026-12-06). Its README states that it "uses Redis for light data and caching, and
  postgresql for most configurations and heavy data, such as logs"; self-hosting also runs its web
  control panel.
- **ProBot** is a hosted, closed-source bot. Its Arabic site describes it as
  "البوت العربي الأول في ديسكورد" and lists welcome images, logs, social commands and moderation
  ([probot.io/ar](https://probot.io/ar)).
- **Open-source Arabic bots.** The GitHub repository search
  [`discord bot arabic in:name,description,topics`, sorted by stars](https://github.com/search?q=discord+bot+arabic+in%3Aname%2Cdescription%2Ctopics&type=repositories&s=stars&o=desc)
  returned 77 repositories on 2026-12-06, mostly small single-purpose projects; the largest
  had 17 stars.

## What follows from it (inference)

- Arabic server owners mostly choose between a closed hosted bot (ProBot) and English-first
  frameworks (Red, YAGPDB) that they would have to extend themselves. Angel's case is an Arabic-first
  bot whose code and data stay with the server owner.
- Angel's footprint is the smallest of the self-hosted options: no database server and no Redis.
  The cost is single-host scale, which matches its target of community servers, not bot networks.
- The properties worth leading with are the ones the others do not document: a typed, in-channel
  confirmation before irreversible moderation, archive search limited to channels the caller can
  read, and member memory that exists only when the member pins it.
