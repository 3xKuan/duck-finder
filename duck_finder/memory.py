"""Memory: where each item and each piece of furniture is. Just a list, so nothing needs training."""

import json
import math
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Place:
    item: str
    where: str  # for people to read, such as "by the bookshelf"
    x: float  # meters; the center of the room is (0, 0)
    y: float


@dataclass(frozen=True)
class Furniture:
    name: str
    x: float  # center, in meters
    y: float
    width: float  # along x
    depth: float  # along y
    height: float


class Memory:
    def __init__(self, places: list[Place], furniture: list[Furniture] = ()):
        self._places = {p.item: p for p in places}
        self.furniture = list(furniture)

    @classmethod
    def load(cls, path: Path) -> "Memory":
        room = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls([Place(**row) for row in room["items"]], [Furniture(**row) for row in room["furniture"]])

    def recall(self, item: str) -> Place | None:
        return self._places.get(item)

    def update(self, item: str, x: float, y: float) -> Place:
        """Remember a new place for an item."""
        self._places[item] = Place(item, self._describe(x, y), x, y)
        return self._places[item]

    def _describe(self, x: float, y: float) -> str:
        def gap(f: Furniture) -> float:
            return math.hypot(max(abs(x - f.x) - f.width / 2, 0), max(abs(y - f.y) - f.depth / 2, 0))

        nearest = min(self.furniture, key=gap, default=None)
        return f"near the {nearest.name}" if nearest and gap(nearest) < 0.5 else "out on the floor"

    def all(self) -> list[Place]:
        return list(self._places.values())
