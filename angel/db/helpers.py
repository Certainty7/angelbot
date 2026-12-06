"""Query normalization and fuzzy-matching helpers for SQLite."""


def _fts_query(text: str) -> str:
  """Safe FTS5 MATCH expression (prefix tokens, OR-joined); empty when nothing usable."""
  import re

  from ..persona import normalize_arabic_text

  # Fold diacritics and tatweel before tokenising: "مُحَمَّد" otherwise splits into single
  # letters and is dropped by the {2,} filter, so the search silently returns nothing.
  normalized = normalize_arabic_text(text or "").lower()
  tokens = re.findall(r"[\w\u0621-\u064A\u0660-\u0669]{2,}", normalized)
  stop = {"the", "and", "you", "are", "what", "وش", "في", "من", "على", "عن", "هو", "هي"}
  tokens = [t for t in tokens if t not in stop][:6]
  return " OR ".join(f'"{t}"*' for t in tokens)


def _like_escape(value: str) -> str:
  """Escape LIKE wildcards so a fact/keyword containing % or _ stays literal."""
  return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _norm_ar(text: str) -> str:
  import re
  import unicodedata

  t = unicodedata.normalize("NFKC", (text or "").lower())
  t = re.sub(r"[\u064B-\u065F\u0670\u0640]", "", t)
  t = t.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ى", "ي").replace("ة", "ه")
  t = re.sub(r"\bال", "", t)
  return re.sub(r"\s+", " ", t).strip()


def _fuzzy_best(query: str, rows, text_key: str, limit: int = 3, threshold: float = 0.52):
  """Arabic morphology rarely matches FTS verbatim; score words with difflib."""
  from difflib import SequenceMatcher

  q_tokens = [w for w in _norm_ar(query).split() if len(w) >= 3]
  if not q_tokens or not rows:
    return []
  scored = []
  for row in rows:
    words = _norm_ar(str(row.get(text_key, ""))).split()
    best = 0.0
    for qt in q_tokens:
      for w in words:
        r = SequenceMatcher(None, qt, w).ratio()
        if r > best:
          best = r
    if best >= threshold:
      scored.append((best, row))
  scored.sort(key=lambda x: x[0], reverse=True)
  return [row for _, row in scored[:limit]]
