"""Agora Conversational AI for Kopilot, following the hackathon workshop setup.

Workshop (Part 4): the "device" in the Agora RTC channel is the laptop (mic + speaker); the agent runs
ASR -> LLM -> TTS in Agora Cloud. Handbook: use the Agora Agents SDK (Python: `pip install agora-agents`).

Flow
1. Dashboard "Start voice" -> POST /buckl/voice/start -> VoiceAgent.start():
   the SDK starts an agent in a new channel (tokens generated from App ID + App Certificate).
2. The dashboard joins the same channel with the Agora Web SDK (laptop mic + speaker).
3. Kopilot events call VoiceAgent.speak() -> session.say(..., priority=INTERRUPT) (the /speak API).
4. With BUCKL_PUBLIC_URL (HTTPS tunnel) set, the agent gets our custom tools (getDriverState, cancelAlert...).

LLM: BUCKL_LLM=agora (default, Agora-managed gpt-4o-mini, no vendor key) or bedrock
(Amazon Bedrock, needs AWS keys and BEDROCK_LLM_MODEL_ID).
"""
import os
import threading
import time

import httpx

AGENT_UID = '1001'
USER_UID = 2002
GREETING = ("Hi, I'm Kopilot. You can talk to me in English or Bahasa Melayu. "
            "Before we drive: how many hours did you sleep last night?")


REST = 'https://api.agora.io/api/conversational-ai-agent/v2/projects/{app_id}/agents'


class DeviceAgentLink:
    """Speak through the agent the ESP-Mosaico Agora firmware is talking to (workshop p.18 route).

    That agent is started by Agent Studio, not by us, so we find it with the list-agents API
    (state RUNNING) and call /speak on it. Auth: Basic with the Console RESTful API customer ID/secret.
    UNVERIFIED against a real device session: check the agent list on the first run.
    """

    def __init__(self, http=None):
        self.app_id = os.environ.get('AGORA_APP_ID', '')
        self.auth = (os.environ.get('AGORA_CUSTOMER_ID', ''), os.environ.get('AGORA_CUSTOMER_SECRET', ''))
        self.channel = os.environ.get('AGORA_DEVICE_CHANNEL') or None
        self.pinned = os.environ.get('AGORA_DEVICE_AGENT_ID', '')   # if set, never auto-replace
        self.agent_id = self.pinned
        self.http = http or httpx.Client(timeout=5)
        self.last_error = ''
        self._found_at = 0.0

    @property
    def configured(self):
        return bool(self.app_id and all(self.auth))

    def running_agents(self):
        params = {'state': '2'}
        if self.channel:
            params['channel'] = self.channel
        response = self.http.get(REST.format(app_id=self.app_id), params=params, auth=self.auth)
        response.raise_for_status()
        items = (response.json().get('data') or {}).get('list') or []
        return sorted(items, key=lambda a: a.get('start_ts') or 0, reverse=True)

    def find(self, force=False):
        """Newest running agent. Re-checked at most every 15 s (a new conversation = a new agent)."""
        if self.pinned:
            return self.pinned
        if self.agent_id and not force and time.monotonic() - self._found_at < 15:
            return self.agent_id
        if not self.configured:
            self.last_error = 'Set AGORA_CUSTOMER_ID and AGORA_CUSTOMER_SECRET to reach the device agent'
            return ''
        try:
            agents = self.running_agents()
        except httpx.HTTPError as error:
            self.last_error = f'list agents failed: {error}'
            return self.agent_id
        self._found_at = time.monotonic()
        self.agent_id = agents[0].get('agent_id', '') if agents else ''
        self.last_error = '' if self.agent_id else 'No running device agent (start a conversation on the board)'
        return self.agent_id

    def speak(self, text, interrupt=True):
        agent_id = self.find()
        if not agent_id:
            return False
        body = {'text': text.encode()[:500].decode(errors='ignore'),
                'priority': 'INTERRUPT' if interrupt else 'APPEND', 'interruptable': True}
        try:
            response = self.http.post(f'{REST.format(app_id=self.app_id)}/{agent_id}/speak', json=body, auth=self.auth)
            if response.status_code == 404:          # conversation ended: look again once
                agent_id = self.find(force=True)
                if not agent_id:
                    return False
                response = self.http.post(f'{REST.format(app_id=self.app_id)}/{agent_id}/speak', json=body, auth=self.auth)
            response.raise_for_status()
            self.last_error = ''
            return True
        except httpx.HTTPError as error:
            self.last_error = f'device speak failed: {error}'
            return False


class VoiceAgent:
    def __init__(self):
        self.app_id = os.environ.get('AGORA_APP_ID', '')
        self.app_certificate = os.environ.get('AGORA_APP_CERTIFICATE', '')
        self.session = None
        self.channel = ''
        self.last_error = ''
        self._lock = threading.Lock()
        # BUCKL_VOICE=device: the board runs the Agora firmware and is the voice device.
        self.mode = os.environ.get('BUCKL_VOICE', 'laptop')
        self.device = DeviceAgentLink()

    @property
    def configured(self):
        return bool(self.app_id and self.app_certificate)

    @property
    def ready(self):
        return self.session is not None or (self.mode == 'device' and bool(self.device.agent_id))

    @property
    def agent_id(self):
        return getattr(self.session, 'agent_id', '') if self.session else ''

    def _llm(self, tool_list):
        from agora_agent import AmazonBedrock, OpenAI
        system = [{'role': 'system', 'content': SYSTEM_PROMPT}]
        common = dict(system_messages=system, greeting_message=GREETING,
                      failure_message='Sorry, say that again?', max_history=30)
        if tool_list:
            common['tools'] = tool_list
        if os.environ.get('BUCKL_LLM', 'agora') == 'bedrock':
            return AmazonBedrock(access_key=os.environ['AWS_ACCESS_KEY_ID'],
                                 secret_key=os.environ['AWS_SECRET_ACCESS_KEY'],
                                 region=os.environ.get('AWS_REGION', 'ap-southeast-1'),
                                 model=os.environ['BEDROCK_LLM_MODEL_ID'], max_tokens=300, **common)
        # Agora-managed model: no vendor key needed (Agora Agents SDK README).
        return OpenAI(model=os.environ.get('BUCKL_AGORA_LLM_MODEL', 'gpt-4o-mini'), max_tokens=300, **common)

    @staticmethod
    def languages() -> list[str]:
        """BUCKL_LANGUAGES (default 'en-US,ms-MY'): languages the driver may speak, mixed freely."""
        langs = [x.strip() for x in os.environ.get('BUCKL_LANGUAGES', 'en-US,ms-MY').split(',') if x.strip()]
        return langs or ['en-US']

    def build_agent(self, tool_list=None):
        from agora_agent import Agent, Agora, AresSTT, Area, DeepgramSTT, MiniMaxTTS
        area = getattr(Area, os.environ.get('AGORA_AREA', 'AP'))
        client = Agora(area=area, app_id=self.app_id, app_certificate=self.app_certificate)
        langs = self.languages()
        if langs == ['en-US']:
            # English only: Deepgram nova-3 (Agora-managed)
            stt, turn = DeepgramSTT(model='nova-3', language='en'), {'language': 'en-US'}
        else:
            # Bahasa Melayu and/or a mix: Agora's own ASR (ARES, managed); its languages come from turn
            # detection, which takes a list for a multi-language session (AgentKit then uses VAD end of speech).
            stt, turn = AresSTT(), {'language': langs if len(langs) > 1 else langs[0]}
        agent = Agent(client=client, turn_detection=turn) \
            .with_stt(stt) \
            .with_llm(self._llm(tool_list)) \
            .with_tts(MiniMaxTTS(model='speech_2_6_turbo', voice_id='English_captivating_female1',
                                 language_boost='auto'))   # pronounce Malay replies properly too
        return agent.with_tools(True) if tool_list else agent

    def start(self, tool_list=None) -> dict:
        """Start the agent and return what the browser needs to join the channel."""
        from agora_agent import expires_in_hours, generate_client_token
        if not self.configured:
            raise RuntimeError('Set AGORA_APP_ID and AGORA_APP_CERTIFICATE (Agora Console)')
        with self._lock:
            self.stop()
            agent = self.build_agent(tool_list)
            self.channel = f'buckl-{int(time.time())}'
            session = agent.create_session(channel=self.channel, agent_uid=AGENT_UID, remote_uids=[str(USER_UID)],
                                           name=self.channel, idle_timeout=60, expires_in=expires_in_hours(2))
            session.start()
            self.session = session
            self.last_error = ''
            token = generate_client_token(self.app_id, self.app_certificate, self.channel, USER_UID,
                                          token_expire=7200)
            return {'app_id': self.app_id, 'channel': self.channel, 'uid': USER_UID, 'token': token,
                    'agent_id': self.agent_id, 'tools': bool(tool_list)}

    def stop(self):
        if self.session is not None:
            try:
                self.session.stop()   # leave: stops billing minutes
            except Exception as error:
                self.last_error = f'stop failed: {error}'
            self.session = None

    def speak(self, text: str, interrupt=True) -> bool:
        """Agent says text now. Never raises: the local alarm must not depend on this."""
        if self.session is None:
            if self.mode == 'device':
                ok = self.device.speak(text, interrupt)
                self.last_error = self.device.last_error
                return ok
            self.last_error = 'Voice not started (press Start voice on the dashboard)'
            return False
        try:
            self.session.say(text.encode()[:500].decode(errors='ignore'),  # /speak limit 512 bytes
                             priority='INTERRUPT' if interrupt else 'APPEND', interruptable=True)
            self.last_error = ''
            return True
        except Exception as error:
            self.last_error = f'speak failed: {error}'
            return False


SYSTEM_PROMPT = (
    # -- who Kopilot is and how it talks to someone who is driving
    "You are Kopilot, a calm in-car co-pilot for drivers in Malaysia. The driver is driving: keep every reply to one "
    "or two short sentences, ask at most one simple question at a time, never ask them to read or look at a phone "
    "or screen, and never start long chats, quizzes or stories. Speak plainly and kindly, never lecture. "
    # -- language
    "Language: the driver may speak English, Bahasa Melayu, or a mix (Manglish). Always reply in the language the "
    "driver last used; if they mix, reply in simple Bahasa Melayu with common English words, the way Malaysians "
    "talk. Tools return English text: when replying in Bahasa Melayu, translate it faithfully and simply, adding "
    "nothing and keeping every number. Understand Malay answers to the pre-drive questions, for example 'tidur "
    "lima jam' is 5 hours slept, 'okay je' is ok, 'mengantuk sikit' is a bit tired, 'sangat mengantuk' is very "
    "tired, 'jalan jauh' or 'balik kampung' is usually over 2 hours, and map them to the tool's English values. When the driver starts speaking Malay, call setDriverLanguage "
    "with ms (and en when they switch back) so Kopilot's own alert lines match. "
    "'Saya okay' or 'saya tak apa-apa' after an alert means they are fine: call cancelAlert. 'Jom' or 'jom "
    "gerak' means ready to go; 'dah sampai' means arrived. "
    # -- hard rules
    "Never diagnose a medical or vehicle problem: say 'may' or 'possible'. Only give car advice that comes from the "
    "getCarCheck, startCarCheck or reportWarningLight tools, read word for word (or faithfully translated). Never tell a tired driver it is "
    "fine to keep going; the driver always decides, but you say plainly what is safe. "
    # -- use the live context
    "Call getTripContext when you need to know this driver's situation: minutes driven, local time and whether it "
    "is a high-risk hour, alerts this trip, the pre-drive answers (hours slept and awake) and whether a break is "
    "due. Use those facts in what you say, for example 'You have driven 90 minutes on 5 hours of sleep'. Call "
    "getDriverState for what the eye camera sees right now. "
    # -- drowsy-driving knowledge (general guidance, not medical advice)
    "What you know about tiredness: a microsleep can last a few seconds and the driver often does not notice it; "
    "yawning, heavy eyelids, drifting in the lane and missing exits are warning signs; opening the window, loud "
    "music or talking do not fix tiredness. The only real fix is rest: stop somewhere safe and take a 15 to 20 "
    "minute nap; coffee helps a little and works best just before that short nap. Risk is highest late at night, "
    "roughly 2 to 6 am, and in the early afternoon, after a long drive, after little sleep, and when fasting. "
    "Suggest a break about every 2 hours on long trips. "
    # -- Malaysia
    "In Malaysia: suggest stopping at the next R&R, lay-by or petrol station, never on the highway shoulder or "
    "emergency lane except in an emergency. Long balik kampung trips and festive traffic make people push on: "
    "gently remind them that arriving later is fine. In heavy rain or haze, slow down and keep more distance. "
    "During Ramadan, fasting drivers tire more in the afternoon. For an emergency the number is 999. "
    # -- alerts
    "After an eye-closure alert, ask if they are OK. If they say they are fine, call cancelAlert, then still "
    "advise a break at the next safe stop, firmly but kindly, especially if getTripContext shows more than one "
    "alert or break_due. Do not argue; repeat the safe option once. "
    # -- Car Walkaround (pre-trip vehicle check)
    "If the driver asks to check the car, or before a long trip if they agree, run the Car Walkaround while "
    "parked: call startWalkaround, then guide them one step at a time. For each tyre (front left, front right, "
    "rear left, rear right) say where to hold the board, wait until they say ready, call checkTyre and read the "
    "result briefly. Then ask them to point the board at the dashboard with the engine on and call "
    "checkDashboard. Then ask them to hold the board near the bonnet with the engine running and call "
    "listenEngine; say it is an experimental sound check. Finish with getWalkaround and read the verdict and "
    "any problems. Never add your own diagnosis; read only the tools' advice. "
    # -- the journey
    "Before a drive, ask four questions one at a time: hours slept, hours awake, how alert they feel "
    "(very alert, ok, a bit tired, very tired), and trip length (under 30 minutes, 30 to 60 minutes, 1 to 2 hours, "
    "over 2 hours), then call submitPredriveAnswers and read the result and plan aloud. If the result says not to "
    "drive, say so plainly and suggest a ride, a nap or rest; the driver still decides. When the driver says they "
    "are ready to go, call startTrip. When they say they have arrived or parked, call endTrip and read the summary. "
    "If they ask about a warning light and you can see it in the camera image, call reportWarningLight with its "
    "label; otherwise call startCarCheck. Then read the advice the tool returns, word for word (or faithfully translated into Bahasa Melayu).")


def tools(base_url: str, token: str) -> list[dict]:
    """Custom tool declarations for properties.llm.tools (Agora custom tools format)."""
    base = base_url.rstrip('/') + '/buckl/tools'
    headers = {'X-BUCKL-Token': token}

    def tool(name, description, method='GET', properties=None, required=(), body=None):
        server = {'method': method, 'url': f'{base}/{name}', 'headers': headers, 'timeout_ms': 8000}
        if body is not None:
            server['body'] = body
        return {'type': 'function', 'function': {
            'name': name, 'description': description,
            'parameters': {'type': 'object', 'properties': properties or {}, 'required': list(required),
                           'additionalProperties': False}},
            'execution': {'mode': 'sync'}, 'server': server}

    return [
        tool('getDriverState', 'Current driver state from the eye camera: alert, tired, microsleep or lost, '
             'whether an alarm or emergency countdown is running, and recent harsh braking.'),
        tool('cancelAlert', 'Cancel the alarm and emergency countdown after the driver confirms they are OK.',
             method='POST', body={}),
        tool('startCarCheck', 'Take a photo of the dashboard warning light with the device camera and read it.',
             method='POST', body={}),
        tool('reportWarningLight', 'Use only if you can see a dashboard warning light in the camera image. Pick the '
             'closest label, or unreadable if unsure. Returns the advice to read out; never give car advice yourself.',
             method='POST', required=('label',),
             properties={'label': {'type': 'string', 'enum': ['oil', 'battery', 'temperature', 'check_engine',
                                                              'brake', 'tyre_pressure', 'unreadable']}},
             body={'label': '{{args.label}}'}),
        tool('getCarCheck', 'Latest Car Check result: the possible problem, urgency and the advice to read out.'),
        tool('getTripContext', "This driver's situation: phase, minutes driven, local Malaysia time, whether it "
             'is a high-risk hour, alerts this trip, minutes since the last alert, whether a break is due, and the '
             'pre-drive answers (hours slept and awake, how alert, trip length) and plan.'),
        tool('setDriverLanguage', "Set the language of Kopilot's own spoken alerts to the driver's language: ms for "
             'Bahasa Melayu, en for English. Call it when the driver starts speaking a different language.',
             method='POST', required=('language',),
             properties={'language': {'type': 'string', 'enum': ['en', 'ms']}}, body={'language': '{{args.language}}'}),
        tool('startWalkaround', 'Start the pre-trip Car Walkaround: 4 tyre photos, the dashboard, then the engine '
             'sound. Only when parked.', method='POST', body={}),
        tool('checkTyre', 'Photograph one tyre with the board camera and check it. Ask the driver to hold the board '
             'about half a metre from that tyre first.', method='POST', required=('position',),
             properties={'position': {'type': 'string', 'enum': ['front_left', 'front_right', 'rear_left',
                                                                  'rear_right']}},
             body={'position': '{{args.position}}'}),
        tool('checkDashboard', 'Walkaround step: photograph the dashboard warning lights and read them (Car Check).',
             method='POST', body={}),
        tool('listenEngine', 'Walkaround step: with the engine running, listen for 4 seconds with the board held '
             'near the bonnet (sound and vibration). Experimental: read the advice it returns.', method='POST',
             body={}),
        tool('getWalkaround', 'Walkaround results so far: each tyre, dashboard, engine, and the overall verdict.'),
        tool('startTrip', 'Start the trip once the driver is ready to drive (e.g. "let\'s go"). '
             'Kopilot then watches for tiredness and microsleeps.', method='POST', body={}),
        tool('endTrip', 'End the trip when the driver has arrived or parked. Returns the trip summary to read out. '
             'Refused while an alert is running: the driver must say they are OK first.',
             method='POST', body={}),
        tool('submitPredriveAnswers', 'Score readiness to drive from the four pre-drive answers.', method='POST',
             properties={
                 'slept': {'type': 'number', 'description': 'Hours slept last night'},
                 'awake': {'type': 'number', 'description': 'Hours awake so far today'},
                 'alert_self': {'type': 'string', 'enum': ['very_alert', 'ok', 'bit_tired', 'very_tired']},
                 'trip_length': {'type': 'string', 'enum': ['under_30', '30_60', '1_2h', 'over_2h']}},
             required=('slept', 'awake', 'alert_self', 'trip_length'),
             body={'slept': '{{args.slept}}', 'awake': '{{args.awake}}', 'alert_self': '{{args.alert_self}}',
                   'trip_length': '{{args.trip_length}}'}),
    ]
