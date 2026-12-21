"""Regression test for administrator permission handling on staff actions."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import discord

from angel.config import check_staff_action_permission


def _member(uid=7, position=10, **perms):
  member = MagicMock(spec=discord.Member)
  member.id = uid
  member.top_role = SimpleNamespace(position=position)
  member.guild_permissions = discord.Permissions(**perms)
  return member


def _guild(gid=1):
  guild = MagicMock()
  guild.id = gid
  guild.owner_id = 999
  guild.me = _member(555, 100)
  return guild


def test_s4_administrator_is_allowed_ban_and_member_is_denied():
  guild = _guild()
  admin = _member(7, administrator=True, ban_members=True)
  assert check_staff_action_permission(admin, guild, "BAN") is True
  member = _member(8)
  assert check_staff_action_permission(member, guild, "BAN") is False
  owner = _member(42, administrator=True)
  assert check_staff_action_permission(owner, guild, "BAN") is True
