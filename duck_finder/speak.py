"""Speak: the duck's side of the conversation, in English or Chinese. The wording is in data/replies.json."""

import json
from pathlib import Path

from .memory import Memory, Place
from .understand import ALIASES, FURNITURE

_replies = json.loads((Path(__file__).parent.parent / "data/replies.json").read_text(encoding="utf-8"))


class Speaker:
    """Answers in the language of the last sentence it heard."""

    def __init__(self, memory: Memory):
        self._memory = memory
        self.language = "en"

    def heard(self, sentence: str) -> None:
        if any(c.isalpha() for c in sentence):
            self.language = "en" if sentence.isascii() else "zh"

    def say(self, reply: str, **values) -> str:
        return _replies[self.language][reply].format(**values)

    def name(self, thing: str) -> str:
        """An item or a piece of furniture, in the current language if it is in the vocabulary."""
        if self.language == "zh":
            return next((a for a in ALIASES.get(thing) or FURNITURE.get(thing) or [] if not a.isascii()), thing)
        return thing

    def names(self, things: list[str]) -> str:
        return ", ".join(map(self.name, things)) if self.language == "en" else "\u3001".join(map(self.name, things))

    def color(self, color: str) -> str:
        return self.say("color", color=_replies["colors"][color] if self.language == "zh" else color)

    def where(self, place: Place) -> str:
        if place.furniture:
            return self.say(place.relation, furniture=self.name(place.furniture))
        if place.where and self.language == "en":
            return place.where
        nearest = self._memory.nearest_furniture(place.x, place.y)
        return self.say("near", furniture=self.name(nearest)) if nearest else self.say("open_floor")

    def entry(self, place: Place) -> str:
        return self.say("entry", item=self.name(place.item), place=self.where(place))
