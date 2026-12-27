"""Navigate: plan a route that avoids furniture and other items, then decide when to turn, walk or stop.

Nothing here moves the legs. It only outputs a forward speed and a turning speed,
and the walking policy carries them out.
"""

import heapq
import math
from dataclasses import dataclass

import numpy as np


@dataclass
class Settings:
    walk_speed: float = 0.3  # m/s; below about 0.3 the walking policy stands still
    turn_speed: float = 1.0  # rad/s, when turning on the spot
    steer_gain: float = 1.5  # how strongly to correct the heading while walking
    max_steer: float = 0.6
    start_turn_deg: float = 35.0  # further off course than this: stop and turn
    stop_turn_deg: float = 10.0  # walk again once within this angle
    stop_distance: float = 0.22  # meters from the target at which to stop
    waypoint_distance: float = 0.10  # meters from a waypoint at which to move on to the next
    clearances: tuple[float, ...] = (0.32, 0.26, 0.20, 0.15)  # meters to keep between the route and obstacles, best first
    use_sensor: bool = True  # look for the item and for unexpected things with the distance sensor
    search: bool = True  # look elsewhere if the item is gone
    avoid_new_things: bool = True  # plan around things that are not in memory


def angle_difference(target: float, current: float) -> float:
    """Signed difference between two headings, in radians, from -pi to pi."""
    return (target - current + math.pi) % (2 * math.pi) - math.pi


Point = tuple[float, float]


@dataclass(frozen=True)
class Box:
    """Something to stay clear of. An item is a box of size zero."""

    x: float
    y: float
    half_width: float = 0.0
    half_depth: float = 0.0

    def corners(self) -> list[Point]:
        return [
            (self.x + i * self.half_width, self.y + j * self.half_depth)
            for i, j in ((1, 1), (-1, 1), (-1, -1), (1, -1))
        ]

    def distance_to_point(self, p: Point) -> float:
        dx = max(abs(p[0] - self.x) - self.half_width, 0.0)
        dy = max(abs(p[1] - self.y) - self.half_depth, 0.0)
        return math.hypot(dx, dy)

    def distance_to_segment(self, a: Point, b: Point) -> float:
        return float(_gaps(a, np.array([b]), [self])[0, 0])


def _gaps(start: Point, ends: np.ndarray, boxes: list[Box]) -> np.ndarray:
    """How close the straight line from start to each end comes to each box. One row per end."""
    a = np.array(start, float)
    center = np.array([(b.x, b.y) for b in boxes])
    half = np.array([(b.half_width, b.half_depth) for b in boxes])
    step = (ends - a)[:, None]  # ends, 1, xy

    to_box = lambda p: np.hypot(*np.moveaxis(np.maximum(np.abs(p - center) - half, 0), -1, 0))
    gap = np.minimum(to_box(ends[:, None]), to_box(a[None, None]))
    length2 = np.maximum((step**2).sum(-1), 1e-12)
    for sign in ((1, 1), (-1, 1), (-1, -1), (1, -1)):
        corner = center + half * sign - a
        t = np.clip((corner * step).sum(-1) / length2, 0, 1)
        gap = np.minimum(gap, np.hypot(*np.moveaxis(corner - t[..., None] * step, -1, 0)))

    # A line that goes right through a box can miss all of its corners
    safe = np.where(step == 0, 1e-12, step)
    t1, t2 = (center - half - a) / safe, (center + half - a) / safe
    enter = np.maximum(np.minimum(t1, t2).max(-1), 0)
    leave = np.minimum(np.maximum(t1, t2).min(-1), 1)
    return np.where(enter <= leave, 0.0, gap)


def plan_path(
    start: Point, target: Point, obstacles: list[Box], limit: float, clearance: float
) -> list[Point] | None:
    """Return the points of the shortest clear route, ending at the target, or None.

    Places candidate points around the corners of each obstacle and joins them with
    Dijkstra's algorithm. limit is the distance from the room's center to the edge of the
    walkable area. If the start or the target is right next to an obstacle, the route only
    has to avoid getting any closer to it there.
    """
    points = [start, target]
    for box in obstacles:
        for k, (cx, cy) in enumerate(box.corners()):
            for angle in (k * math.pi / 2 + j * math.pi / 4 for j in range(3)):
                p = (cx + 1.1 * clearance * math.cos(angle), cy + 1.1 * clearance * math.sin(angle))
                if max(abs(p[0]), abs(p[1])) <= limit and all(
                    o.distance_to_point(p) >= clearance for o in obstacles
                ):
                    points.append(p)

    where = np.array(points, float)
    margins = np.full((len(points), len(obstacles)), clearance)
    for i in (0, 1):
        margins[i] = [min(clearance, 0.99 * o.distance_to_point(points[i])) for o in obstacles]

    best = {0: 0.0}
    previous: dict[int, int] = {}
    queue = [(0.0, 0)]
    done = set()
    while queue:
        cost, i = heapq.heappop(queue)
        if i in done:
            continue
        if i == 1:
            route = [1]
            while previous[route[-1]] != 0:
                route.append(previous[route[-1]])
            return [points[j] for j in reversed(route)]
        done.add(i)
        clear = np.ones(len(points), bool)
        if obstacles:
            clear = np.all(_gaps(points[i], where, obstacles) >= np.minimum(margins[i], margins), axis=1)
        for j in map(int, np.flatnonzero(clear)):
            new_cost = cost + math.dist(points[i], points[j])
            if j not in done and new_cost < best.get(j, math.inf):
                best[j], previous[j] = new_cost, i
                heapq.heappush(queue, (new_cost, j))
    return None


class Navigator:
    def __init__(self, path: list[Point], settings: Settings | None = None, stop_distance: float | None = None, turning: bool = True):
        self.path = list(path)
        self.target = self.path[-1]
        self.settings = settings or Settings()
        self.stop_distance = stop_distance or self.settings.stop_distance
        self.arrived = False
        self.turning = turning  # whether it is turning on the spot at the moment

    def command(self, x: float, y: float, heading: float) -> tuple[float, float]:
        """Take the current pose and return (forward speed, turning speed)."""
        s = self.settings
        while len(self.path) > 1 and math.dist((x, y), self.path[0]) <= s.waypoint_distance:
            self.path.pop(0)
        # From further away than usual, there may still be furniture in between, so finish the route first
        may_stop = len(self.path) == 1 or self.stop_distance <= s.stop_distance
        if self.arrived or (may_stop and math.dist((x, y), self.target) <= self.stop_distance):
            self.arrived = True
            return 0.0, 0.0
        dx, dy = self.path[0][0] - x, self.path[0][1] - y

        error = angle_difference(math.atan2(dy, dx), heading)
        limit = s.stop_turn_deg if self.turning else s.start_turn_deg
        self.turning = abs(error) > math.radians(limit)
        if self.turning:
            return 0.0, math.copysign(s.turn_speed, error)
        steer = max(-s.max_steer, min(s.max_steer, s.steer_gain * error))
        return s.walk_speed, steer
