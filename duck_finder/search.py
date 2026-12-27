"""Search: where to look next when an item isn't where the duck remembers it."""

import math

import numpy as np

from .localize import Pose
from .memory import Place
from .navigate import Box
from .sensor import View

SQUARE = 0.1  # the floor is divided into squares of this size
ENOUGH_LOOKS = 8  # looks at a square before it counts as checked
EDGE = 0.22  # leave the floor this close to other things for last, because it is easy to bump into them
TURN_COST = 0.1  # meters of walking that turning by one radian is worth
STICK_TO_IT = 0.3  # meters; how much better another square must be before the duck changes its mind
REACH = 1.35  # meters from the center of the room to the furthest square


class Search:
    """Keeps track of which parts of the floor the duck has looked at."""

    def __init__(self, target: Place):
        steps = np.arange(-REACH + SQUARE / 2, REACH, SQUARE)
        self._x, self._y = (a.ravel() for a in np.meshgrid(steps, steps))
        self._side = len(steps)
        self._looks = np.zeros(len(self._x), int)
        self._target = target

    def looked(self, view: View) -> None:
        self._looks += view.covers(self._x, self._y)

    def checked(self, x: float, y: float) -> bool:
        """Has the duck had a good look at the floor around this point?"""
        near = np.hypot(self._x - x, self._y - y) < 0.17
        return bool(np.mean(self._looks[near] >= ENOUGH_LOOKS) > 0.8) if near.any() else False

    def give_up_on(self, place: tuple[float, float]) -> None:
        self._looks[np.hypot(self._x - place[0], self._y - place[1]) < 0.15] = ENOUGH_LOOKS

    def _worthwhile(self, todo: np.ndarray) -> np.ndarray:
        """Leave out slivers: squares with hardly any other unchecked squares around them."""
        grid = np.pad(todo.reshape(self._side, self._side).astype(int), 1)
        around = sum(np.roll(grid, (i, j), (0, 1)) for i in (-1, 0, 1) for j in (-1, 0, 1))
        return (around[1:-1, 1:-1] >= 4).ravel()

    def next_place(
        self, pose: Pose, current: tuple[float, float], blocked: list[Box]
    ) -> tuple[float, float] | None:
        """The unchecked square that is closest to both the duck and the item's old place."""
        todo = self._looks < ENOUGH_LOOKS
        gap = np.full(len(todo), np.inf)
        for b in blocked:
            dx, dy = np.abs(self._x - b.x) - b.half_width, np.abs(self._y - b.y) - b.half_depth
            gap = np.minimum(gap, np.hypot(np.maximum(dx, 0), np.maximum(dy, 0)))
        todo &= gap >= SQUARE / 2  # closer than this there is no floor to look at
        todo &= self._worthwhile(todo)
        in_the_open = todo & (gap >= EDGE)
        if in_the_open.any():
            todo = in_the_open
        if not todo.any():
            return None
        x, y = self._x[todo], self._y[todo]
        away = np.hypot(x - pose[0], y - pose[1]) + np.hypot(x - self._target.x, y - self._target.y)
        turn = np.arctan2(y - pose[1], x - pose[0]) - pose[2]
        away += TURN_COST * np.abs((turn + math.pi) % (2 * math.pi) - math.pi)
        away -= STICK_TO_IT * (np.hypot(x - current[0], y - current[1]) < 0.01)
        best = int(np.argmin(away))
        return float(x[best]), float(y[best])
