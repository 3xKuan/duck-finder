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

from duck_finder import sound
from duck_finder.finder import Walk
from duck_finder.localize import Localizer
from duck_finder.memory import Memory
from duck_finder.simulator import DECISION_SECONDS, Simulator
from duck_finder.understand import find_items

RIGHT, LEFT, DOWN, UP = 262, 263, 264, 265  # GLFW key codes
WALK_SPEED = 0.3  # m/s; the walking policy stands still below about 0.3
TURN_SPEED = 1.0  # rad/s, when turning on the spot
STEER_SPEED = 0.5  # rad/s, when turning while walking
START = (0.0, -0.7, 1.57)  # x, y, heading
POSITION_ERROR = 0.05  # meters; how wrong the duck is about where it is
GIVE_UP_SECONDS = 120
PAUSE_SECONDS = 2  # how long to stand at each item before going on to the next

HELP = """
Ask:    type a question here, such as "Where are the scissors?"
        Name several things and the duck visits them in that order
        It quacks each time it reaches one
Drive:  click the simulator window, then press an arrow key once
        Up = walk, Left/Right = turn, Down = stop
        This also takes over while the duck is on its way somewhere.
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

    def __init__(self, sim: Simulator, memory: Memory, on_arrive: Callable[[], None] = lambda: None):
        self.sim, self.memory, self.on_arrive = sim, memory, on_arrive
        self.localizer = Localizer(sim.pose, POSITION_ERROR)
        self.driver = Driver()
        self.walk = None  # set while the duck is walking to an item
        self.stops = []  # places still to visit, starting with the current one
        self.started = 0.0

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
        self.walk, self.stops = None, []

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

        self.walk.step()
        seconds = self.sim.time - self.started
        if not self.walk.arrived and seconds <= GIVE_UP_SECONDS:
            return None
        place = self.stops.pop(0)
        if self.walk.arrived:
            self.on_arrive()
            message = f"Here we are: {place.item}! That took {seconds:.0f} seconds."
        else:
            message = f"I couldn't get to this one: {place.item}."
        self.walk, self.started = None, self.sim.time
        return message + (f" Next: {self.stops[0].item}." if self.stops else "")

    def _set_off(self) -> None:
        self.walk = Walk(self.sim, self.localizer, self.stops[0], self.memory)
        self.started = self.sim.time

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
    memory = Memory.load(Path(__file__).parent / "data/room.json")
    game = Game(Simulator(memory, *START), memory, on_arrive=sound.play)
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
                    say(game.ask(sentence) if sentence else None)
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
