# Design Principles

The durable decision rules for AngelBot, in priority order. When two principles conflict, the earlier one wins. Load this file before proposing options on any tradeoff; changes to it are approved by the repository owner.

## P1 — Explicit Consent and Privacy Over Passive Collection

**Rule:** When a feature could learn something about a member automatically, we choose explicit, member-authored storage that can be erased, over passive profiling, hidden logging, or inferred attributes.
**Because:** Discord's user-profiling restrictions make inferred dossiers a compliance and trust risk, and every stored fact a member did not type is a fact they cannot audit or delete.
**Example:** ADR 0003 keeps `/memory pin` as the only source of durable member notes, clears them through `/memory forget` and `/data delete`, and leaves the legacy `user_profile` and `user_dossier` tables emptied by migrations; the Opt-Out Tombstone is enforced inside SQL `INSERT`/`UPDATE` so background summarizers fail closed. `tests/test_privacy_lifecycle.py` and `tests/test_memory_channel_scope.py` guard it.

## P2 — Runtime Permission and Confirmation Gates Over Frictionless Execution

**Rule:** When a destructive action is faster to run without a gate, we choose the author-only confirmation hold, re-validated permissions at execution time, and a strict owner allowlist over one-click execution.
**Because:** Instant moderation is one mistyped target or one injected instruction away from unrecoverable loss, and a permission checked only when the command was queued says nothing about the hierarchy at the moment it fires.
**Example:** ADR 0002 queues `PURGE`, `BAN`, and `CLEAR_WARNINGS` behind a 60-second in-channel gate with target IDs frozen at queue time and permissions plus role hierarchy re-checked before execution; reversible actions get an author-only undo. The `require_perm_or_owner` runtime gate and the `ANGEL_OWNER_ID`-only bypass are documented in `SECURITY.md`, the invite requests 16 granular permissions and never Administrator, and `tests/test_confirmation_scope.py` plus `tests/test_owner_slash_permissions.py` guard both paths.

## P3 — Parsed Host Allowlists Over Permissive URL Handling

**Rule:** When a branch depends on where a URL points, we choose a parsed hostname compared against an explicit allowlist, with exact or dot-suffix matching, over substring tests or permissive fetching.
**Because:** Substring checks pass `https://youtube.com.example/` as readily as the real host, and a public entry URL that resolves and redirects on its own can reach loopback, private, or cloud-metadata addresses after the Python-side check has already said yes.
**Example:** ADR 0006 routes every host decision through `angel.net.is_allowed_hostname` or an equivalent parsed-origin comparison. ADR 0007 limits direct audio to known media hosts, accepts the SoundCloud HLS manifest only from its exact hostname plus any host listed in `ANGEL_HLS_HOSTS`, keeps Spotify metadata-only with no stream URL handed to a subprocess, and validates every extracted CDN URL separately. `tests/test_hls_manifest_guard.py` and `tests/test_ssrf_untrusted_fetch.py` hold the boundary.

## P4 — Single-File SQLite Simplicity Over External Infrastructure

**Rule:** When durable state could live in an external service, we choose one local SQLite database in WAL mode with FTS5 indexes behind domain mixins over a database server, a cache daemon, or an ORM with a separate migration runner.
**Because:** A single-host bot inside a 1 GiB container gains nothing from a network database and pays for it twice, once in memory and once in every backup, restore, and failure mode that now involves another service.
**Example:** ADR 0001 keeps the archive, pinned memory, rolling memory, warnings, guild configuration, and XP in one file with `PRAGMA user_version` migrations and a single-writer asyncio lock, so a backup is one atomic filesystem snapshot taken by `scripts/backup_db.sh`. `tests/test_database_integrity.py` and `tests/test_db_migration_v2.py` guard the schema and the migration path.

## P5 — Pure-Python Public Boundaries Over Monorepo Convenience

**Rule:** When a related artifact could be added to this repository for convenience, we choose to keep the public repo pure Python, with the website and other toolchains living in their own repositories and releasing from changelogs instead of pinned README versions.
**Because:** A second toolchain widens CI, dependency, and security scope for a project whose whole value is a readable bot, and a README that names a release number drifts from the actual release the day after it is typed.
**Example:** ADR 0008 keeps the showcase site external with no build or runtime dependency, starts the public changelog at the `v2.1.0` baseline, and uses GitHub's live latest-release badge. `tests/test_release_consistency.py` fails a static version badge, a pinned release tag, a release-specific heading, or a hardcoded suite count in either README.

## P6 — Natural Arabic Craft and RTL Hygiene Over Literal Translation

**Rule:** When Arabic user-facing copy competes with a literal rendering of an English string, we choose hand-written natural Arabic with explicit BiDi isolation around embedded Latin text and identifiers over word-for-word translation, and we choose restrained formatting over emoji clutter.
**Because:** Literal translation reads as machine output to the members this bot exists for, and unisolated Latin tokens inside an Arabic sentence reorder visually and turn a clear moderation warning into an ambiguous one.
**Example:** `angel/persona.py` supports per-server dialect settings (`gulf`, `msa`, `egyptian`, `levantine`) instead of one translated template, `angel/output_filter.py` normalizes outbound text, and `tests/test_pre_v2_cogs_and_bidi.py` asserts BiDi isolation on Arabic replies that embed command names and identifiers.

## Changelog

- 2026-12-31 — Initial principles signed off by owner (inferred from ADRs 0001-0008, SECURITY.md, and repo history).
