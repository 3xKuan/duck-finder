"""Rearrange: put things in the simulated room, or move them. The duck isn't told by any of this."""

import math

import numpy as np

from .memory import Furniture, Memory, gap
from .navigate import Box, plan_path
from .simulator import ROOM_SIZE, SPARE_COLORS, Simulator, position

TRIES = 2000


def move_item(sim: Simulator, room: Memory, item: str, rng: np.random.Generator) -> bool:
    """Put an item somewhere else on the floor. False if no free place was found."""
    old, others = room.recall(item), _on_floor(room, item)
    boxes = [_box(f) for f in room.furniture]
    reach = ROOM_SIZE / 2 - 0.25
    duck = sim.pose[:2]
    for _ in range(TRIES):
        x, y = (float(v) for v in rng.uniform(-reach, reach, 2))
        if math.dist((x, y), (old.x, old.y)) < 0.5 or math.dist((x, y), duck) < 0.4:
            continue
        if any(math.dist((x, y), (p.x, p.y)) < 0.4 for p in others):
            continue
        if any(b.distance_to_point((x, y)) < 0.25 for b in boxes):
            continue
        if plan_path(duck, (x, y), boxes + [Box(p.x, p.y) for p in others], ROOM_SIZE / 2 - 0.15, 0.2):
            room.update(item, x, y)
            show(sim, room, item)
            return True
    return False


def move_furniture(sim: Simulator, room: Memory, name: str, rng: np.random.Generator) -> bool:
    """Put a piece of furniture somewhere else. False if no free place was found."""
    number = next(i for i, f in enumerate(room.furniture) if f.name == name)
    piece = room.furniture[number]
    others = [_box(f) for f in room.furniture if f.name != name]
    reach_x, reach_y = (ROOM_SIZE / 2 - 0.02 - size / 2 for size in (piece.width, piece.depth))
    for _ in range(TRIES):
        x, y = float(rng.uniform(-reach_x, reach_x)), float(rng.uniform(-reach_y, reach_y))
        new = Box(x, y, piece.width / 2, piece.depth / 2)
        if math.dist((x, y), (piece.x, piece.y)) < 0.4 or new.distance_to_point(sim.pose[:2]) < 0.35:
            continue
        if any(new.distance_to_point((p.x, p.y)) < 0.25 for p in _on_floor(room)):
            continue
        if any(
            abs(x - o.x) < new.half_width + o.half_width + 0.45 and abs(y - o.y) < new.half_depth + o.half_depth + 0.45
            for o in others
        ):
            continue
        room.furniture[number] = Furniture(name, x, y, piece.width, piece.depth, piece.height)
        sim.move(f"furniture_{number}", x, y)
        for p in room.all():  # take along what is on, in or under it
            if p.furniture == name:
                room.teach(p.item, name, p.relation, (x, y))
                show(sim, room, p.item)
        return True
    return False


def spot_beside(room: Memory, piece: Furniture, item: str, duck: tuple[float, float], rng: np.random.Generator):
    """A free spot on the floor beside a piece of furniture, or None."""
    boxes = [_box(f) for f in room.furniture]
    others = _on_floor(room, item)
    reach = ROOM_SIZE / 2 - 0.25
    for _ in range(TRIES):
        x = float(np.clip(piece.x + rng.uniform(-1, 1) * (piece.width / 2 + 0.45), -reach, reach))
        y = float(np.clip(piece.y + rng.uniform(-1, 1) * (piece.depth / 2 + 0.45), -reach, reach))
        if not 0.25 <= gap(piece, x, y) <= 0.45 or any(b.distance_to_point((x, y)) < 0.25 for b in boxes):
            continue
        if math.dist((x, y), duck) < 0.4 or any(math.dist((x, y), (p.x, p.y)) < 0.4 for p in others):
            continue
        if plan_path(duck, (x, y), boxes + [Box(p.x, p.y) for p in others], ROOM_SIZE / 2 - 0.15, 0.2):
            return x, y
    return None


def spot_ahead(sim: Simulator, room: Memory, item: str) -> tuple[float, float] | None:
    """A free spot on the floor in front of the duck: meters forward and to its left. None if there is none."""
    x, y, heading = sim.pose
    for degrees in (0, 20, -20, 40, -40, 60, -60):
        a = heading + math.radians(degrees)
        px, py = x + 0.28 * math.cos(a), y + 0.28 * math.sin(a)
        free = max(abs(px), abs(py)) < ROOM_SIZE / 2 - 0.2 and all(gap(f, px, py) > 0.2 for f in room.furniture)
        if free and all(math.dist((px, py), (p.x, p.y)) > 0.35 for p in _on_floor(room, item)):
            return 0.28 * math.cos(math.radians(degrees)), 0.28 * math.sin(math.radians(degrees))
    return None


def show(sim: Simulator, room: Memory, item: str) -> str | None:
    """Draw an item where the room says it is. Returns the color, if it is one of the spare blocks."""
    names = [p.item for p in room.all()]
    number = names.index(item)
    sim.move(f"item_{number}", *position(room, room.recall(item)))
    return sim.color(number)


def _on_floor(room: Memory, but: str = "") -> list:
    return [p for p in room.all() if p.in_sight and p.item != but]


def _box(f: Furniture) -> Box:
    return Box(f.x, f.y, f.width / 2, f.depth / 2)
