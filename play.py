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
from pathlib import Path
from typing import Callable

import mujoco.viewer
import numpy as np

from duck_finder import sound
from duck_finder.finder import Walk
from duck_finder.localize import Localizer
from duck_finder.memory import Memory
from duck_finder.rearrange import move_furniture, move_item
from duck_finder.sensor import Surroundings
from duck_finder.simulator import DECISION_SECONDS, ROOM_SIZE, Simulator
from duck_finder.understand import find_furniture, find_items, wants_to_move, yes_or_no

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

    def __init__(self, room: Memory, memory: Memory, on_arrive: Callable[[], None] = lambda: None):
        self.room = room  # where things really are, which the duck never gets to see
        self.memory = memory  # where the duck thinks they are
        self.on_arrive = on_arrive
        self.sim = Simulator(room, *START)
        self.surroundings = Surroundings(memory, ROOM_SIZE)
        self.random = np.random.default_rng()
        self.localizer = Localizer(self.sim.pose, POSITION_ERROR)
        self.driver = Driver()
        self.walk = None  # set while the duck is walking to an item
        self.stops = []  # places still to visit, starting with the current one
        self.started = 0.0
        self.finished = None  # the last walk, so that you can still say "no, that's not it"

    def hear(self, sentence: str) -> str:
        """Take in whatever was typed and return the reply."""
        if wants_to_move(sentence):
            return self._rearrange(sentence)
        if self.walk and self.walk.asking and yes_or_no(sentence) is not None:
            return self._answered(yes_or_no(sentence), find_items(sentence))
        if self.finished and not self.stops and yes_or_no(sentence) is False:
            self.walk, self.stops = self.finished, [self.finished.target]
            self.finished, self.started = None, self.sim.time
            return self._answered(False, find_items(sentence))
        return self.ask(sentence)

    def ask(self, sentence: str) -> str:
        found = [self.memory.recall(item) for item in find_items(sentence)]
        stops = [place for place in found if place]
        if not stops:
            return "I don't remember where that is."
        self.stop()
        self.stops = stops
        self._set_off()
        return "I remember: " + "; ".join(f"{p.item}, {p.where}" for p in stops) + ". Follow me!"

    def press(self, key: int) -> str | None:
        if key not in (UP, DOWN, LEFT, RIGHT):
            return None
        was_busy = bool(self.stops)
        self.stop()
        self.driver.press(key)
        return "OK, you're driving." if was_busy else None

    def stop(self) -> None:
        self.driver.press(DOWN)
        self.walk, self.finished, self.stops = None, None, []

    def step(self) -> str | None:
        """Move the duck on by 0.02 seconds. Returns a message when it reaches an item."""
        if not self.stops:
            self._move(*self.driver.command())
            return None
        if not self.walk:  # standing at an item, with more to visit
            self._move(0.0, 0.0)
            if self.sim.time - self.started >= PAUSE_SECONDS:
                self._set_off()
            return None

        was_searching, was_asking = self.walk.searching, self.walk.asking
        self.walk.step()
        if self.walk.asking:
            self.started += DECISION_SECONDS  # waiting for an answer doesn't count
            if was_asking:
                return None
            self.on_arrive()
            return f"I found something. Is this it: {self.stops[0].item}? (yes or no)"
        if self.walk.searching and not was_searching:
            return f"It's not where I remember: {self.stops[0].item}. I'll look around."
        seconds = self.sim.time - self.started
        if not (self.walk.arrived or self.walk.gave_up) and seconds <= GIVE_UP_SECONDS:
            return None
        place = self.stops.pop(0)
        if self.walk.arrived:
            if not self.walk.searching:  # otherwise it has already called out, when it asked
                self.on_arrive()
            message = f"Here we are: {place.item}! That took {seconds:.0f} seconds."
        else:
            message = f"I couldn't find this one: {place.item}."
        self.finished = self.walk if self.walk.arrived else None
        self.walk, self.started = None, self.sim.time
        return message + (f" Next: {self.stops[0].item}." if self.stops else "")

    def _set_off(self) -> None:
        target = self.memory.recall(self.stops[0].item)
        self.walk = Walk(self.sim, self.localizer, target, self.memory, surroundings=self.surroundings)
        self.started = self.sim.time

    def _answered(self, yes: bool, items: list[str]) -> str:
        x, y = self.walk.goal
        self.walk.answer(yes)
        if yes:
            place = self.memory.recall(self.stops[0].item)
            return f"Got it. I'll remember: {place.item}, {place.where}."
        others = [item for item in items if item != self.stops[0].item]
        if not others:
            return "OK, I'll keep looking."
        place = self.memory.update(others[0], x, y)
        return f"OK, I'll remember: {place.item}, {place.where}. I'll keep looking."

    def _rearrange(self, sentence: str) -> str:
        """Move things in the room behind the duck's back."""
        done = [i for i in find_items(sentence) if move_item(self.sim, self.room, i, self.random)]
        if not find_items(sentence):
            done += [f for f in find_furniture(sentence) if move_furniture(self.sim, self.room, f, self.random)]
        if not done:
            return "I couldn't move anything. Try \"hide the scissors\" or \"move the table\"."
        return "Moved: " + ", ".join(done) + ". The duck doesn't know."

    def _move(self, forward: float, turn: float) -> None:
        self.sim.step(forward, turn)
        self.localizer.update(self.sim.pose, DECISION_SECONDS)


def read_questions(questions: queue.Queue) -> None:
    """Runs in its own thread, so the simulation keeps going while you type."""
    for line in sys.stdin:
        questions.put(line.strip())
    questions.put("")


def say(message: str | None) -> None:
    if message:
        print(f"\r{message}\n> ", end="", flush=True)


def main() -> None:
    file = Path(__file__).parent / "data/room.json"
    memory = Memory.load(file)
    game = Game(Memory.load(file), memory, on_arrive=sound.play)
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

        next_step = time.perf_counter()
        quitting = False
        try:
            while viewer.is_running() and not quitting:
                while not questions.empty():
                    sentence = questions.get()
                    quitting = quitting or not sentence
                    say(game.hear(sentence) if sentence else None)
                while not keys.empty():
                    say(game.press(keys.get()))
                say(game.step())
                viewer.sync()
                next_step = max(next_step + DECISION_SECONDS, time.perf_counter() - DECISION_SECONDS)
                time.sleep(max(0.0, next_step - time.perf_counter()))
        except KeyboardInterrupt:
            pass

    # Let the window finish closing, then exit without waiting for the thread that reads the terminal
    for thread in window_threads:
        thread.join(timeout=3)
    print()
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
