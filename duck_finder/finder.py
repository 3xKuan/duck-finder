"""Walk to a remembered item: joins memory, navigation and walking."""

import math
from dataclasses import dataclass
from typing import Callable

from .memory import Place
from .navigate import Navigator, Settings, plan_path
from .simulator import DECISION_SECONDS, ROOM_SIZE, Simulator

FALLEN_BELOW = 0.5  # tilted more than 60 degrees counts as a fall
SETTLE_SECONDS = 2.0  # keep going after stopping, to check that it stays up
WALL_MARGIN = 0.15  # meters to keep between the route and the walls


@dataclass
class Trip:
    arrived: bool
    fell: bool
    distance: float  # final distance from the target, in meters
    seconds: float
    touched: list[str]


def start_trip(
    sim: Simulator, target: Place, others: list[Place], settings: Settings | None = None
) -> Navigator:
    """Plan a route from where the duck is to the target, around the other remembered items."""
    settings = settings or Settings()
    route = plan_path(
        sim.pose[:2], (target.x, target.y), [(p.x, p.y) for p in others],
        ROOM_SIZE / 2 - WALL_MARGIN, settings.clearance,
    )
    return Navigator(route, settings)


def go_to(
    sim: Simulator,
    target: Place,
    others: list[Place],
    settings: Settings | None = None,
    timeout: float = 90.0,
    on_step: Callable[[Simulator], None] | None = None,
) -> Trip:
    """Walk up to the target and report how the trip went."""
    navigator = start_trip(sim, target, others, settings)
    fell = False
    start = sim.time
    stopped_at = None
    while sim.time - start < timeout:
        sim.step(*navigator.command(*sim.pose))
        fell = fell or sim.uprightness < FALLEN_BELOW
        if on_step:
            on_step(sim)
        if navigator.arrived:
            stopped_at = stopped_at or sim.time
            if sim.time - stopped_at >= SETTLE_SECONDS - DECISION_SECONDS / 2:
                break
    px, py, _ = sim.pose
    return Trip(
        arrived=navigator.arrived,
        fell=fell,
        distance=math.dist((target.x, target.y), (px, py)),
        seconds=(stopped_at or sim.time) - start,
        touched=sorted(sim.touched),
    )
