"""Car Walkaround: tyres (photos), dashboard (Car Check) and engine (sound + vibration) before a trip.

Same rule as Car Check (design principle 3): a classifier only picks one label from a fixed list;
urgency and advice come from the tables below, never from generated text. The engine sound check
is EXPERIMENTAL: simple, explainable rules on the board's spectrum and IMU, not a trained model,
so every result says "possible" and asks for a mechanic's check.

Why sound + vibration: research on acoustic engine-fault detection reports better results when
audio and vibration are fused (arXiv 2403.11037); commercial sound apps (Skoda Sound Analyser)
recognise only ~10 patterns. We claim less than either: a few coarse patterns.
"""
import json
import math
import os
import re
import statistics

URGENCY = {'ok': 'No action', 'monitor': 'Monitor', 'soon': 'Book service soon', 'stop': 'Do not drive until checked'}
DISCLAIMER = 'A possible cause, not a diagnosis. Get the car checked by a mechanic.'

# ---- engine sound ---------------------------------------------------------------------------
SOUND_ADVICE = {
    'engine_normal': ('Engine sounds normal', 'ok',
                      'I did not hear anything unusual. This quick check cannot find every problem.'),
    'high_squeal': ('Possible belt or brake squeal', 'soon',
                    'I hear a steady high-pitched sound. It may be a worn or loose drive belt, or brakes. '
                    'Have it checked soon, especially if it gets louder.'),
    'knocking': ('Possible knocking', 'soon',
                 'I hear repeated sharp knocks. It may be an engine or suspension problem. Drive gently and '
                 'have it checked soon. If it gets louder or a warning light comes on, stop safely.'),
    'rough_running': ('Possible rough running', 'soon',
                      'The car is shaking more than usual. The engine may be misfiring. If the engine light '
                      'flashes, stop safely and get help; otherwise book a check soon.'),
    'too_quiet': ('Could not hear the engine', 'monitor',
                  'It was too quiet to judge. Start the engine and hold me close to the bonnet, then try again.'),
}
SOUND_LABELS = tuple(SOUND_ADVICE)

# Thresholds: board microphone RMS (16-bit samples) and IMU accel (16384 = 1 g). Set from a few
# recordings on the board; untuned for real engines -> experimental.
QUIET_RMS = 1500           # median RMS below this: engine not heard
SQUEAL_HZ = 2000           # dominant peak at or above this ...
SQUEAL_SHARE = 0.5         # ... in at least half the frames, and steady (tonal), means squeal
SQUEAL_SPREAD = 0.25       # tonal: spread of those peaks under 25% of their median
KNOCK_RATIO = 2.0          # frame RMS over 2x the median ...
KNOCK_MIN = 5              # ... at least 5 separate times ...
KNOCK_REGULAR = 0.25       # ... evenly spaced (gap std under 25% of the mean gap) means knocking
ROUGH_G = 0.15             # IMU magnitude std above 0.15 g means shaking (a hand holding the board is ~0.1 g)
G = 16384.0


def sound_features(data: dict) -> dict:
    frames = data.get('frames') or []
    rms = [float(f.get('r', 0)) for f in frames]
    peaks = [float(f.get('f', 0)) for f in frames]
    mags = [math.sqrt(sum(float(v) ** 2 for v in s)) / G for s in (data.get('imu') or []) if len(s) == 3]
    median_rms = statistics.median(rms) if rms else 0.0
    high = [p for p in peaks if p >= SQUEAL_HZ]
    # separate spikes: rising edges over the threshold, and how regular their spacing is
    # (engine knocks repeat steadily; speech and bumps do not)
    starts, above = [], False
    for i, r in enumerate(rms):
        now = median_rms > 0 and r > KNOCK_RATIO * median_rms
        if now and not above:
            starts.append(i)
        above = now
    spikes = len(starts)
    gaps = [b - a for a, b in zip(starts, starts[1:])]
    regularity = round(statistics.pstdev(gaps) / statistics.mean(gaps), 2) if len(gaps) >= 2 else None
    return {
        'frames': len(frames),
        'median_rms': round(median_rms),
        'high_peak_share': round(len(high) / len(peaks), 2) if peaks else 0.0,
        'high_peak_hz': round(statistics.median(high)) if high else None,
        'high_peak_spread': round(statistics.pstdev(high) / statistics.median(high), 2) if len(high) > 1 else None,
        'spikes': spikes,
        'spike_irregularity': regularity,
        'vibration_g': round(statistics.pstdev(mags), 3) if len(mags) > 1 else 0.0,
        'peak_hz_median': round(statistics.median(peaks)) if peaks else None,
    }


def classify_sound(data: dict) -> tuple[str, dict]:
    f = sound_features(data)
    if f['frames'] < 5 or f['median_rms'] < QUIET_RMS:
        return 'too_quiet', f
    if (f['high_peak_share'] >= SQUEAL_SHARE and f['high_peak_spread'] is not None
            and f['high_peak_spread'] <= SQUEAL_SPREAD):
        return 'high_squeal', f
    if f['spikes'] >= KNOCK_MIN and f['spike_irregularity'] is not None and f['spike_irregularity'] <= KNOCK_REGULAR:
        return 'knocking', f
    if f['vibration_g'] >= ROUGH_G:
        return 'rough_running', f
    return 'engine_normal', f


def sound_finding(label: str, features: dict) -> dict:
    title, urgency, advice = SOUND_ADVICE[label]
    return {'label': label, 'title': title, 'urgency': urgency, 'urgency_label': URGENCY[urgency],
            'advice': advice, 'features': features, 'experimental': True, 'disclaimer': DISCLAIMER}


# ---- tyres ----------------------------------------------------------------------------------
TYRE_POSITIONS = ('front_left', 'front_right', 'rear_left', 'rear_right')
TYRE_ADVICE = {
    'tyre_ok': ('Tyre looks OK', 'ok', 'This tyre looks fine in the photo. Check the pressure at the petrol station.'),
    'low_or_flat': ('Possible low or flat tyre', 'stop',
                    'This tyre may be low or flat. Do not drive on it: inflate it to the pressure on the driver '
                    'door sticker, or change to the spare.'),
    'worn_tread': ('Possible worn tread', 'soon',
                   'The tread may be worn. Grip in rain is poor on worn tyres. Have it checked and replaced soon.'),
    'damaged': ('Possible tyre damage', 'stop',
                'I may see a cut, bulge or object in the tyre. Do not drive on it at speed; have it checked now.'),
    'unreadable': ('Could not see the tyre', 'monitor',
                   'I could not see the tyre clearly. Hold me about half a metre away, facing the tread, and try again.'),
}
TYRE_LABELS = tuple(TYRE_ADVICE)
TYRE_PROMPT = ('You are looking at a photo of one car tyre. Classify it as exactly one of: '
               + ', '.join(TYRE_LABELS) + '. Use low_or_flat if the sidewall bulges at the bottom or it looks '
               'deflated, worn_tread if the tread grooves look shallow or bald, damaged for a cut, bulge or '
               'embedded object, unreadable if no tyre is clearly visible. Reply with JSON only: {"label": "<one label>"}')


def parse_tyre_label(text: str) -> str:
    try:
        label = json.loads(re.search(r'\{[^{}]{0,300}\}', text[:2000]).group(0)).get('label', '')
    except (AttributeError, ValueError):
        label = text
    label = str(label).strip().lower().replace(' ', '_').replace('-', '_')
    return label if label in TYRE_LABELS else 'unreadable'


class TyreClassifier:
    """Claude vision (ANTHROPIC_API_KEY). Without a key, tyres are photographed but not judged."""

    def __init__(self, model=None, client=None):
        self.model = model or os.environ.get('BUCKL_CLAUDE_MODEL', 'claude-opus-5-5')
        self._client = client

    @property
    def ready(self):
        return bool(self._client or os.environ.get('ANTHROPIC_API_KEY'))

    def classify(self, jpeg: bytes) -> str:
        import base64

        import anthropic
        client = self._client or anthropic.Anthropic()
        response = client.messages.create(
            model=self.model, max_tokens=2000, output_config={'effort': 'low'},
            messages=[{'role': 'user', 'content': [
                {'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/jpeg',
                                             'data': base64.standard_b64encode(jpeg).decode()}},
                {'type': 'text', 'text': TYRE_PROMPT}]}])
        if response.stop_reason == 'refusal':
            return 'unreadable'
        return parse_tyre_label(''.join(b.text for b in response.content if b.type == 'text'))


def tyre_finding(position: str, label: str | None) -> dict:
    if label is None:
        # No vision key (ANTHROPIC_API_KEY): show the photo and give the driver a by-eye checklist.
        return {'position': position, 'label': 'not_checked', 'title': 'Photo taken', 'urgency': 'monitor',
                'urgency_label': 'Check by eye',
                'advice': 'Look at the photo and the tyre: no bulges or cuts on the side, no nails, tread not worn '
                          'down to the wear bars, and it should not look flat. Check the pressure at the next '
                          'petrol station.'}
    title, urgency, advice = TYRE_ADVICE[label]
    return {'position': position, 'label': label, 'title': title, 'urgency': urgency,
            'urgency_label': URGENCY[urgency], 'advice': advice, 'disclaimer': DISCLAIMER}


# ---- summary --------------------------------------------------------------------------------
ORDER = {'ok': 0, 'monitor': 1, 'soon': 2, 'stop': 3}


def summarise(walk: dict) -> dict:
    """Worst urgency across all checks, plus one short sentence per problem."""
    items = list(walk.get('tyres', {}).values())
    if walk.get('dashboard'):
        items.append(walk['dashboard'])
    if walk.get('sound'):
        items.append(walk['sound'])
    worst = max((ORDER.get(i.get('urgency', 'monitor'), 1) for i in items), default=0)
    level = next(k for k, v in ORDER.items() if v == worst)
    problems = [f"{i.get('position', '').replace('_', ' ')} {i['title']}".strip()
                for i in items if ORDER.get(i.get('urgency'), 1) >= 2]
    done = {'tyres': len(walk.get('tyres', {})), 'dashboard': bool(walk.get('dashboard')),
            'engine': bool(walk.get('sound'))}
    verdict = {'ok': 'All checks look fine.', 'monitor': 'Mostly fine; some checks need another look.',
               'soon': 'Drive gently and book a check soon.', 'stop': 'Do not drive until this is checked.'}[level]
    return {'level': level, 'urgency_label': URGENCY[level], 'verdict': verdict, 'problems': problems, 'done': done}
