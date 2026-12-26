"""Understand: work out which item a sentence is asking for.

This first version uses rules, not an AI model. The words it knows, in English
and Chinese, are in data/vocabulary.json.
"""

import json
import re
from pathlib import Path

_vocabulary = json.loads(
    (Path(__file__).parent.parent / "data/vocabulary.json").read_text(encoding="utf-8")
)
ALIASES: dict[str, list[str]] = _vocabulary["aliases"]
# Phrases that contain an item's name but mean something else
LOOKALIKES: list[str] = _vocabulary["lookalikes"]


def _pattern(word: str) -> str:
    # English words must match whole, so "monkey" is not "key". Chinese has no spaces to go by.
    return rf"\b{re.escape(word)}\b" if word.isascii() else re.escape(word)


def find_item(sentence: str) -> str | None:
    """Return the item's standard name, or None if it is unknown or unclear."""
    text = sentence.lower()
    for phrase in LOOKALIKES:
        text = re.sub(_pattern(phrase), " ", text)
    items = {
        item for item, aliases in ALIASES.items() if any(re.search(_pattern(a), text) for a in aliases)
    }
    # Don't guess when asked about two things at once
    return items.pop() if len(items) == 1 else None
