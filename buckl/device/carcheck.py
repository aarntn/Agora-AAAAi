"""Car Check: one dashboard photo -> one label from a fixed list -> our own advice.

The vision model only classifies. Urgency and advice come from ADVICE below, never from
generated text (design principle 3 in docs/BUCKL_MOSAICO_ARCHITECTURE.md).
"""
import json
import os
import re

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
        label = json.loads(re.search(r'\{.*\}', text, re.S).group(0)).get('label', '')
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


def make_classifier():
    """BUCKL_CARCHECK=anthropic|bedrock picks one; otherwise use whichever has credentials."""
    choice = os.environ.get('BUCKL_CARCHECK', '').lower()
    if choice == 'anthropic' or (not choice and os.environ.get('ANTHROPIC_API_KEY')):
        return AnthropicClassifier()
    return BedrockClassifier()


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
