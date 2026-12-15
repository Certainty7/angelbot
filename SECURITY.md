# Security policy

## Reporting a vulnerability

Do not open a public issue with vulnerability details. Use GitHub's private vulnerability reporting
on this repository (**Security** tab -> **Report a vulnerability**). If private reporting is ever
unavailable, open a minimal issue requesting a private contact channel without sharing exploit
details.

Please include the affected command or code path, reproduction steps, and the version or commit you
tested.

## In scope

- Bypassing owner or permission checks, including through the natural-language router or model
  output tags.
- Reading archive data outside channels a member can access, or exposing direct messages through
  guild search.
- Leaking tokens, keys, or database files through code, logs, or replies.
- Command injection or path traversal in media downloads, cleanup, or subprocess execution.

## Authorization and confirmation model

Every registered command declares an explicit policy in `angel/authz.py` (`scope`, `guild_only`,
required Discord permission, and intent). `tests/test_command_policy.py` fails if the live command
tree disagrees with the policy inventory.

Destructive actions pass through three layers:

1. **Discord permission** (`default_permissions` + `has_perm_or_mistress`).
2. **Role hierarchy** (`can_moderate_member`, `can_assign_role`), enforcing caller rank above the
   target rather than relying only on the bot's own role position.
3. **Typed confirmation** for irreversible actions (`purge`, `ban`, `clear_warnings`, and
   destructive triggers or model-proposed `[EXEC: ...]` actions): `angel/confirmations.py` queues a
   60-second entry bound to guild, author, and channel, and re-checks caller permissions and target
   identity when `تأكيد` arrives. Reversible single-target moderation commands (`/timeout`,
   `/untimeout`, `/kick`, `/lock`, `/unlock`, `/slowmode`, `/add_role`, `/remove_role`, `/warn`,
   `/unban`) execute immediately after permission and hierarchy checks.

Natural-language routing shares the exact same authorization and confirmation primitives as slash
commands.

## Data flow and privacy

| Path | Collected | Stored | Sent to provider | Opt-out honored | Deleted by `/data delete` |
|---|---|---|---|---|---|
| Guild chat | author id, display name, text | `server_messages` (365 days), `messages` (60 per member), `user_summaries` | only the active prompt snippet | yes (SQL predicate) | yes |
| DM chat | author id, text | `dm_logs` (30 days) | only if owner forwards (`ENABLE_SOVEREIGN_TOOLS=1`) | yes | yes |
| Channel summary | up to 500 messages | nothing | transcript wrapped in `<untrusted_transcript>` | yes, filtered first | n/a |
| Memory facts | only explicit `/memory pin` | `user_preferences` | relevant notes in prompt | yes | yes |
| Member index | id, display name, counts | `user_index` | no | yes | yes |
| Ambient lines | bot's own text | `ambient_log` | no | yes | yes |
| Moderation | warnings + moderator id | `warnings` | no | no (guild evidence) | no (disclosed in reply) |
| Cost | per-day tokens and USD | `llm_usage` | no identifying data | n/a | n/a |
| Logs | module, ids, timings | host journal | no message bodies | n/a | n/a |
| Backups | whole database | `ANGEL_BACKUP_DIR` | no | follows DB | ages out in 14 days |

Provider keys travel in the `x-goog-api-key` header, never in URLs. `/data delete` sets `opt_out = 1`
so subsequent write paths refuse to store that member again inside SQL.

## Owner-only commands

Commands gated by the configured `ANGEL_OWNER_ID`: `/sovereign`, `/dm_logs`, `/dm_send`,
`/whisper`, `/harem`, `/autonomy`, `/silence`, `/mood`, `/sync`, `/diagnostics`, and `/cleanup`.
`/budget` is available to administrators and the owner. Direct messages to the bot are mirrored to
the owner and kept for 30 days as disclosed in [docs/MEMORY.md](docs/MEMORY.md). High-privilege
sovereign actions remain disabled unless `ENABLE_SOVEREIGN_TOOLS=1` is explicitly set in the host
environment.

## Media and network

Outbound fetches use `angel/net.py`: `SafeAsyncResolver` blocks loopback, RFC1918, link-local,
CGNAT, metadata, IPv4-mapped, 6to4, Teredo, and NAT64 targets; redirects are validated per hop with
`Cookie` and `Authorization` stripped across origins; responses are read under strict byte caps.
`yt-dlp` and `ffmpeg` run via `argv` arrays only, never via a shell, and process groups are killed
and reaped on timeout or cancellation.

## Supported versions

The `master` branch is supported with security updates.

## Response

AngelBot is maintained by its repository owner ([Certainty7](https://github.com/Certainty7)). Reports
are reviewed and patched directly on `master`. Please allow reasonable time for a fix before
publishing details.
