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
    assert names == ['getDriverState', 'cancelAlert', 'startCarCheck', 'reportWarningLight', 'getCarCheck', 'getTripContext', 'setDriverLanguage', 'startWalkaround', 'checkTyre', 'checkDashboard', 'listenEngine', 'getWalkaround', 'startTrip', 'endTrip', 'submitPredriveAnswers']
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


def test_driver_journey_on_the_board(monkeypatch):
    """predrive -> ready -> driving (microsleep, I'm OK, Car Check) -> summary -> new trip, all from the board."""
    import threading
    import time
    from buckl.device.sensors import PushFrames
    monkeypatch.setenv('BUCKL_TOOL_TOKEN', 'tool')
    monkeypatch.setenv('BUCKL_DEVICE_TOKEN', 'board')
    monkeypatch.setenv('BUCKL_NO_AUTOSTART', '1')
    from buckl.server import create_app as create_buckl_app
    service, face = make_service()
    service.frames = PushFrames(timeout_s=2)
    client = TestClient(create_buckl_app(service))
    board, tool = {'X-BUCKL-Device-Token': 'board'}, {'X-BUCKL-Token': 'tool'}
    screen = lambda: client.get('/buckl/device/screen', headers=board).json()
    press = lambda: client.post('/buckl/device/button', headers=board).json()

    # the Agora tool token must not open the board endpoints
    assert client.get('/buckl/device/screen', headers={'X-BUCKL-Device-Token': 'tool'}).status_code == 401
    assert screen()['state'] == 'predrive'

    # pre-drive by voice -> verdict on the board
    client.post('/buckl/tools/submitPredriveAnswers', headers=tool,
                json={'slept': '4', 'awake': '17', 'alert_self': 'very_tired', 'trip_length': 'over_2h'})
    s = screen()
    assert s['state'] == 'ready' and s['level'] == 'high' and s['title'] == "DON'T DRIVE"

    # AI button starts the trip; motion follows the trip
    assert press()['action'] == 'start_trip' and service.moving
    for t in range(0, 2000, 66):
        service.on_frame(b'x', t)
    face.closed = True
    for t in range(2000, 4000, 66):
        service.on_frame(b'x', t)
    s = screen()
    assert s['state'] == 'alarm' and s['countdown'] is not None and s['hint'] == 'Tap: I am OK'
    # a misheard "we've arrived" must not silence the alarm
    refused = client.post('/buckl/tools/endTrip', headers=tool).json()
    assert refused['ended'] is False and refused['reason'] == 'alert_active' and screen()['state'] == 'alarm'
    assert press() == {'action': 'ok', 'cancelled': True}

    face.closed = False
    for t in range(4000, 5000, 66):
        service.on_frame(b'x', t)
    assert press()['action'] == 'car_check'

    # agent ends the trip -> summary counts this trip's events
    summary = client.post('/buckl/tools/endTrip', headers=tool).json()['summary']
    assert summary['microsleep'] == 1 and summary['alerts'] >= 1 and summary['predrive'] == 'high'
    assert screen()['state'] == 'summary' and not service.moving
    assert press()['action'] == 'new_trip' and screen()['state'] == 'predrive'

    # frame push: JPEG only, size-capped, delivered to whoever waits in shot()
    got = []
    waiter = threading.Thread(target=lambda: got.append(service.frames.shot()))
    waiter.start()
    time.sleep(.1)
    assert client.post('/buckl/device/frame', headers=board, content=b'not a jpeg').status_code == 415
    assert client.post('/buckl/device/frame', headers=board, content=b'\xff\xd8' + b'0' * (600 * 1024)).status_code == 413
    assert client.post('/buckl/device/frame', headers=board, content=b'\xff\xd8board').json() == {'ok': True}
    waiter.join(2)
    assert got == [b'\xff\xd8board']


def test_anthropic_car_check_classifier_parses_label_and_refusal():
    from types import SimpleNamespace as NS
    from buckl.device.carcheck import AnthropicClassifier

    class FakeMessages:
        def __init__(self, reply, stop='end_turn'):
            self.reply, self.stop, self.kwargs = reply, stop, None

        def create(self, **kwargs):
            self.kwargs = kwargs
            return NS(stop_reason=self.stop, content=[NS(type='thinking', thinking=''), NS(type='text', text=self.reply)])

    messages = FakeMessages('{"label": "battery"}')
    classifier = AnthropicClassifier(client=NS(messages=messages))
    assert classifier.ready and classifier.classify(b'\xff\xd8x') == 'battery'
    assert messages.kwargs['model'] == 'claude-opus-5-5'
    assert messages.kwargs['messages'][0]['content'][0]['source']['media_type'] == 'image/jpeg'
    refused = AnthropicClassifier(client=NS(messages=FakeMessages('', stop='refusal')))
    assert refused.classify(b'\xff\xd8x') == 'unreadable'


def test_demo_pages_preview_and_preflight(monkeypatch):
    monkeypatch.setenv('BUCKL_NO_AUTOSTART', '1')
    monkeypatch.setenv('BUCKL_DEVICE_TOKEN', 'board')
    monkeypatch.delenv('BUCKL_PUBLIC_URL', raising=False)
    from buckl.server import create_app as create_buckl_app
    service, _ = make_service()
    client = TestClient(create_buckl_app(service))
    for page in ('/buckl/board', '/buckl/carcheck-sheet', '/buckl/preflight'):
        assert client.get(page).status_code == 200
        assert client.get(page, headers={'CF-Connecting-IP': '1.2.3.4'}).status_code == 403
    # the preview reads the same screen JSON but does not count as the board being online
    assert client.get('/buckl/board/screen').json()['state'] == 'predrive'
    assert client.get('/buckl/state').json()['board']['online'] is False
    assert client.post('/buckl/board/press').json()['action'] == 'start_trip'
    client.get('/buckl/device/screen', headers={'X-BUCKL-Device-Token': 'board'})
    assert client.get('/buckl/state').json()['board']['online'] is True
    report = client.get('/buckl/preflight.json').json()
    names = {c['name']: c for c in report['checks']}
    assert names['Board screen link']['ok'] and not names['Tunnel reaches the tools']['ok']
    assert report['ready'] is False and names['Tunnel reaches the tools']['fix']


def test_local_controls_refuse_cross_site_posts(monkeypatch):
    monkeypatch.setenv('BUCKL_NO_AUTOSTART', '1')
    from buckl.server import create_app as create_buckl_app
    service, _ = make_service()
    client = TestClient(create_buckl_app(service))
    evil = {'Origin': 'https://evil.example', 'Sec-Fetch-Site': 'cross-site'}
    assert client.post('/buckl/board/press', headers=evil).status_code == 403
    assert client.post('/buckl/acknowledge', headers={'Origin': 'https://evil.example'}).status_code == 403
    assert client.post('/buckl/board/press', headers={'Origin': 'http://localhost:8000',
                                                     'Sec-Fetch-Site': 'same-origin'}).status_code == 200


def test_free_offline_car_check_and_agent_vision_route(monkeypatch):
    import cv2
    import numpy as np
    from buckl.device.carcheck import TEMPLATES, LocalMatcher, make_classifier
    for key in ('ANTHROPIC_API_KEY', 'BUCKL_CARCHECK', 'BEDROCK_VISION_MODEL_ID'):
        monkeypatch.delenv(key, raising=False)
    matcher = make_classifier()
    assert isinstance(matcher, LocalMatcher) and matcher.ready          # no keys -> free matcher

    def framed(label, scale=.5):
        icon = cv2.imread(str(TEMPLATES / f'{label}.png'))
        icon = cv2.resize(icon, None, fx=scale * 640 / icon.shape[1], fy=scale * 640 / icon.shape[1])
        frame = np.full((480, 640, 3), 25, np.uint8)
        frame[60:60 + icon.shape[0], 100:100 + icon.shape[1]] = icon
        return cv2.imencode('.jpg', frame)[1].tobytes()

    for label in LocalMatcher.TONES:
        assert matcher.classify(framed(label)) == label
    assert matcher.classify(cv2.imencode('.jpg', np.full((480, 640, 3), 25, np.uint8))[1].tobytes()) == 'unreadable'

    # Agora route: the Agent Studio agent names the light; advice still comes from our table
    monkeypatch.setenv('BUCKL_TOOL_TOKEN', 'tool')
    monkeypatch.setenv('BUCKL_NO_AUTOSTART', '1')
    from buckl.server import create_app as create_buckl_app
    service, _ = make_service()
    client = TestClient(create_buckl_app(service))
    result = client.post('/buckl/tools/reportWarningLight', headers={'X-BUCKL-Token': 'tool'},
                         json={'label': 'brake'}).json()
    assert result['urgency'] == 'stop' and result['source'] == 'agent_vision (unverified)' and service.car_check['label'] == 'brake'
    made_up = client.post('/buckl/tools/reportWarningLight', headers={'X-BUCKL-Token': 'tool'},
                          json={'label': 'engine on fire'}).json()
    assert made_up['label'] == 'unreadable' and not made_up['readable']


def test_plan_c_board_on_claw_button_and_screen_push():
    """Board stays on Mosaico Claw: its AI button drives the journey; the laptop pushes the screen to it."""
    import httpx
    from buckl.device.screen import screen_for
    from buckl.device.sensors import Board
    service, _ = make_service()
    service.on_button(0)                       # first poll = baseline
    service.on_button(1)                       # a press
    assert service.phase == 'driving' and service.board_status()['online']
    pushed = []

    def handler(request):
        pushed.append((request.url.path, request.read()))
        return httpx.Response(200, json={'ok': True, 'drawn': False, 'reason': 'no display module'})
    board = Board('http://board', http=httpx.Client(transport=httpx.MockTransport(handler)))
    reply = board.show(screen_for(service.state(), service.car_check))
    assert pushed[0][0] == '/api/lua/buckl/screen' and b'"state"' in pushed[0][1]
    assert reply['drawn'] is False


def test_board_button_counter_anomalies_count_as_one_press_and_summary_survives_event_ring():
    service, _ = make_service()
    service.on_button(5)                       # baseline
    service.on_button(9)                       # jump: one press, visible note
    assert service.phase == 'driving' and 'jumped by 4' in service.errors['button_counter']
    service.on_button(1)                       # board rebooted with one press: one press (Car Check)
    assert 'reset' in service.errors['button_counter'] and service.phase == 'driving'
    service.on_button(1)                       # no change: nothing happens
    for _ in range(80):                        # flood the 50-event ring during the trip
        service._event('tired')
    summary = service.end_trip()['summary']
    assert summary['tired'] == 80 and summary['alerts'] == 80


def test_anomalous_button_count_never_acknowledges_an_alert():
    service, face = make_service()
    service.start_trip()
    for t in range(0, 2000, 66):
        service.on_frame(b'x', t)
    face.closed = True
    for t in range(2000, 4000, 66):
        service.on_frame(b'x', t)
    assert service.countdown_until is not None
    service.on_button(3)                       # baseline
    service.on_button(7)                       # jump during alert: ignored for the safety action
    assert service.countdown_until is not None and 'during an alert' in service.errors['button_counter']
    service.on_button(8)                       # clean +1 press: "I'm OK"
    assert service.countdown_until is None


def test_trip_context_tool_gives_the_agent_this_drivers_situation(monkeypatch):
    """getTripContext: pre-drive answers, minutes driven, alerts this trip and break_due, behind the tool token."""
    import time
    monkeypatch.setenv('BUCKL_TOOL_TOKEN', 'tool')
    monkeypatch.setenv('BUCKL_NO_AUTOSTART', '1')
    from buckl.server import create_app as create_buckl_app
    service, face = make_service()
    client = TestClient(create_buckl_app(service))
    tool = {'X-BUCKL-Token': 'tool'}
    context = lambda: client.get('/buckl/tools/getTripContext', headers=tool).json()

    assert client.get('/buckl/tools/getTripContext').status_code == 401
    c = context()
    assert c['phase'] == 'predrive' and c['trip_minutes'] is None and c['break_due'] is False
    assert c['predrive_level'] == 'not done' and ':' in c['local_time']

    client.post('/buckl/tools/submitPredriveAnswers', headers=tool,
                json={'slept': '5', 'awake': '14', 'alert_self': 'bit_tired', 'trip_length': '1_2h'})
    c = context()
    assert c['predrive_answers'] == {'slept': 5.0, 'awake': 14.0, 'alert_self': 'bit_tired', 'trip_length': '1_2h'}

    client.post('/buckl/tools/startTrip', headers=tool)
    service.trip_started = time.time() - 125 * 60          # 2 h 5 min on the road
    c = context()
    assert c['phase'] == 'driving' and c['trip_minutes'] == 125 and c['break_due'] is True
    assert c['alerts_this_trip'] == {'tired': 0, 'microsleep': 0, 'harsh_brake': 0}


def test_voice_agent_speaks_malay_and_english(monkeypatch):
    """Default BUCKL_LANGUAGES: English + Bahasa Melayu via Agora ARES; en-US only falls back to Deepgram."""
    from buckl.device.agora import GREETING, SYSTEM_PROMPT, VoiceAgent
    monkeypatch.setenv('AGORA_APP_ID', 'a' * 32)
    monkeypatch.setenv('AGORA_APP_CERTIFICATE', 'b' * 32)
    monkeypatch.delenv('BUCKL_LANGUAGES', raising=False)
    agent = VoiceAgent().build_agent()
    assert agent.stt == {'vendor': 'ares'} and agent.turn_detection == {'language': ['en-US', 'ms-MY']}
    assert agent.tts['params']['language_boost'] == 'auto'
    assert 'Bahasa Melayu' in GREETING and 'Bahasa Melayu' in SYSTEM_PROMPT and 'cancelAlert' in SYSTEM_PROMPT
    monkeypatch.setenv('BUCKL_LANGUAGES', 'en-US')
    agent = VoiceAgent().build_agent()
    assert agent.stt['vendor'] == 'deepgram' and agent.turn_detection == {'language': 'en-US'}


def _listen_data(rms=6000, peak=300, spikes=0, shake=0.0, n=48):
    """Synthetic /listen reply: n frames of RMS + peak Hz, optional spikes, IMU with optional shaking (g)."""
    frames = [{'b': [100] * 32, 'r': rms, 'f': peak} for _ in range(n)]
    for i in range(spikes):
        frames[5 + i * 10]['r'] = rms * 3
    imu = [[0, 0, 16384 * (1 + (shake if i % 2 else -shake))] for i in range(n)]
    return {'ok': True, 'sample_rate': 16000, 'frames': frames, 'imu': imu}


def test_engine_sound_rules_pick_one_label_with_fixed_advice():
    from buckl.device.walkaround import SOUND_ADVICE, classify_sound, sound_finding
    assert classify_sound(_listen_data(rms=500))[0] == 'too_quiet'
    assert classify_sound(_listen_data(peak=3200))[0] == 'high_squeal'
    assert classify_sound(_listen_data(spikes=5))[0] == 'knocking'
    assert classify_sound(_listen_data(shake=0.25))[0] == 'rough_running'
    talk = _listen_data()                              # irregular loud bursts (speech, bumps): not knocking
    for i in (3, 5, 20, 22, 40):
        talk['frames'][i]['r'] = 6000 * 3
    assert classify_sound(talk)[0] != 'knocking'
    assert classify_sound(_listen_data())[0] == 'engine_normal'
    mixed = _listen_data()
    for i, f in enumerate(mixed['frames']):           # high peaks, but wandering: not a steady squeal
        f['f'] = 2000 + (i % 5) * 1500
    assert classify_sound(mixed)[0] != 'high_squeal'
    finding = sound_finding('high_squeal', {})
    assert finding['advice'] == SOUND_ADVICE['high_squeal'][2] and finding['experimental'] is True
    assert 'Possible' in finding['title']


def test_car_walkaround_by_tool_and_by_tap(monkeypatch):
    """startWalkaround -> 4 tyres -> dashboard -> engine -> verdict; the board screen follows; a tap runs a step."""
    monkeypatch.setenv('BUCKL_TOOL_TOKEN', 'tool')
    monkeypatch.setenv('BUCKL_NO_AUTOSTART', '1')
    monkeypatch.delenv('ANTHROPIC_API_KEY', raising=False)
    from buckl.device.screen import screen_for
    from buckl.server import create_app as create_buckl_app
    service, _ = make_service()
    service.board.listen = lambda ms=4000: _listen_data(peak=3200)
    client = TestClient(create_buckl_app(service))
    tool = {'X-BUCKL-Token': 'tool'}
    post = lambda name, **body: client.post(f'/buckl/tools/{name}', headers=tool, json=body or None).json()

    assert client.post('/buckl/tools/startWalkaround').status_code == 401
    assert post('startWalkaround')['started'] is True
    s = screen_for(service.state())
    assert s['title'] == 'CAR WALKAROUND' and 'front left' in s['line'] and s['verdict'].startswith('Tyres 0/4')

    # without a vision key the tyre is photographed, not judged (honest)
    first = post('checkTyre', position='front_left')
    assert first['label'] == 'not_checked' and first['remaining'][0] == 'front_right'
    service.tyre_classifier = type('T', (), {'ready': True, 'classify': lambda self, j: 'worn_tread'})()
    for position in ('front_right', 'rear_left'):
        assert post('checkTyre', position=position)['label'] == 'worn_tread'
    # a tap runs the current step (last tyre), in a background thread
    assert service.press_button()['action'] == 'walkaround_tyres'
    import time
    for _ in range(50):
        if len(service.walkaround['tyres']) == 4:
            break
        time.sleep(.02)
    assert service.walkaround['step'] == 'dashboard'

    assert post('checkDashboard')['label'] == 'temperature'
    engine = post('listenEngine')
    assert engine['label'] == 'high_squeal' and engine['experimental'] is True
    report = client.get('/buckl/tools/getWalkaround', headers=tool).json()
    assert report['step'] == 'done' and report['summary']['level'] == 'stop'      # temperature light: stop
    assert any('squeal' in p for p in report['summary']['problems'])
    s = screen_for(service.state())
    assert s['title'] == 'CAR CHECKED' and s['color'] == '#C81E1E' and s['hint'] == 'Tap: start trip'
    assert service.press_button()['action'] == 'start_trip'
    # after the trip the board shows the trip summary, not the old walkaround
    assert service.walkaround is None
    service.end_trip()
    assert screen_for(service.state())['title'] == 'TRIP DONE'


def test_buckl_speaks_its_own_alerts_in_the_drivers_language(monkeypatch):
    """setDriverLanguage ms -> the microsleep alert is spoken in Bahasa Melayu; en switches back."""
    monkeypatch.setenv('BUCKL_TOOL_TOKEN', 'tool')
    monkeypatch.setenv('BUCKL_NO_AUTOSTART', '1')
    from buckl.server import create_app as create_buckl_app
    service, face = make_service()
    client = TestClient(create_buckl_app(service))
    tool = {'X-BUCKL-Token': 'tool'}
    assert client.post('/buckl/tools/setDriverLanguage', json={'language': 'ms'}).status_code == 401
    assert client.post('/buckl/tools/setDriverLanguage', headers=tool, json={'language': 'ms'}).json() == {'language': 'ms'}
    assert client.get('/buckl/tools/getTripContext', headers=tool).json()['driver_language'] == 'ms'
    service.moving = True
    for t in range(0, 2000, 66):
        service.on_frame(b'x', t)
    face.closed = True
    for t in range(2000, 4000, 66):
        service.on_frame(b'x', t)
    import time
    time.sleep(.1)                                   # say() runs in a thread
    assert any(line.startswith('Anda tutup mata') for line in service.speaker.said)
    service.set_language('en')
    assert service.line('go') == "Let's go. I'll keep an eye on you."


def test_board_screen_follows_the_drivers_language():
    from buckl.device.screen import screen_for
    service, face = make_service()
    assert screen_for(service.state())['title'] == 'PRE-DRIVE CHECK'
    service.set_language('ms')
    s = screen_for(service.state())
    assert s['title'] == 'SEMAKAN AWAL' and s['hint'] == 'Sentuh: langkau & mula'
    service.start_trip()
    service.moving = True
    for t in range(0, 2000, 66):
        service.on_frame(b'x', t)
    face.closed = True
    for t in range(2000, 4000, 66):
        service.on_frame(b'x', t)
    s = screen_for(service.state())
    assert s['title'] == 'BANGUN' and s['line'].startswith('Cakap "saya okay"') and s['hint'] == 'Sentuh: saya okay'
    assert all(ch.isascii() for key in ('title', 'line', 'hint') for ch in s[key])   # board font is ASCII only

def test_local_walkaround_and_alert_language(monkeypatch):
    monkeypatch.setenv('BUCKL_NO_AUTOSTART', '1')
    from buckl.server import create_app
    monkeypatch.delenv('ANTHROPIC_API_KEY', raising=False)
    service, _ = make_service()
    service.board.listen = lambda ms=4000: _listen_data(peak=3200)
    client = TestClient(create_app(service))
    assert client.post('/buckl/walkaround/start', headers={'Origin': 'https://example.com'}).status_code == 403
    assert client.post('/buckl/walkaround/next').status_code == 409
    assert client.post('/buckl/walkaround/start').json()['started']
    for _ in range(4):
        assert client.post('/buckl/walkaround/next').status_code == 200
    state = client.get('/buckl/state').json()
    assert state['walkaround']['summary']['done']['tyres'] == 4
    assert state['walkaround']['step'] == 'dashboard'
    assert client.post('/buckl/walkaround/next').json()['label'] == 'temperature'
    assert client.get('/buckl/state').json()['walkaround']['step'] == 'engine'
    assert client.post('/buckl/walkaround/next').json()['experimental'] is True
    assert client.get('/buckl/state').json()['walkaround']['step'] == 'done'
    assert client.post('/buckl/language/ms').json() == {'language': 'ms'}
    assert client.post('/buckl/language/fr').status_code == 404
    client.post('/buckl/trip/start')
    assert client.post('/buckl/walkaround/start').status_code == 409
    assert client.post('/buckl/walkaround/next').status_code == 409

def test_standalone_vehicle_checks_do_not_start_a_walkaround(monkeypatch):
    monkeypatch.setenv('BUCKL_NO_AUTOSTART', '1')
    monkeypatch.delenv('ANTHROPIC_API_KEY', raising=False)
    from buckl.server import create_app
    service, _ = make_service()
    service.board.listen = lambda ms=4000: _listen_data(peak=3200)
    client = TestClient(create_app(service))
    assert client.post('/buckl/car-check/tyre/front_left', headers={'Origin': 'https://example.com'}).status_code == 403
    tyre = client.post('/buckl/car-check/tyre/front_left').json()
    assert tyre['position'] == 'front_left' and tyre['label'] == 'not_checked'
    assert client.post('/buckl/car-check/tyre/invalid').status_code == 422
    engine = client.post('/buckl/car-check/engine').json()
    assert engine['experimental'] and engine['label'] == 'high_squeal'
    assert service.walkaround is None
    service.start_trip()
    assert client.post('/buckl/car-check/engine').status_code == 409


def test_tyre_check_falls_back_to_laptop_camera_shows_photo_and_speaks(monkeypatch):
    """Board offline -> laptop camera; the photo is served back for the result card; Kopilot reads the result."""
    import time
    monkeypatch.setenv('BUCKL_NO_AUTOSTART', '1')
    monkeypatch.delenv('ANTHROPIC_API_KEY', raising=False)
    from buckl.server import create_app
    service, _ = make_service()
    service.frames = type('Webcam', (), {'shot': lambda self: b'\xff\xd8laptop'})()
    client = TestClient(create_app(service))
    assert client.get('/buckl/car-check/photo').status_code == 404
    tyre = client.post('/buckl/car-check/tyre/rear_left').json()
    assert tyre['camera'] == 'laptop' and tyre['photo'] is True        # board never polled -> offline
    photo = client.get('/buckl/car-check/photo')
    assert photo.status_code == 200 and photo.content == b'\xff\xd8laptop'
    assert photo.headers['cache-control'] == 'no-store'
    service.board_seen['imu'] = time.time()                             # board online -> board camera
    assert client.post('/buckl/car-check/tyre/rear_left').json()['camera'] == 'board'
    time.sleep(.1)
    assert any(line.startswith('rear left: Photo taken') for line in service.speaker.said)

def test_tyre_tap_records_repeatable_wheels_and_rejects_motion(monkeypatch):
    monkeypatch.setenv('BUCKL_NO_AUTOSTART', '1')
    from buckl.server import create_app
    from buckl.device.screen import screen_for
    service, _ = make_service()
    moving = True
    peak = 800

    def listen(ms, mode):
        assert ms == 6000 and mode == 'tyre'
        frames = [{'r': 180, 'f': 0, 'b': [0] * 32} for _ in range(60)]
        for i in (12, 26, 41):
            frames[i] = {'r': 2200, 'f': peak, 'b': [20] * 32}
        imu = [[0, 0, 16384] for _ in frames]
        if moving:
            imu[20] = [10000, 0, 16384]
        return {'frames': frames, 'imu': imu, 'ms': ms}

    service.board.listen = listen
    client = TestClient(create_app(service))
    assert client.post('/buckl/tyre-tap/start', headers={'Origin': 'https://example.com'}).status_code == 403
    assert client.post('/buckl/tyre-tap/start').json()['wheel'] == 'front_left'
    assert screen_for(service.state())['title'] == 'TYRE TAP'
    rejected = client.post('/buckl/tyre-tap/take').json()
    assert rejected['last_take']['reason'] == 'board_moved' and rejected['wheels'] == {}
    moving = False
    first = client.post('/buckl/tyre-tap/take').json()
    assert first['wheels']['front_left']['take_count'] == 1 and first['wheel'] == 'front_left'
    assert len(first['wheels']['front_left']['trace']) == 24
    peak = 1100
    inconsistent = client.post('/buckl/tyre-tap/take').json()
    assert inconsistent['last_take']['reason'] == 'inconsistent'
    assert inconsistent['wheels']['front_left']['take_count'] == 1
    peak = 800
    client.post('/buckl/tyre-tap/take')
    assert client.post('/buckl/tyre-tap/take').json()['wheel'] == 'front_right'
    peak = 1200
    import time
    assert service.press_button()['action'] == 'tyre_tap_capture'
    for _ in range(100):
        if 'front_right' in service.tyre_tap.snapshot()['wheels']:
            break
        time.sleep(.01)
    second = client.post('/buckl/tyre-tap/take').json()
    assert second['comparison']['differences'] == [['front_left', 'front_right']]
    client.post('/buckl/tyre-tap/finish')
    assert not service.state()['tyre_tap']['active']
    service.start_trip()
    assert client.post('/buckl/tyre-tap/start').status_code == 409
