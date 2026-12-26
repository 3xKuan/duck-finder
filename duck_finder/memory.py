"""Memory: where each item is kept. It is just a list, so nothing needs training."""

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Place:
    item: str
    where: str  # for people to read, such as "by the bookshelf"
    x: float  # meters; the center of the room is (0, 0)
    y: float


class Memory:
    def __init__(self, places: list[Place]):
        self._places = {p.item: p for p in places}

    @classmethod
    def load(cls, path: Path) -> "Memory":
        rows = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls([Place(**row) for row in rows])

    def recall(self, item: str) -> Place | None:
        return self._places.get(item)

    def all(self) -> list[Place]:
        return list(self._places.values())
