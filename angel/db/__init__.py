"""SQLite database facade for Angel."""

from .archive import ArchiveMixin
from .guild import GuildMixin
from .helpers import _fts_query, _fuzzy_best, _like_escape, _norm_ar
from .memory import MemoryMixin
from .playlists import PlaylistsMixin
from .schema import SchemaMixin, cleanup_legacy_tables


class BotDatabase(SchemaMixin, ArchiveMixin, MemoryMixin, GuildMixin, PlaylistsMixin):
  """Shared SQLite connection and domain mixins."""


__all__ = [
    "BotDatabase",
    "_fts_query",
    "_like_escape",
    "_norm_ar",
    "_fuzzy_best",
    "cleanup_legacy_tables",
]
