"""Car Check: one dashboard photo -> one label from a fixed list -> our own advice.

The vision model only classifies. Urgency and advice come from ADVICE below, never from
generated text (design principle 3 in docs/BUCKL_MOSAICO_ARCHITECTURE.md).
"""
import json
import os
import re
from pathlib import Path

LABELS = ('oil', 'battery', 'temperature', 'check_engine', 'brake', 'tyre_pressure', 'unreadable')
URGENCY = {'monitor': 'Monitor', 'soon': 'Book service soon', 'stop': 'Stop safely now'}

ADVICE = {
    'temperature': ('Possible engine overheating', 'stop',
                    'Pull over and switch off the engine. Let it cool for at least 30 minutes. Check the coolant '
                    'tank and top up to the MAX line if it is low. If the light comes back on, do not drive on.'),
    'battery': ('Possible battery or charging fault', 'soon',
                'Switch off extras such as the air conditioning and the radio. Drive to a workshop soon, without '
                'switching the engine off on the way. Have the battery and alternator tested.'),
    'oil': ('Possible low oil pressure', 'stop',
            'Pull over when it is safe and switch off the engine. Check the oil level once the engine has cooled. '
            'Do not drive on if the light stays on.'),
    'check_engine': ('Possible engine fault', 'soon',
                     'If the light is steady, drive gently and book a check soon. If it flashes or the car shakes, '
                     'pull over when safe and get help.'),
    'brake': ('Possible brake system warning', 'stop',
              'Check the handbrake is fully released. If the light stays on, pull over when safe. Brakes may not '
              'work fully: do not drive on until checked.'),
    'tyre_pressure': ('Possible low tyre pressure', 'soon',
                      'Slow down and check all four tyres at the next petrol station. Inflate to the pressure on the '
                      'driver door sticker. A flat or damaged tyre needs changing before you drive on.'),
}

PROMPT = ('You are looking at a photo of a car dashboard warning light or icon. Classify it as exactly one of: '
          + ', '.join(LABELS) + '. If no warning light is clearly visible, answer unreadable. '
          'Reply with JSON only: {"label": "<one label>"}')


def parse_label(text: str) -> str:
    try:
        text = text[:2000]
        label = json.loads(re.search(r'\{[^{}]{0,300}\}', text).group(0)).get('label', '')
    except (AttributeError, ValueError):
        label = text
    label = str(label).strip().lower().replace(' ', '_').replace('-', '_')
    return label if label in LABELS else 'unreadable'


def finding_for(label: str) -> dict:
    if label not in ADVICE:
        return {'label': 'unreadable', 'readable': False,
                'advice': 'I could not see a warning light clearly. Hold the camera closer, keep it steady and try again.'}
    title, urgency, advice = ADVICE[label]
    return {'label': label, 'readable': True, 'title': title, 'urgency': urgency,
            'urgency_label': URGENCY[urgency], 'advice': advice,
            'disclaimer': 'A possible cause, not a diagnosis. Get the car checked by a mechanic.'}


class AnthropicClassifier:
    """Claude vision on the Anthropic API. Credentials: ANTHROPIC_API_KEY (or an `ant auth login` profile)."""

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
            model=self.model,
            max_tokens=2000,                       # thinking is always on for this model; leave room
            output_config={'effort': 'low'},       # a one-label classification needs little reasoning
            messages=[{'role': 'user', 'content': [
                {'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/jpeg',
                                             'data': base64.standard_b64encode(jpeg).decode()}},
                {'type': 'text', 'text': PROMPT}]}])
        if response.stop_reason == 'refusal':
            return 'unreadable'
        return parse_label(''.join(b.text for b in response.content if b.type == 'text'))


TEMPLATES = Path(__file__).resolve().parents[2] / 'assets' / 'carcheck'


class LocalMatcher:
    """Free, offline Car Check: OpenCV shape matching against the six standard symbols on our test sheet.

    Finds the lit (strongly saturated red/amber) symbol in the frame, crops it and compares its shape with
    each reference by overlap. Weak matches return 'unreadable'. It only knows these six symbols, so it is a
    demo-grade stand-in for a vision model, and we say so.
    """
    SIZE, MIN_SCORE, MIN_MARGIN = 96, 0.32, 0.05
    TONES = {'oil': 'red', 'battery': 'red', 'temperature': 'red', 'brake': 'red',
             'check_engine': 'amber', 'tyre_pressure': 'amber'}

    def __init__(self, template_dir=TEMPLATES):
        import cv2
        import numpy as np
        self.cv2, self.np = cv2, np
        self.templates = {}
        for label in self.TONES:
            image = cv2.imread(str(template_dir / f'{label}.png'))
            shape = self.extract(image) if image is not None else None
            if shape is not None:
                self.templates[label] = shape[1]
        self.last_score = 0.0

    @property
    def ready(self):
        return len(self.templates) == len(self.TONES)

    def extract(self, bgr):
        """-> (tone, square binary mask of the lit symbol) or None."""
        cv2, np = self.cv2, self.np
        if max(bgr.shape[:2]) > 960:                     # bound compute: frames are 320x240 anyway
            f = 960 / max(bgr.shape[:2])
            bgr = cv2.resize(bgr, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
        hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
        h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
        lit = (s >= 140) & (v >= 150)                  # glowing lamps are far more saturated than skin
        masks = {'red': lit & ((h <= 10) | (h >= 168)), 'amber': lit & (h >= 14) & (h <= 36)}
        tone = max(masks, key=lambda k: int(masks[k].sum()))
        mask = masks[tone].astype(np.uint8)
        if mask.sum() < 0.0015 * mask.size:
            return None
        # merge the strokes of one symbol, keep the biggest cluster
        k = min(77, max(5, int(0.08 * max(mask.shape))))
        merged = cv2.dilate(mask, np.ones((k, k), np.uint8))
        count, labels, stats, _ = cv2.connectedComponentsWithStats(merged)
        if count < 2:
            return None
        best = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        x, y, w, hh = stats[best, :4]
        crop = mask[y:y + hh, x:x + w] * (labels[y:y + hh, x:x + w] == best)
        side = max(w, hh)
        square = np.zeros((side, side), np.uint8)
        square[(side - hh) // 2:(side - hh) // 2 + hh, (side - w) // 2:(side - w) // 2 + w] = crop
        small = cv2.resize(square * 255, (self.SIZE, self.SIZE), interpolation=cv2.INTER_AREA) > 40
        return tone, cv2.dilate(small.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)

    def classify(self, jpeg: bytes) -> str:
        cv2, np = self.cv2, self.np
        image = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        shape = self.extract(image) if image is not None else None
        self.last_score = 0.0
        if shape is None:
            return 'unreadable'
        tone, mask = shape
        scores = {label: float((mask & t).sum() / max(1, (mask | t).sum())) for label, t in self.templates.items()
                  if self.TONES[label] == tone}
        if not scores:
            return 'unreadable'
        ranked = sorted(scores.values(), reverse=True)
        label = max(scores, key=scores.get)
        self.last_score = round(scores[label], 2)
        # A wrong light is worse than "try again": refuse weak or ambiguous matches.
        margin = ranked[0] - (ranked[1] if len(ranked) > 1 else 0)
        return label if scores[label] >= self.MIN_SCORE and margin >= self.MIN_MARGIN else 'unreadable'


def make_classifier():
    """BUCKL_CARCHECK=anthropic|bedrock|local picks one. Default: a vision model if one has credentials,
    else the free offline matcher."""
    choice = os.environ.get('BUCKL_CARCHECK', '').lower()
    if choice == 'anthropic' or (not choice and os.environ.get('ANTHROPIC_API_KEY')):
        return AnthropicClassifier()
    bedrock = BedrockClassifier()
    if choice == 'bedrock' or (not choice and bedrock.ready):
        return bedrock
    return LocalMatcher()


class BedrockClassifier:
    """Calls a Claude vision model on Amazon Bedrock with the Converse API."""

    def __init__(self, model_id=None, region=None, client=None):
        self.model_id = model_id or os.environ.get('BEDROCK_VISION_MODEL_ID')
        self.region = region or os.environ.get('AWS_REGION', 'ap-southeast-1')
        self._client = client

    @property
    def ready(self):
        return bool(self.model_id and (os.environ.get('AWS_ACCESS_KEY_ID') or os.environ.get('AWS_PROFILE')
                                       or self._client))

    def client(self):
        if self._client is None:
            import boto3  # only needed when Car Check actually runs
            self._client = boto3.client('bedrock-runtime', region_name=self.region)
        return self._client

    def classify(self, jpeg: bytes) -> str:
        if not self.ready:
            raise RuntimeError('Car Check needs ANTHROPIC_API_KEY, or BEDROCK_VISION_MODEL_ID + AWS keys')
        response = self.client().converse(
            modelId=self.model_id,
            messages=[{'role': 'user', 'content': [
                {'image': {'format': 'jpeg', 'source': {'bytes': jpeg}}}, {'text': PROMPT}]}],
            inferenceConfig={'maxTokens': 30, 'temperature': 0})
        parts = response['output']['message']['content']
        return parse_label(''.join(p.get('text', '') for p in parts))
