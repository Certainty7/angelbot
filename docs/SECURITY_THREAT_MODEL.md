# Security threat model — Angel bot

Scope: the `angelbot` repository at `master`, its production deployment on the bot host, and the
CI workflow that validates it. The bot is a pure-Python Discord service; there is no website build
or static-site pipeline in this repository.
Method: assets → trust boundaries → threats → controls → residual risk. OWASP ASVS 5.0 is used for
the parts that apply.

## 1. Assets

| Asset | Where it lives | Why it matters |
|---|---|---|
| Discord bot token | `/opt/angelbot/.env` on the bot host, never in git | full control of the bot identity |
| Message archive (`chat_history.db`) | bot host, gitignored | member messages, names, ids |
| Pinned memory (`user_memory`, `kind='preference'`, `angel/db/memory.py`) | member-written, host only | only what the member typed into `/memory pin` |
| AI provider keys | host `.env` | cost and abuse |
| Git push rights | scoped token outside git | can rewrite the product |
| Deploy pipeline | `.github/workflows/checks.yml` | code that runs with repo access |
| Owner identity and private configuration | bot host, private | privacy of the owner |

## 2. Trust boundaries

```
Internet ──▶ Discord gateway ──▶ bot process ──▶ SQLite (host)
                                      │
                                      └──▶ outbound: AI APIs, media sources, yt-dlp

GitHub ──▶ Actions runner ──▶ repository checks (no deploy credentials)
```

Three boundaries matter: (a) untrusted Discord input into the bot, (b) untrusted URLs and media
the bot fetches, and (c) untrusted pull-request code into CI.

## 3. Threats and controls

| ID | Threat | Control in place | Evidence |
|---|---|---|---|
| T-01 | Prompt injection or model output attempts destructive moderation/admin actions | natural-language actions are gated: the deterministic router never parses model output as commands, moderation paths require the confirmation gate and re-check the invoker's permission and hierarchy at execution time, and outgoing text is filtered | `angel/nl_router.py`, `angel/slash_confirm.py`, `angel/output_filter.py`, `cogs/admin.py` |
| T-02 | SSRF from member-supplied media URLs into cloud metadata or loopback | every outbound request goes through `angel/net.py`: strict URL syntax (no userinfo, control chars or non-canonical IPv4), every resolved address must be public, `SafeAsyncResolver` re-checks at connect time, redirects are followed manually with each hop validated, and FFmpeg gets `-protocol_whitelist`; direct audio links are restricted to trusted media hosts (ADR 0007); `yt-dlp` and FFmpeg subprocesses resolve and connect themselves after pre-flight validation | `angel/net.py`, `angel/media.py`, `angel/audio_source.py`, `angel/voice_engine.py` |
| T-03 | Secret leakage into git | `.env`, `*.db`, `cookies.txt`, `venv/`, `backups/`, `stage/` are gitignored; `scripts/scan_secrets.py` scans tracked files and git blobs on every push and pull request in CI | `.gitignore`, `scripts/scan_secrets.py`, `.github/workflows/checks.yml` |
| T-04 | Supply-chain compromise of CI | all third-party actions are pinned to commit SHAs, the workflow uses `permissions: contents: read`, and no deploy token is stored in CI | `.github/workflows/checks.yml` |
| T-05 | Public metrics/status surface exposing internals | no metrics, status API, or inbound HTTP listener is exposed by the bot | `bot.py`, `docker-compose.yml` |
| T-06 | Privilege escalation inside a guild through role commands | caller permission and role hierarchy are re-checked at execution; owner-only commands are gated at runtime and marked in help output | `cogs/admin.py`, `angel/authz.py`, `angel/slash_confirm.py` |
| T-07 | Denial of service by resource exhaustion on a small VM | the unit caps memory and CPU, `ExecStartPre` runs `bot.py --checkpoint-db` before startup, outbound reads have byte caps, and offline gates run in the pytest suite | `deploy/angelbot.service`, `angel/net.py`, `tests/test_quality_gates.py` |

## 4. Out of scope

- Discord's own platform security.
- The AI providers' internal handling of prompts.
- Third-party media hosts and the operating host's hypervisor layer.
- Legal review of the privacy text (flagged for the owner).

## 5. Residual risk that is accepted, not fixed

| Risk | Reason | Mitigation |
|---|---|---|
| `hashlib.md5` used as a content-dedupe key (`angel/media_pipeline/common.py`) | not a security primitive here; it compares image bytes inside one process | documented, `usedforsecurity=False` is explicitly set at the call site |
| Video transcode writes under a private temp dir | fixed: `tempfile.mkdtemp` with mode 0700 per transcode, removed in `finally` | none |
| Bot has 16 Discord permissions including `manage_roles` | functional requirement (moderation role management and command gates) | justified command by command in the policy inventory; no Administrator |
| The URL guard resolves the name and the HTTP client resolves it again | fixed for aiohttp by `SafeAsyncResolver` (checked at connect); `yt-dlp` and FFmpeg subprocesses resolve and connect themselves after pre-flight validation, so the host egress firewall remains the second line of defence | restrict outbound host egress to public addresses at the host firewall ([`docs/LIVE_VERIFICATION.md`](LIVE_VERIFICATION.md)) |

## 6. What this model does not claim

This is a threat model, not a proof. It lists what was looked for and what was found. Any statement of
"no known unresolved critical or high-severity vulnerability within the tested scope" is bounded by
the automated checks in `.github/workflows/checks.yml`, `tests/test_quality_gates.py`, and
`tests/test_security_probes.py`.
