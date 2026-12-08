"""Conservative matching rules for data originating from the Stud Book scrape only."""

from __future__ import annotations

import re
import unicodedata

_PUNCTUATION_RE = re.compile(r"[^\w\s]", flags=re.UNICODE)


def normalize_owner_name(raw_name: str) -> str:
    """Create a safe comparison key without changing the source name.

    Only casing, punctuation, and whitespace are normalized. This function does
    not use fuzzy matching, so similar-but-different owners stay separate.
    """
    normalized = unicodedata.normalize("NFKC", raw_name).casefold()
    normalized = _PUNCTUATION_RE.sub(" ", normalized)
    return " ".join(normalized.split())
