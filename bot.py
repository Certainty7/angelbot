"""Angel Discord bot entry point: wires the client, cogs/events, and CLI flags."""
# Bootstrap first: angel.config resolves ffmpeg and loads .env at import time.
import asyncio
import os
import sys

import angel.config  # noqa: F401
from angel import config as _angel_config
from angel.brain import AngelBrainService
from angel.client import AngelDiscordBot
from angel.config import DB_PATH, DISCORD_TOKEN, GEMINI_API_KEY, TEXT_VISION_MODELS
from angel.db import BotDatabase, cleanup_legacy_tables
from angel.events import install_events
from angel.media import perform_storage_cleanup
from angel.net import close_shared_http_session
from angel.quota import QuotaGuard

quota_guard = QuotaGuard()
db_manager = BotDatabase(DB_PATH)
angel_brain = AngelBrainService(
    api_key=GEMINI_API_KEY, models_list=TEXT_VISION_MODELS, quota_guard=quota_guard
)
bot = AngelDiscordBot(db=db_manager, ai=angel_brain, quota=quota_guard)
# One explicit registry replaces per-module placeholders and dynamic globals().
_angel_config.install(bot)
# Cogs register commands at import time, so the tree is complete before on_ready syncs it.
from cogs import (  # noqa: E402
    admin, ai_chat, community, context_menus, control, flagship, media_tools,
    memory_rules, setup_and_catchup,
)
admin.install(bot)
media_tools.install(bot)
memory_rules.install(bot)
ai_chat.install(bot)
control.install(bot)
community.install(bot)
flagship.install(bot)
context_menus.install(bot)
setup_and_catchup.install(bot)
install_events(bot)


def _force_utf8_console() -> None:
  """CLI output must never crash on a legacy Windows code page."""
  for stream in (sys.stdout, sys.stderr):
    try:
      stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
      pass


def _run_sqlite_cli_utility(mode: str) -> int:
  import sqlite3
  _force_utf8_console()
  print(f"=== AngelBot SQLite Database Utility ({mode}) ===")
  if not os.path.exists(DB_PATH):
    if mode == "checkpoint":
      print(f"ℹ️ No database yet at '{DB_PATH}' — the first start creates it. Nothing to checkpoint.")
      return 0
    print(f"⚠️ Database file '{DB_PATH}' not found in {os.getcwd()}.")
    return 1
  conn = sqlite3.connect(DB_PATH, timeout=15.0)
  try:
    if mode == "checkpoint":
      res = conn.execute("PRAGMA wal_checkpoint(TRUNCATE);").fetchone()
      conn.commit()
      print(f"✅ WAL Checkpoint (TRUNCATE) result: {res} (0 = full success)")
    integrity = conn.execute("PRAGMA integrity_check;").fetchone()
    print(f"✅ PRAGMA integrity_check: {integrity[0] if integrity else 'unknown'}")
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    tables = [r[0] for r in rows]
    print(f"✅ Tables found ({len(tables)}): {', '.join(tables)}")
    for tbl in ("messages", "user_memory", "guild_settings", "state"):
      if tbl in tables:
        cnt = conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
        print(f"   • {tbl}: {cnt} rows")
    return 0 if (integrity and integrity[0] == "ok") else 2
  finally:
    conn.close()


if __name__ == "__main__":
  if "--checkpoint-db" in sys.argv:
    sys.exit(_run_sqlite_cli_utility("checkpoint"))
  if "--verify-db" in sys.argv:
    sys.exit(_run_sqlite_cli_utility("verify"))
  if "--cleanup-legacy-tables" in sys.argv:
    _force_utf8_console()
    dropped = asyncio.run(cleanup_legacy_tables(DB_PATH))
    if dropped:
      print(f"✅ Dropped legacy tables ({len(dropped)}): {', '.join(dropped)}")
    else:
      print("ℹ️ No legacy tables to drop.")
    sys.exit(0)
  if "--cleanup" in sys.argv:
    async def _cli_cleanup():
      try:
        return await perform_storage_cleanup(deep=True)
      finally:
        await bot.db.close()
        await close_shared_http_session()
    _force_utf8_console()
    res = asyncio.run(_cli_cleanup())
    print(f"=== AngelBot Storage Cleanup Complete ===\n{res}", flush=True)
    sys.exit(0)
  import signal

  def _graceful_sigterm_handler(signum, frame):
    try:
      asyncio.get_running_loop().call_soon_threadsafe(lambda: asyncio.create_task(bot.close()))
    except RuntimeError:
      sys.exit(0)
  for _sig in (getattr(signal, "SIGTERM", None), getattr(signal, "SIGINT", None)):
    if _sig is not None:
      try:
        signal.signal(_sig, _graceful_sigterm_handler)
      except Exception:
        pass
  if not DISCORD_TOKEN or not GEMINI_API_KEY:
    raise ValueError("Missing DISCORD_TOKEN or GEMINI_API_KEY in .env")
  bot.run(DISCORD_TOKEN, reconnect=True, log_handler=None)
