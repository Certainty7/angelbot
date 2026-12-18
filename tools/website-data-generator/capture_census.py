#!/usr/bin/env python3
"""Re-capture `tests/website/fixtures/runtime_census.json` from the real command tree.

The census is the oracle the website catalogue is tested against, so it must come from what
discord.py actually builds, not from the AST generator it checks. Importing `bot` installs every
eager cog on the real `CommandTree` without connecting to the gateway or opening the database.

Run after changing a command's name, description, options, or default permissions:

    PYTHONPATH=. ANGEL_OWNER_ID=42 python tools/website-data-generator/capture_census.py
"""
from __future__ import annotations

import datetime as dt
import importlib
import json
import pathlib
import subprocess
import sys

import discord
from discord import app_commands

REPO = pathlib.Path(__file__).resolve().parents[2]
FIXTURE = REPO / "tests" / "website" / "fixtures" / "runtime_census.json"


def _permissions(command) -> list[str]:
    required = (getattr(command, "extras", None) or {}).get("required_permission")
    if required:
        return [required]
    perms = command.default_permissions
    if perms is None:
        return []
    return sorted(name for name, value in perms if value)


def _entry(command) -> dict:
    callback = getattr(command, "callback", None)
    is_menu = isinstance(command, app_commands.ContextMenu)
    return {
        "name": command.name,
        "description": None if is_menu else command.description,
        "module": callback.__module__ if callback else None,
        "type": "ContextMenu" if is_menu else "Command",
        "default_permissions": _permissions(command),
        "options": [] if is_menu else [p.name for p in command.parameters],
    }


def main() -> int:
    sys.path.insert(0, str(REPO))
    tree = importlib.import_module("bot").bot.tree
    slash = sorted(tree.get_commands(type=discord.AppCommandType.chat_input), key=lambda c: c.name)
    menus = sorted(tree.get_commands(type=discord.AppCommandType.message), key=lambda c: c.name)
    menus += sorted(tree.get_commands(type=discord.AppCommandType.user), key=lambda c: c.name)
    commit = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], cwd=REPO, capture_output=True, text=True
    ).stdout.strip()
    census = {
        "note": (
            "Captured by tools/website-data-generator/capture_census.py from the real command tree "
            f"(no gateway, no database) on {dt.date.today().isoformat()}. "
            "Eager tree only: the music cog is loaded lazily."
        ),
        "source_commit": commit,
        "discord_py": discord.__version__,
        "global_commands": len(slash) + len(menus),
        "slash": len(slash),
        "context_menu": len(menus),
        "commands": [_entry(c) for c in sorted(slash + menus, key=lambda c: c.name)],
    }
    FIXTURE.write_text(json.dumps(census, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{census['global_commands']} commands ({census['slash']} slash, {census['context_menu']} menus)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
