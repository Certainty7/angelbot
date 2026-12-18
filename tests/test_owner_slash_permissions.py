"""Runtime command gates: ANGEL_OWNER_ID bypasses Discord permissions, staff need the declared bit.

`app_commands.default_permissions` hides a slash command from members missing the permission,
including the owner when they hold no Discord staff role. These tests prove the runtime gate in
`require_perm_or_owner` allows the owner, refuses permissionless non-owners, and still lets staff
with the matching permission through.
"""
import asyncio
import inspect
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
from discord import app_commands

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
os.environ.setdefault("ANGEL_OWNER_ID", "42")
os.environ.setdefault("ANGEL_AUTO_INSTALL", "0")

from angel import config, events  # noqa: E402


REQUIRED_ADMIN_MODERATION = {
    "kick",
    "ban",
    "unban",
    "timeout",
    "untimeout",
    "purge",
    "warn",
    "warnings",
    "clear_warnings",
    "lock",
    "unlock",
    "slowmode",
    "add_role",
    "remove_role",
    "announce",
    "set_modlog",
    "sync",
    "knowledge",
    "guard",
    "diagnostics",
    "budget",
    "cleanup",
}


def _interaction(user_id: int, permissions: discord.Permissions):
    user = SimpleNamespace(id=user_id, guild_permissions=permissions)
    return SimpleNamespace(user=user)


async def _passes(command, interaction) -> bool:
    checks = list(command.checks)
    if not checks:
        return False
    for predicate in checks:
        result = predicate(interaction)
        if inspect.isawaitable(result):
            result = await result
        if not result:
            return False
    return True


class OwnerPermissionBypassTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import bot  # noqa: F401 - importing registers every eager command

        cls.commands = {c.name: c for c in bot.bot.tree.get_commands()}
        cls.gated = {
            name: command
            for name, command in cls.commands.items()
            if (getattr(command, "extras", None) or {}).get("required_permission")
        }

    def test_admin_moderation_commands_are_runtime_gated(self):
        self.assertTrue(
            REQUIRED_ADMIN_MODERATION.issubset(self.gated),
            sorted(REQUIRED_ADMIN_MODERATION - set(self.gated)),
        )
        for name, command in self.gated.items():
            self.assertTrue(command.checks, f"{name} has no runtime permission check")
            self.assertIsNone(
                getattr(command, "default_permissions", None),
                f"{name} still uses default_permissions and can hide itself from the owner",
            )

    def test_owner_passes_every_gate_with_zero_server_permissions(self):
        interaction = _interaction(config.MISTRESS_INT_ID, discord.Permissions.none())
        failed = [
            name
            for name, command in self.gated.items()
            if not asyncio.run(_passes(command, interaction))
        ]
        self.assertFalse(failed, "owner was refused on: " + ", ".join(sorted(failed)))

    def test_non_owner_with_zero_permissions_is_refused_on_every_gate(self):
        interaction = _interaction(999, discord.Permissions.none())
        allowed = [
            name
            for name, command in self.gated.items()
            if asyncio.run(_passes(command, interaction))
        ]
        self.assertFalse(allowed, "permissionless non-owner passed: " + ", ".join(sorted(allowed)))

    def test_staff_with_matching_permission_passes_each_gate(self):
        failed = []
        for name, command in self.gated.items():
            permission = command.extras["required_permission"]
            interaction = _interaction(999, discord.Permissions(**{permission: True}))
            if not asyncio.run(_passes(command, interaction)):
                failed.append(f"{name}:{permission}")
        self.assertFalse(failed, "staff with matching permission refused: " + ", ".join(failed))

    def test_refusal_is_ephemeral_arabic_permission_error(self):
        interaction = MagicMock()
        interaction.user = SimpleNamespace(id=999, guild_permissions=discord.Permissions.none())
        interaction.response.is_done.return_value = False
        interaction.response.send_message = AsyncMock()

        asyncio.run(events.on_app_command_error(interaction, app_commands.CheckFailure("denied")))

        kwargs = interaction.response.send_message.await_args.kwargs
        self.assertTrue(kwargs["ephemeral"])
        self.assertIn("لا تملك الصلاحية", kwargs["content"])


if __name__ == "__main__":
    unittest.main()
