"""Navigate: decide when to turn, walk or stop, from where the duck is and where the target is.

Nothing here moves the legs. It only outputs a forward speed and a turning speed,
and the walking policy carries them out.
"""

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


def angle_difference(target: float, current: float) -> float:
    """Signed difference between two headings, in radians, from -pi to pi."""
    return (target - current + math.pi) % (2 * math.pi) - math.pi


class Navigator:
    def __init__(self, target_x: float, target_y: float, settings: Settings | None = None):
        self.target = (target_x, target_y)
        self.settings = settings or Settings()
        self.arrived = False
        self._turning = True

    def command(self, x: float, y: float, heading: float) -> tuple[float, float]:
        """Take the current pose and return (forward speed, turning speed)."""
        s = self.settings
        dx, dy = self.target[0] - x, self.target[1] - y
        if self.arrived or math.hypot(dx, dy) <= s.stop_distance:
            self.arrived = True
            return 0.0, 0.0

        error = angle_difference(math.atan2(dy, dx), heading)
        limit = s.stop_turn_deg if self._turning else s.start_turn_deg
        self._turning = abs(error) > math.radians(limit)
        if self._turning:
            return 0.0, math.copysign(s.turn_speed, error)
        steer = max(-s.max_steer, min(s.max_steer, s.steer_gain * error))
        return s.walk_speed, steer
