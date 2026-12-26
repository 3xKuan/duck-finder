"""Walk to a remembered item: joins memory, navigation and walking."""

import math
from dataclasses import dataclass
from typing import Callable

from .navigate import Navigator, Settings
from .simulator import DECISION_SECONDS, Simulator

FALLEN_BELOW = 0.5  # tilted more than 60 degrees counts as a fall
SETTLE_SECONDS = 2.0  # keep going after stopping, to check that it stays up


@dataclass
class Trip:
    arrived: bool
    fell: bool
    distance: float  # final distance from the target, in meters
    seconds: float
    touched: list[str]


def go_to(
    sim: Simulator,
    x: float,
    y: float,
    settings: Settings | None = None,
    timeout: float = 90.0,
    on_step: Callable[[Simulator], None] | None = None,
) -> Trip:
    navigator = Navigator(x, y, settings)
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
        distance=math.hypot(x - px, y - py),
        seconds=(stopped_at or sim.time) - start,
        touched=sorted(sim.touched),
    )
