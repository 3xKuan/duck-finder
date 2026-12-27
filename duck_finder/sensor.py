"""Sensor: work out what is around the duck from its own distance sensor.

A real Microduck has a distance sensor in its head that measures 8 x 8 distances and sees the
floor from about 0.3 m ahead. That is enough to notice that something is there and whether it
is small, like an item, or tall, like furniture. It is not enough to tell what it is.
"""

import math
from dataclasses import dataclass, field

import numpy as np

from .localize import Pose
from .memory import Memory, Place
from .navigate import Box

ON_FLOOR = 0.018  # anything lower than this, in meters, is taken to be the floor
TALLEST_ITEM = 0.06  # anything taller is furniture or a wall
ITEM_RADIUS = 0.03  # from the side the sensor sees to the middle of the item
SAME_ITEM = 0.22  # how far from its remembered place an item may appear to be
FAR = 0.75  # small things are easy to miss beyond this many meters

# One stray reading proves nothing: noise can make bare floor look like an item. It takes
# this many sightings, this close together, within this many seconds.
AGREEING = 4
AGREE_WITHIN = 0.07
AGREE_SECONDS = 1.5
MISSES = 30  # forget a small thing after looking at its place this many times without seeing it

CELL = 0.05  # the size of the squares in which tall things are noted down
TOO_CLOSE = 0.08  # small things this close to something tall are ignored
GROUP = 4  # up to this many squares, in each direction, are treated as one obstacle
GONE = 15  # looks at bare floor where furniture should be, before believing that it is gone
WALL_MARGIN = 0.12  # a tall thing this close to a wall is taken to be the wall
MAP_MARGIN = 0.05  # a tall thing this close to remembered furniture is taken to be that furniture


@dataclass(eq=False)
class Thing:
    """Something small on the floor."""

    x: float
    y: float
    sightings: list[tuple[float, float, float]] = field(default_factory=list)  # time, x, y
    missed: int = 0


@dataclass
class View:
    """Where bare floor was seen: one wedge per column of the sensor, in duck coordinates."""

    pose: Pose
    wedges: list[tuple[float, float, float]]  # direction in radians, nearest and furthest distance

    def covers(self, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        dx, dy = np.asarray(x) - self.pose[0], np.asarray(y) - self.pose[1]
        distance = np.hypot(dx, dy)
        direction = (np.arctan2(dy, dx) - self.pose[2] + math.pi) % (2 * math.pi) - math.pi
        seen = np.zeros(distance.shape, bool)
        for middle, near, far in self.wedges:
            seen |= (np.abs(direction - middle) < math.radians(3.2)) & (near <= distance) & (distance <= far)
        return seen


class Surroundings:
    """What the duck has noticed since the start, in room coordinates."""

    def __init__(self, memory: Memory, room_size: float):
        self._memory = memory
        self._edge = room_size / 2
        self._recent: list[tuple[float, float, float]] = []
        self._tall: dict[tuple[int, int], int] = {}
        self.things: list[Thing] = []
        self.new_furniture: list[Box] = []
        self._bare: dict[str, int] = {}

    def look(self, scan: np.ndarray, pose: Pose, time: float) -> View:
        """Take in one reading of the sensor. `scan` is what Simulator.scan returns."""
        self._recent = [s for s in self._recent if time - s[0] <= AGREE_SECONDS]
        wedges, seen_things, tall = [], set(), []
        for column in np.swapaxes(scan, 0, 1):
            column = column[~np.isnan(column[:, 0])]
            if not len(column):
                continue
            distance = np.hypot(column[:, 0], column[:, 1])
            height = column[:, 2]
            is_tall = height >= TALLEST_ITEM
            tall += [to_room(pose, p[:2]) for p in column[is_tall]]
            is_small = (height > ON_FLOOR) & ~is_tall & (distance < FAR)
            for (forward, left, _), here in zip(column[is_small], distance[is_small]):
                if np.any(np.abs(distance[is_tall] - here) < 0.15):
                    continue  # the lower part of something tall
                stretch = (here + ITEM_RADIUS) / here
                spot = to_room(pose, (forward * stretch, left * stretch))
                if self._beside_something_tall(spot):
                    continue
                thing = self._sighted(time, *spot)
                if thing:
                    seen_things.add(id(thing))
            floor = distance[height <= ON_FLOOR]
            if len(floor):
                nearest = column[np.argmin(distance)]
                wedges.append((math.atan2(nearest[1], nearest[0]), floor.min(), min(floor.max(), FAR)))
        view = View(pose, wedges)
        self._forget(view, seen_things)
        self._note_tall(tall, view)
        self._check_furniture(view)
        return view

    def _beside_something_tall(self, spot: tuple[float, float]) -> bool:
        """Too close to furniture or a wall to tell a small thing from its lower edge."""
        tall = [Box(f.x, f.y, f.width / 2, f.depth / 2) for f in self._memory.furniture] + self.new_furniture
        return max(abs(spot[0]), abs(spot[1])) > self._edge - TOO_CLOSE or any(
            box.distance_to_point(spot) < TOO_CLOSE for box in tall
        )

    def _sighted(self, time: float, x: float, y: float) -> Thing | None:
        self._recent.append((time, x, y))
        agreeing = [s for s in self._recent if math.dist(s[1:], (x, y)) <= AGREE_WITHIN]
        near = min(self.things, key=lambda t: math.dist((t.x, t.y), (x, y)), default=None)
        if near is None or math.dist((near.x, near.y), (x, y)) > 2 * AGREE_WITHIN:
            if len(agreeing) < AGREEING:
                return None
            near = Thing(x, y, agreeing)
            self.things.append(near)
        elif len(agreeing) >= 2:
            near.sightings.append((time, x, y))
        else:
            return None
        near.sightings = [s for s in near.sightings[-40:] if time - s[0] <= 3.0]
        near.x, near.y = (float(v) for v in np.median([s[1:] for s in near.sightings], axis=0))
        near.missed = 0
        return near

    def _forget(self, view: View, seen: set[int]) -> None:
        for thing in self.things:
            if id(thing) not in seen and view.covers(thing.x, thing.y):
                thing.missed += 1
        self.things = [t for t in self.things if t.missed < MISSES]

    def _note_tall(self, points: list[tuple[float, float]], view: View) -> None:
        solid = lambda: {cell for cell, n in self._tall.items() if n >= 2}
        before = solid()
        if self._tall:
            cells = np.array(list(self._tall), float) * CELL
            for cell, clear in zip(list(self._tall), view.covers(cells[:, 0], cells[:, 1])):
                if clear:  # floor there, so whatever it was is gone
                    self._tall[cell] -= 1
        known = [Box(f.x, f.y, f.width / 2, f.depth / 2) for f in self._memory.furniture]
        for p in points:
            if max(abs(p[0]), abs(p[1])) > self._edge - WALL_MARGIN:
                continue
            if any(box.distance_to_point(p) < MAP_MARGIN for box in known):
                continue
            cell = (round(p[0] / CELL), round(p[1] / CELL))
            self._tall[cell] = min(self._tall.get(cell, 0) + 1, 5)
        self._tall = {cell: n for cell, n in self._tall.items() if n > 0}
        if solid() != before:
            self.new_furniture = _boxes(solid())

    def _check_furniture(self, view: View) -> None:
        """Forget remembered furniture once bare floor has been seen in the middle of it."""
        for f in list(self._memory.furniture):
            if view.covers(f.x, f.y):
                self._bare[f.name] = self._bare.get(f.name, 0) + 1
                if self._bare[f.name] >= GONE:
                    self._memory.furniture.remove(f)

    def owner(self, thing: Thing) -> Place | None:
        """The remembered item that this thing is, going by where it is."""
        exact = [p for p in self._memory.all() if p.exact]
        nearest = min(exact, key=lambda p: math.dist((p.x, p.y), (thing.x, thing.y)), default=None)
        if nearest and math.dist((nearest.x, nearest.y), (thing.x, thing.y)) < SAME_ITEM:
            return nearest
        return None


def _boxes(cells: set[tuple[int, int]]) -> list[Box]:
    """Draw small boxes around the squares. Large ones would also cover free floor."""
    groups = {}
    for i, j in sorted(cells):
        groups.setdefault((i // GROUP, j // GROUP), []).append((i, j))
    boxes = []
    for group in groups.values():
        low, high = np.min(group, axis=0) * CELL, np.max(group, axis=0) * CELL
        middle, half = (low + high) / 2, (high - low) / 2
        boxes.append(Box(*map(float, (*middle, *half))))
    return boxes


def to_room(pose: Pose, seen: tuple[float, float]) -> tuple[float, float]:
    x, y, heading = pose
    c, s = math.cos(heading), math.sin(heading)
    return x + seen[0] * c - seen[1] * s, y + seen[0] * s + seen[1] * c
