"""Database correctness: LIKE escaping, one-time migrations, FTS hygiene, Arabic search."""
import asyncio
import os
import sqlite3
import tempfile
import unittest

from angel.db import BotDatabase


def _fresh_db():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    return path


class ForgetKeywordTest(unittest.TestCase):
    """% and _ are literals in a keyword, not wildcards."""

    def test_percent_does_not_erase_everything(self):
        async def _run():
            path = _fresh_db()
            db = BotDatabase(path)
            try:
                await db.initialize()
                await db.add_exchange(1, 42, "alpha secret", "reply one")
                await db.add_exchange(1, 42, "beta normal", "reply two")
                await db.add_exchange(1, 99, "other member", "reply three")
                await db.forget_user_keyword(42, "%")
                _, mine = await db.get_context_data(1, 42)
                _, theirs = await db.get_context_data(1, 99)
                return len(mine), len(theirs)
            finally:
                await db.close()
                os.unlink(path)

        mine, theirs = asyncio.run(_run())
        self.assertEqual(mine, 4, "a literal % must not match every row")
        self.assertEqual(theirs, 2)

    def test_a_real_keyword_still_removes_its_rows(self):
        async def _run():
            path = _fresh_db()
            db = BotDatabase(path)
            try:
                await db.initialize()
                await db.add_exchange(1, 42, "alpha secret", "reply one")
                await db.add_exchange(1, 42, "beta normal", "reply two")
                await db.forget_user_keyword(42, "alpha")
                _, mine = await db.get_context_data(1, 42)
                return mine
            finally:
                await db.close()
                os.unlink(path)

        rows = asyncio.run(_run())
        self.assertFalse(any("alpha" in row["content"] for row in rows))


class MigrationTest(unittest.TestCase):
    """initialize() must be idempotent and non-destructive."""

    def test_a_short_summary_survives_a_second_initialize(self):
        """A short summary written after v2 migration must survive a restart."""

        async def _run():
            path = _fresh_db()
            db = BotDatabase(path)
            try:
                await db.initialize()
                await db.apply_summary_and_prune(1, 42, "يحب القهوة", 0)
                await db.close()
                db = BotDatabase(path)
                await db.initialize()
                summary, _ = await db.get_context_data(1, 42)
                return summary
            finally:
                await db.close()
                os.unlink(path)

        self.assertEqual(asyncio.run(_run()), "يحب القهوة")

    def test_migrations_are_recorded(self):
        async def _run():
            path = _fresh_db()
            db = BotDatabase(path)
            try:
                await db.initialize()
                async with db._connect() as conn:
                    cur = await conn.execute("PRAGMA user_version")
                    return (await cur.fetchone())[0]
            finally:
                await db.close()
                os.unlink(path)

        self.assertGreaterEqual(asyncio.run(_run()), 3)

    def test_an_interrupted_index_rebuild_resumes(self):
        """A crash between dropping and rebuilding the FTS index must not leave it empty."""

        async def _run():
            path = _fresh_db()
            db = BotDatabase(path)
            try:
                await db.initialize()
                await db.log_server_message(1, 2, 42, "member", "كلمة فريدة للاختبار")
                async with db._connect() as conn:
                    # Simulate the crash: version already 3, marker still set, index empty.
                    await conn.execute("DROP TABLE server_messages_fts")
                    await conn.execute(
                        "INSERT OR REPLACE INTO state (key, value) VALUES ('fts_rebuild_pending', '1')"
                    )
                    await conn.commit()
                await db.close()
                db = BotDatabase(path)
                await db.initialize()
                return await db.search_archive(["فريدة"], limit=5, allowed_channels={2})
            finally:
                await db.close()
                os.unlink(path)

        self.assertTrue(asyncio.run(_run()), "the pending rebuild was not resumed")

    def test_legacy_dossier_rows_migrate_once(self):
        async def _run():
            path = _fresh_db()
            legacy = sqlite3.connect(path)
            legacy.executescript(
                "CREATE TABLE user_dossier (user_id INTEGER PRIMARY KEY, summary TEXT);"
                "INSERT INTO user_dossier (user_id, summary) VALUES (7, 'legacy');"
                "PRAGMA user_version = 1;"
            )
            legacy.commit()
            legacy.close()
            db = BotDatabase(path)
            try:
                await db.initialize()
                await db.close()
                db = BotDatabase(path)
                await db.initialize()
                dossier = await db.get_user_dossier(7)
                async with db._connect() as conn:
                    async with conn.execute(
                        "SELECT COUNT(*) FROM user_memory WHERE kind = 'dossier' AND user_id = 7"
                    ) as cur:
                        count = (await cur.fetchone())[0]
                return dossier, count
            finally:
                await db.close()
                os.unlink(path)

        dossier, count = asyncio.run(_run())
        self.assertEqual(dossier["summary"], "legacy")
        self.assertEqual(count, 1)

    def test_legacy_user_profile_rows_migrate_once(self):
        async def _run():
            path = _fresh_db()
            legacy = sqlite3.connect(path)
            legacy.executescript(
                "CREATE TABLE user_profile (user_id INTEGER NOT NULL, fact_key TEXT NOT NULL,"
                " fact_value TEXT NOT NULL, confidence REAL DEFAULT 0.7, source TEXT DEFAULT 'chat',"
                " updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY (user_id, fact_key));"
                "INSERT INTO user_profile (user_id, fact_key, fact_value) VALUES (7, 'city', 'muscat');"
                "PRAGMA user_version = 4;"
            )
            legacy.commit()
            legacy.close()
            db = BotDatabase(path)
            try:
                await db.initialize()
                await db.close()
                db = BotDatabase(path)
                await db.initialize()
                return await db.get_profile_facts(7)
            finally:
                await db.close()
                os.unlink(path)

        facts = asyncio.run(_run())
        self.assertEqual([(f["fact_key"], f["fact_value"]) for f in facts], [("city", "muscat")])


class RulesIndexTest(unittest.TestCase):
    """a deletion must not leave a ghost row in the FTS index."""

    def test_delete_trigger_removes_the_index_row(self):
        async def _run():
            path = _fresh_db()
            db = BotDatabase(path)
            try:
                await db.initialize()
                await db.replace_rules(1, [("قاعدة 1", "spam is forbidden")])
                before = await db.search_rules(1, "spam", 3)
                await db.clear_rules(1)
                after = await db.search_rules(1, "spam", 3)
                return before, after
            finally:
                await db.close()
                os.unlink(path)

        before, after = asyncio.run(_run())
        self.assertTrue(before)
        self.assertEqual(after, [], "a deleted rule must not still match")

    def test_replace_is_atomic(self):
        async def _run():
            path = _fresh_db()
            db = BotDatabase(path)
            try:
                await db.initialize()
                await db.replace_rules(1, [("قاعدة 1", "keep this rule")])
                with self.assertRaises(Exception):
                    await db.replace_rules(1, [("قاعدة 1", "new rule"), ("bad", None)])
                return await db.search_rules(1, "keep", 3)
            finally:
                await db.close()
                os.unlink(path)

        self.assertTrue(asyncio.run(_run()), "a failed replace must leave the old rules intact")


class ArabicSearchTest(unittest.TestCase):
    """folded diacritics and a mandatory channel allow-list."""

    def test_diacritics_match_the_plain_word(self):
        async def _run():
            path = _fresh_db()
            db = BotDatabase(path)
            try:
                await db.initialize()
                await db.log_server_message(7, 8, 42, "member", "محمد كان هنا")
                return await db.search_archive(["مُحَمَّد"], limit=5, allowed_channels={8})
            finally:
                await db.close()
                os.unlink(path)

        self.assertTrue(asyncio.run(_run()), "a vocalised query must match the plain word")

    def test_search_without_a_channel_set_is_refused(self):
        async def _run():
            path = _fresh_db()
            db = BotDatabase(path)
            try:
                await db.initialize()
                await db.log_server_message(7, 8, 42, "member", "private ticket text")
                return await db.search_archive(["private"], limit=5)
            finally:
                await db.close()
                os.unlink(path)

        self.assertEqual(asyncio.run(_run()), [])

    def test_fts_operators_do_not_raise(self):
        async def _run():
            path = _fresh_db()
            db = BotDatabase(path)
            try:
                await db.initialize()
                await db.log_server_message(7, 8, 42, "member", "hello world")
                return await db.search_archive(
                    ["NOT", '"unclosed', "content:"], limit=5, allowed_channels={8}
                )
            finally:
                await db.close()
                os.unlink(path)

        self.assertIsInstance(asyncio.run(_run()), list)


if __name__ == "__main__":
    unittest.main()
