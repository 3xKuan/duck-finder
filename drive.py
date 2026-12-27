"""Drive the duck yourself with the arrow keys.

    python drive.py        Windows, Linux
    mjpython drive.py      macOS

Click the simulator window first, then press a key once. The duck keeps going
until you press another key, because the window only reports key presses.
"""

import time
from pathlib import Path

import mujoco.viewer

from duck_finder.memory import Memory
from duck_finder.simulator import DECISION_SECONDS, Simulator

RIGHT, LEFT, DOWN, UP = 262, 263, 264, 265  # GLFW key codes
WALK_SPEED = 0.3  # m/s; the walking policy stands still below about 0.3
TURN_SPEED = 1.0  # rad/s, when turning on the spot
STEER_SPEED = 0.5  # rad/s, when turning while walking

HELP = """Click the simulator window, then press:
  Up          walk forward
  Left/Right  turn (while walking, curve that way)
  Down        stop
Close the window to quit."""


class Driver:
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


def main() -> None:
    sim = Simulator(Memory.load(Path(__file__).parent / "data/room.json").all())
    driver = Driver()
    print(HELP)
    with mujoco.viewer.launch_passive(sim.model, sim.data, key_callback=driver.press) as viewer:
        viewer.cam.lookat[:] = (0, 0, 0)
        viewer.cam.distance, viewer.cam.azimuth, viewer.cam.elevation = 4.2, 90, -50
        next_step = time.perf_counter()
        while viewer.is_running():
            sim.step(*driver.command())
            viewer.sync()
            next_step = max(next_step + DECISION_SECONDS, time.perf_counter() - DECISION_SECONDS)
            time.sleep(max(0.0, next_step - time.perf_counter()))


if __name__ == "__main__":
    main()
