"""Phase 4 v2 schema, non-destructive v1.1.3 migration, and privacy invariants."""

import asyncio
from datetime import datetime, timedelta, timezone
import re
import sqlite3

from angel.db import BotDatabase, cleanup_legacy_tables

SHADOW = re.compile(r"_(config|data|docsize|idx)$")
CORE_TABLES = {
    "messages",
    "user_memory",
    "server_knowledge",
    "saved_playlists",
    "warnings",
    "guild_settings",
    "guild_daily_usage",
    "silent_channels",
    "server_messages",
    "rules",
    "llm_usage",
    "state",
}
FTS_TABLES = {"rules_fts", "user_memory_fts", "server_messages_fts"}
LEGACY_MEMORY = {
    "user_summaries",
    "user_preferences",
    "user_profile",
    "user_dossier",
    "user_index",
    "admin_memory",
}
DEAD_TABLES = {
    "harem_members",
    "custom_action_triggers",
    "giveaways",
    "sticky_messages",
    "user_xp",
    "afk_users",
    "auto_triggers",
    "gif_pool",
    "ambient_log",
    "persona_culture",
    "dm_logs",
    "bot_flags",
}


async def _table_names(db):
    async with db._connect() as conn:
        async with conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ) as cur:
            return {row[0] for row in await cur.fetchall()}


async def _snapshot(db):
    tables = sorted(await _table_names(db))
    out = {}
    async with db._connect() as conn:
        for table in tables:
            try:
                async with conn.execute(f'SELECT COUNT(*) FROM "{table}"') as cur:
                    out[table] = int((await cur.fetchone())[0])
            except sqlite3.OperationalError:
                continue
    return out


def _legacy_fixture(path):
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    conn = sqlite3.connect(path)
    conn.executescript(
        f"""
        CREATE TABLE messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            channel_id INTEGER NOT NULL DEFAULT 0,
            user_id INTEGER NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO messages (channel_id, user_id, role, content) VALUES (100, 42, 'user', 'legacy chat row');

        CREATE TABLE user_summaries (
            channel_id INTEGER NOT NULL DEFAULT 0,
            user_id INTEGER NOT NULL,
            summary TEXT NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (channel_id, user_id)
        );
        INSERT INTO user_summaries (channel_id, user_id, summary) VALUES (100, 42, 'legacy summary');

        CREATE TABLE user_preferences (
            user_id INTEGER PRIMARY KEY,
            pinned_facts TEXT DEFAULT '',
            style_mode TEXT DEFAULT 'realistic',
            opt_out INTEGER DEFAULT 0,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO user_preferences (user_id, pinned_facts, style_mode, opt_out)
        VALUES (42, '• likes tea', 'sarcastic', 0);

        CREATE TABLE user_profile (
            user_id INTEGER NOT NULL,
            fact_key TEXT NOT NULL,
            fact_value TEXT NOT NULL,
            confidence REAL DEFAULT 0.7,
            source TEXT DEFAULT 'chat',
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, fact_key)
        );
        INSERT INTO user_profile (user_id, fact_key, fact_value, confidence, source)
        VALUES (7, 'city', 'muscat', 0.9, 'chat');

        CREATE TABLE user_dossier (
            user_id INTEGER PRIMARY KEY, display_name TEXT, summary TEXT,
            facts_json TEXT, style TEXT, topics TEXT, notes TEXT,
            msg_count INTEGER, model TEXT, updated_at TEXT
        );
        INSERT INTO user_dossier VALUES
            (7, 'Bob', 'lives in muscat', '[{{"key":"city","value":"muscat"}}]',
             'realistic', '', 'legacy note', 3, 'old-model', '2026-01-01');

        CREATE TABLE user_index (
            guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
            display_name TEXT DEFAULT '', first_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP, msg_count INTEGER DEFAULT 0,
            topics TEXT DEFAULT '', PRIMARY KEY (guild_id, user_id)
        );
        INSERT INTO user_index (guild_id, user_id, display_name, msg_count)
        VALUES (1, 42, 'Alice', 7);

        CREATE TABLE admin_memory (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL, channel_id INTEGER NOT NULL,
            topic TEXT NOT NULL, content TEXT NOT NULL,
            author_id INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO admin_memory (id, guild_id, channel_id, topic, content, author_id)
        VALUES (5, 1, 2, 'rules', 'staff note about tickets', 99);

        CREATE TABLE warnings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
            moderator_id INTEGER NOT NULL, reason TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO warnings (guild_id, user_id, moderator_id, reason)
        VALUES (1, 42, 9, 'legacy warning');

        CREATE TABLE guild_settings (
            guild_id INTEGER PRIMARY KEY,
            modlog_channel_id INTEGER,
            welcome_channel_id INTEGER,
            dmlog_channel_id INTEGER
        );
        INSERT INTO guild_settings VALUES (1, 55, 56, 57);

        CREATE TABLE saved_playlists (
            guild_id INTEGER NOT NULL, name TEXT NOT NULL,
            query TEXT NOT NULL, added_by INTEGER NOT NULL,
            PRIMARY KEY (guild_id, name)
        );
        INSERT INTO saved_playlists VALUES (1, 'Chill', 'song1', 9);
        INSERT INTO saved_playlists VALUES (1, 'Lofi', 'song2', 9);

        CREATE TABLE rules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL, rule_key TEXT NOT NULL,
            content TEXT NOT NULL, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(guild_id, rule_key)
        );
        INSERT INTO rules (guild_id, rule_key, content)
        VALUES (1, 'spam', 'spam is forbidden');

        CREATE TABLE server_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL, channel_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL, display_name TEXT,
            content TEXT NOT NULL, created_at TEXT NOT NULL, message_id TEXT
        );
        INSERT INTO server_messages
            (guild_id, channel_id, user_id, display_name, content, created_at, message_id)
        VALUES (1, 2, 42, 'Alice', 'legacy archive token', '{now}', 'old-mid');

        CREATE TABLE harem_members (
            user_id INTEGER PRIMARY KEY, display_name TEXT NOT NULL,
            custom_title TEXT DEFAULT 'title', added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO harem_members (user_id, display_name) VALUES (42, 'Alice');

        CREATE TABLE user_xp (
            guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
            xp INTEGER DEFAULT 0, level INTEGER DEFAULT 1,
            messages_count INTEGER DEFAULT 0, rep_points INTEGER DEFAULT 0,
            PRIMARY KEY (guild_id, user_id)
        );
        INSERT INTO user_xp VALUES (1, 42, 500, 3, 20, 2);

        CREATE TABLE ambient_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL, channel_id INTEGER NOT NULL,
            user_id INTEGER DEFAULT 0, angel_text TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO ambient_log (guild_id, channel_id, user_id, angel_text)
        VALUES (1, 2, 42, 'legacy ambient');

        CREATE TABLE dm_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sender_id INTEGER NOT NULL, sender_name TEXT NOT NULL,
            content TEXT NOT NULL, attachments TEXT, angel_reply TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO dm_logs (sender_id, sender_name, content)
        VALUES (42, 'Alice', 'legacy dm');

        PRAGMA user_version = 6;
        """
    )
    conn.commit()
    conn.close()


def test_fresh_database_creates_only_lean_v2_core_tables(tmp_path):
    path = tmp_path / "fresh.db"
    db = BotDatabase(path)

    async def run():
        await db.initialize()
        try:
            all_tables = await _table_names(db)
            non_shadow = {t for t in all_tables if not SHADOW.search(t)}
            async with db._connect() as conn:
                async with conn.execute("PRAGMA auto_vacuum") as cur:
                    av = (await cur.fetchone())[0]
                async with conn.execute("PRAGMA user_version") as cur:
                    version = (await cur.fetchone())[0]
            return all_tables, non_shadow, int(av), int(version)
        finally:
            await db.close()

    all_tables, non_shadow, av, version = asyncio.run(run())
    assert non_shadow == CORE_TABLES | FTS_TABLES
    assert not (non_shadow & DEAD_TABLES), "fresh DB still creates dead feature tables"
    assert not (non_shadow & LEGACY_MEMORY), "fresh DB still creates legacy memory tables"
    assert len(all_tables) == 27, f"expected 12 core + 3 FTS + 12 shadows, got {len(all_tables)}"
    assert av == 2
    assert version >= 8


def test_v1_1_3_database_migrates_without_data_loss_and_keeps_legacy_tables(tmp_path):
    path = tmp_path / "legacy.db"
    _legacy_fixture(path)
    db = BotDatabase(path)

    async def run():
        await db.initialize()
        try:
            prefs = await db.get_user_prefs(42)
            summary, messages = await db.get_context_data(100, 42)
            facts = await db.get_profile_facts(7)
            dossier = await db.get_user_dossier(7)
            active = await db.get_active_users(1)
            admin = await db.read_admin_memory(1, "tickets")
            warnings = await db.get_warnings(1, 42)
            settings = await db.get_guild_settings(1)
            playlists = await db.get_saved_playlists(1)
            rules = await db.search_rules(1, "spam")
            archive = await db.search_archive(["token"], allowed_channels={2})
            async with db._connect() as conn:
                async with conn.execute("SELECT value FROM state WHERE key='db_v2_migrated'") as cur:
                    marker = (await cur.fetchone())[0]
                async with conn.execute(
                    "SELECT COUNT(*) FROM user_memory_fts f JOIN user_memory m ON m.id = f.rowid "
                    "WHERE user_memory_fts MATCH 'muscat' AND m.kind='profile' AND m.user_id=7"
                ) as cur:
                    profile_hits = (await cur.fetchone())[0]
                async with conn.execute(
                    "SELECT COUNT(*) FROM user_memory WHERE kind='preference' AND user_id=42"
                ) as cur:
                    pref_rows = (await cur.fetchone())[0]
                async with conn.execute("SELECT name FROM sqlite_master WHERE type='table'") as cur:
                    tables = {r[0] for r in await cur.fetchall()}
                legacy_counts = {}
                for table in (
                    "messages", "user_summaries", "user_preferences", "user_profile",
                    "user_dossier", "user_index", "admin_memory", "warnings",
                    "guild_settings", "saved_playlists", "rules", "server_messages",
                    "harem_members", "user_xp", "ambient_log", "dm_logs",
                ):
                    async with conn.execute(f"SELECT COUNT(*) FROM {table}") as cur:
                        legacy_counts[table] = int((await cur.fetchone())[0])
            return (
                prefs, summary, messages, facts, dossier, active, admin, warnings, settings,
                playlists, rules, archive, marker, profile_hits, pref_rows, tables, legacy_counts,
            )
        finally:
            await db.close()

    (
        prefs, summary, messages, facts, dossier, active, admin, warnings, settings,
        playlists, rules, archive, marker, profile_hits, pref_rows, tables, legacy_counts,
    ) = asyncio.run(run())

    assert prefs["pinned_facts"] == "• likes tea"
    assert prefs["style_mode"] == "sarcastic"
    assert prefs["opt_out"] == 0
    assert summary == "legacy summary"
    assert "legacy chat row" in " ".join(m["content"] for m in messages)
    assert [(f["fact_key"], f["fact_value"]) for f in facts] == [("city", "muscat")]
    assert dossier["summary"] == "lives in muscat"
    assert "city" in (dossier["facts_json"] or "")
    assert active == [{
        "user_id": 42, "display_name": "Alice",
        "last_seen": active[0]["last_seen"], "msg_count": 7,
    }]
    assert admin and admin[0]["content"] == "staff note about tickets"
    assert len(warnings) == 1 and warnings[0]["reason"] == "legacy warning"
    assert settings["modlog_channel_id"] == 55
    assert settings["dialect"] == "gulf"
    assert settings["daily_ai_limit"] == 40
    assert {p["name"] for p in playlists} == {"chill", "lofi"}
    assert rules and rules[0]["content"] == "spam is forbidden"
    assert archive and "legacy archive token" in archive[0]["content"]
    assert marker == "1"
    assert profile_hits == 1
    assert pref_rows == 3

    assert legacy_counts["user_summaries"] == 1
    assert legacy_counts["user_preferences"] == 1
    assert legacy_counts["user_profile"] == 1
    assert legacy_counts["user_dossier"] == 1
    assert legacy_counts["user_index"] == 1
    assert legacy_counts["admin_memory"] == 1
    assert legacy_counts["harem_members"] == 1
    assert legacy_counts["user_xp"] == 1
    assert legacy_counts["ambient_log"] == 1
    assert legacy_counts["dm_logs"] == 1
    for legacy in LEGACY_MEMORY | {"harem_members", "user_xp", "ambient_log", "dm_logs"}:
        assert legacy in tables, f"legacy table {legacy} was dropped or renamed"
    assert "saved_playlists_legacy" in tables, "old playlist table must stay as rollback copy"
    async def playlist_add():
        db2 = BotDatabase(path)
        try:
            return await db2.save_playlist_track(1, "Chill", "song3", 9)
        finally:
            await db2.close()
    assert asyncio.run(playlist_add()) is True


def test_migration_is_idempotent_across_repeated_initialize_and_marker_reset(tmp_path):
    path = tmp_path / "idem.db"
    _legacy_fixture(path)

    async def run():
        db = BotDatabase(path)
        await db.initialize()
        try:
            first = await _snapshot(db)
            # Re-running while the marker exists is a no-op.
            await db.close()
            db = BotDatabase(path)
            await db.initialize()
            second = await _snapshot(db)
            # Even if the marker is lost, INSERT OR IGNORE/upsert keys prevent duplicates.
            async with db._connect() as conn:
                await conn.execute("DELETE FROM state WHERE key='db_v2_migrated'")
                await conn.commit()
            await db.close()
            db = BotDatabase(path)
            await db.initialize()
            third = await _snapshot(db)
            return first, second, third
        finally:
            await db.close()

    first, second, third = asyncio.run(run())
    assert first == second, "second initialize changed row counts"
    assert first == third, "re-running migration without marker duplicated rows"


def test_v2_privacy_scoping_fts_and_retention(tmp_path):
    path = tmp_path / "invariants.db"
    db = BotDatabase(path)

    async def run():
        await db.initialize()
        try:
            # Channel-scoped rolling memory and summaries.
            await db.add_exchange(100, 42, "room a secret", "a reply")
            await db.add_exchange(200, 42, "room b secret", "b reply")
            await db.apply_summary_and_prune(100, 42, "summary a", 0)
            await db.apply_summary_and_prune(200, 42, "summary b", 0)
            sa, ma = await db.get_context_data(100, 42)
            sb, mb = await db.get_context_data(200, 42)
            assert sa == "summary a" and sb == "summary b"
            assert "room a secret" in " ".join(m["content"] for m in ma)
            assert "room a secret" not in " ".join(m["content"] for m in mb)
            await db.clear_user_memory(100, 42)
            sa_after, ma_after = await db.get_context_data(100, 42)
            sb_after, mb_after = await db.get_context_data(200, 42)
            assert sa_after is None and not ma_after
            assert sb_after == "summary b" and mb_after

            # Server-scoped admin and knowledge memory.
            await db.add_admin_memory(1, 2, "tickets", "note for guild one", 9)
            assert await db.read_admin_memory(1, "guild one")
            assert await db.read_admin_memory(2, "guild one") == []
            await db.add_knowledge(1, "rules", "be nice", 9)
            assert await db.get_guild_knowledge(1)
            assert await db.get_guild_knowledge(2) == []

            # FTS stays in sync for rules and profile facts.
            await db.replace_rules(1, [("rule", "spam is forbidden")])
            async with db._connect() as conn:
                async with conn.execute(
                    "SELECT COUNT(*) FROM rules_fts WHERE rules_fts MATCH 'spam'"
                ) as cur:
                    assert (await cur.fetchone())[0] == 1
            await db.clear_rules(1)
            async with db._connect() as conn:
                async with conn.execute(
                    "SELECT COUNT(*) FROM rules_fts WHERE rules_fts MATCH 'spam'"
                ) as cur:
                    assert (await cur.fetchone())[0] == 0

            await db.upsert_profile_fact(7, "city", "muscat", 0.9)
            async with db._connect() as conn:
                async with conn.execute(
                    "SELECT COUNT(*) FROM user_memory_fts f JOIN user_memory m ON m.id = f.rowid "
                    "WHERE user_memory_fts MATCH 'muscat' AND m.kind='profile'"
                ) as cur:
                    assert (await cur.fetchone())[0] == 1
            await db.forget_user_keyword(7, "muscat")
            assert await db.get_profile_facts(7) == []
            async with db._connect() as conn:
                async with conn.execute(
                    "SELECT COUNT(*) FROM user_memory_fts WHERE user_memory_fts MATCH 'muscat'"
                ) as cur:
                    assert (await cur.fetchone())[0] == 0

            # /data delete erases every personal kind and blocks re-learning.
            await db.pin_user_fact(42, "likes coffee")
            await db.upsert_profile_fact(42, "city", "muscat")
            await db.touch_user_index(1, 42, "Alice")
            await db.log_server_message(1, 2, 42, "Alice", "archived member line")
            await db.add_warning(1, 42, 9, "server-owned warning")
            before = await db.count_user_data(42)
            assert before["user_memory"] >= 3
            deleted = await db.delete_all_user_data(42)
            assert deleted["user_memory"] >= 3
            after = await db.count_user_data(42)
            assert after == {"server_messages": 0, "messages": 0, "user_memory": 0}
            assert (await db.get_user_prefs(42))["opt_out"] == 1
            assert 42 in await db.get_opted_out_ids()
            assert (await db.get_warnings(1, 42)), "server-owned warning must survive erasure"
            await db.upsert_profile_fact(42, "city", "muscat")
            await db.add_exchange(100, 42, "after delete", "reply")
            await db.touch_user_index(1, 42, "Alice")
            await db.log_server_message(1, 2, 42, "Alice", "after delete archive")
            await db.apply_summary_and_prune(100, 42, "after delete summary", 0)
            assert await db.count_user_data(42) == {
                "server_messages": 0, "messages": 0, "user_memory": 0,
            }

            # Retention: 365-day archive window and per-conversation 60/override cap.
            old = (datetime.now(timezone.utc) - timedelta(days=366)).isoformat(timespec="seconds")
            fresh = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(timespec="seconds")
            async with db._connect() as conn:
                await conn.execute(
                    "INSERT OR REPLACE INTO server_messages "
                    "(guild_id, channel_id, user_id, display_name, content, created_at, message_id) "
                    "VALUES (1, 2, 8, 'x', 'old row', ?, 'ret-old'), (1, 2, 8, 'x', 'fresh row', ?, 'ret-new')",
                    (old, fresh),
                )
                await conn.execute("DELETE FROM state WHERE key='retention_day'")
                await conn.commit()
            db.MESSAGES_RETAINED_PER_USER = 2
            await db.add_exchange(300, 8, "m1", "r1")
            await db.add_exchange(300, 8, "m2", "r2")
            await db.add_exchange(300, 8, "m3", "r3")
            await db.add_exchange(301, 8, "n1", "s1")
            async with db._connect() as conn:
                await conn.execute("DELETE FROM state WHERE key='retention_day'")
                await db._apply_retention(conn)
                await conn.commit()
                async with conn.execute(
                    "SELECT content FROM server_messages WHERE user_id=8 ORDER BY message_id"
                ) as cur:
                    rows = [r[0] for r in await cur.fetchall()]
                async with conn.execute("PRAGMA auto_vacuum") as cur:
                    av = (await cur.fetchone())[0]
            assert rows == ["fresh row"]
            _, third = await db.get_context_data(300, 8)
            _, fourth = await db.get_context_data(301, 8)
            assert [m["content"] for m in third] == ["m3", "r3"]
            assert [m["content"] for m in fourth] == ["n1", "s1"]
            assert av == 2
        finally:
            await db.close()

    asyncio.run(run())


def test_explicit_legacy_cleanup_helper_removes_only_requested_tables(tmp_path):
    path = tmp_path / "cleanup.db"
    _legacy_fixture(path)
    db = BotDatabase(path)

    async def migrate():
        await db.initialize()
        await db.close()

    asyncio.run(migrate())

    async def run():
        dropped = await cleanup_legacy_tables(str(path))
        assert {"harem_members", "user_xp", "user_dossier", "user_summaries"} <= set(dropped)
        check = BotDatabase(path)
        await check.initialize()
        try:
            tables = await _table_names(check)
            assert not (tables & DEAD_TABLES)
            assert not (tables & LEGACY_MEMORY)
            assert await check.get_context_data(100, 42)
            assert await check.get_profile_facts(7)
            assert await check.get_warnings(1, 42)
        finally:
            await check.close()

    asyncio.run(run())
