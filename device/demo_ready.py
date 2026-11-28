"""Kopilot demo check: run before every take.

    .venv/bin/python device/demo_ready.py            # check, fix what it can, reset to a clean trip
    .venv/bin/python device/demo_ready.py --no-buzz  # skip the 0.3 s buzz test

Checks: latest code, laptop and board on the same network, board scripts up to date (uploads them and
restarts the board if not), laptop server, tunnel reaching THIS server, Agora keys, preflight, board
screen / motion / taps / buzz / microphone, then resets the journey to a fresh pre-drive with English
alerts. Prints PASS / FIX / FAIL with what to do. Exit code 0 only when everything needed is green.
"""
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
ENV = dotenv_values(ROOT / '.env')
BOARD = (ENV.get('BUCKL_BOARD_URL') or '').rstrip('/')
TUNNEL = (ENV.get('BUCKL_PUBLIC_URL') or '').rstrip('/')
LOCAL = 'http://localhost:8000/buckl'
TOOL = {'X-BUCKL-Token': ENV.get('BUCKL_TOOL_TOKEN', '')}
SCRIPTS = ('buckl_screen.lua', 'buckl_probe.lua')       # screen job first: the probe starts it
http = httpx.Client(timeout=10)
failed = []


def say(status, what, detail=''):
    print(f'{status:4s}  {what}' + (f'  ({detail})' if detail else ''))
    if status == 'FAIL':
        failed.append(what)


def get(url, **kw):
    try:
        return http.get(url, **kw)
    except httpx.HTTPError:
        return None


# 1. code
subprocess.run(['git', '-C', str(ROOT), 'fetch', '-q'], check=False)
behind = subprocess.run(['git', '-C', str(ROOT), 'rev-list', '--count', 'HEAD..origin/main'],
                        capture_output=True, text=True).stdout.strip()
dirty = subprocess.run(['git', '-C', str(ROOT), 'status', '--porcelain', '--untracked-files=no'],
                       capture_output=True, text=True).stdout.strip()
if behind and behind != '0':
    say('FAIL', 'code is behind GitHub', f'{behind} new commit(s): git pull, then rerun')
else:
    say('PASS', 'code is the latest main' + (' (with local edits)' if dirty else ''))

# 2. board reachable (same network)
probe = get(f'{BOARD}/api/status', timeout=4) if BOARD else None
if not BOARD:
    say('FAIL', 'BUCKL_BOARD_URL is empty in .env')
elif probe is None:
    say('FAIL', 'board not reachable', f'{BOARD}: put laptop AND board on the phone hotspot; board on Mosaico Claw')
else:
    say('PASS', 'board reachable', BOARD)

# 3. board scripts up to date -> upload + restart if not
if probe is not None:
    def on_board(name):                               # compare contents: same-size edits (colours) count
        r = get(f'{BOARD}/files/scripts/{name}')
        return r.content if r is not None and r.status_code == 200 else None
    stale = [s for s in SCRIPTS if on_board(s) != (ROOT / 'device' / s).read_bytes()]
    if stale:
        for name in stale:
            r = http.post(f'{BOARD}/api/files/upload', params={'path': f'/scripts/{name}'},
                          content=(ROOT / 'device' / name).read_bytes())
            say('FIX' if r.status_code == 200 else 'FAIL', f'uploaded {name} to the board', str(r.status_code))
        http.post(f'{BOARD}/api/restart')
        for _ in range(30):
            time.sleep(2)
            r = get(f'{BOARD}/api/lua/buckl/imu', timeout=3)
            if r is not None and r.status_code == 200:
                break
        say('FIX', 'board restarted with the new scripts')
    else:
        say('PASS', 'board scripts match the repo')
    r = get(f'{BOARD}/api/lua/buckl/imu', timeout=4)
    if r is None or r.status_code != 200:
        say('FAIL', 'board scripts not running', 'curl -X POST BOARD/api/restart, or check the Claw startup rule')

# 4. laptop server
state = get(f'{LOCAL}/state', timeout=4)
if state is None:
    say('FAIL', 'laptop server not running',
        'cd ~/Desktop/Agora-AAAAi && .venv/bin/python -m uvicorn buckl.server:app --host 0.0.0.0 --port 8000')
else:
    say('PASS', 'laptop server running')

# 5. tunnel reaches THIS server (set a marker locally, read it through the tunnel)
if state is not None:
    if not TUNNEL:
        say('FAIL', 'BUCKL_PUBLIC_URL is empty', 'run cloudflared tunnel --url http://localhost:8000, put the URL in .env')
    else:
        http.post(f'{LOCAL}/language/ms')
        r = get(f'{TUNNEL}/buckl/tools/getTripContext', headers=TOOL, timeout=15)
        http.post(f'{LOCAL}/language/en')
        if r is not None and r.status_code == 200 and r.json().get('driver_language') == 'ms':
            say('PASS', 'tunnel reaches this laptop', TUNNEL)
        else:
            say('FAIL', 'tunnel does not reach this laptop',
                'restart: cloudflared tunnel --url http://localhost:8000; new URL -> BUCKL_PUBLIC_URL; restart server')

# 6. Agora keys + preflight
if not (ENV.get('AGORA_APP_ID') and ENV.get('AGORA_APP_CERTIFICATE')):
    say('FAIL', 'Agora App ID / Certificate missing in .env')
else:
    say('PASS', 'Agora keys set')
if state is not None:
    time.sleep(3)                                   # let the board loops report in after a restart
    pf = get(f'{LOCAL}/preflight.json', timeout=40)
    if pf is not None:
        for c in pf.json()['checks']:
            if not c['ok'] and c['required']:
                say('FAIL', f"preflight: {c['group']} / {c['name']}", c['fix'])
        say('PASS' if pf.json()['ready'] else 'FAIL', 'preflight ready')

# 7. board hardware, live
if probe is not None:
    r = get(f'{BOARD}/api/lua/buckl/button')
    say('PASS' if r is not None and r.json().get('ok') else 'FAIL', 'board taps', (r.json().get('source') if r else ''))
    if '--no-buzz' not in sys.argv:
        r = get(f'{BOARD}/api/lua/buckl/buzz', params={'ms': 300})
        say('PASS' if r is not None and r.json().get('ok') else 'FAIL', 'board buzz (you should feel 0.3 s)')
    r = get(f'{BOARD}/api/lua/buckl/listen', params={'ms': 1000}, timeout=15)
    ok = r is not None and r.status_code == 200 and len(r.json().get('frames', [])) > 5
    say('PASS' if ok else 'FAIL', 'board microphone + motion (engine check, Tyre Tap)')

# 8. reset to a clean take
if state is not None:
    http.post(f'{LOCAL}/trip/new')
    http.post(f'{LOCAL}/language/en')
    s = get(f'{LOCAL}/state').json()
    say('PASS' if s['phase'] == 'predrive' and not s.get('walkaround') else 'FAIL',
        'reset: fresh pre-drive, no walkaround, English alerts')

print('\nREADY FOR THE TAKE' if not failed else f'\nNOT READY: {len(failed)} problem(s) above')
print('Then: dashboard -> Enable alarm sound -> Laptop voice (restart voice if it was running).')
sys.exit(1 if failed else 0)
