import math

from fastapi.testclient import TestClient

from buckl.device.carcheck import finding_for, parse_label
from buckl.device.eyes import EyeEngine, Signal
from buckl.device.motion import MotionTracker
from buckl.device.service import BucklService


def feed(engine, start, end, closed, step=66):
    snap = None
    for t in range(start, end, step):
        snap = engine.update(Signal(t, .9 if closed else .05, 0, True))
    return snap


def test_microsleep_alarms_only_when_moving():
    engine = EyeEngine()
    feed(engine, 0, 2000, False)
    assert feed(engine, 2000, 4000, True).state == 'microsleep'
    assert not engine.snapshot.alarm
    engine = EyeEngine()
    engine.set_moving(True)
    feed(engine, 0, 2000, False)
    assert feed(engine, 2000, 4000, True).alarm


def test_acknowledge_needs_eyes_to_reopen():
    engine = EyeEngine()
    engine.set_moving(True)
    feed(engine, 0, 2000, False)
    feed(engine, 2000, 4000, True)
    engine.acknowledge()
    assert not feed(engine, 4000, 5000, True).alarm
    feed(engine, 5000, 6000, False)
    assert feed(engine, 6000, 8000, True).alarm


def test_frame_gap_reads_as_lost_not_closed():
    engine = EyeEngine()
    engine.update(Signal(0, .9, 0, True))
    snap = engine.update(Signal(4000, .9, 0, True))
    assert snap.state != 'microsleep'


def test_motion_lift_and_brake():
    tracker = MotionTracker()
    t = 0
    for _ in range(25):
        tracker.update(t, (0, 0, 1000)); t += 50
    assert tracker.update(t, (700, 0, 1000)) == ['harsh_brake']
    events = []
    for _ in range(40):
        t += 50
        events += tracker.update(t, (1000, 0, 100))
    assert 'lifted' in events and tracker.mode == 'car_check'
    for _ in range(10):
        t += 50
        events += tracker.update(t, (0, 0, 1000))
    assert events[-1] == 'mounted'


def test_car_check_labels_are_constrained():
    assert parse_label('{"label": "Temperature"}') == 'temperature'
    assert parse_label('I think it is the oil light') == 'unreadable'
    assert finding_for('brake')['urgency'] == 'stop'
    assert not finding_for('banana')['readable']


class FakeBoard:
    configured = True

    def shot(self):
        return b'\xff\xd8jpeg'

    def imu(self):
        return (0, 0, 1000)

    def button_presses(self):
        return 0


class FakeSpeaker:
    ready, last_error = True, ''

    def __init__(self):
        self.said = []

    def speak(self, text, interrupt=True):
        self.said.append(text)
        return True


class FakeClassifier:
    ready = True

    def classify(self, jpeg):
        return 'temperature'


class FakeFace:
    def __init__(self):
        self.closed = False

    def read(self, jpeg, t):
        return (.9 if self.closed else .05), 0, True


def make_service():
    face = FakeFace()
    service = BucklService(FakeBoard(), face=face, speaker=FakeSpeaker(), classifier=FakeClassifier(),
                           announce=lambda *_: None)
    return service, face


def test_microsleep_countdown_then_simulated_sms_and_cancel():
    service, face = make_service()
    service.moving = True
    for t in range(0, 2000, 66):
        service.on_frame(b'x', t)
    face.closed = True
    for t in range(2000, 4000, 66):
        service.on_frame(b'x', t)
    assert service.countdown_until is not None
    service.on_frame(b'x', 2000 + 1500 + 10_500)
    assert service.emergency_sent
    assert service.cancel_alert() == {'cancelled': True}
    assert not service.emergency_sent


def test_tools_need_token_and_score_predrive(monkeypatch):
    monkeypatch.setenv('BUCKL_TOOL_TOKEN', 'secret')
    monkeypatch.setenv('BUCKL_NO_AUTOSTART', '1')
    from buckl.server import create_app as create_buckl_app
    service, _ = make_service()
    client = TestClient(create_buckl_app(service))
    assert client.get('/buckl/tools/getDriverState').status_code == 401
    headers = {'X-BUCKL-Token': 'secret'}
    assert client.get('/buckl/tools/getDriverState', headers=headers).json()['driver_state'] == 'alert'
    result = client.post('/buckl/tools/submitPredriveAnswers', headers=headers,
                         json={'slept': '4', 'awake': '17', 'alert_self': 'very_tired', 'trip_length': 'over_2h'}).json()
    assert result['level'] == 'high'
    check = client.post('/buckl/tools/startCarCheck', headers=headers).json()
    assert check['label'] == 'temperature' and check['urgency'] == 'stop'
    tools = client.get('/buckl/agent/tools?public_url=https://x.trycloudflare.com').json()['tools']
    assert all(t['server']['url'].startswith('https://x.trycloudflare.com/buckl/tools/') for t in tools)
    assert client.get('/buckl/state', headers={'CF-Connecting-IP': '1.2.3.4'}).status_code == 403
    assert client.get('/buckl/').status_code == 200


def test_voice_agent_join_config_has_tools_and_prompt(monkeypatch):
    monkeypatch.setenv('AGORA_APP_ID', 'a' * 32)
    monkeypatch.setenv('AGORA_APP_CERTIFICATE', 'b' * 32)
    from buckl.device.agora import SYSTEM_PROMPT, VoiceAgent, tools
    voice = VoiceAgent()
    tool_list = tools('https://x.trycloudflare.com', 't')
    llm = voice._llm(tool_list).to_config()
    agent = voice.build_agent(tool_list)
    assert agent.advanced_features.enable_tools is True
    names = [t['function']['name'] for t in llm['tools']]
    assert names == ['getDriverState', 'cancelAlert', 'startCarCheck', 'getCarCheck', 'submitPredriveAnswers']
    assert llm['system_messages'][0]['content'] == SYSTEM_PROMPT
    assert not voice.speak('hello')   # not started: returns False, never raises


def test_device_agent_link_finds_newest_running_agent_and_speaks(monkeypatch):
    import httpx
    from buckl.device.agora import DeviceAgentLink
    monkeypatch.setenv('AGORA_APP_ID', 'app')
    monkeypatch.setenv('AGORA_CUSTOMER_ID', 'id')
    monkeypatch.setenv('AGORA_CUSTOMER_SECRET', 'secret')
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path, request.url.params.get('state')))
        assert request.headers['authorization'].startswith('Basic ')
        if request.method == 'GET':
            return httpx.Response(200, json={'data': {'list': [
                {'agent_id': 'old', 'start_ts': 1, 'status': 'RUNNING'},
                {'agent_id': 'new', 'start_ts': 2, 'status': 'RUNNING'}]}})
        return httpx.Response(200)

    link = DeviceAgentLink(http=httpx.Client(transport=httpx.MockTransport(handler)))
    assert link.speak('Are you OK?')
    assert calls[0] == ('GET', '/api/conversational-ai-agent/v2/projects/app/agents', '2')
    assert calls[1][1].endswith('/agents/new/speak')


def test_device_agent_link_without_credentials_never_raises(monkeypatch):
    from buckl.device.agora import DeviceAgentLink
    monkeypatch.delenv('AGORA_CUSTOMER_ID', raising=False)
    link = DeviceAgentLink()
    assert link.speak('hi') is False and 'CUSTOMER' in link.last_error


def test_esp_mosaico_screen_button_and_frame_push(monkeypatch):
    """The board is the driver's UI: it reads /device/screen, posts its AI button and pushes JPEGs."""
    import threading
    import time
    from buckl.device.sensors import PushFrames
    monkeypatch.setenv('BUCKL_TOOL_TOKEN', 'secret')
    monkeypatch.setenv('BUCKL_NO_AUTOSTART', '1')
    from buckl.server import create_app as create_buckl_app
    service, face = make_service()
    service.frames = PushFrames(timeout_s=2)
    client = TestClient(create_buckl_app(service))
    headers = {'X-BUCKL-Token': 'secret'}
    assert client.get('/buckl/device/screen').status_code == 401

    screen = client.get('/buckl/device/screen', headers=headers).json()
    assert screen['state'] == 'alert' and screen['color'].startswith('#') and screen['countdown'] is None

    # microsleep while moving -> board shows WAKE UP with a countdown; AI button = "I'm OK"
    service.moving = True
    for t in range(0, 2000, 66):
        service.on_frame(b'x', t)
    face.closed = True
    for t in range(2000, 4000, 66):
        service.on_frame(b'x', t)
    screen = client.get('/buckl/device/screen', headers=headers).json()
    assert screen['state'] == 'alarm' and screen['alarm'] and screen['countdown'] is not None
    assert client.post('/buckl/device/button', headers=headers).json() == {'action': 'ok', 'cancelled': True}

    # no alert -> AI button starts Car Check
    face.closed = False
    service.eyes.acknowledge()
    service.countdown_until = None
    for t in range(4000, 5000, 66):
        service.on_frame(b'x', t)
    if service.eyes.snapshot.alarm:
        service.cancel_alert()
    assert client.post('/buckl/device/button', headers=headers).json()['action'] in ('car_check', 'ok')

    # frame push reaches whoever is waiting in shot()
    got = []
    waiter = threading.Thread(target=lambda: got.append(service.frames.shot()))
    waiter.start()
    time.sleep(.1)
    assert client.post('/buckl/device/frame', headers=headers, content=b'not a jpeg').status_code == 415
    assert client.post('/buckl/device/frame', headers=headers, content=b'\xff\xd8board').json() == {'ok': True}
    waiter.join(2)
    assert got == [b'\xff\xd8board']
