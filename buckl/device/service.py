"""Kopilot device loop: board frames + IMU -> EyeEngine, motion, alarm, countdown, agent voice.

Safety order on a microsleep: 1) local alarm state (the dashboard page beeps), 2) agent speaks,
3) 10-second countdown, 4) SIMULATED emergency text. Voice failing never blocks 1-3.
"""
import os
import threading
import time
from datetime import datetime, timedelta, timezone

from .agora import VoiceAgent
from .carcheck import finding_for, make_classifier
from .eyes import EyeConfig, EyeEngine, Signal
from .motion import MotionTracker
from .tyre_tap import TyreTap
from . import walkaround as wa

COUNTDOWN_S = 10


def now_ms():
    return time.monotonic() * 1000


# Lines Kopilot speaks by itself (not via the LLM), in the driver's language. The agent switches it with the
# setDriverLanguage tool when the driver speaks Malay or English. Tool advice tables stay English.
LINES = {
    'microsleep': {'en': 'You closed your eyes for {n} seconds. Are you OK? Say I am OK, or I will alert your '
                         'emergency contact.',
                   'ms': 'Anda tutup mata selama {n} saat. Anda okay? Cakap saya okay, atau saya akan hubungi '
                         'kenalan kecemasan anda.'},
    'tired': {'en': 'You look tired. Take a 15-minute break at the next safe stop.',
              'ms': 'Anda nampak mengantuk. Berehat 15 minit di tempat berhenti yang selamat seterusnya.'},
    'emergency': {'en': 'I could not hear you, so I have alerted your emergency contact. Pull over when it is safe.',
                  'ms': 'Saya tidak dengar jawapan anda, jadi saya sudah maklumkan kenalan kecemasan anda. '
                        'Berhenti di tepi apabila selamat.'},
    'go': {'en': "Let's go. I'll keep an eye on you.", 'ms': 'Jom. Saya akan perhatikan anda.'},
    'new_trip': {'en': 'New trip. Before we drive: how many hours did you sleep last night?',
                 'ms': 'Perjalanan baru. Sebelum memandu: berapa jam anda tidur malam tadi?'},
    'hard_stop': {'en': 'That was a hard stop. Keep a safe distance.',
                  'ms': 'Tadi brek mengejut. Jaga jarak yang selamat.'},
    'car_check_mode': {'en': 'Car Check. Point the camera at the warning light and tap the screen.',
                       'ms': 'Semakan kereta. Halakan kamera ke lampu amaran dan sentuh skrin.'},
    'walk_done': {'en': 'Walkaround done. {verdict}', 'ms': 'Pemeriksaan kereta selesai. {verdict}'},
}
WALK_VERDICT_MS = {'ok': 'Semua nampak baik.', 'monitor': 'Kebanyakannya baik; ada yang perlu disemak semula.',
                   'soon': 'Pandu perlahan dan buat pemeriksaan di bengkel tidak lama lagi.',
                   'stop': 'Jangan memandu sehingga ini diperiksa.'}


class BucklService:
    def __init__(self, board, face=None, speaker=None, classifier=None, frame_source=None, announce=print):
        self.board, self.face = board, face
        self.frames = frame_source or board          # board, or Webcam() fallback
        self.speaker = speaker or VoiceAgent()
        self.classifier = classifier or make_classifier()
        self.announce = announce
        config = EyeConfig(max_frame_gap_ms=float(os.environ.get('BUCKL_MAX_FRAME_GAP_MS', 500)))
        self.eyes = EyeEngine(config)
        self.motion = MotionTracker()
        self.lock = threading.Lock()
        self.frame_lock = threading.Lock()
        self.audio_lock = threading.Lock()
        self.tyre_tap = TyreTap()
        self.last_jpeg: bytes | None = None
        self.moving = False                          # office demo: toggled, labelled simulated
        self.countdown_until: float | None = None
        self.emergency_sent = False
        self.events: list[dict] = []
        self.car_check: dict | None = None
        self.fps = 0.0
        self.errors = {'camera': '', 'imu': '', 'button': '', 'button_counter': '', 'screen': ''}
        self._button_seen: int | None = None
        self._last_state = 'alert'
        # Driver journey: predrive -> ready -> driving -> summary -> (new trip) predrive
        self.phase = 'predrive'
        self.predrive: dict | None = None
        self.trip_started: float | None = None
        self.trip_counts: dict[str, int] = {}     # per-trip event counts (not limited by the 50-event ring)
        self.summary: dict | None = None
        # Car Walkaround (pre-trip): tyres (photos), dashboard (Car Check), engine (sound + vibration)
        self.walkaround: dict | None = None
        self.lang = 'en'                             # language of Kopilot's own spoken lines: en | ms
        self.tyre_classifier = wa.TyreClassifier()
        self.last_photo: bytes | None = None
        self.board_seen = {'screen': 0.0, 'button': 0.0, 'frame': 0.0, 'imu': 0.0}   # last ESP-Mosaico requests
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []

    # ---- events and voice -------------------------------------------------------------------
    def _event(self, kind, **extra):
        event = {'kind': kind, 'at': datetime.now(timezone.utc).isoformat(), **extra}
        self.events = (self.events + [event])[-50:]
        if getattr(self, 'phase', None) == 'driving':
            self.trip_counts[kind] = self.trip_counts.get(kind, 0) + 1
        self.announce(f'[BUCKL] {kind} {extra or ""}')
        return event

    def line(self, key, **values):
        return LINES[key].get(self.lang, LINES[key]['en']).format(**values)

    def set_language(self, language):
        self.lang = 'ms' if str(language).lower().startswith(('ms', 'malay', 'bm', 'bahasa')) else 'en'
        return {'language': self.lang}

    def say(self, text):
        threading.Thread(target=self.speaker.speak, args=(text,), daemon=True).start()

    # ---- eyes -------------------------------------------------------------------------------
    def on_frame(self, jpeg: bytes, t: float):
        self.last_jpeg = jpeg
        if self.motion.mode == 'car_check' or self.face is None:
            return
        eye_closed, jaw_open, visible = self.face.read(jpeg, int(t))
        with self.lock:
            self.eyes.set_moving(self.moving)
            snap = self.eyes.update(Signal(t, eye_closed, jaw_open, visible))
            if snap.alarm and self.countdown_until is None and not self.emergency_sent:
                self.countdown_until = t + COUNTDOWN_S * 1000
                self._event('microsleep', closed_seconds=round(snap.closed_seconds, 1))
                self.say(self.line('microsleep', n=f'{snap.closed_seconds:.0f}'))
            elif snap.state == 'tired' and self._last_state != 'tired':
                self._event('tired', perclos=round(snap.perclos, 2))
                self.say(self.line('tired'))
            self._last_state = snap.state
            self._tick_countdown(t)

    def _tick_countdown(self, t):
        if self.countdown_until is not None and t >= self.countdown_until and not self.emergency_sent:
            self.emergency_sent = True
            self.countdown_until = None
            # SIMULATED, exactly like the standalone demo: nothing leaves the machine.
            self._event('emergency_sms_simulated', to='demo emergency contact')
            self.say(self.line('emergency'))

    def cancel_alert(self):
        with self.lock:
            active = self.eyes.snapshot.alarm or self.countdown_until is not None or self.emergency_sent
            self.eyes.acknowledge()
            self.countdown_until = None
            self.emergency_sent = False
        if active:
            self._event('alert_cancelled')
        return {'cancelled': active}

    # ---- trip flow ----------------------------------------------------------------------------
    def set_predrive(self, result: dict, answers: dict | None = None):
        """Pre-drive answers scored (by voice tool or the debug form) -> show the verdict, wait to start."""
        self.predrive = {k: result[k] for k in ('level', 'label', 'plan', 'reasons') if k in result}
        if answers:
            self.predrive['answers'] = answers
        if self.phase in ('predrive', 'ready', 'summary'):
            self.phase = 'ready'
        self._event('predrive', level=result.get('level'))
        return self.predrive

    def start_trip(self):
        if self.phase == 'driving':
            return {'phase': 'driving', 'started': False}
        self.phase, self.moving, self.summary = 'driving', True, None
        self.trip_started, self.trip_counts = time.time(), {}
        self.tyre_tap.finish()
        self.walkaround = None                       # the walkaround belongs before the trip; results were spoken
        with self.lock:
            self.eyes.set_moving(True)
        self._event('trip_started', predrive=(self.predrive or {}).get('level', 'skipped'))
        return {'phase': 'driving', 'started': True}

    def end_trip(self):
        if self.phase != 'driving':
            return {'phase': self.phase, 'ended': False, 'summary': self.summary}
        # Never end (and so silence) a trip while an alert runs: the driver must answer it first
        # ("I'm OK" / AI button). A misheard "we've arrived" must not cancel a microsleep alarm.
        if self.eyes.snapshot.alarm or self.countdown_until is not None or self.emergency_sent:
            return {'phase': 'driving', 'ended': False, 'reason': 'alert_active',
                    'say': 'An alert is still running. Say "I am OK" first.'}
        self.moving = False
        with self.lock:
            self.eyes.set_moving(False)

        minutes = max(0, round((time.time() - (self.trip_started or time.time())) / 60))
        counts = {k: self.trip_counts.get(k, 0) for k in ('tired', 'microsleep', 'emergency_sms_simulated', 'harsh_brake', 'car_check')}
        alerts = counts['tired'] + counts['microsleep']
        verdict = ('Safe trip. No fatigue alerts.' if not alerts else
                   'Rest before your next drive.' if counts['microsleep'] else 'You showed signs of tiredness. Rest before driving again.')
        self.summary = {'minutes': minutes, 'alerts': alerts, **counts, 'verdict': verdict,
                        'predrive': (self.predrive or {}).get('level', 'skipped')}
        self.phase = 'summary'
        self._event('trip_ended', alerts=alerts, minutes=minutes)
        return {'phase': 'summary', 'ended': True, 'summary': self.summary}

    def press_button(self):
        """The ESP-Mosaico AI button (short press). Its meaning follows the journey stage."""
        s = self.state()
        tap = s['tyre_tap']
        if tap['active'] and s['phase'] != 'driving' and not (s['alarm'] or s['countdown_seconds'] is not None):
            if tap['busy']:
                return {'action': 'tyre_tap_busy'}
            if not tap['wheel']:
                self.tyre_tap.finish()
                return {'action': 'tyre_tap_finished'}
            threading.Thread(target=self._board_tyre_tap, daemon=True).start()
            return {'action': 'tyre_tap_capture'}
        walk = self.walkaround
        if walk and walk['step'] != 'done' and s['phase'] in ('predrive', 'ready'):
            step = walk['step']                     # a tap runs the current walkaround step
            if step == 'tyres':
                target = lambda: self._say_finding(self.check_tyre(''))
            elif step == 'dashboard':
                target = self.check_dashboard       # Car Check speaks its own result
            else:
                target = lambda: self._say_finding(self.listen_engine())
            threading.Thread(target=target, daemon=True).start()
            return {'action': f'walkaround_{step}'}
        if s['phase'] in ('predrive', 'ready'):
            self.say(self.line('go'))
            return {'action': 'start_trip'} | self.start_trip()
        if s['phase'] == 'summary':
            self.say(self.line('new_trip'))
            return {'action': 'new_trip'} | self.new_trip()
        if s['alarm'] or s['countdown_seconds'] is not None or s['emergency_sms']:
            return {'action': 'ok'} | self.cancel_alert()
        self._event('ai_button')
        threading.Thread(target=self.run_car_check, daemon=True).start()
        return {'action': 'car_check'}

    def _say_finding(self, finding):
        where = finding.get('position', '').replace('_', ' ')
        self.say(f"{where + ': ' if where else ''}{finding.get('title', '')}. {finding.get('advice', '')}".strip())
        if self.walkaround and self.walkaround['step'] == 'done':
            summary = wa.summarise(self.walkaround)
            verdict = WALK_VERDICT_MS[summary['level']] if self.lang == 'ms' else summary['verdict']
            self.say(self.line('walk_done', verdict=verdict))

    def board_status(self):
        now = time.time()
        ago = {k: (round(now - v, 1) if v else None) for k, v in self.board_seen.items()}
        return {'online': any(a is not None and a < 3 for a in ago.values()), 'seconds_ago': ago}

    def new_trip(self):
        if self.end_trip().get('reason') == 'alert_active':
            return {'phase': 'driving', 'new': False, 'reason': 'alert_active'}
        self.phase, self.predrive, self.summary, self.trip_started = 'predrive', None, None, None
        self.walkaround = None
        self.moving = False
        return {'phase': 'predrive'}

    # ---- motion -----------------------------------------------------------------------------
    def on_imu(self, accel, t):
        for kind in self.motion.update(t, accel):
            if kind == 'harsh_brake':
                self._event('harsh_brake')
                self.say(self.line('hard_stop'))
            elif kind == 'lifted':
                self._event('mode', mode='car_check')
                self.say(self.line('car_check_mode'))
            elif kind == 'mounted':
                self._event('mode', mode='driver_watch')

    def on_button(self, presses):
        """Polled AI-button counter from the board. Any new press counts as exactly ONE press:
        a counter reset (board reboot) with presses > 0, or a jump of several (presses during a network gap,
        or a glitch), never replays as several actions. Anomalies are shown in errors['button'], not dropped."""
        if self._button_seen is None:
            self._button_seen = presses
            return
        reset = presses < self._button_seen
        new = presses if reset else presses - self._button_seen
        self._button_seen = presses
        if new <= 0:
            return
        self.board_seen['button'] = time.time()
        anomalous = reset or new > 1
        if anomalous:
            alert = self.eyes.snapshot.alarm or self.countdown_until is not None or self.emergency_sent
            if alert:
                # Fail closed for the safety action: only a clean +1 press may acknowledge an alert.
                self.errors['button_counter'] = (f'button counter {"reset" if reset else f"jumped by {new}"} '
                                                 'during an alert: ignored; press again or say "I am OK"')
                return
            self.errors['button_counter'] = (f'button counter {"reset" if reset else f"jumped by {new}"}; '
                                             'treated as one press')
        self.press_button()          # same meaning as on the firmware route: follows the journey stage

    # ---- car check --------------------------------------------------------------------------
    def _capture_frame(self, source=None):
        with self.frame_lock:
            return (self.frames if source is None else source).shot()

    def run_car_check(self):
        try:
            jpeg = self._capture_frame()
            label = self.classifier.classify(jpeg)
            result = finding_for(label) | {'source': type(self.classifier).__name__, 'stub': False,
                                           'score': getattr(self.classifier, 'last_score', None)}
        except Exception as error:  # report, never crash the loop
            # Short, provider-neutral error text: this reaches the board screen and the agent.
            self.announce(f'[BUCKL] car check failed: {error!r}')
            message = str(error) if isinstance(error, RuntimeError) else error.__class__.__name__
            result = {'label': 'error', 'readable': False, 'error': message[:150], 'stub': False,
                      'advice': 'Car Check is not available right now.'}
        result['at'] = datetime.now(timezone.utc).isoformat()
        self.car_check = result
        self._event('car_check', label=result['label'])
        if result.get('readable'):
            self.say(f"{result['title']}. {result['urgency_label']}. {result['advice']}")
        else:
            self.say(result['advice'])
        return result

    def report_car_check(self, label, source='agent_vision'):
        """A label picked elsewhere (the Agent Studio agent looking through the board camera).
        Same rule as our own classifier: only the label crosses over; advice comes from ADVICE."""
        result = finding_for(label) | {'source': source, 'verified': False, 'stub': False,
                                       'at': datetime.now(timezone.utc).isoformat()}
        self.car_check = result
        self._event('car_check', label=result['label'], source=source)
        return result

    # ---- Car Walkaround ---------------------------------------------------------------------
    def _camera(self):
        """Tyre photos come from the board's camera when it is online (hold it at the tyre); otherwise the
        laptop camera, so the check still works if the hotspot drops."""
        if getattr(self.board, 'configured', False) and self.board_status()['online']:
            return self.board
        return self.frames

    def start_walkaround(self):
        if self.phase == 'driving':
            return {'started': False, 'reason': 'driving: park first'}
        self.walkaround = {'started_at': datetime.now(timezone.utc).isoformat(), 'tyres': {}, 'dashboard': None,
                           'sound': None, 'step': 'tyres'}
        self._event('walkaround_started')
        return {'started': True, 'steps': ['4 tyres', 'dashboard', 'engine sound'],
                'next': 'Hold the board about half a metre from the front left tyre.'}

    def _walk(self):
        if self.walkaround is None:
            self.start_walkaround()
        return self.walkaround

    def check_tyre(self, position):
        walk = self._walk()
        if position not in wa.TYRE_POSITIONS:
            position = next((p for p in wa.TYRE_POSITIONS if p not in walk['tyres']), wa.TYRE_POSITIONS[0])
        finding = self.inspect_tyre(position)
        walk['tyres'][position] = finding
        walk['step'] = 'tyres' if len(walk['tyres']) < 4 else 'dashboard'
        self._event('walkaround_tyre', position=position, label=finding['label'])
        return finding | {'remaining': [p for p in wa.TYRE_POSITIONS if p not in walk['tyres']]}

    def inspect_tyre(self, position):
        try:
            camera = self._camera()
            jpeg = self._capture_frame(camera)
            self.last_photo = jpeg                   # shown with the result (dashboard), never sent elsewhere
            label = self.tyre_classifier.classify(jpeg) if self.tyre_classifier.ready else None
            finding = wa.tyre_finding(position, label) | {
                'photo': True, 'camera': 'board' if camera is self.board else 'laptop'}
        except Exception as error:
            self.announce(f'[BUCKL] tyre check failed: {error!r}')
            finding = {'position': position, 'label': 'error', 'title': 'Tyre check failed', 'urgency': 'monitor',
                       'urgency_label': wa.URGENCY['monitor'], 'advice': 'Could not take the photo. Try again.'}
        return finding

    def check_dashboard(self):
        walk = self._walk()
        result = self.run_car_check()
        walk['dashboard'] = result if result.get('readable') else None
        if result.get('readable'):
            walk['step'] = 'engine'
        return result

    def listen_engine(self, ms=4000):
        walk = self._walk()
        finding = self.sample_engine(ms)
        if finding['label'] != 'error':
            walk['sound'] = finding
            walk['step'] = 'done'
            self._event('walkaround_engine', label=finding['label'])
        return finding

    def _listen_on_board(self, ms, **options):
        if not self.audio_lock.acquire(blocking=False):
            raise RuntimeError('The board microphone is already in use.')
        try:
            return self.board.listen(ms, **options)
        finally:
            self.audio_lock.release()

    def capture_tyre_tap(self):
        if self.phase == 'driving':
            raise RuntimeError('Park and end the drive before recording.')
        self.tyre_tap.capture(self._listen_on_board)

    def _board_tyre_tap(self):
        try:
            self.capture_tyre_tap()
        except RuntimeError:
            # A second tap or a trip start can race the background worker.
            return

    def sample_engine(self, ms=4000):
        if not getattr(self.board, 'configured', False) or not hasattr(self.board, 'listen'):
            return {'label': 'error', 'advice': 'Engine listening needs the ESP-Mosaico board.'}
        try:
            data = self._listen_on_board(ms)
            label, features = wa.classify_sound(data)
            finding = wa.sound_finding(label, features)
        except Exception as error:
            self.announce(f'[BUCKL] engine listen failed: {error!r}')
            return {'label': 'error', 'advice': 'I could not listen just now. Try again.', 'error': str(error)[:150]}
        return finding

    def walkaround_report(self):
        if self.walkaround is None:
            return {'started': False}
        walk = self.walkaround
        return {'started': True, 'step': walk['step'], 'summary': wa.summarise(walk), 'tyres': walk['tyres'],
                'dashboard': walk['dashboard'], 'engine': walk['sound']}

    # ---- state ------------------------------------------------------------------------------
    def trip_context(self):
        """What the voice agent needs to talk about THIS driver and trip (getTripContext tool).
        Facts only; the agent's prompt decides what to say. Times are Malaysia time (UTC+8)."""
        now = datetime.now(timezone(timedelta(hours=8)))
        driving = self.phase == 'driving' and self.trip_started
        minutes = round((time.time() - self.trip_started) / 60) if driving else None
        alerts = [e for e in self.events if e['kind'] in ('tired', 'microsleep')]
        last_alert_min = None
        if driving and alerts:
            last_alert_min = max(0, round((now - datetime.fromisoformat(alerts[-1]['at'])).total_seconds() / 60))
        counts = {k: self.trip_counts.get(k, 0) for k in ('tired', 'microsleep', 'harsh_brake')} if driving else {}
        hour = now.hour
        predrive = self.predrive or {}
        return {
            'phase': self.phase,
            'local_time': now.strftime('%H:%M'),
            'high_risk_hour': 2 <= hour < 6 or 13 <= hour < 16,
            'trip_minutes': minutes,
            'break_due': bool(driving and (minutes >= 120 or counts.get('tired', 0) + counts.get('microsleep', 0) >= 2)),
            'alerts_this_trip': counts,
            'minutes_since_last_alert': last_alert_min,
            'predrive_level': predrive.get('level', 'not done'),
            'predrive_answers': predrive.get('answers'),
            'predrive_plan': predrive.get('plan'),
            'driver_state': self.eyes.snapshot.state,
            'alarm': bool(self.eyes.snapshot.alarm or self.countdown_until is not None),
            'driver_language': self.lang,
        }

    def state(self):
        s = self.eyes.snapshot
        remaining = None
        if self.countdown_until is not None:
            remaining = max(0, round((self.countdown_until - now_ms()) / 1000, 1))
        return {
            'mode': self.motion.mode, 'driver_state': s.state, 'alarm': s.alarm, 'face_visible': s.face_visible,
            'eye_closed': round(s.eye_closed, 2), 'closed_seconds': round(s.closed_seconds, 1),
            'perclos': round(s.perclos, 3), 'yawns': s.yawns,
            'moving': self.moving, 'moving_source': 'trip started (simulated motion)',
            'phase': self.phase, 'predrive': self.predrive, 'summary': self.summary,
            'trip_minutes': round((time.time() - self.trip_started) / 60, 1) if self.phase == 'driving' and self.trip_started else None,
            'countdown_seconds': remaining, 'emergency_sms': 'simulated, sent' if self.emergency_sent else None,
            'recent_harsh_brakes': sum(e['kind'] == 'harsh_brake' for e in self.events[-20:]),
            'tilt_deg': round(self.motion.tilt_deg, 1), 'fps': round(self.fps, 1),
            'voice': ('device agent ' + self.speaker.device.agent_id if getattr(self.speaker, 'mode', '') == 'device' and self.speaker.device.agent_id else 'live' if self.speaker.ready else self.speaker.last_error or 'not started'),
            'car_check_ready': self.classifier.ready, 'errors': self.errors, 'events': self.events[-8:],
            'board': self.board_status(),
            'walkaround': self.walkaround_report() if self.walkaround else None,
            'lang': self.lang,
            'tyre_tap': self.tyre_tap.snapshot(),
        }

    # ---- loops ------------------------------------------------------------------------------
    def _frame_loop(self):
        count, started = 0, now_ms()
        while not self._stop.is_set():
            try:
                jpeg = self._capture_frame()
                if self.frames is self.board:
                    self.board_seen['frame'] = time.time()
                self.on_frame(jpeg, now_ms())
                self.errors['camera'] = ''
                count += 1
            except Exception as error:
                self.errors['camera'] = str(error)[:200]
                time.sleep(.5)
            with self.lock:
                self._tick_countdown(now_ms())
            if now_ms() - started >= 2000:
                self.fps, count, started = count * 1000 / (now_ms() - started), 0, now_ms()

    def _imu_loop(self):
        while not self._stop.is_set():
            try:
                self.on_imu(self.board.imu(), now_ms())
                self.board_seen['imu'] = time.time()
                self.errors['imu'] = ''
            except Exception as error:
                self.errors['imu'] = str(error)[:200]
                time.sleep(.5)
            time.sleep(.05)

    def _button_loop(self):
        """Own loop at ~10/s: on Claw the 'AI button' is a screen tap, sampled per poll, so a slow
        poll (it used to share the IMU loop, ~1/s over a hotspot) misses short taps."""
        while not self._stop.is_set():
            try:
                presses = self.board.button_presses()
                if presses is not None:
                    self.on_button(presses)
                self.errors['button'] = '' if presses is not None else 'AI Button not available on board'
            except Exception as error:
                self.errors['button'] = str(error)[:200]
                time.sleep(.5)
            time.sleep(.1)

    def _screen_loop(self):
        """Plan C (board on Mosaico Claw): push the screen JSON to the board's Lua /screen route.
        Sends on every change, and at least every 2 s so a rebooted board catches up."""
        from .screen import screen_for
        last, sent_at = None, 0.0
        while not self._stop.is_set():
            screen = screen_for(self.state(), self.car_check)
            key = {k: v for k, v in screen.items() if k not in ('perclos', 'fps')}
            if key != last or time.time() - sent_at > 2:
                try:
                    reply = self.board.show(screen)
                    last, sent_at = key, time.time()
                    self.board_seen['screen'] = sent_at
                    self.errors['screen'] = '' if reply.get('drawn', True) else f"board got it, not drawn: {reply.get('reason', '')}"[:200]
                except Exception as error:
                    self.errors['screen'] = str(error)[:200]
                    time.sleep(1)
            time.sleep(.25)

    def start(self):
        if self._threads:
            return
        targets = [self._frame_loop] + ([self._imu_loop, self._button_loop] if self.board.configured else [])
        if self.board.configured and hasattr(self.board, 'show'):
            targets.append(self._screen_loop)
        self._threads = [threading.Thread(target=t, daemon=True) for t in targets]
        for thread in self._threads:
            thread.start()

    def stop(self):
        self._stop.set()
