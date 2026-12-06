"""Backward-compatible facade re-exporting BotDatabase and query helpers from angel.db."""

from .db import BotDatabase, _fts_query, _fuzzy_best, _like_escape, _norm_ar

__all__ = [
    "BotDatabase",
    "_fts_query",
    "_like_escape",
    "_norm_ar",
    "_fuzzy_best",
]
