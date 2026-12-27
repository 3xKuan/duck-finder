"""Memory: where each item and each piece of furniture is. Just a list, so nothing needs training."""

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

REACH = 1.3  # meters from the center of the room that the duck can get to


@dataclass(frozen=True)
class Place:
    item: str
    where: str  # for people to read, such as "by the bookshelf". May be empty
    x: float  # meters; the center of the room is (0, 0)
    y: float
    furniture: str = ""  # set if the duck was only told which furniture it is at. x and y are then a guess
    relation: str = ""  # beside, on, in or under that furniture

    @property
    def exact(self) -> bool:
        return not self.furniture

    @property
    def in_sight(self) -> bool:
        """Can the duck see it from the floor?"""
        return self.relation in ("", "beside")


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
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    @classmethod
    def from_dict(cls, room: dict) -> "Memory":
        return cls([Place(**row) for row in room["items"]], [Furniture(**row) for row in room["furniture"]])

    def to_dict(self) -> dict:
        return {"items": [asdict(p) for p in self.all()], "furniture": [asdict(f) for f in self.furniture]}

    def recall(self, item: str) -> Place | None:
        return self._places.get(item)

    def update(self, item: str, x: float, y: float) -> Place:
        """Remember exactly where an item is."""
        self._places[item] = Place(item, "", x, y)
        return self._places[item]

    def teach(self, item: str, furniture: str, relation: str, spot: tuple[float, float]) -> Place:
        """Remember that an item is at a piece of furniture. `spot` is where to start looking."""
        self._places[item] = Place(item, "", *spot, furniture, relation)
        return self._places[item]

    def spot_at(self, furniture: str, duck: tuple[float, float]) -> tuple[float, float] | None:
        """The nearest spot to the duck from which to look around a piece of furniture."""
        f = next((f for f in self.furniture if f.name == furniture), None)
        if not f:
            return None
        dx, dy = f.width / 2 + 0.32, f.depth / 2 + 0.32
        spots = [(f.x + side * dx, f.y + t * f.depth) for side in (1, -1) for t in (0, 0.5, -0.5)]
        spots += [(f.x + t * f.width, f.y + side * dy) for side in (1, -1) for t in (0, 0.5, -0.5)]
        items = [(p.x, p.y) for p in self._places.values() if p.exact]
        free = [
            s for s in spots
            if max(abs(s[0]), abs(s[1])) < REACH
            and all(gap(o, *s) > 0.2 for o in self.furniture)
            and all(math.dist(s, i) > 0.3 for i in items)
        ]
        return min(free or spots, key=lambda s: math.dist(s, duck))

    def forget(self, item: str) -> None:
        self._places.pop(item, None)

    def nearest_furniture(self, x: float, y: float, within: float = 0.5) -> str | None:
        nearest = min(self.furniture, key=lambda f: gap(f, x, y), default=None)
        return nearest.name if nearest and gap(nearest, x, y) < within else None

    def all(self) -> list[Place]:
        return list(self._places.values())


def gap(f: Furniture, x: float, y: float) -> float:
    """Distance from a point to the edge of a piece of furniture."""
    return math.hypot(max(abs(x - f.x) - f.width / 2, 0), max(abs(y - f.y) - f.depth / 2, 0))
