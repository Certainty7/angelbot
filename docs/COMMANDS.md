# Command reference

Angel registers 47 commands in total: 44 slash commands (40 eager + 4 lazy music commands loaded when `MUSIC_ENABLED` is set) and 3 message context menus. 40 slash commands and 3 context menus are registered eagerly at startup; the 4 music commands load when `MUSIC_ENABLED` is active.

Parameters use `<required>` and `[optional]` notation. The permission column is the Discord permission the command needs by default; the owner ID bypasses these checks. Command descriptions are Arabic inside Discord.

Five commands also refuse everyone but the owner at runtime: `/sync`, `/diagnostics`, `/mood`, `/silence` and `/cleanup` (global storage sweep). Their row still shows the Discord permission the command carries.

## Natural-language commands (v2.1)

Members can also address Angel in Arabic or English chat. The deterministic parser in
`angel/nl_router.py` maps allowlisted phrases to the same ActionService, permissions, hierarchy,
and audit rules as slash commands. Model output is never parsed as a command, and unknown text stays
conversational.

- Destructive actions (purge, ban, clear warnings) queue behind a 60-second gate. The requester can
  press the author-only **تأكيد** button or type `تأكيد` / `confirm` / `نفذي` in the same channel.
  Cancel words and a mismatched channel/author cancel or reject the request.
- Immediate timeout and channel actions offer an author-only **تراجع** undo button for 60 seconds;
  permissions are re-checked before the rollback runs.
- `/purge` accepts 1–500 messages, with optional member filter and pinned-message handling.
- Gemini 4 Helium (`gemini-4-helium`) is the default model. Configure `GEMINI_MODEL`,
  `GEMINI_THINKING_LEVEL` (default `MINIMAL`), `GEMINI_THINKING_BUDGET` (default `0`), and the
  fallback chain via environment variables; see [`.env.example`](../.env.example). There are no
  daily AI quota walls and no `/budget` command.

## Moderation (17)

| Command | Parameters | Permission |
|---|---|---|
| `/add_role` | <member>, <role> | `manage_roles` |
| `/announce` | <channel>, <title>, <message>, [ping_everyone] | `manage_guild` |
| `/ban` | <member>, [reason], [delete_days] | `ban_members` |
| `/clear_warnings` | <member> | `moderate_members` |
| `/kick` | <member>, [reason] | `kick_members` |
| `/lock` | [channel], [reason] | `manage_channels` |
| `/purge` | <amount (1-500)>, [member], [include_pinned] | `manage_messages` |
| `/remove_role` | <member>, <role> | `manage_roles` |
| `/set_modlog` | [channel] | `administrator` |
| `/slowmode` | <seconds> | `manage_channels` |
| `/sync` |  | `administrator` |
| `/timeout` | <member>, <minutes>, [reason] | `moderate_members` |
| `/unban` | <user_id>, [reason] | `ban_members` |
| `/unlock` | [channel] | `manage_channels` |
| `/untimeout` | <member> | `moderate_members` |
| `/warn` | <member>, <reason> | `moderate_members` |
| `/warnings` | <member> | `moderate_members` |

## Community (4)

| Command | Parameters | Permission |
|---|---|---|
| `/avatar` | [member] | none |
| `/ping` |  | none |
| `/serverinfo` |  | none |
| `/userinfo` | [member] | none |

## Memory (6)

| Command | Parameters | Permission |
|---|---|---|
| `/admin_note` | <topic>, <content> | none |
| `/clear_history` |  | none |
| `/data` | [action], [confirm] | none (self-service) |
| `/memory` | [action], [text], [style], [confirm] | none |
| `/mood` | <value> | none |
| `/rules` | <question>, [refresh] | none (`refresh` is `manage_guild`) |

## Chat (4)

| Command | Parameters | Permission |
|---|---|---|
| `/chat` | <message>, [image] | none |
| `/imagine` | <prompt>, [style] | none |
| `/summarize_channel` | [limit (10-200)], [question] | none |
| `/translate` | <text>, <target_language> | none |

## Media (2)

| Command | Parameters | Permission |
|---|---|---|
| `/cleanup` |  | `manage_guild` |
| `/fix` | <url> | none |

## Control (2)

| Command | Parameters | Permission |
|---|---|---|
| `/help` |  | none |
| `/silence` | <mode>, [channel] | none |

`/help` opens a mobile-first clickable dashboard: a category selector with permission-aware entries
plus a dedicated chat-commands view for natural-language examples.

## Flagship (3)

| Command | Parameters | Permission |
|---|---|---|
| `/diagnostics` |  | `administrator` |
| `/guard` | <mode> | `manage_guild` |
| `/knowledge` | <action>, [topic], [content], [entry_id] | `manage_guild` |

## Setup (2)

| Command | Parameters | Permission |
|---|---|---|
| `/setup` |  | owner or `manage_guild` |
| `/catchup` | [count] | none |

## Context menus (3)

| Command | Applies to |
|---|---|
| تلخيص الرسالة | Message |
| ترجمة وتحليل | Message |
| اقتراح رد ومهام | Message |

## Music (4, lazy)

Registered only when the music cog is enabled (`MUSIC_ENABLED`, default on).

| Command | Parameters | Permission |
|---|---|---|
| `/play` | <query> | none (use in a voice channel) |
| `/skip` |  | none (use in a voice channel) |
| `/queue` |  | none (use in a voice channel) |
| `/playlist` | <action>, [name], [query] | none (use in a voice channel) |
