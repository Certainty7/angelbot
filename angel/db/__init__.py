"""Modular SQLite database layer (aiosqlite, WAL mode)."""

from .archive import ArchiveMixin
from .community import CommunityMixin
from .helpers import _fts_query, _fuzzy_best, _like_escape, _norm_ar
from .memory import MemoryMixin
from .schema import SchemaMixin


class BotDatabase(SchemaMixin, ArchiveMixin, MemoryMixin, CommunityMixin):
  """
  Persistent single-connection SQLite manager optimized for a small single-core host.
  Avoids spawning a new OS thread per query and keeps WAL + synchronous=NORMAL + temp_store=MEMORY active permanently.
  """


__all__ = [
    "BotDatabase",
    "_fts_query",
    "_like_escape",
    "_norm_ar",
    "_fuzzy_best",
]
