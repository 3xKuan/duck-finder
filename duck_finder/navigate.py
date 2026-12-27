"""Navigate: plan a route that avoids other items, then decide when to turn, walk or stop.

Nothing here moves the legs. It only outputs a forward speed and a turning speed,
and the walking policy carries them out.
"""

import heapq
import math
from dataclasses import dataclass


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
    clearances: tuple[float, ...] = (0.32, 0.26, 0.20)  # meters to keep between the route and obstacles, best first
    use_sensor: bool = True  # steer by the distance sensor once it sees the item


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
        if self._crosses(a, b):
            return 0.0
        return min(
            self.distance_to_point(a), self.distance_to_point(b),
            *(_point_to_segment(c, a, b) for c in self.corners()),
        )

    def _crosses(self, a: Point, b: Point) -> bool:
        enter, leave = 0.0, 1.0
        for start, end, center, half in (
            (a[0], b[0], self.x, self.half_width), (a[1], b[1], self.y, self.half_depth)
        ):
            step = end - start
            if step == 0:
                if abs(start - center) > half:
                    return False
                continue
            t1, t2 = (center - half - start) / step, (center + half - start) / step
            enter, leave = max(enter, min(t1, t2)), min(leave, max(t1, t2))
        return enter <= leave


def _point_to_segment(p: Point, a: Point, b: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2
    t = max(0.0, min(1.0, t))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))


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

    margins = [[clearance] * len(obstacles)] * len(points)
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
        for j, p in enumerate(points):
            new_cost = cost + math.dist(points[i], p)
            if j in done or new_cost >= best.get(j, math.inf):
                continue
            if all(
                o.distance_to_segment(points[i], p) >= min(m, n)
                for o, m, n in zip(obstacles, margins[i], margins[j])
            ):
                best[j], previous[j] = new_cost, i
                heapq.heappush(queue, (new_cost, j))
    return None


class Navigator:
    def __init__(self, path: list[Point], settings: Settings | None = None):
        self.path = list(path)
        self.target = self.path[-1]
        self.settings = settings or Settings()
        self.arrived = False
        self._turning = True

    def command(self, x: float, y: float, heading: float) -> tuple[float, float]:
        """Take the current pose and return (forward speed, turning speed)."""
        s = self.settings
        if self.arrived or math.dist((x, y), self.target) <= s.stop_distance:
            self.arrived = True
            return 0.0, 0.0
        while len(self.path) > 1 and math.dist((x, y), self.path[0]) <= s.waypoint_distance:
            self.path.pop(0)
        dx, dy = self.path[0][0] - x, self.path[0][1] - y

        error = angle_difference(math.atan2(dy, dx), heading)
        limit = s.stop_turn_deg if self._turning else s.start_turn_deg
        self._turning = abs(error) > math.radians(limit)
        if self._turning:
            return 0.0, math.copysign(s.turn_speed, error)
        steer = max(-s.max_steer, min(s.max_steer, s.steer_gain * error))
        return s.walk_speed, steer
