"""Walk to a remembered item: joins memory, the sensor, searching, navigation and walking."""

import math
from dataclasses import dataclass
from typing import Callable

from .localize import Localizer, Pose
from .memory import Memory, Place
from .navigate import Box, Navigator, Settings, plan_path
from .search import Search
from .sensor import SAME_ITEM, Surroundings, Thing
from .simulator import DECISION_SECONDS, ROOM_SIZE, Simulator

FALLEN_BELOW = 0.5  # tilted more than 60 degrees counts as a fall
SETTLE_SECONDS = 2.0  # keep going after stopping, to check that it stays up
STEPS_PER_SCAN = 4  # look with the distance sensor 12.5 times a second (a real one manages 15)
NEARBY = 0.8  # meters; how far from the spot beside the furniture an item may be
AT_FURNITURE = 0.12  # meters from that spot, when the item itself is out of sight
LOOK_FROM = 0.35  # meters; the sensor can't see the floor any closer than this
WALL_MARGIN = 0.15  # meters to keep between the route and the walls


@dataclass
class Trip:
    arrived: bool
    fell: bool
    searched: bool
    questions: int  # how often the duck asked whether it had found the right thing
    corrections: int  # how often it was sure, but had to be told that it was wrong
    seconds: float
    touched: list[str]


class Walk:
    """One walk to one item. If the item is gone, the duck looks for it.

    When the duck finds something that may be the item, it stops, and `asking` is where that is.
    Call `answer` to go on.
    """

    def __init__(
        self,
        sim: Simulator,
        localizer: Localizer,
        target: Place,
        memory: Memory,
        settings: Settings | None = None,
        surroundings: Surroundings | None = None,
    ):
        self._sim, self._localizer, self.target, self._memory = sim, localizer, target, memory
        self._settings = settings or Settings()
        self._around = surroundings or Surroundings(memory, ROOM_SIZE)
        self._search = Search(target)
        self._rejected: list[tuple[float, float]] = []
        self._steps = 0
        self.searching = False
        self.arrived = False
        self.gave_up = False
        self.asked = False
        self.saw_it_gone = False  # looked at the exact place, and the item wasn't there
        self.asking: tuple[float, float] | None = None
        self.goal = (target.x, target.y)
        self._stop_distance = self._settings.stop_distance
        self._navigator: Navigator | None = None
        self._plan()

    def step(self) -> None:
        """Walk on for 0.02 seconds."""
        if self.arrived or self.gave_up or self.asking:
            self.move(0.0, 0.0)
            return
        if self._settings.use_sensor and self._steps % STEPS_PER_SCAN == 0:
            self._look()
        self._steps += 1
        self.move(*self._navigator.command(*self._localizer.pose))
        if self._navigator.arrived:
            self._reached()

    def answer(self, yes: bool) -> None:
        """Say whether the thing the duck stopped at is the right one.

        "No" also works after the duck has arrived, in case something else is in the item's place.
        """
        stopped_at, self.asking = self.asking or self.goal, None
        self.arrived = yes
        if yes:
            self.target = self._memory.update(self.target.item, *stopped_at)
        else:
            self._rejected.append(stopped_at)
            self.searching = True
            self._choose_goal()
            self._plan()

    def move(self, forward: float, turn: float) -> None:
        self._sim.step(forward, turn)
        self._localizer.update(self._sim.pose, DECISION_SECONDS)

    def _look(self) -> None:
        view = self._around.look(self._sim.scan(), self._localizer.pose, self._sim.time)
        self._search.looked(view)
        if self._settings.search and not self.searching and not self._found() and self.target.in_sight:
            self.searching = self._search.checked(self.target.x, self.target.y)
            self.saw_it_gone = self.searching and self.target.exact
        self._choose_goal()

    def _found(self) -> Thing | None:
        """The thing at the place where the duck remembers the item."""
        if self.target.relation == "beside":
            return self._candidate(near=self.target)
        if not self.target.in_sight:
            return None
        things = [t for t in self._around.things if self._around.owner(t) == self.target]
        return min(things, key=lambda t: math.dist((t.x, t.y), (self.target.x, self.target.y)), default=None)

    def _candidate(self, near: Place | None = None) -> Thing | None:
        """The nearest thing that isn't in memory and that nobody has said no to."""
        x, y, _ = self._localizer.pose
        things = [
            t for t in self._around.things
            if self._around.owner(t) in (None, self.target)
            and all(math.dist((t.x, t.y), r) > SAME_ITEM for r in self._rejected)
            and (near is None or math.dist((t.x, t.y), (near.x, near.y)) < NEARBY)
        ]
        return min(things, key=lambda t: math.dist((t.x, t.y), (x, y)), default=None)

    def _choose_goal(self) -> None:
        thing = self._candidate() if self.searching else self._found()
        if thing:
            goal = (thing.x, thing.y)
        elif self.searching:
            goal = self._search.next_place(self._localizer.pose, self.goal, self._obstacles())
            if goal is None:
                self.gave_up = True
                return
        else:
            goal = (self.target.x, self.target.y)
        obstacles = self._obstacles(goal)
        moved = math.dist(goal, self.goal)
        stop_distance = self._settings.stop_distance
        if not thing and (self.searching or not self.target.exact):
            stop_distance = LOOK_FROM if self.target.in_sight else AT_FURNITURE
        self.goal = goal
        if moved > 0.03 or stop_distance != self._stop_distance or _changed(obstacles, self._planned_around):
            self._stop_distance = stop_distance
            self._plan()

    def _reached(self) -> None:
        if not self.target.in_sight:
            self.arrived = True  # nothing to see, so go by what the duck was told
        elif (self.searching and self._candidate()) or (not self.target.exact and self._found()):
            self.asking, self.asked = self.goal, True
        elif self.searching:
            self._search.give_up_on(self.goal)
            self._choose_goal()
        elif self._found() or not (self._settings.use_sensor and self._settings.search):
            self.arrived = True
        else:
            self.searching = True  # it should be right here, but the duck never saw it
            self._choose_goal()

    def _obstacles(self, goal: tuple[float, float] | None = None) -> list[Box]:
        boxes = [Box(f.x, f.y, f.width / 2, f.depth / 2) for f in self._memory.furniture]
        boxes += [Box(p.x, p.y) for p in self._memory.all() if p.exact and p != self.target]
        if self._settings.avoid_new_things:
            boxes += self._around.new_furniture
            boxes += [Box(t.x, t.y) for t in self._around.things if (t.x, t.y) != goal]
        return boxes

    def _plan(self) -> None:
        """Plan a route to the goal, around the furniture and the other items."""
        start = self._localizer.pose[:2]
        obstacles = self._planned_around = self._obstacles(self.goal)
        route = None
        for clearance in self._settings.clearances:
            route = plan_path(start, self.goal, obstacles, ROOM_SIZE / 2 - WALL_MARGIN, clearance)
            if route:
                break
        self._navigator = Navigator(
            route or [self.goal],  # if there is no clear route, head straight there
            self._settings,
            self._stop_distance,
            turning=self._navigator.turning if self._navigator else True,
        )


def _changed(new: list[Box], old: list[Box]) -> bool:
    return len(new) != len(old) or any(
        max(abs(a.x - b.x) + abs(a.half_width - b.half_width), abs(a.y - b.y) + abs(a.half_depth - b.half_depth)) > 0.03
        for a, b in zip(new, old)
    )


def go_to(
    sim: Simulator,
    target: Place,
    memory: Memory,
    localizer: Localizer | None = None,
    settings: Settings | None = None,
    timeout: float = 120.0,
    on_step: Callable[[Simulator], None] | None = None,
    is_it: Callable[[], bool] = lambda: True,
    object_on_arrival: bool = False,
) -> Trip:
    """Walk up to the target and report how the trip went.

    `is_it` answers the duck when it stops at something and asks whether that is the item. With
    `object_on_arrival`, it is also used to say no when the duck is sure but wrong.
    """
    walk = Walk(sim, localizer or Localizer(sim.pose), target, memory, settings)
    fell = False
    questions = corrections = 0
    start = sim.time
    stopped_at = None
    while sim.time - start < timeout:
        walk.step()
        fell = fell or sim.uprightness < FALLEN_BELOW
        if on_step:
            on_step(sim)
        if walk.asking:
            questions += 1
            walk.answer(is_it())
        elif walk.arrived and not walk.searching and object_on_arrival and not is_it():
            corrections += 1
            walk.answer(False)
        if walk.arrived or walk.gave_up:
            stopped_at = stopped_at or sim.time
            if sim.time - stopped_at >= SETTLE_SECONDS - DECISION_SECONDS / 2:
                break
    return Trip(
        arrived=walk.arrived,
        fell=fell,
        searched=walk.searching,
        questions=questions,
        corrections=corrections,
        seconds=(stopped_at or sim.time) - start,
        touched=sorted(sim.touched),
    )
