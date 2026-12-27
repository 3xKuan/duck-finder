"""Walk to a remembered item: joins memory, navigation and walking."""

import math
from dataclasses import dataclass
from typing import Callable

from .localize import Localizer, Pose
from .memory import Memory, Place
from .navigate import Box, Navigator, Settings, plan_path
from .sensor import Spotter
from .simulator import DECISION_SECONDS, ROOM_SIZE, Simulator

FALLEN_BELOW = 0.5  # tilted more than 60 degrees counts as a fall
SETTLE_SECONDS = 2.0  # keep going after stopping, to check that it stays up
STEPS_PER_SCAN = 4  # look with the distance sensor 12.5 times a second (a real one manages 15)
WALL_MARGIN = 0.15  # meters to keep between the route and the walls


@dataclass
class Trip:
    arrived: bool
    fell: bool
    distance: float  # true final distance from the target, in meters
    seconds: float
    touched: list[str]


class Walk:
    """One walk to one item."""

    def __init__(
        self, sim: Simulator, localizer: Localizer, target: Place, memory: Memory, settings: Settings | None = None
    ):
        settings = settings or Settings()
        self._sim, self._localizer = sim, localizer
        self._spotter = Spotter(target, memory.all())
        self._navigator = _plan(localizer.position, target, memory, settings)
        self._use_sensor = settings.use_sensor
        self._steps = 0

    @property
    def arrived(self) -> bool:
        return self._navigator.arrived

    def step(self) -> None:
        """Walk on for 0.02 seconds."""
        where = self._localizer
        if self._use_sensor and self._steps % STEPS_PER_SCAN == 0 and not self.arrived:
            self._spotter.look(self._sim.scan(), where.position, where.odometry)
        self._steps += 1
        self._sim.step(*self._navigator.command(*self._spotter.correct(where.position, where.odometry)))
        where.update(self._sim.pose, DECISION_SECONDS)


def _plan(pose: Pose, target: Place, memory: Memory, settings: Settings) -> Navigator:
    """Plan a route from the duck's pose to the target, around the furniture and the other items."""
    obstacles = [Box(p.x, p.y) for p in memory.all() if p != target]
    obstacles += [Box(f.x, f.y, f.width / 2, f.depth / 2) for f in memory.furniture]
    goal = (target.x, target.y)
    for clearance in settings.clearances:
        route = plan_path(pose[:2], goal, obstacles, ROOM_SIZE / 2 - WALL_MARGIN, clearance)
        if route:
            return Navigator(route, settings)
    return Navigator([goal], settings)  # no clear route, so head straight there


def go_to(
    sim: Simulator,
    target: Place,
    memory: Memory,
    localizer: Localizer | None = None,
    settings: Settings | None = None,
    timeout: float = 120.0,
    on_step: Callable[[Simulator], None] | None = None,
) -> Trip:
    """Walk up to the target and report how the trip went."""
    walk = Walk(sim, localizer or Localizer(sim.pose), target, memory, settings)
    fell = False
    start = sim.time
    stopped_at = None
    while sim.time - start < timeout:
        walk.step()
        fell = fell or sim.uprightness < FALLEN_BELOW
        if on_step:
            on_step(sim)
        if walk.arrived:
            stopped_at = stopped_at or sim.time
            if sim.time - stopped_at >= SETTLE_SECONDS - DECISION_SECONDS / 2:
                break
    px, py, _ = sim.pose
    return Trip(
        arrived=walk.arrived,
        fell=fell,
        distance=math.dist((target.x, target.y), (px, py)),
        seconds=(stopped_at or sim.time) - start,
        touched=sorted(sim.touched),
    )
