"""rolling memory must be scoped to one conversation.

`messages` and `user_summaries` were keyed by `user_id` alone, so a DM sentinel appeared in
the next guild prompt and guild-A text reached a guild-B payload. Pinned facts stay
cross-room on purpose; everything else follows `(channel_id, user_id)`.
"""

from __future__ import annotations

import asyncio
import os
import sqlite3
import tempfile

from angel.db import BotDatabase


def _fresh_path() -> str:
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    return path


DM, GUILD_A, GUILD_B = 900, 100, 200
USER = 42


async def _db() -> BotDatabase:
    db = BotDatabase(_fresh_path())
    await db.initialize()
    return db


def _contents(messages) -> str:
    return " | ".join(m["content"] for m in messages)


def test_dm_and_guild_memory_do_not_mix():
    async def _run():
        db = await _db()
        try:
            await db.add_exchange(DM, USER, "dm sentinel", "dm reply")
            await db.add_exchange(GUILD_A, USER, "guild a sentinel", "a reply")
            _, dm = await db.get_context_data(DM, USER)
            _, a = await db.get_context_data(GUILD_A, USER)
            _, b = await db.get_context_data(GUILD_B, USER)
            return _contents(dm), _contents(a), _contents(b)
        finally:
            await db.close()

    dm, a, b = asyncio.run(_run())
    assert "dm sentinel" in dm
    assert "guild a sentinel" not in dm
    assert "guild a sentinel" in a
    assert "dm sentinel" not in a
    assert b == "", "a third conversation must start empty"


def test_summaries_are_per_conversation():
    async def _run():
        db = await _db()
        try:
            await db.apply_summary_and_prune(GUILD_A, USER, "summary A", 0)
            await db.apply_summary_and_prune(GUILD_B, USER, "summary B", 0)
            sa, _ = await db.get_context_data(GUILD_A, USER)
            sb, _ = await db.get_context_data(GUILD_B, USER)
            return sa, sb
        finally:
            await db.close()

    assert asyncio.run(_run()) == ("summary A", "summary B")


def test_clear_only_affects_the_current_conversation():
    async def _run():
        db = await _db()
        try:
            await db.add_exchange(DM, USER, "dm secret", "r")
            await db.add_exchange(GUILD_A, USER, "guild secret", "r")
            await db.clear_user_memory(DM, USER)
            _, dm = await db.get_context_data(DM, USER)
            _, a = await db.get_context_data(GUILD_A, USER)
            return _contents(dm), _contents(a)
        finally:
            await db.close()

    dm, a = asyncio.run(_run())
    assert dm == ""
    assert "guild secret" in a


def test_forget_erases_every_conversation():
    async def _run():
        db = await _db()
        try:
            await db.add_exchange(DM, USER, "the token", "r")
            await db.add_exchange(GUILD_A, USER, "the token", "r")
            await db.apply_summary_and_prune(GUILD_A, USER, "remembers the token", 0)
            await db.forget_user_keyword(USER, "token")
            _, dm = await db.get_context_data(DM, USER)
            _, a = await db.get_context_data(GUILD_A, USER)
            sa, _ = await db.get_context_data(GUILD_A, USER)
            return _contents(dm), _contents(a), sa
        finally:
            await db.close()

    dm, a, summary = asyncio.run(_run())
    assert "token" not in dm and "token" not in a
    assert summary in (None, "")


def test_legacy_mixed_rows_are_preserved_not_discarded():
    path = _fresh_path()
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE user_summaries (
            user_id INTEGER PRIMARY KEY,
            summary TEXT NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO messages (user_id, role, content) VALUES (42, 'user', 'legacy line');
        INSERT INTO user_summaries (user_id, summary) VALUES (42, 'legacy summary');
        PRAGMA user_version = 3;
        """
    )
    conn.commit()
    conn.close()

    async def _run():
        db = BotDatabase(path)
        await db.initialize()
        try:
            async with db._connect() as c:
                async with c.execute("PRAGMA user_version") as cur:
                    version = (await cur.fetchone())[0]
                async with c.execute("SELECT COUNT(*) FROM messages") as cur:
                    rows = (await cur.fetchone())[0]
                async with c.execute("SELECT COUNT(*) FROM user_summaries") as cur:
                    summaries = (await cur.fetchone())[0]
                async with c.execute(
                    "SELECT value FROM user_memory WHERE kind='summary' AND user_id=42 AND channel_id=0"
                ) as cur:
                    migrated = [r[0] for r in await cur.fetchall()]
            summary, messages = await db.get_context_data(0, 42)
            await db.add_exchange(GUILD_A, 42, "fresh line", "reply")
            _, fresh = await db.get_context_data(GUILD_A, 42)
            return int(version), int(rows), int(summaries), migrated, summary, messages, _contents(fresh)
        finally:
            await db.close()

    version, rows, summaries, migrated, summary, messages, fresh = asyncio.run(_run())
    assert version >= 8, "the v2 migration must bump user_version"
    assert rows == 1, "legacy chat rows must be preserved"
    assert summaries == 1, "legacy summary table must stay intact for rollback"
    assert migrated == ["legacy summary"]
    assert summary == "legacy summary"
    assert "legacy line" in _contents(messages)
    assert "fresh line" in fresh


def test_retention_keeps_the_cap_per_conversation():
    async def _run():
        db = await _db()
        db.MESSAGES_RETAINED_PER_USER = 2
        try:
            for i in range(5):
                await db.add_exchange(GUILD_A, USER, f"a{i}", "r")
                await db.add_exchange(GUILD_B, USER, f"b{i}", "r")
            async with db._connect() as c:
                await c.execute("DELETE FROM state WHERE key = 'retention_day'")
                await db._apply_retention(c)
                await c.commit()
            _, a = await db.get_context_data(GUILD_A, USER)
            _, b = await db.get_context_data(GUILD_B, USER)
            return [m["content"] for m in a], [m["content"] for m in b]
        finally:
            await db.close()

    a, b = asyncio.run(_run())
    assert a == ["a4", "r"], a
    assert b == ["b4", "r"], b


class _ScopeBot:
    """Minimal AngelDiscordBot stand-in for driving `handle_conversation`."""

    def __init__(self, db):
        from types import SimpleNamespace
        from unittest import mock

        from angel.cache import WeakLockMap
        from angel.client import AngelDiscordBot

        self._impl = AngelDiscordBot.handle_conversation
        self.db = db
        self.settings = {}
        self.harem_cache = {}
        self.guild_dialects = {}
        self.angel_last_spoke = {}
        self.recent_channel_msgs = {}
        self.active_chat_window = {}
        self._bg_tasks = set()
        self._connection = SimpleNamespace(user=SimpleNamespace(id=999))
        self.quota = SimpleNamespace(check_user_allowed=lambda user, is_harem=False: (True, None))
        self.user_locks = WeakLockMap()
        self.ai = SimpleNamespace(
            generate_angel_reply=mock.AsyncMock(return_value="reply"),
            fetch_anime_gif_data=mock.AsyncMock(return_value=(None, None)),
            generate_image_bytes=mock.AsyncMock(return_value=(None, None)),
        )
        self.forward_dm_to_mistress = mock.AsyncMock()
        self.get_harem_title = lambda uid: None

    async def handle_conversation(self, user, prompt, **kwargs):
        return await self._impl(self, user, prompt, **kwargs)

    async def commit_turn(self, turn):
        from angel.client import AngelDiscordBot

        return await AngelDiscordBot.commit_turn(self, turn)


def test_handle_conversation_uses_explicit_channel_id_and_guild():
    from types import SimpleNamespace
    from unittest import mock

    async def _run():
        db = await _db()
        try:
            bot = _ScopeBot(db)
            user = SimpleNamespace(
                id=USER, display_name="u", bot=False, guild=None,
                guild_permissions=SimpleNamespace(administrator=False),
            )
            guild = SimpleNamespace(id=GUILD_A)
            with mock.patch("angel.client.archive.lookup", mock.AsyncMock(return_value=None)):
                dm_turn = await bot.handle_conversation(
                    user, "dm question", channel_id=DM, guild=None
                )
                await bot.commit_turn(dm_turn)
                guild_turn = await bot.handle_conversation(
                    user, "guild question", channel_id=GUILD_A, guild=guild
                )
                await bot.commit_turn(guild_turn)

            _, dm = await db.get_context_data(DM, USER)
            _, a = await db.get_context_data(GUILD_A, USER)
            await db.clear_user_memory(GUILD_A, USER)
            _, dm_after = await db.get_context_data(DM, USER)
            _, a_after = await db.get_context_data(GUILD_A, USER)
            return _contents(dm), _contents(a), _contents(dm_after), _contents(a_after)
        finally:
            await db.close()

    dm, a, dm_after, a_after = asyncio.run(_run())
    assert "dm question" in dm and "guild question" not in dm
    assert "guild question" in a and "dm question" not in a
    assert "dm question" in dm_after
    assert a_after == "", "clearing the guild conversation must not touch the DM"
