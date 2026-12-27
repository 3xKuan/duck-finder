"""Localize: where the duck thinks it is, which is never exactly where it is.

Pollen Robotics measured their mapping software on a real Microduck: it was typically
3 to 5 cm off, and 15 cm at worst. The tests here use errors of up to 15 cm.
https://pollen-robotics.com/microduck/blog/microduck-slam/
"""

import math

import numpy as np

Pose = tuple[float, float, float]


class Localizer:
    """Tracks the duck in two ways, and both are wrong in the way a real duck's would be.

    `position` comes from a map. It is always `error` meters off, in a direction that slowly
    wanders. `odometry` counts the duck's own steps. It is smooth, so it is good over short
    distances, but it drifts further off the longer the duck walks. `pose` is the duck's best
    guess from both: it moves with the odometry and is pulled slowly towards the map position.
    """

    HEADING_ERROR = math.radians(3)
    WANDER = 0.3  # how fast the direction of the error changes, in radians per square root of a second
    ODOMETRY_DRIFT = 0.024  # share of the distance walked, as measured on a real Microduck
    ODOMETRY_TURN = math.radians(2)

    PULL_SECONDS = 10.0

    def __init__(self, true_pose: Pose, error: float = 0.0, seed: int = 0):
        self.error = error
        self._rng = np.random.default_rng(seed)
        self._direction = self._rng.uniform(-math.pi, math.pi)
        self._heading_error = self._rng.choice([-1, 1]) * self.HEADING_ERROR if error else 0.0
        self._last = true_pose
        self.odometry: Pose = true_pose
        self.position: Pose = true_pose
        self.update(true_pose, 0.0)
        self.pose: Pose = self.position

    def update(self, true_pose: Pose, seconds: float) -> None:
        """Take in where the simulated duck really is, `seconds` after the last call."""
        x, y, heading = true_pose
        dx, dy = x - self._last[0], y - self._last[1]
        c, s = math.cos(self.ODOMETRY_TURN), math.sin(self.ODOMETRY_TURN)
        k = 1 + self.ODOMETRY_DRIFT
        step_x, step_y = k * (dx * c - dy * s), k * (dx * s + dy * c)
        self.odometry = (self.odometry[0] + step_x, self.odometry[1] + step_y, heading + self.ODOMETRY_TURN)
        self._last = true_pose

        self._direction += self.WANDER * math.sqrt(seconds) * self._rng.standard_normal()
        self.position = (
            x + self.error * math.cos(self._direction),
            y + self.error * math.sin(self._direction),
            heading + self._heading_error,
        )
        if seconds:
            pull = seconds / self.PULL_SECONDS
            guess_x, guess_y = self.pose[0] + step_x, self.pose[1] + step_y
            self.pose = (
                guess_x + pull * (self.position[0] - guess_x),
                guess_y + pull * (self.position[1] - guess_y),
                self.position[2],
            )
