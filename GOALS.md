# Project Goals

How success is measured for AngelBot, overall and per subsystem. Every goal carries a metric, a measured baseline, a target, and a guardrail. Ordering is priority when goals conflict.

## Project goals

### G1 — Zero-Defect Release Gate

- **Metric:** pass, skip, and failure counts from the offline quality gate (pytest, ruff, bytecode compile, secret scan) on the default branch and on every pull request.
- **Baseline:** 508 passed, 1 skipped, 111 subtests passed in 81.51s; ruff clean; compileall silent; secret scan reports no secrets found (measured 2026-12-31).
- **Target:** 0 failures, 0 lint errors, 0 compile errors, and 0 secret findings on every push to master and every pull request, permanently.
- **Guardrail:** the skip count stays at 1 and the passing count never drops; a suite that grows skips or loses security probes is a regression even when the gate is green.
- **Method:** `~/.venvs/angelbot/bin/pytest -q`, `~/.venvs/angelbot/bin/ruff check .`, `~/.venvs/angelbot/bin/python -m compileall -q bot.py angel cogs scripts tests`, `~/.venvs/angelbot/bin/python scripts/scan_secrets.py` — the same four checks the `checks` workflow runs.

### G2 — Zero Secret and Infrastructure Leaks in Public Repo

- **Metric:** count of findings reported by the secret scanner and by the documentation infrastructure scan, over working-tree files and every blob reachable from any ref.
- **Baseline:** 0 secret findings and 0 infrastructure findings across 199 tracked files (measured 2026-12-31).
- **Target:** 0 findings on every commit, including history reachable from any ref, permanently.
- **Guardrail:** the scans keep covering both history and the working tree; narrowing a pattern or dropping a path from coverage counts as a regression, and a new documentation file must pass the infrastructure scan before it is committed.
- **Method:** `~/.venvs/angelbot/bin/python scripts/scan_secrets.py` and `~/.venvs/angelbot/bin/pytest -q tests/test_no_infra_in_docs.py tests/test_scan_secrets.py`.

### G3 — Lean Public Footprint and Fast CI Feedback

- **Metric:** pytest wall-clock time for the full suite, tracked file count, and working-tree size excluding the git directory.
- **Baseline:** pytest wall time 82.02s, 199 tracked files, 7.0M working tree, 26997 Python lines (measured 2026-12-31).
- **Target:** full-suite wall time stays under 120s and tracked file count stays under 250 as features land.
- **Guardrail:** the passing test count does not fall below 508 and the security-probe modules stay in the run; a faster suite that drops checks is not a win.
- **Method:** `time ~/.venvs/angelbot/bin/pytest -q`, `git ls-files | wc -l`, `du -sh --exclude=.git .`, `git ls-files '*.py' | xargs wc -l | tail -1`.

## Subsystem goals

### Music and Voice E2EE Stack (traces to G1, G2)

- **Metric:** pass count from the music and voice guard modules, and the declared dependency pins for the voice stack.
- **Baseline:** 26 passed with 23 subtests passed in 0.68s across `tests/test_voice_and_guard.py`, `tests/test_audio_hardening.py`, and `tests/test_hls_manifest_guard.py`; `PyNaCl==1.6.2` and `davey==0.1.7` pinned (measured 2026-12-31).
- **Target:** those modules stay green on every commit, and the DAVE encryption check keeps blocking playback on a voice channel without verified encryption capability.
- **Guardrail:** no new audio host or manifest source is added without a parsed-hostname allowlist entry and a regression test; the pinned voice dependencies are not simplified back to a voice extra.
- **Method:** `~/.venvs/angelbot/bin/pytest -q tests/test_voice_and_guard.py tests/test_audio_hardening.py tests/test_hls_manifest_guard.py` plus `git grep -nE 'PyNaCl|davey' requirements.txt`.

## Met goals

- (none yet)
