"""Sensor: spot the item with the duck's own distance sensor, to make up for not knowing where it is.

The duck knows where it is only to within several centimeters, which is not enough to stop
right in front of something small. A real Microduck has a distance sensor in its head that
sees the floor from about 0.3 m ahead. Once the item comes into view, the duck steers by what
it sees instead of by where it thinks it is.
"""

import math

import numpy as np

from .localize import Pose
from .memory import Place

ON_FLOOR = 0.015  # anything lower than this, in meters, is taken to be the floor
TALLEST_ITEM = 0.06  # anything taller is furniture or a wall
ITEM_RADIUS = 0.03  # from the side the sensor sees to the middle of the item
SAME_ITEM = 0.20  # how far from its remembered place an item may appear to be
ENOUGH_SIGHTINGS = 3


class Spotter:
    """Collects sightings of one item and corrects the duck's position with them."""

    def __init__(self, target: Place, places: list[Place]):
        self._target = (target.x, target.y)
        self._others = [(p.x, p.y) for p in places if p != target]
        self._sightings: list[tuple[float, float]] = []  # where the item is, as measured by odometry

    @property
    def spotted(self) -> bool:
        return len(self._sightings) >= ENOUGH_SIGHTINGS

    def look(self, scan: np.ndarray, position: Pose, odometry: Pose) -> None:
        """Pick out the readings that are the item. `scan` is what Simulator.scan returns."""
        for column in np.swapaxes(scan, 0, 1):
            column = column[~np.isnan(column[:, 0])]
            for forward, left, height in column:
                if not ON_FLOOR < height < TALLEST_ITEM:
                    continue
                distance = np.hypot(column[:, 0], column[:, 1])
                here = math.hypot(forward, left)
                if np.any((column[:, 2] >= TALLEST_ITEM) & (np.abs(distance - here) < 0.15)):
                    continue  # the lower part of something tall
                stretch = (here + ITEM_RADIUS) / here
                seen = (forward * stretch, left * stretch)
                on_map = _to_room(position, seen)
                off_by = math.dist(on_map, self._target)
                if off_by < SAME_ITEM and all(off_by < math.dist(on_map, o) for o in self._others):
                    self._sightings.append(_to_room(odometry, seen))

    def correct(self, position: Pose, odometry: Pose) -> Pose:
        """Return the position at which the item is where memory says it is."""
        if not self.spotted:
            return position
        x, y = np.median(self._sightings, axis=0)
        dx, dy = x - odometry[0], y - odometry[1]
        turn = position[2] - odometry[2]
        return (
            self._target[0] - (dx * math.cos(turn) - dy * math.sin(turn)),
            self._target[1] - (dx * math.sin(turn) + dy * math.cos(turn)),
            position[2],
        )


def _to_room(pose: Pose, seen: tuple[float, float]) -> tuple[float, float]:
    x, y, heading = pose
    c, s = math.cos(heading), math.sin(heading)
    return x + seen[0] * c - seen[1] * s, y + seen[0] * s + seen[1] * c
