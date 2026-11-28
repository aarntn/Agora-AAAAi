"""Motion logic from the board's BMI270 IMU.

The IMU returns raw chip units, not g. Everything here is relative to a baseline taken
while the device sits on its mount, so it works whatever the scale is.

- Mounted vs lifted: angle between the current gravity direction and the mounted one.
- Harsh brake: a short jump in acceleration, measured against gravity's own magnitude.
Thresholds are starting points. Record real readings and tune them (see device/README.md).
"""
import math
from collections import deque
from dataclasses import dataclass


@dataclass
class MotionConfig:
    baseline_samples: int = 20       # samples averaged as "mounted" reference
    lift_angle_deg: float = 45       # tilt beyond this = lifted / pointed elsewhere
    lift_hold_ms: float = 1000       # must stay tilted this long (debounce)
    brake_ratio: float = .5          # spike above 0.5 x gravity magnitude = harsh brake
    brake_cooldown_ms: float = 3000


def _norm(v):
    return math.sqrt(sum(x * x for x in v))


def _angle(a, b):
    na, nb = _norm(a), _norm(b)
    if not na or not nb:
        return 0.0
    cos = max(-1.0, min(1.0, sum(x * y for x, y in zip(a, b)) / (na * nb)))
    return math.degrees(math.acos(cos))


class MotionTracker:
    def __init__(self, config: MotionConfig | None = None):
        self.config = config or MotionConfig()
        self.reset()

    def reset(self):
        self._baseline: list[tuple[float, float, float]] = []
        self.reference = None
        self._smooth = deque(maxlen=5)
        self._tilted_at = None
        self._last_brake = -math.inf
        self.mode = 'driver_watch'
        self.tilt_deg = 0.0

    def update(self, t: float, accel: tuple[float, float, float]) -> list[str]:
        """Feed one sample (t in ms). Returns events: 'harsh_brake', 'lifted', 'mounted'."""
        c, events = self.config, []
        if self.reference is None:
            self._baseline.append(accel)
            if len(self._baseline) >= c.baseline_samples:
                n = len(self._baseline)
                self.reference = tuple(sum(s[i] for s in self._baseline) / n for i in range(3))
            return events
        g = _norm(self.reference)
        self._smooth.append(accel)
        smooth = tuple(sum(s[i] for s in self._smooth) / len(self._smooth) for i in range(3))
        # Spike: raw sample far from the smoothed gravity vector.
        spike = _norm(tuple(a - s for a, s in zip(accel, smooth)))
        if g and spike > c.brake_ratio * g and t - self._last_brake > c.brake_cooldown_ms and self.mode == 'driver_watch':
            self._last_brake = t
            events.append('harsh_brake')
        self.tilt_deg = _angle(smooth, self.reference)
        if self.tilt_deg > c.lift_angle_deg:
            if self._tilted_at is None:
                self._tilted_at = t
            if self.mode == 'driver_watch' and t - self._tilted_at >= c.lift_hold_ms:
                self.mode = 'car_check'
                events.append('lifted')
        else:
            self._tilted_at = None
            if self.mode == 'car_check':
                self.mode = 'driver_watch'
                events.append('mounted')
        return events
