"""HTTP routes for the BUCKL device build.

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
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel

from ..core.models import PreDrive
from ..core.scoring import predrive_score
from .agora import SYSTEM_PROMPT, tools

PAGE = Path(__file__).with_name('dashboard.html')


SCREEN = {  # state -> (title, colour) for the ESP-Mosaico screen
    'alert': ('ALERT', '#22C58B'), 'tired': ('TIRED', '#F5A524'), 'microsleep': ('EYES CLOSED', '#FF4D5E'),
    'lost': ('NO FACE', '#64748B'), 'alarm': ('WAKE UP', '#FF4D5E'), 'car_check': ('CAR CHECK', '#0A9DFF'),
}


def screen_for(s, car=None):
    """Everything the board's screen needs, flat and short (fits small LCD fonts)."""
    key = 'car_check' if s['mode'] == 'car_check' else 'alarm' if s['alarm'] else s['driver_state']
    title, colour = SCREEN.get(key, (key.upper(), '#64748B'))
    countdown = None if s['countdown_seconds'] is None else int(-(-s['countdown_seconds'] // 1))
    if countdown is not None:
        line = f'Say "I am OK" or press AI ({countdown}s)'
    elif s['emergency_sms']:
        line = 'Contact alerted (demo). Pull over.'
    elif key == 'car_check':
        line = 'Show the warning light, press AI'
    elif key == 'tired':
        line = 'Take a 15-min break soon'
    elif key == 'lost':
        line = 'Face the camera'
    else:
        line = 'Driving' if s['moving'] else 'Parked'
    out = {'state': key, 'title': title, 'line': line, 'color': colour, 'alarm': bool(s['alarm']),
           'countdown': countdown, 'perclos': s['perclos'], 'fps': s['fps']}
    if car and car.get('label') and car.get('at'):
        out['car'] = {'title': car.get('title') or 'Unreadable', 'urgency': car.get('urgency_label', ''),
                      'advice': (car.get('advice') or '')[:120], 'at': car['at']}
    return out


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


def build_router(service) -> APIRouter:
    router = APIRouter(prefix='/buckl', tags=['BUCKL device'])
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

    @local.post('/car-check')
    def car_check():
        return service.run_car_check()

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
        spoke = link.speak('BUCKL is connected.') if agent_id else False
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
        return {k: result[k] for k in ('level', 'label', 'reasons', 'plan', 'disclaimer')} | {
            'note': 'Voice check: no tap test or face reading.'}

    # ---- ESP-Mosaico: the driver's screen, button and camera (X-BUCKL-Token) ----------------
    @router.get('/device/screen')
    def device_screen(x_buckl_token: str | None = Header(default=None)):
        check(x_buckl_token)
        return screen_for(service.state(), service.car_check)

    @router.post('/device/button')
    def device_button(x_buckl_token: str | None = Header(default=None)):
        """AI button short press: "I'm OK" while an alert is running, otherwise Car Check."""
        check(x_buckl_token)
        s = service.state()
        if s['alarm'] or s['countdown_seconds'] is not None or s['emergency_sms']:
            return {'action': 'ok'} | service.cancel_alert()
        service._event('ai_button')
        threading.Thread(target=service.run_car_check, daemon=True).start()
        return {'action': 'car_check'}

    @router.post('/device/frame')
    async def device_frame(request: Request, x_buckl_token: str | None = Header(default=None)):
        check(x_buckl_token)
        push = getattr(service.frames, 'push', None)
        if push is None:
            raise HTTPException(409, 'Set BUCKL_FRAME_SOURCE=push on the laptop to use board frames')
        jpeg = await request.body()
        if not jpeg.startswith(b'\xff\xd8'):
            raise HTTPException(415, 'Body must be one JPEG image')
        push(jpeg)
        return {'ok': True}

    router.include_router(local)
    return router
