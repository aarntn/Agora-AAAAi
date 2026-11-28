"""Python port of apps/web/src/eyewatch/engine.ts (EyeEngine).

Same thresholds and rules, so the board-fed laptop pipeline behaves like the phone app.
Times are milliseconds; eye_closed and jaw_open are MediaPipe blendshape scores (0-1).
"""
from dataclasses import dataclass, field, replace
from datetime import datetime


@dataclass
class EyeConfig:
    closed_threshold: float = .5
    jaw_threshold: float = .6
    yawn_ms: float = 1500
    perclos_window_ms: float = 60000
    perclos_tired: float = .15
    min_evidence_ms: float = 5000
    mean_blink_tired_ms: float = 400
    min_blink_ms: float = 50
    yawn_window_ms: float = 300000
    tired_yawns: int = 3
    microsleep_ms: float = 1500
    lost_ms: float = 3000
    # Phone app uses 500 ms. Board frames arrive over Wi-Fi, so this is tunable (BUCKL_MAX_FRAME_GAP_MS).
    max_frame_gap_ms: float = 500


@dataclass
class Signal:
    t: float
    eye_closed: float
    jaw_open: float
    face_visible: bool


@dataclass
class EyeSnapshot:
    state: str = 'alert'          # alert | tired | microsleep | lost
    eye_closed: float = 0
    face_visible: bool = False
    closed_seconds: float = 0
    moving: bool = False
    alarm: bool = False
    perclos: float = 0
    blink_rate: float = 0
    mean_blink_ms: float = 0
    yawns: int = 0
    minutes_driving: float = 0


def _valid(f: Signal) -> bool:
    return f.face_visible and 0 <= f.eye_closed <= 1 and 0 <= f.jaw_open <= 1


class EyeEngine:
    def __init__(self, config: EyeConfig | None = None):
        self.config = config or EyeConfig()
        self.snapshot = EyeSnapshot()
        self._previous: Signal | None = None
        self._intervals: list[tuple[float, float, bool]] = []
        self._blinks: list[tuple[float, float]] = []
        self._yawns: list[float] = []
        self._closed_at = self._missing_at = self._jaw_at = self._started_at = None
        self._yawn_counted = False
        self._acknowledged_closure = False

    def set_moving(self, moving: bool):
        self.snapshot.moving = moving

    def acknowledge(self):
        """Silence the alarm. An ongoing closure must reopen before it can alarm again."""
        self.snapshot.alarm = False
        self._acknowledged_closure = (not self.snapshot.face_visible) or self._closed_at is not None

    def update(self, signal: Signal) -> EyeSnapshot:
        c, prev = self.config, self._previous
        if prev and signal.t <= prev.t:
            return replace(self.snapshot)
        f = replace(signal, face_visible=_valid(signal))
        if self._started_at is None:
            self._started_at = f.t
        closed = f.face_visible and f.eye_closed >= c.closed_threshold
        gap = f.t - prev.t if prev else 0
        if gap > c.max_frame_gap_ms:
            self._closed_at = self._jaw_at = None
            self._yawn_counted = False
            if self._missing_at is None:
                self._missing_at = prev.t
        if prev and prev.face_visible and f.face_visible and gap <= c.max_frame_gap_ms:
            self._intervals.append((prev.t, f.t, prev.eye_closed >= c.closed_threshold))
        if not f.face_visible:
            if self._missing_at is None:
                self._missing_at = f.t
            self._closed_at = self._jaw_at = None
            self._yawn_counted = False
        else:
            self._missing_at = None
            if closed:
                if self._closed_at is None:
                    self._closed_at = f.t
            else:
                if self._closed_at is not None and gap <= c.max_frame_gap_ms:
                    ms = f.t - self._closed_at
                    if ms >= c.min_blink_ms:
                        self._blinks.append((f.t, ms))
                self._closed_at = None
                self._acknowledged_closure = False
            if f.jaw_open > c.jaw_threshold:
                if self._jaw_at is None:
                    self._jaw_at = f.t
                if not self._yawn_counted and f.t - self._jaw_at > c.yawn_ms:
                    self._yawns.append(f.t)
                    self._yawn_counted = True
            else:
                self._jaw_at = None
                self._yawn_counted = False

        cutoff = f.t - c.perclos_window_ms
        self._intervals = [i for i in self._intervals if i[1] > cutoff]
        self._blinks = [b for b in self._blinks if b[0] > cutoff]
        self._yawns = [y for y in self._yawns if y > f.t - c.yawn_window_ms]
        observed = closed_ms = 0.0
        for start, end, was_closed in self._intervals:
            ms = end - max(start, cutoff)
            observed += ms
            if was_closed:
                closed_ms += ms
        perclos = closed_ms / observed if observed else 0
        mean_blink = sum(ms for _, ms in self._blinks) / len(self._blinks) if self._blinks else 0
        closed_seconds = 0 if self._closed_at is None else (f.t - self._closed_at) / 1000
        if self._missing_at is not None and f.t - self._missing_at >= c.lost_ms:
            state = 'lost'
        elif closed_seconds * 1000 >= c.microsleep_ms:
            state = 'microsleep'
        elif (observed >= c.min_evidence_ms and perclos > c.perclos_tired) or mean_blink > c.mean_blink_tired_ms \
                or len(self._yawns) >= c.tired_yawns:
            state = 'tired'
        else:
            state = 'alert'
        moving = self.snapshot.moving
        alarm = self.snapshot.alarm or (state == 'microsleep' and moving and not self._acknowledged_closure)
        self.snapshot = EyeSnapshot(
            state=state, eye_closed=f.eye_closed if f.face_visible else 0, face_visible=f.face_visible,
            closed_seconds=closed_seconds, moving=moving, alarm=alarm, perclos=perclos,
            blink_rate=len(self._blinks) * 60000 / observed if observed else 0, mean_blink_ms=mean_blink,
            yawns=len(self._yawns), minutes_driving=(f.t - self._started_at) / 60000)
        self._previous = f
        return replace(self.snapshot)
