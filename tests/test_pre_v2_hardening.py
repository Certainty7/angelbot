"""Pre-v2.0.0 hardening regressions (DB, quota, maintenance, audio, client, docs)."""

import asyncio
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

REPO = Path(__file__).resolve().parent.parent


def _temp_db() -> str:
  fd, path = tempfile.mkstemp(suffix=".db")
  os.close(fd)
  return path


def _remove_db(path: str) -> None:
  for suffix in ("", "-wal", "-shm"):
    try:
      os.unlink(path + suffix)
    except FileNotFoundError:
      pass


def _legacy_fixture(path: str, *, opted_out_state: tuple = ()) -> None:
  conn = sqlite3.connect(path)
  conn.executescript(
      """
      CREATE TABLE messages (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          channel_id INTEGER NOT NULL DEFAULT 0,
          user_id INTEGER NOT NULL,
          role TEXT NOT NULL,
          content TEXT NOT NULL,
          created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
      );
      INSERT INTO messages (channel_id, user_id, role, content) VALUES (100, 42, 'user', 'legacy chat');

      CREATE TABLE user_summaries (
          channel_id INTEGER NOT NULL DEFAULT 0,
          user_id INTEGER NOT NULL,
          summary TEXT NOT NULL,
          updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
          PRIMARY KEY (channel_id, user_id)
      );
      CREATE TABLE user_preferences (
          user_id INTEGER PRIMARY KEY,
          pinned_facts TEXT DEFAULT '',
          style_mode TEXT DEFAULT 'realistic',
          opt_out INTEGER DEFAULT 0,
          updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
      );
      CREATE TABLE user_profile (
          user_id INTEGER NOT NULL,
          fact_key TEXT NOT NULL,
          fact_value TEXT NOT NULL,
          confidence REAL DEFAULT 0.7,
          source TEXT DEFAULT 'chat',
          updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
          PRIMARY KEY (user_id, fact_key)
      );
      CREATE TABLE user_dossier (
          user_id INTEGER PRIMARY KEY, display_name TEXT, summary TEXT,
          facts_json TEXT, style TEXT, topics TEXT, notes TEXT,
          msg_count INTEGER, model TEXT, updated_at TEXT
      );
      CREATE TABLE user_index (
          guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
          display_name TEXT DEFAULT '', first_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
          last_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP, msg_count INTEGER DEFAULT 0,
          topics TEXT DEFAULT '', PRIMARY KEY (guild_id, user_id)
      );
      CREATE TABLE admin_memory (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          guild_id INTEGER NOT NULL, channel_id INTEGER NOT NULL,
          topic TEXT NOT NULL, content TEXT NOT NULL,
          author_id INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
      );
      CREATE TABLE harem_members (
          user_id INTEGER PRIMARY KEY, display_name TEXT NOT NULL,
          custom_title TEXT DEFAULT 'title', added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
      );
      CREATE TABLE user_xp (
          guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
          xp INTEGER DEFAULT 0, level INTEGER DEFAULT 1,
          messages_count INTEGER DEFAULT 0, rep_points INTEGER DEFAULT 0,
          PRIMARY KEY (guild_id, user_id)
      );
      CREATE TABLE afk_users (
          user_id INTEGER PRIMARY KEY, reason TEXT, since TIMESTAMP
      );
      CREATE TABLE afk_users_scoped (
          guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
          reason TEXT, PRIMARY KEY (guild_id, user_id)
      );
      CREATE TABLE ambient_log (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          guild_id INTEGER NOT NULL, channel_id INTEGER NOT NULL,
          user_id INTEGER DEFAULT 0, angel_text TEXT NOT NULL,
          created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
      );
      CREATE TABLE dm_logs (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          sender_id INTEGER NOT NULL, sender_name TEXT NOT NULL,
          content TEXT NOT NULL, attachments TEXT, angel_reply TEXT,
          created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
      );
      CREATE TABLE state (
          key TEXT PRIMARY KEY,
          value TEXT NOT NULL,
          updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
      );
      """
  )
  for uid, opt_out in ((42, 0), (7, 0)):
    conn.execute(
        "INSERT INTO user_summaries (channel_id, user_id, summary) VALUES (100, ?, ?)",
        (uid, f"summary {uid}"),
    )
    conn.execute(
        "INSERT INTO user_preferences (user_id, pinned_facts, style_mode, opt_out) "
        "VALUES (?, ?, 'realistic', ?)",
        (uid, f"pinned {uid}", opt_out),
    )
    conn.execute(
        "INSERT INTO user_profile (user_id, fact_key, fact_value) VALUES (?, 'city', ?)",
        (uid, f"city {uid}"),
    )
    conn.execute(
        "INSERT INTO user_dossier VALUES (?, ?, ?, '[]', 'realistic', '', 'note', 1, 'm', '2026-01-01')",
        (uid, f"user{uid}", f"dossier {uid}"),
    )
    conn.execute(
        "INSERT INTO user_index (guild_id, user_id, display_name, msg_count) VALUES (1, ?, ?, 2)",
        (uid, f"user{uid}"),
    )
    conn.execute("INSERT INTO harem_members (user_id, display_name) VALUES (?, ?)", (uid, f"user{uid}"))
    conn.execute("INSERT INTO user_xp (guild_id, user_id, xp) VALUES (1, ?, 10)", (uid,))
    conn.execute("INSERT INTO afk_users (user_id, reason) VALUES (?, 'away')", (uid,))
    conn.execute("INSERT INTO afk_users_scoped (guild_id, user_id, reason) VALUES (1, ?, 'away')", (uid,))
    conn.execute(
        "INSERT INTO ambient_log (guild_id, channel_id, user_id, angel_text) VALUES (1, 2, ?, 'hi')",
        (uid,),
    )
    conn.execute(
        "INSERT INTO dm_logs (sender_id, sender_name, content) VALUES (?, ?, 'dm')",
        (uid, f"user{uid}"),
    )
  for uid in opted_out_state:
    conn.execute(
        "INSERT INTO state (key, value) VALUES (?, '1')", (f"opt_out:{uid}",)
    )
  conn.commit()
  conn.close()


def _table_names(path: str) -> set:
  conn = sqlite3.connect(path)
  try:
    return {
        r[0]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        )
    }
  finally:
    conn.close()


def _count(path: str, table: str, column: str, uid: int) -> int:
  conn = sqlite3.connect(path)
  try:
    return int(
        conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {column} = ?", (uid,)).fetchone()[0]
    )
  finally:
    conn.close()


def test_f01_delete_all_user_data_erases_legacy_rows_without_dropping_tables(tmp_path):
  from angel.db import BotDatabase

  path = str(tmp_path / "legacy.db")
  _legacy_fixture(path)
  legacy_tables = (
      "user_summaries", "user_preferences", "user_profile", "user_dossier", "user_index",
      "harem_members", "user_xp", "afk_users", "afk_users_scoped", "ambient_log", "dm_logs",
  )

  async def run():
    db = BotDatabase(path)
    await db.initialize()
    try:
      before_tables = _table_names(path)
      deleted = await db.delete_all_user_data(42)
      after_tables = _table_names(path)
      return deleted, before_tables, after_tables
    finally:
      await db.close()

  deleted, before_tables, after_tables = asyncio.run(run())
  assert deleted["legacy"] == len(legacy_tables)
  assert set(legacy_tables) <= before_tables
  assert set(legacy_tables) <= after_tables, "/data delete must never drop legacy tables"
  for table in legacy_tables:
    column = "sender_id" if table == "dm_logs" else "user_id"
    assert _count(path, table, column, 42) == 0, f"{table} kept rows for deleted member"
    assert _count(path, table, column, 7) == 1, f"{table} deleted another member's row"


def test_f01_cleanup_legacy_tables_cli_flag_drops_only_when_invoked(tmp_path):
  path = tmp_path / "legacy.db"
  _legacy_fixture(str(path))
  assert "user_dossier" in _table_names(str(path))
  env = dict(os.environ)
  env.update({
      "ANGEL_DB_PATH": str(path),
      "ANGEL_OWNER_ID": "42",
      "ANGEL_AUTO_INSTALL": "0",
      "PYTHONPATH": str(REPO),
  })
  result = subprocess.run(
      [sys.executable, "bot.py", "--cleanup-legacy-tables"],
      cwd=REPO, env=env, capture_output=True, text=True,
      encoding="utf-8", errors="replace", timeout=120,
  )
  assert result.returncode == 0, result.stdout + result.stderr
  assert "Dropped legacy tables" in result.stdout
  tables = _table_names(str(path))
  assert "user_dossier" not in tables and "dm_logs" not in tables


def test_f02_opted_out_reads_return_empty_defaults(tmp_path):
  from angel.db import BotDatabase

  path = str(tmp_path / "optout.db")

  async def run():
    db = BotDatabase(path)
    await db.initialize()
    try:
      async with db._connect() as conn:
        await conn.execute(
            "INSERT INTO messages (channel_id, user_id, role, content) VALUES (1, 42, 'user', 'secret')"
        )
        await conn.execute(
            "INSERT INTO user_memory (kind, channel_id, user_id, key, value) VALUES "
            "('summary', 1, 42, '', 'summary'), "
            "('preference', 0, 42, 'pinned_facts', 'pinned'), "
            "('preference', 0, 42, 'style_mode', 'sarcastic'), "
            "('profile', 0, 42, 'city', 'muscat'), "
            "('dossier', 0, 42, '', 'dossier')"
        )
        await conn.execute(
            "INSERT INTO state (key, value) VALUES ('opt_out:42', '1')"
        )
        await conn.execute(
            "INSERT INTO user_memory (kind, channel_id, user_id, key, value) VALUES "
            "('summary', 1, 43, '', 'summary43'), "
            "('preference', 0, 43, 'opt_out', '1'), "
            "('profile', 0, 43, 'city', 'muscat')"
        )
        await conn.commit()
      return (
          await db.get_user_prefs(42),
          await db.get_context_data(1, 42),
          await db.get_profile_facts(42),
          await db.get_user_dossier(42),
          await db.get_user_prefs(43),
          await db.get_context_data(1, 43),
          await db.get_profile_facts(43),
      )
    finally:
      await db.close()

  prefs42, ctx42, facts42, dossier42, prefs43, ctx43, facts43 = asyncio.run(run())
  assert prefs42["opt_out"] == 1 and prefs42["pinned_facts"] == ""
  assert prefs42["style_mode"] == "realistic"
  assert ctx42 == (None, [])
  assert facts42 == []
  assert dossier42 is None
  assert prefs43["opt_out"] == 1 and prefs43["pinned_facts"] == ""
  assert ctx43 == (None, [])
  assert facts43 == []


def test_f02_migration_skips_opted_out_user_memory(tmp_path):
  from angel.db import BotDatabase

  path = str(tmp_path / "migrate-optout.db")
  _legacy_fixture(path, opted_out_state=(9,))
  conn = sqlite3.connect(path)
  conn.execute("UPDATE user_preferences SET opt_out = 1 WHERE user_id = 42")
  conn.commit()
  conn.close()

  async def run():
    db = BotDatabase(path)
    await db.initialize()
    try:
      async with db._connect() as conn:
        async with conn.execute(
            "SELECT user_id, kind, key, value FROM user_memory WHERE user_id IN (42, 9) "
            "ORDER BY user_id, kind, key"
        ) as cur:
          rows = [tuple(r) for r in await cur.fetchall()]
        async with conn.execute("SELECT key FROM state WHERE key LIKE 'opt_out:%'") as cur:
          markers = {r[0] for r in await cur.fetchall()}
        async with conn.execute(
            "SELECT COUNT(*) FROM user_memory WHERE user_id = 7 AND kind = 'profile'"
        ) as cur:
          kept_profile = int((await cur.fetchone())[0])
      return rows, markers, kept_profile
    finally:
      await db.close()

  rows, markers, kept_profile = asyncio.run(run())
  assert {r[0] for r in rows} <= {42, 9}
  for uid in (42, 9):
    user_rows = [r for r in rows if r[0] == uid]
    assert all(r[1] == "preference" and r[2] == "opt_out" and r[3] == "1" for r in user_rows), user_rows
  assert {"opt_out:42", "opt_out:9"} <= markers
  assert kept_profile == 1


def test_f04_retention_preserves_legacy_channel_zero_messages(tmp_path):
  from angel.db import BotDatabase

  path = str(tmp_path / "retention.db")

  async def run():
    db = BotDatabase(path)
    await db.initialize()
    try:
      db.MESSAGES_RETAINED_PER_USER = 2
      async with db._connect() as conn:
        for i in range(5):
          await conn.execute(
              "INSERT INTO messages (channel_id, user_id, role, content) VALUES (0, 42, 'user', ?)",
              (f"legacy{i}",),
          )
          await conn.execute(
              "INSERT INTO messages (channel_id, user_id, role, content) VALUES (100, 42, 'user', ?)",
              (f"room{i}",),
          )
        await conn.execute("DELETE FROM state WHERE key = 'retention_day'")
        await conn.commit()
        await db._apply_retention(conn)
        await conn.commit()
        async with conn.execute(
            "SELECT content FROM messages WHERE channel_id = 0 ORDER BY id"
        ) as cur:
          legacy_after = [r[0] for r in await cur.fetchall()]
        async with conn.execute(
            "SELECT content FROM messages WHERE channel_id = 100 ORDER BY id"
        ) as cur:
          room_after = [r[0] for r in await cur.fetchall()]
        for i in range(4):
          await conn.execute(
              "INSERT INTO messages (channel_id, user_id, role, content) VALUES (100, 42, 'user', ?)",
              (f"extra{i}",),
          )
        await conn.commit()
      await db.cleanup_and_vacuum(deep=False)
      async with db._connect() as conn:
        async with conn.execute(
            "SELECT content FROM messages WHERE channel_id = 0 ORDER BY id"
        ) as cur:
          legacy_after_cleanup = [r[0] for r in await cur.fetchall()]
        async with conn.execute(
            "SELECT content FROM messages WHERE channel_id = 100 ORDER BY id"
        ) as cur:
          room_after_cleanup = [r[0] for r in await cur.fetchall()]
      return legacy_after, room_after, legacy_after_cleanup, room_after_cleanup
    finally:
      await db.close()

  legacy_after, room_after, legacy_cleanup, room_cleanup = asyncio.run(run())
  assert legacy_after == ["legacy0", "legacy1", "legacy2", "legacy3", "legacy4"]
  assert room_after == ["room3", "room4"]
  assert legacy_cleanup == legacy_after
  assert room_cleanup == ["extra2", "extra3"]


def test_f06_sync_all_commands_cleanly_returns_bool():
  from angel import client as client_module
  from angel.client import AngelDiscordBot

  bot = SimpleNamespace(
      guilds=[],
      guard_modes_cache={},
      db=SimpleNamespace(get_guard_mode=AsyncMock()),
      tree=MagicMock(),
  )
  bot.tree.sync = AsyncMock()
  sync = AngelDiscordBot.sync_all_commands_cleanly
  with patch.object(client_module, "_safe_gc_collect"):
    assert asyncio.run(sync(bot)) is True
    bot.tree.sync = AsyncMock(side_effect=RuntimeError("boom"))
    assert asyncio.run(sync(bot)) is False


def test_f07_guild_denial_does_not_burn_member_quota():
  from angel.quota import QuotaGuard, admit_ai_request

  quota = QuotaGuard()
  db = SimpleNamespace(consume_guild_ai_quota=AsyncMock(return_value=(False, 40)))
  bot = SimpleNamespace(quota=quota, db=db)
  user = SimpleNamespace(id=7)
  guild = SimpleNamespace(id=1)
  with patch("angel.quota.is_mistress", return_value=False):
    allowed, reason, charged = asyncio.run(admit_ai_request(bot, user, guild=guild))
    assert allowed is False and "40" in reason and charged is False
    assert quota.user_daily_counts.get(7, 0) == 0
    assert 7 not in quota.user_last_call

    db.consume_guild_ai_quota = AsyncMock(return_value=(True, 1))
    allowed, reason, charged = asyncio.run(admit_ai_request(bot, user, guild=guild))
    assert allowed is True and charged is True
    assert quota.user_daily_counts[7] == 1
    assert 7 in quota.user_last_call


def test_f08_maintenance_keeps_recent_social_and_transcode_temp_dirs(tmp_path):
  from angel.media_pipeline import maintenance

  now = time.time()
  old = now - 7200
  fresh = now - 120
  paths = {}
  for dirname in ("angelbot_social_1", "angelbot_transcode_2", "angelbot_social"):
    d = tmp_path / dirname
    d.mkdir()
    for name, mtime in (("old.tmp", old), ("fresh.tmp", fresh)):
      f = d / name
      f.write_text("x", encoding="utf-8")
      os.utime(f, (mtime, mtime))
      paths[(dirname, name)] = f

  with patch.object(maintenance.tempfile, "gettempdir", return_value=str(tmp_path)), \
       patch.object(maintenance, "get_bot", return_value=None):
    asyncio.run(maintenance.perform_storage_cleanup(deep=False))

  for (dirname, name), f in paths.items():
    if name == "fresh.tmp":
      assert f.exists(), f"{dirname}/{name} was deleted before the 1-hour age threshold"
    else:
      assert not f.exists(), f"{dirname}/{name} was not cleaned up"


def test_f09_maintenance_does_not_pop_user_locks():
  from angel.cache import BoundedDict, WeakLockMap
  from angel.media_pipeline import maintenance

  bot = MagicMock()
  bot.db = None
  bot.social_url_cooldowns = BoundedDict(10)
  bot.spam_tracker = BoundedDict(10)
  bot.user_locks = WeakLockMap()
  held = bot.user_locks[5]
  popped = MagicMock()
  bot.user_locks.pop = popped

  with tempfile.TemporaryDirectory(prefix="angel_maint_locks_") as tmp, \
       patch.object(maintenance.tempfile, "gettempdir", return_value=tmp), \
       patch.object(maintenance, "get_bot", return_value=bot):
    asyncio.run(maintenance.perform_storage_cleanup(deep=False))

  assert bot.user_locks[5] is held
  popped.assert_not_called()


def test_f10_close_always_closes_connection_after_checkpoint_error(tmp_path):
  from angel.db import BotDatabase

  path = str(tmp_path / "close.db")

  class FailingCheckpointConn:
    def __init__(self, real):
      self._real = real
      self.closed = False

    async def execute(self, sql, *args):
      if "wal_checkpoint" in sql:
        raise RuntimeError("checkpoint failed")
      return await self._real.execute(sql, *args)

    async def close(self):
      self.closed = True
      await self._real.close()

  async def run():
    db = BotDatabase(path)
    await db.initialize()
    proxy = FailingCheckpointConn(db._conn)
    db._conn = proxy
    await db.close()
    return proxy.closed, db._conn

  closed, conn_after = asyncio.run(run())
  assert closed is True
  assert conn_after is None


def test_f12_audio_cookies_only_on_ytsearch_and_safe_youtube():
  import angel.audio_source as audio_source

  def args_for(target):
    with patch.object(audio_source, "_find_youtube_cookies_file", return_value="/tmp/cookies.txt"):
      return audio_source._build_args(target)

  for target in ("ytsearch:", "ytsearch1:song", "ytsearch5:song", "https://youtu.be/abc"):
    args = args_for(target)
    assert "--cookies" in args, target
    assert args[-2:] == ["--", target]
  for target in ("scsearch:", "scsearch1:song", "https://soundcloud.com/x/y"):
    args = args_for(target)
    assert "--cookies" not in args, target
    assert args[-2:] == ["--", target]


def test_docs_sync_d01_to_d07():
  arch = (REPO / "ARCHITECTURE.md").read_text(encoding="utf-8")
  assert "community" not in re.search(r"db/.*", arch).group(0)
  assert re.search(r"db/.*__init__.*helpers.*schema.*archive.*memory.*guild.*playlists", arch)
  assert "router/" not in arch
  assert "gif_pool" not in arch
  threat = (REPO / "docs" / "SECURITY_THREAT_MODEL.md").read_text(encoding="utf-8")
  assert "user_preferences.pinned_facts" not in threat
  assert "angel/guard.py" not in threat
  assert "yt-dlp" in threat and "pre-flight validation" in threat
  unit = (REPO / "deploy" / "angelbot.service").read_text(encoding="utf-8")
  assert "KillSignal=SIGINT" in unit
  assert "SIGINT/SIGTERM" in unit
