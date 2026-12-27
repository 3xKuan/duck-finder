"""Ask the duck where something is, or drive it yourself, in the same window.

    python play.py        Windows, Linux
    mjpython play.py      macOS

Type questions in the terminal. Press arrow keys in the simulator window.
"""

import os
import queue
import sys
import threading
import time
from typing import Callable

import mujoco
import mujoco.viewer
import numpy as np

from duck_finder import sound, storage
from duck_finder.finder import Walk
from duck_finder.localize import Localizer, Pose
from duck_finder.memory import Memory
from duck_finder.rearrange import move_furniture, move_item, show, spot_ahead, spot_beside
from duck_finder.sensor import Surroundings, to_room
from duck_finder.simulator import DECISION_SECONDS, ROOM_SIZE, Simulator
from duck_finder.speak import Speaker
from duck_finder.understand import (
    Lesson, find_furniture, find_items, find_lesson, wants_to_forget, wants_to_move, yes_or_no
)

RIGHT, LEFT, DOWN, UP = 262, 263, 264, 265  # GLFW key codes
WALK_SPEED = 0.3  # m/s; the walking policy stands still below about 0.3
TURN_SPEED = 1.0  # rad/s, when turning on the spot
STEER_SPEED = 0.5  # rad/s, when turning while walking
START = (0.0, -0.7, 1.57)  # x, y, heading
POSITION_ERROR = 0.05  # meters; how wrong the duck is about where it is
GIVE_UP_SECONDS = 300
PAUSE_SECONDS = 2  # how long to stand at each item before going on to the next

HELP = """
Ask:    type a question here, such as "Where are the scissors?"
        Name several things and the duck visits them in that order
        It quacks each time it reaches one
Teach:  type "my passport is by the sofa", or drive the duck to it and type "my passport is here"
        "Forget the passport" makes it forget again
Drive:  click the simulator window, then press an arrow key once
        Up = walk, Left/Right = turn, Down = stop
        This also takes over while the duck is on its way somewhere.
Move:   type "hide the scissors" or "move the table". The duck isn't told, so it has to
        look for the item, or notice the table. When it asks "Is this it?", answer yes or no,
        or tell it what it found: "no, that's the wallet"
Quit:   press Enter on an empty line, or close the window
"""


class Driver:
    """Turns arrow keys into speeds. The window reports presses only, so each one lasts until the next."""

    def __init__(self):
        self.walking = False
        self.side = 0  # 1 is left, -1 is right

    def press(self, key: int) -> None:
        if key == UP:
            self.walking, self.side = True, 0
        elif key == DOWN:
            self.walking, self.side = False, 0
        elif key in (LEFT, RIGHT):
            self.side = 1 if key == LEFT else -1

    def command(self) -> tuple[float, float]:
        """Return (forward speed, turning speed)."""
        if self.walking:
            return WALK_SPEED, self.side * STEER_SPEED
        return 0.0, self.side * TURN_SPEED


class Game:
    """Decides, 50 times a second, whether the duck follows a route or the arrow keys."""

    def __init__(self, room: Memory, memory: Memory, start: Pose = START, on_arrive: Callable[[], None] = lambda: None):
        self.room = room  # where things really are, which the duck never gets to see
        self.memory = memory  # where the duck thinks they are
        self.on_arrive = on_arrive
        self.speaker = Speaker(memory)
        self.sim = Simulator(room, *start)
        self.surroundings = Surroundings(memory, ROOM_SIZE)
        self.random = np.random.default_rng()
        self.localizer = Localizer(self.sim.pose, POSITION_ERROR)
        self.driver = Driver()
        self.walk = None  # set while the duck is walking to an item
        self.stops = []  # names of the items still to visit, starting with the current one
        self.started = 0.0
        self.finished = None  # the last walk, so that you can still say "no, that's not it"

    def hear(self, sentence: str) -> str:
        """Take in whatever was typed and return the reply."""
        self.speaker.heard(sentence)
        items = find_items(sentence, [p.item for p in self.memory.all()])
        if wants_to_move(sentence):
            return self._rearrange(items, find_furniture(sentence))
        if wants_to_forget(sentence):
            return self._forget(items)
        answer = yes_or_no(sentence)
        if self.walk and self.walk.asking and answer is not None:
            return self._answered(answer, items)
        if self.finished and not self.stops and answer is False:
            self.walk, self.stops = self.finished, [self.finished.target.item]
            self.finished, self.started = None, self.sim.time
            return self._answered(False, items)
        lesson = find_lesson(sentence)
        return self._learn(lesson) if lesson else self._ask(items)

    def press(self, key: int) -> str | None:
        if key not in (UP, DOWN, LEFT, RIGHT):
            return None
        was_busy = bool(self.stops)
        self.stop()
        self.driver.press(key)
        return self.speaker.say("driving") if was_busy else None

    def stop(self) -> None:
        self.driver.press(DOWN)
        self.walk, self.finished, self.stops = None, None, []

    def step(self) -> str | None:
        """Move the duck on by 0.02 seconds. Returns a message when something happens."""
        if not self.stops:
            self._move(*self.driver.command())
            return None
        if not self.walk:  # standing at an item, with more to visit
            self._move(0.0, 0.0)
            if self.sim.time - self.started >= PAUSE_SECONDS:
                self._set_off()
            return None

        say, name = self.speaker.say, self.speaker.name(self.stops[0])
        was_searching, was_asking = self.walk.searching, self.walk.asking
        self.walk.step()
        if self.walk.asking:
            self.started += DECISION_SECONDS  # waiting for an answer doesn't count
            if was_asking:
                return None
            self.on_arrive()
            return say("found", item=name)
        if self.walk.searching and not was_searching:
            return say("searching" if self.walk.saw_it_gone else "looking_nearby", item=name)
        seconds = self.sim.time - self.started
        if not (self.walk.arrived or self.walk.gave_up) and seconds <= GIVE_UP_SECONDS:
            return None
        self.stops.pop(0)
        place = self.walk.target
        if self.walk.arrived:
            if not self.walk.asked:  # otherwise it has already called out, when it asked
                self.on_arrive()
            message = say("arrived", item=name, seconds=round(seconds))
            if not place.in_sight:
                message = say("arrived_out_of_sight", item=name, place=self.speaker.where(place))
        else:
            message = say("gave_up", item=name)
        self.finished = self.walk if self.walk.arrived and place.in_sight else None
        self.walk, self.started = None, self.sim.time
        return message + (say("next", item=self.speaker.name(self.stops[0])) if self.stops else "")

    def save(self) -> None:
        storage.save(self.room, self.memory, self.sim.pose)

    def _ask(self, items: list[str]) -> str:
        stops = [item for item in items if self.memory.recall(item)]
        if not stops:
            return self.speaker.say("unknown")
        self.stop()
        self.stops = stops
        self._set_off()
        entries = [self.speaker.entry(self.memory.recall(item)) for item in stops]
        return self.speaker.say("remember", list=self.speaker.say("separator").join(entries))

    def _set_off(self) -> None:
        target = self.memory.recall(self.stops[0])
        self.walk = Walk(self.sim, self.localizer, target, self.memory, surroundings=self.surroundings)
        self.started = self.sim.time

    def _answered(self, yes: bool, items: list[str]) -> str:
        x, y = self.walk.goal
        self.walk.answer(yes)
        if yes:
            place = self.memory.recall(self.stops[0])
            return self.speaker.say("learned", item=self.speaker.name(place.item), place=self.speaker.where(place))
        others = [item for item in items if item != self.stops[0]]
        reply = self.speaker.say("keep_looking")
        if others:
            place = self.memory.update(others[0], x, y)
            name, where = self.speaker.name(place.item), self.speaker.where(place)
            reply = self.speaker.say("learned", item=name, place=where) + " " + reply
        return reply

    def _learn(self, lesson: Lesson) -> str:
        """Remember what you said. In the simulator, saying it also puts the thing there."""
        item, piece = lesson.item, next((f for f in self.room.furniture if f.name == lesson.furniture), None)
        spot = self.memory.spot_at(lesson.furniture, self.localizer.pose[:2])
        if lesson.relation != "here" and not (piece and spot):
            known = self.speaker.names([f.name for f in self.memory.furniture])
            return self.speaker.say("unknown_place", list=known)

        is_new = not self.room.recall(item)
        if lesson.relation == "here":
            ahead = spot_ahead(self.sim, self.room, item)
            real = ahead and to_room(self.sim.pose, ahead)
        elif lesson.relation == "beside":
            real = spot_beside(self.room, piece, item, self.sim.pose[:2], self.random)
        else:
            real = piece.x, piece.y
        if not real or (is_new and len(self.room.all()) >= self.sim.item_limit):
            return self.speaker.say("no_room")

        if item in self.stops:
            self.stop()
        if lesson.relation in ("on", "in", "under"):
            self.room.teach(item, piece.name, lesson.relation, real)
        else:
            self.room.update(item, *real)
        if lesson.relation == "here":
            place = self.memory.update(item, *to_room(self.localizer.pose, ahead))
        else:
            place = self.memory.teach(item, piece.name, lesson.relation, spot)
        color = show(self.sim, self.room, item)
        reply = self.speaker.say("taught", item=self.speaker.name(item), place=self.speaker.where(place))
        return reply + (self.speaker.color(color) if is_new and color and place.in_sight else "")

    def _forget(self, items: list[str]) -> str:
        if not items:
            return self.speaker.say("unknown")
        if set(items) & set(self.stops):
            self.stop()
        for item in items:
            self.memory.forget(item)
        return self.speaker.say("forgotten", list=self.speaker.names(items))

    def _rearrange(self, items: list[str], furniture: list[str]) -> str:
        """Move things in the room behind the duck's back."""
        done = [i for i in items if self.room.recall(i) and move_item(self.sim, self.room, i, self.random)]
        if not items:
            done += [f for f in furniture if move_furniture(self.sim, self.room, f, self.random)]
        if not done:
            return self.speaker.say("cannot_move")
        return self.speaker.say("moved", list=self.speaker.names(done))

    def _move(self, forward: float, turn: float) -> None:
        self.sim.step(forward, turn)
        self.localizer.update(self.sim.pose, DECISION_SECONDS)


def label(viewer, room: Memory) -> None:
    """Write the names of things in the window. Its font has no Chinese characters."""
    signs = [(p.item, (p.x, p.y, 0.1)) for p in room.all() if p.in_sight and p.item.isascii()]
    signs += [(f.name, (f.x, f.y, f.height + 0.03)) for f in room.furniture]
    with viewer.lock():
        scene = viewer.user_scn
        scene.ngeom = 0
        for text, where in signs[:scene.maxgeom]:
            geom = scene.geoms[scene.ngeom]
            mujoco.mjv_initGeom(
                geom, mujoco.mjtGeom.mjGEOM_LABEL, np.zeros(3), np.array(where), np.eye(3).ravel(), np.ones(4, np.float32)
            )
            geom.label = text
            scene.ngeom += 1


def read_questions(questions: queue.Queue) -> None:
    """Runs in its own thread, so the simulation keeps going while you type."""
    for line in sys.stdin:
        questions.put(line.strip())
    questions.put("")


def say(message: str | None) -> None:
    if message:
        print(f"\r{message}\n> ", end="", flush=True)


def main() -> None:
    room, memory, start = storage.load(START)
    game = Game(room, memory, start, on_arrive=sound.play)
    questions, keys = queue.Queue(), queue.Queue()

    print(HELP)
    say("I remember these: " + ", ".join(p.item for p in memory.all()))
    with mujoco.viewer.launch_passive(game.sim.model, game.sim.data, key_callback=keys.put) as viewer:
        viewer.cam.lookat[:] = (0, 0, 0)
        viewer.cam.distance, viewer.cam.azimuth, viewer.cam.elevation = 4.2, 90, -50
        window_threads = [
            t for t in threading.enumerate() if t not in (threading.main_thread(), threading.current_thread())
        ]
        threading.Thread(target=read_questions, args=(questions,), daemon=True).start()

        label(viewer, game.room)
        next_step = time.perf_counter()
        quitting = False
        try:
            while viewer.is_running() and not quitting:
                while not questions.empty():
                    sentence = questions.get()
                    quitting = quitting or not sentence
                    if sentence:
                        say(game.hear(sentence))
                        game.save()
                        label(viewer, game.room)
                while not keys.empty():
                    say(game.press(keys.get()))
                message = game.step()
                if message:
                    say(message)
                    game.save()
                viewer.sync()
                next_step = max(next_step + DECISION_SECONDS, time.perf_counter() - DECISION_SECONDS)
                time.sleep(max(0.0, next_step - time.perf_counter()))
        except KeyboardInterrupt:
            pass
        game.save()

    # Let the window finish closing, then exit without waiting for the thread that reads the terminal
    for thread in window_threads:
        thread.join(timeout=3)
    print()
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
