"""HTTP routes for the Kopilot device build.

/buckl/                 dashboard page (status, local alarm sound, demo toggles)
/buckl/state            JSON state for the page
/buckl/frame.jpg        latest camera frame
/buckl/tools/*          Agora agent custom tools (X-BUCKL-Token header required)
/buckl/voice/start      start the Agora agent (Agents SDK) and return browser join details
/buckl/voice/stop       stop the agent (stops Agora minutes)
/buckl/agent/tools      tool declarations (for reference / other starters)
"""
import os
import secrets
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel

from ..core.models import PreDrive
from ..core.scoring import predrive_score
from .agora import SYSTEM_PROMPT, tools
from .carcheck import parse_label
from .screen import screen_for
from .walkaround import TYRE_POSITIONS

PAGE = Path(__file__).with_name('dashboard.html')
BOARD_PAGE = Path(__file__).with_name('board.html')
SHEET_PAGE = Path(__file__).with_name('carcheck_sheet.html')
PREFLIGHT_PAGE = Path(__file__).with_name('preflight.html')
MAX_FRAME = 512 * 1024


def run_preflight(service, tool_token, device_token):
    """Everything the demo depends on, each with a plain fix. Runs only on the laptop."""
    import httpx
    env = os.environ.get
    s = service.state()
    checks = []

    def add(group, name, ok, detail, fix='', required=True):
        checks.append({'group': group, 'name': name, 'ok': bool(ok), 'required': required,
                       'detail': detail, 'fix': '' if ok else fix})

    voice_mode = env('BUCKL_VOICE', 'laptop')
    add('Camera', 'Frames arriving', s['fps'] > 3, f"{s['fps']} fps from {env('BUCKL_FRAME_SOURCE', 'webcam')}",
        'Check the webcam / board camera; see errors on the dashboard')
    add('Camera', 'Face visible', s['face_visible'], 'face tracked' if s['face_visible'] else 'no face in frame',
        'Sit in front of the camera, light on your face', required=False)
    add('Agora', 'App ID', len(env('AGORA_APP_ID', '')) == 32, 'set' if env('AGORA_APP_ID') else 'missing',
        'AGORA_APP_ID in .env (Console → project)')
    add('Agora', 'App Certificate', bool(env('AGORA_APP_CERTIFICATE')), 'set' if env('AGORA_APP_CERTIFICATE') else 'missing',
        'AGORA_APP_CERTIFICATE in .env (needed for laptop voice fallback)', required=voice_mode == 'laptop')
    add('Agora', 'RESTful customer ID + secret', env('AGORA_CUSTOMER_ID') and env('AGORA_CUSTOMER_SECRET'),
        'set' if env('AGORA_CUSTOMER_ID') else 'missing',
        'Console → Developer Toolkit → RESTful API → Add secret; put both in .env', required=voice_mode == 'device')
    add('Agora', 'Voice', s['voice'].startswith('device agent') or s['voice'] == 'live', s['voice'],
        'Board talking? press Link board voice. Fallback: Laptop voice', required=False)

    public = env('BUCKL_PUBLIC_URL', '')
    reachable, detail = False, 'BUCKL_PUBLIC_URL not set'
    if public.startswith('https://'):
        try:
            r = httpx.get(public.rstrip('/') + '/buckl/tools/getDriverState',
                          headers={'X-BUCKL-Token': tool_token}, timeout=6)
            reachable, detail = r.status_code == 200, f'{public} → HTTP {r.status_code}'
        except httpx.HTTPError as error:
            detail = f'{public} unreachable: {error.__class__.__name__}'
    add('Tools', 'Tunnel reaches the tools', reachable, detail,
        'cloudflared tunnel --url http://localhost:8000, then BUCKL_PUBLIC_URL=<https url> and restart; '
        'update Agent Studio tools if the URL changed')
    add('Tools', 'Tool token set in .env', bool(env('BUCKL_TOOL_TOKEN')) and env('BUCKL_TOOL_TOKEN') != 'change-me-long-random',
        'set' if env('BUCKL_TOOL_TOKEN') else 'generated per run (changes on restart)', 'Set BUCKL_TOOL_TOKEN in .env')

    board = s['board']
    add('Board', 'Device token set in .env', bool(env('BUCKL_DEVICE_TOKEN')),
        'set' if env('BUCKL_DEVICE_TOKEN') else 'generated per run', 'Set BUCKL_DEVICE_TOKEN in .env')
    add('Board', 'Board screen link', board['online'],
        f"last poll {board['seconds_ago']['screen']} s ago" if board['seconds_ago']['screen'] is not None else 'never',
        'Firmware route only (plan C pushes to the board instead)', required=False)
    plan_c = os.environ.get('BUCKL_FRAME_SOURCE') == 'board'
    ago = board['seconds_ago']
    add('Board', 'Board motion sensor (IMU)', ago['imu'] is not None and ago['imu'] < 3,
        f"last sample {ago['imu']} s ago" if ago['imu'] is not None else 'never',
        'Claw running buckl_probe.lua? BUCKL_BOARD_URL=http://BOARD_IP in .env', required=plan_c)
    add('Board', 'Board screen drawing', ago['screen'] is not None and ago['screen'] < 5 and not s['errors'].get('screen'),
        s['errors'].get('screen') or (f"pushed {ago['screen']} s ago" if ago['screen'] is not None else 'never'),
        'Lua draw() in buckl_probe.lua needs Claw\'s display API (see the TODO in the file)', required=False)
    add('Board', 'Board camera frames', board['seconds_ago']['frame'] is not None and board['seconds_ago']['frame'] < 3,
        f"last frame {board['seconds_ago']['frame']} s ago" if board['seconds_ago']['frame'] is not None else 'never',
        'Plan C: BUCKL_FRAME_SOURCE=board + BUCKL_BOARD_URL; firmware route: push', required=plan_c)

    add('Car Check', 'Car Check engine ready', s['car_check_ready'],
        type(service.classifier).__name__ if s['car_check_ready'] else 'no credentials',
        'ANTHROPIC_API_KEY in .env, or BEDROCK_VISION_MODEL_ID + AWS keys; restart')
    last = service.car_check or {}
    add('Car Check', 'Last check worked', last.get('label') not in (None, 'error'),
        last.get('label', 'not run yet') if not last.get('error') else last['error'][:120],
        'Print /buckl/carcheck-sheet, hold one light to the camera, press Car Check', required=False)

    ready = all(c['ok'] for c in checks if c['required'])
    return {'ready': ready, 'voice_mode': voice_mode, 'checks': checks}


class Toggle(BaseModel):
    moving: bool


def local_only(request: Request):
    """Dashboard controls are for the laptop only. Requests through the cloudflared tunnel carry
    CF-Connecting-IP (or X-Forwarded-For), so they are refused here; the agent uses /tools with a token."""
    if request.headers.get('cf-connecting-ip') or request.headers.get('x-forwarded-for'):
        raise HTTPException(403, 'Dashboard is local only')
    # The server listens on 0.0.0.0 for the board, so also refuse other LAN machines.
    host = request.client.host if request.client else ''
    if host not in ('127.0.0.1', '::1', 'localhost', 'testclient'):
        raise HTTPException(403, 'Dashboard is local only')
    # CSRF: another site open in the same browser must not press buttons here (cancel alerts, end trips).
    if request.method != 'GET':
        from urllib.parse import urlparse
        site, origin = request.headers.get('sec-fetch-site'), request.headers.get('origin')
        if site and site not in ('same-origin', 'none'):
            raise HTTPException(403, 'Cross-site request refused')
        if origin and urlparse(origin).hostname not in ('localhost', '127.0.0.1', '::1'):
            raise HTTPException(403, 'Cross-site request refused')


def build_router(service) -> APIRouter:
    router = APIRouter(prefix='/buckl', tags=['Kopilot device'])
    local = APIRouter(dependencies=[Depends(local_only)])
    token = os.environ.get('BUCKL_TOOL_TOKEN') or secrets.token_urlsafe(18)
    if not os.environ.get('BUCKL_TOOL_TOKEN'):
        print(f'[BUCKL] BUCKL_TOOL_TOKEN not set; generated one for this run: {token}')

    def check(value):
        if not value or not secrets.compare_digest(value, token):
            raise HTTPException(401, 'Bad tool token')

    # ---- dashboard (local only) ----------------------------------------------------------
    @local.get('/', include_in_schema=False)
    def page():
        return FileResponse(PAGE)

    @local.get('/state')
    def state():
        return service.state()

    @local.get('/frame.jpg')
    def frame():
        if not service.last_jpeg:
            raise HTTPException(404, 'No frame yet')
        return Response(service.last_jpeg, media_type='image/jpeg', headers={'Cache-Control': 'no-store'})

    @local.post('/moving')
    def moving(body: Toggle):
        service.moving = body.moving
        return {'moving': service.moving, 'source': 'simulated toggle'}

    @local.post('/acknowledge')
    def acknowledge():
        return service.cancel_alert()

    @local.get('/board', include_in_schema=False)
    def board_page():
        return FileResponse(BOARD_PAGE)

    @local.get('/board/screen')
    def board_screen():
        """Same JSON the ESP-Mosaico gets, for the on-laptop preview (does not mark the board as seen)."""
        return screen_for(service.state(), service.car_check)

    @local.post('/board/press')
    def board_press():
        return service.press_button()

    @local.get('/carcheck-sheet', include_in_schema=False)
    def carcheck_sheet():
        return FileResponse(SHEET_PAGE)

    @local.get('/preflight', include_in_schema=False)
    def preflight_page():
        return FileResponse(PREFLIGHT_PAGE)

    @local.get('/preflight.json')
    def preflight():
        return run_preflight(service, token, device_token)

    @local.post('/trip/{action}')
    def trip(action: str):
        actions = {'start': service.start_trip, 'end': service.end_trip, 'new': service.new_trip}
        if action not in actions:
            raise HTTPException(404, 'Unknown trip action')
        return actions[action]()

    @local.post('/predrive')
    async def predrive_form(request: Request):
        """Debug-view fallback for the voice pre-drive check (same scoring as the agent tool)."""
        body = await request.json()
        try:
            data = PreDrive(
                slept=float(body['slept']), awake=float(body['awake']),
                alert_self=str(body['alert_self']), trip_length=str(body['trip_length']),
                taps_ms=[270.0], misses=0, face_perclos=0, face_mean_blink_ms=0, face_yawns=0,
                hour=datetime.now(timezone(timedelta(hours=8))).hour)
        except (KeyError, ValueError) as error:
            raise HTTPException(422, f'Bad answers: {error}') from error
        return service.set_predrive(predrive_score(data), answers={k: getattr(data, k) for k in ('slept', 'awake', 'alert_self', 'trip_length')})

    @local.post('/walkaround/{action}')
    def walkaround(action: str):
        if action not in ('start', 'next'):
            raise HTTPException(404, 'Unknown walkaround action')
        if service.phase == 'driving':
            raise HTTPException(409, 'Park and end the drive before starting a walkaround.')
        report = service.walkaround_report()
        if action == 'start':
            if report.get('started') and report['step'] != 'done':
                raise HTTPException(409, 'A walkaround is already in progress.')
            return service.start_walkaround()
        step = report.get('step')
        if step == 'tyres':
            result = service.check_tyre('')
        elif step == 'dashboard':
            result = service.check_dashboard()
        elif step == 'engine':
            result = service.listen_engine()
        else:
            raise HTTPException(409, 'Start a walkaround first.')
        if result.get('label') == 'error':
            raise HTTPException(503, result['advice'])
        if step in ('tyres', 'engine'):
            service._say_finding(result)      # the dashboard step speaks (Car Check speaks on its own)
        return result

    @local.post('/language/{language}')
    def alert_language(language: str):
        if language not in ('en', 'ms'):
            raise HTTPException(404, 'Unsupported alert language')
        return service.set_language(language)

    @local.post('/car-check')
    def car_check():
        return service.run_car_check()

    def require_parked_check():
        if service.phase == 'driving':
            raise HTTPException(409, 'Park and end the drive before running this check.')

    @local.post('/tyre-tap/{action}')
    def tyre_tap(action: str):
        if action not in ('start', 'take', 'finish'):
            raise HTTPException(404, 'Unknown Tyre Tap action.')
        require_parked_check()
        if action != 'finish' and (not service.board.configured or not hasattr(service.board, 'listen')):
            raise HTTPException(503, 'Connect the ESP-Mosaico board before recording.')
        try:
            if action == 'start':
                service.tyre_tap.start()
            elif action == 'take':
                service.capture_tyre_tap()
            else:
                service.tyre_tap.finish()
        except RuntimeError as error:
            raise HTTPException(409, str(error)) from error
        return service.tyre_tap.snapshot()

    @local.post('/car-check/tyre/{position}')
    def inspect_tyre(position: str):
        require_parked_check()
        if position not in TYRE_POSITIONS:
            raise HTTPException(422, 'Choose one of the four tyre positions.')
        result = service.inspect_tyre(position)
        if result.get('label') == 'error':
            raise HTTPException(503, result['advice'])
        service._say_finding(result)          # same as the warning-light scan: Kopilot reads the result
        return result

    @local.get('/car-check/photo')
    def last_photo():
        if not service.last_photo:
            raise HTTPException(404, 'No photo yet')
        return Response(service.last_photo, media_type='image/jpeg', headers={'Cache-Control': 'no-store'})

    @local.post('/car-check/engine')
    def sample_engine():
        require_parked_check()
        result = service.sample_engine()
        if result.get('label') == 'error':
            raise HTTPException(503, result['advice'])
        service._say_finding(result)
        return result

    @local.get('/car-check-result')
    def car_check_result():
        return service.car_check or {}

    @local.post('/recalibrate-motion')
    def recalibrate():
        service.motion.reset()
        return {'ok': True, 'note': 'Keep the device still on its mount for 2 seconds.'}

    def tool_base():
        return os.environ.get('BUCKL_PUBLIC_URL', '').strip()

    @local.post('/voice/start')
    def voice_start():
        base = tool_base()
        # Agora only calls HTTPS tool URLs: without a tunnel the agent still talks and speaks alerts, no tools.
        tool_list = tools(base, token) if base.startswith('https://') else None
        try:
            return service.speaker.start(tool_list)
        except Exception as error:
            service.speaker.last_error = str(error)[:300]
            raise HTTPException(502, f'Could not start the Agora agent: {error}') from error

    @local.post('/voice/device')
    def voice_device():
        """Find the agent the ESP-Mosaico Agora firmware is talking to and say a test line through it."""
        link = service.speaker.device
        agent_id = link.find(force=True)
        spoke = link.speak('Kopilot is connected.') if agent_id else False
        return {'agent_id': agent_id, 'spoke': spoke, 'error': link.last_error}

    @local.post('/voice/stop')
    def voice_stop():
        service.speaker.stop()
        return {'stopped': True}

    @local.get('/agent/tools')
    def agent_tools(request: Request, public_url: str | None = None):
        base = public_url or os.environ.get('BUCKL_PUBLIC_URL') or str(request.base_url)
        return {'note': 'Paste into the join request. Tool URLs must be HTTPS (use the tunnel URL as public_url).',
                'advanced_features': {'enable_tools': True},
                'system_message': SYSTEM_PROMPT, 'tools': tools(base, token)}

    # ---- Agora tools ---------------------------------------------------------------------
    @router.get('/tools/getDriverState')
    def get_driver_state(x_buckl_token: str | None = Header(default=None)):
        check(x_buckl_token)
        s = service.state()
        return {k: s[k] for k in ('driver_state', 'alarm', 'countdown_seconds', 'emergency_sms', 'closed_seconds',
                                  'perclos', 'recent_harsh_brakes', 'mode')}

    @router.post('/tools/cancelAlert')
    def cancel_alert(x_buckl_token: str | None = Header(default=None)):
        check(x_buckl_token)
        return service.cancel_alert()

    @router.post('/tools/startCarCheck')
    def start_car_check(x_buckl_token: str | None = Header(default=None)):
        check(x_buckl_token)
        return service.run_car_check()

    @router.post('/tools/reportWarningLight')
    async def report_warning_light(request: Request, x_buckl_token: str | None = Header(default=None)):
        check(x_buckl_token)
        if int(request.headers.get('content-length') or 0) > 1024:
            raise HTTPException(413, 'Too large')
        body = await request.json()
        return service.report_car_check(parse_label(str(body.get('label', ''))[:64]), source='agent_vision (unverified)')

    @router.get('/tools/getCarCheck')
    def get_car_check(x_buckl_token: str | None = Header(default=None)):
        check(x_buckl_token)
        return service.car_check or {'label': 'none', 'advice': 'No Car Check yet.'}

    @router.post('/tools/submitPredriveAnswers')
    async def submit_predrive(request: Request, x_buckl_token: str | None = Header(default=None)):
        check(x_buckl_token)
        body = await request.json()
        try:
            data = PreDrive(
                slept=float(body['slept']), awake=float(body['awake']),
                alert_self=str(body['alert_self']), trip_length=str(body['trip_length']),
                # Voice check has no tap test or face reading: neutral tap, face treated as missing.
                taps_ms=[270.0], misses=0, face_perclos=0, face_mean_blink_ms=0, face_yawns=0,
                hour=datetime.now(timezone(timedelta(hours=8))).hour)
        except (KeyError, ValueError) as error:
            raise HTTPException(422, f'Bad answers: {error}') from error
        result = predrive_score(data)
        service.set_predrive(result, answers={k: getattr(data, k) for k in ('slept', 'awake', 'alert_self', 'trip_length')})
        return {k: result[k] for k in ('level', 'label', 'reasons', 'plan', 'disclaimer')} | {
            'note': 'Voice check: no tap test or face reading.'}

    # ---- Car Walkaround (pre-trip): tyres, dashboard, engine sound + vibration -----------------
    @router.post('/tools/startWalkaround')
    def start_walkaround_tool(x_buckl_token: str | None = Header(default=None)):
        check(x_buckl_token)
        return service.start_walkaround()

    @router.post('/tools/checkTyre')
    async def check_tyre_tool(request: Request, x_buckl_token: str | None = Header(default=None)):
        check(x_buckl_token)
        if int(request.headers.get('content-length') or 0) > 1024:
            raise HTTPException(413, 'Too large')
        body = await request.json() if int(request.headers.get('content-length') or 0) else {}
        return service.check_tyre(str(body.get('position', ''))[:32])

    @router.post('/tools/checkDashboard')
    def check_dashboard_tool(x_buckl_token: str | None = Header(default=None)):
        check(x_buckl_token)
        return service.check_dashboard()

    @router.post('/tools/listenEngine')
    def listen_engine_tool(x_buckl_token: str | None = Header(default=None)):
        check(x_buckl_token)
        return service.listen_engine()

    @router.get('/tools/getWalkaround')
    def get_walkaround_tool(x_buckl_token: str | None = Header(default=None)):
        check(x_buckl_token)
        return service.walkaround_report()

    @router.post('/tools/setDriverLanguage')
    async def set_driver_language(request: Request, x_buckl_token: str | None = Header(default=None)):
        check(x_buckl_token)
        if int(request.headers.get('content-length') or 0) > 256:
            raise HTTPException(413, 'Too large')
        body = await request.json()
        return service.set_language(str(body.get('language', 'en'))[:16])

    @router.get('/tools/getTripContext')
    def get_trip_context(x_buckl_token: str | None = Header(default=None)):
        check(x_buckl_token)
        return service.trip_context()

    @router.post('/tools/startTrip')
    def start_trip_tool(x_buckl_token: str | None = Header(default=None)):
        check(x_buckl_token)
        return service.start_trip()

    @router.post('/tools/endTrip')
    def end_trip_tool(x_buckl_token: str | None = Header(default=None)):
        check(x_buckl_token)
        return service.end_trip()

    # ---- ESP-Mosaico: the driver's screen, button and camera (X-BUCKL-Device-Token) ---------
    # Its own token: the tool token is handed to Agora's cloud, this one stays with the team.
    device_token = os.environ.get('BUCKL_DEVICE_TOKEN') or secrets.token_urlsafe(18)
    if not os.environ.get('BUCKL_DEVICE_TOKEN'):
        print(f'[BUCKL] BUCKL_DEVICE_TOKEN not set; generated one for this run: {device_token}')

    def check_device(value):
        if not value or not secrets.compare_digest(value, device_token):
            raise HTTPException(401, 'Bad device token')

    @router.get('/device/screen')
    def device_screen(x_buckl_device_token: str | None = Header(default=None)):
        check_device(x_buckl_device_token)
        service.board_seen['screen'] = time.time()
        return screen_for(service.state(), service.car_check)

    @router.post('/device/button')
    def device_button(x_buckl_device_token: str | None = Header(default=None)):
        """AI button short press. predrive/ready: start trip. summary: new trip.
        driving: "I'm OK" while an alert runs, otherwise Car Check."""
        check_device(x_buckl_device_token)
        service.board_seen['button'] = time.time()
        return service.press_button()

    @router.post('/device/frame')
    async def device_frame(request: Request, x_buckl_device_token: str | None = Header(default=None)):
        check_device(x_buckl_device_token)
        push = getattr(service.frames, 'push', None)
        if push is None:
            raise HTTPException(409, 'Set BUCKL_FRAME_SOURCE=push on the laptop to use board frames')
        if int(request.headers.get('content-length') or 0) > MAX_FRAME:
            raise HTTPException(413, 'Frame too large (max 512 KB)')
        jpeg = b''
        async for chunk in request.stream():
            jpeg += chunk
            if len(jpeg) > MAX_FRAME:
                raise HTTPException(413, 'Frame too large (max 512 KB)')
        if not jpeg.startswith(b'\xff\xd8'):
            raise HTTPException(415, 'Body must be one JPEG image')
        service.board_seen['frame'] = time.time()
        push(jpeg)
        return {'ok': True}

    router.include_router(local)
    return router
