"""Understand: work out which items a sentence is asking for.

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


def find_items(sentence: str) -> list[str]:
    """Return the items a sentence mentions, in order. The list is empty if it mentions none."""
    text = sentence.lower()
    for phrase in LOOKALIKES:
        text = re.sub(_pattern(phrase), " ", text)
    first_mention = {}
    for item, aliases in ALIASES.items():
        positions = [m.start() for a in aliases if (m := re.search(_pattern(a), text))]
        if positions:
            first_mention[item] = min(positions)
    return sorted(first_mention, key=first_mention.get)
