"""Experimental comparison of parked tyre taps using board microphone and IMU features."""
from math import dist, isfinite
from statistics import median
from threading import Lock

from .walkaround import G, TYRE_POSITIONS

CAPTURE_MS = 6000
TRACE_BINS = 24


def _relative_gap(a, b):
    return abs(a - b) / max(a, b)


def analyse_taps(data):
    frames, imu = data.get('frames') or [], data.get('imu') or []
    if len(frames) < TRACE_BINS or len(imu) != len(frames) or any(len(sample) != 3 for sample in imu):
        return {'reason': 'incomplete_capture'}
    rms = [float(frame.get('r', 0)) for frame in frames]
    peaks = [float(frame.get('f', 0)) for frame in frames]
    axes = [tuple(map(float, sample)) for sample in imu]
    if not all(isfinite(v) for v in (*rms, *peaks, *(v for sample in axes for v in sample))):
        return {'reason': 'incomplete_capture'}
    baseline = tuple(median(values) for values in zip(*axes))
    if max(dist(sample, baseline) for sample in axes) > .25 * G:
        return {'reason': 'board_moved'}

    floor = median(rms)
    threshold = floor + max(300, floor * 1.5)
    groups = []
    for index, value in enumerate(rms):
        if value < threshold:
            continue
        if groups and index - groups[-1][-1] < 4:
            groups[-1].append(index)
        else:
            groups.append([index])
    if len(groups) != 3:
        return {'reason': 'tap_count', 'taps': len(groups)}
    tap_peaks = [peaks[max(group, key=rms.__getitem__)] for group in groups]
    if min(tap_peaks) <= 0:
        return {'reason': 'incomplete_capture'}
    ceiling = max(rms)
    trace = [
        round(100 * max(rms[i * len(rms) // TRACE_BINS:(i + 1) * len(rms) // TRACE_BINS]) / ceiling)
        for i in range(TRACE_BINS)
    ]
    return {'reason': None, 'taps': 3, 'peak_hz': round(median(tap_peaks)), 'trace': trace}


class TyreTap:
    def __init__(self):
        self._lock = Lock()
        self._active = self._busy = False
        self._wheels = {}
        self._last = None

    def _wheel(self):
        return next((wheel for wheel in TYRE_POSITIONS if len(self._wheels.get(wheel, ())) < 2), None)

    def start(self):
        with self._lock:
            if self._busy or self._active:
                raise RuntimeError('Finish the current Tyre Tap session first.')
            self._wheels = {}
            self._last = None
            self._active = True

    def finish(self):
        with self._lock:
            self._active = False

    def capture(self, listen):
        with self._lock:
            if not self._active or self._busy or not (wheel := self._wheel()):
                raise RuntimeError('No tyre is ready to record.')
            self._busy = True
        try:
            try:
                take = analyse_taps(listen(CAPTURE_MS, mode='tyre'))
            except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
                take = {'reason': 'capture_failed'}
            with self._lock:
                if not self._active:
                    return
                if take['reason'] is None:
                    takes = self._wheels.setdefault(wheel, [])
                    if takes and _relative_gap(takes[0]['peak_hz'], take['peak_hz']) > .20:
                        takes.clear()
                        take['reason'] = 'inconsistent'
                    takes.append(take)
                self._last = {'wheel': wheel, 'reason': take['reason'], 'taps': take.get('taps')}
        finally:
            with self._lock:
                self._busy = False

    def snapshot(self):
        with self._lock:
            wheels = {
                wheel: {'take_count': len(takes), 'peak_hz': round(median(t['peak_hz'] for t in takes)),
                        'trace': takes[-1]['trace']}
                for wheel, takes in self._wheels.items()
            }
            compared = {wheel: value['peak_hz'] for wheel, value in wheels.items() if value['take_count'] == 2}
            pairs = [(a, b) for i, a in enumerate(compared) for b in list(compared)[i + 1:]
                     if _relative_gap(compared[a], compared[b]) > .25]
            return {'active': self._active, 'busy': self._busy, 'wheel': self._wheel() if self._active else None,
                    'wheels': wheels, 'last_take': self._last,
                    'comparison': {'count': len(compared), 'differences': pairs}}
