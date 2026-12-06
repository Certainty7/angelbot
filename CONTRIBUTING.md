# Contributing

Contributions are welcome. Follow these checks before opening a pull request.

## Before opening a pull request

```bash
python -m compileall -q bot.py angel cogs tools tests
python tools/selftest.py
python tools/security_probe.py
python tools/recall_probe.py
python scripts/scan_secrets.py
pytest -q
```

Confirm `tools/selftest.py` ends with `N/N checks passed`, `scripts/scan_secrets.py` prints
`no secrets found`, and `pytest -q` passes. Include the verification output in your pull request.

## Style and boundaries

- Keep one topic per pull request.
- Match the surrounding code style (two-space indentation in core modules, concise docstrings).
- New runtime behavior or invariants should add a check in `tools/selftest.py` / `tools/gate_checks.py`
  or a regression test under `tests/`.
- Commands are registered via `install(bot)` from `cogs/`. When adding or renaming a command, update
  the census counts in `tools/gate_checks.py` and `docs/COMMANDS.md`, and run
  `python3 tools/website-data-generator/generate.py`.
- Avoid adding new runtime dependencies or external network calls unless needed.
- Never commit `.env`, `cookies.txt`, SQLite database files, tokens, real Discord IDs, or host
  connection details.

## Commits

Use Conventional Commits with an imperative subject of 72 characters or fewer:

```text
fix(archive): scope recall to readable channels
feat(music): add a queue command
docs: clarify backup restore steps
```

## Reporting issues

Open an issue with the triggering command or input, expected behavior, actual behavior, and
relevant log lines with tokens and private IDs removed.

Report security vulnerabilities privately as described in [SECURITY.md](SECURITY.md) rather than
in public issues. Also follow [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
