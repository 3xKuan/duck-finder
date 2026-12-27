"""Rearrange: move things in the simulated room without telling the duck."""

import math

import numpy as np

from .memory import Furniture, Memory
from .navigate import Box, plan_path
from .simulator import ROOM_SIZE, Simulator

TRIES = 2000


def move_item(sim: Simulator, room: Memory, item: str, rng: np.random.Generator) -> bool:
    """Put an item somewhere else on the floor. False if no free place was found."""
    places = room.all()
    number = next(i for i, p in enumerate(places) if p.item == item)
    old, others = places[number], [p for p in places if p.item != item]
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
            sim.move(f"item_{number}", x, y)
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
        if any(new.distance_to_point((p.x, p.y)) < 0.25 for p in room.all()):
            continue
        if any(
            abs(x - o.x) < new.half_width + o.half_width + 0.45 and abs(y - o.y) < new.half_depth + o.half_depth + 0.45
            for o in others
        ):
            continue
        room.furniture[number] = Furniture(name, x, y, piece.width, piece.depth, piece.height)
        sim.move(f"furniture_{number}", x, y)
        return True
    return False


def _box(f: Furniture) -> Box:
    return Box(f.x, f.y, f.width / 2, f.depth / 2)
