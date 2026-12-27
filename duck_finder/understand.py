"""Understand: work out what a sentence asks for, or what it teaches.

This first version uses rules, not an AI model. The words it knows, in English
and Chinese, are in data/vocabulary.json.
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path

_vocabulary = json.loads(
    (Path(__file__).parent.parent / "data/vocabulary.json").read_text(encoding="utf-8")
)
ALIASES: dict[str, list[str]] = _vocabulary["aliases"]
FURNITURE: dict[str, list[str]] = _vocabulary["furniture"]
# Phrases that contain an item's name but mean something else
LOOKALIKES: list[str] = _vocabulary["lookalikes"]


def _pattern(word: str) -> str:
    # English words must match whole, so "monkey" is not "key". Chinese has no spaces to go by.
    return rf"\b{re.escape(word)}\b" if re.search(r"[a-z]", word) else re.escape(word)


@dataclass(frozen=True)
class Lesson:
    """Something you told the duck, such as "my passport is by the sofa"."""

    item: str
    furniture: str | None  # None if it isn't a place the duck knows
    relation: str  # beside, on, in, under or here


def find_items(sentence: str, taught: list[str] = ()) -> list[str]:
    """Return the items a sentence mentions, in order. The list is empty if it mentions none.

    `taught` holds the names of items that aren't in the vocabulary.
    """
    text = sentence.lower()
    first_mention = {}
    # Longest first, so that asking for a "passport cover" doesn't also find "passport"
    for name in sorted(set(taught) - set(ALIASES), key=len, reverse=True):
        text = _take(text, name, name, first_mention)
    for phrase in LOOKALIKES:
        text = _take(text, phrase)
    for item, aliases in ALIASES.items():
        for alias in sorted(aliases, key=len, reverse=True):
            text = _take(text, alias, item, first_mention)
    return sorted(first_mention, key=first_mention.get)


def find_furniture(sentence: str) -> list[str]:
    """Return the pieces of furniture a sentence mentions, in order."""
    text, first_mention = sentence.lower(), {}
    for name, aliases in FURNITURE.items():
        for alias in aliases:
            text = _take(text, alias, name, first_mention)
    return sorted(first_mention, key=first_mention.get)


def find_lesson(sentence: str) -> Lesson | None:
    """Return what the sentence teaches, or None if it is a question or anything else."""
    text = sentence.strip().lower().rstrip(".!\u3002\uff01 ")
    asks = _vocabulary["asks"]
    if _starts_with(text, asks["starts_with"]) or any(re.search(_pattern(w), text) for w in asks["contains"]):
        return None
    match = next((m for p in _vocabulary["teach"] if (m := re.match(p, text))), None)
    if not match:
        return None
    item, place = match["item"].strip(), match["place"].strip()
    item = next((name for name, aliases in ALIASES.items() if item in aliases), item)
    furniture = find_furniture(place)
    if not furniture:
        here = any(re.fullmatch(rf"(?:right )?{word}", place) for word in _vocabulary["here"])
        return Lesson(item, None, "here" if here else "beside")
    for relation, patterns in _vocabulary["relations"].items():
        for name in FURNITURE[furniture[0]]:
            if any(re.search(p.format(re.escape(name)), place) for p in patterns):
                return Lesson(item, furniture[0], relation)
    return Lesson(item, furniture[0], "beside")


def wants_to_forget(sentence: str) -> bool:
    return _starts_with(sentence, _vocabulary["forget"])


def wants_to_move(sentence: str) -> bool:
    """Is this an order to move something, such as "move the table"?"""
    return _starts_with(sentence, _vocabulary["move"])


def yes_or_no(sentence: str) -> bool | None:
    """True for yes, False for no, None if it is neither."""
    if _starts_with(sentence, _vocabulary["no"]):
        return False
    return True if _starts_with(sentence, _vocabulary["yes"]) else None


def _starts_with(sentence: str, words: list[str]) -> bool:
    text = sentence.strip().lower()
    return any(re.match(_pattern(word), text) for word in words)


def _take(text: str, phrase: str, name: str | None = None, first_mention: dict[str, int] | None = None) -> str:
    """Blank out a phrase, noting under this name where it first appeared."""
    match = re.search(_pattern(phrase), text)
    if match and name:
        first_mention[name] = min(match.start(), first_mention.get(name, len(text)))
    return re.sub(_pattern(phrase), lambda m: " " * len(m[0]), text)
