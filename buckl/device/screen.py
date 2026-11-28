"""What the ESP-Mosaico screen shows: one flat, short JSON per journey stage (fits small LCD fonts)."""

import re

SCREEN = {  # state -> (title, colour) for the ESP-Mosaico screen
    'alert': ('ALERT', '#047857'), 'tired': ('TIRED', '#B45309'), 'microsleep': ('EYES CLOSED', '#C81E1E'),
    'lost': ('NO FACE', '#475569'), 'alarm': ('WAKE UP', '#C81E1E'), 'car_check': ('CAR CHECK', '#0369A1'),
}


VERDICT = {'safe': ('READY TO DRIVE', '#047857'), 'caution': ('BREAK FIRST', '#B45309'),
           'high': ("DON'T DRIVE", '#C81E1E')}


def _screen_en(s, car=None):
    """Everything the board's screen needs, flat and short (fits small LCD fonts)."""
    phase = s.get('phase', 'driving')
    base = {'phase': phase, 'alarm': False, 'countdown': None, 'perclos': s['perclos'], 'fps': s['fps']}
    tap = s.get('tyre_tap', {})
    if tap.get('active') and phase != 'driving' and not (s['alarm'] or s['countdown_seconds'] is not None):
        wheel = tap['wheel']
        last = tap.get('last_take') or {}
        if not wheel:
            return base | {'state': 'tyre_tap', 'title': 'TYRE TAP DONE', 'color': '#0369A1',
                           'line': 'Compare on laptop', 'hint': 'Tap: exit Tyre Tap'}
        count = tap['wheels'].get(wheel, {}).get('take_count', 0)
        retry = last.get('wheel') == wheel and last.get('reason')
        hint = ('Tap: retry' if retry else 'Tap: record 3 taps')
        return base | {'state': 'tyre_tap', 'title': 'TYRE TAP', 'color': '#0369A1',
                       'line': wheel.replace('_', ' ').title() + f' - take {count + 1}/2',
                       'hint': 'Hold still' if tap['busy'] else hint}
    walk = s.get('walkaround')
    if walk and walk.get('started') and phase in ('predrive', 'ready') and s['mode'] != 'car_check':
        return base | walkaround_screen(walk)
    if s['mode'] != 'car_check' and phase == 'predrive':
        return base | {'state': 'predrive', 'title': 'PRE-DRIVE CHECK', 'color': '#0369A1',
                       'line': "Answer Kopilot's 4 questions", 'hint': 'Tap: skip & start'}
    if s['mode'] != 'car_check' and phase == 'ready':
        level = (s.get('predrive') or {}).get('level', 'safe')
        title, colour = VERDICT.get(level, VERDICT['safe'])
        return base | {'state': 'ready', 'title': title, 'color': colour, 'level': level,
                       'line': ((s.get('predrive') or {}).get('plan') or '')[:60], 'hint': 'Tap: start trip'}
    if s['mode'] != 'car_check' and phase == 'summary':
        m = s.get('summary') or {}
        return base | {'state': 'summary', 'title': 'TRIP DONE', 'color': '#5B3FD9',
                       'line': f"{m.get('minutes', 0)} min · {m.get('alerts', 0)} alerts", 'hint': 'Tap: new trip',
                       'verdict': m.get('verdict', '')}
    key = 'car_check' if s['mode'] == 'car_check' else 'alarm' if s['alarm'] else s['driver_state']
    title, colour = SCREEN.get(key, (key.upper(), '#475569'))
    countdown = None if s['countdown_seconds'] is None else int(-(-s['countdown_seconds'] // 1))
    if countdown is not None:
        line = f'Say "I am OK" or tap the screen ({countdown}s)'
    elif s['emergency_sms']:
        line = 'Contact alerted (demo). Pull over.'
    elif key == 'car_check':
        line = 'Show the warning light, tap screen'
    elif key == 'tired':
        line = 'Take a 15-min break soon'
    elif key == 'lost':
        line = 'Face the camera'
    else:
        line = 'Driving' if s['moving'] else 'Parked'
    out = base | {'state': key, 'title': title, 'line': line, 'color': colour, 'alarm': bool(s['alarm']),
                  'countdown': countdown, 'hint': 'Tap: I am OK' if countdown is not None or s['alarm'] else 'Tap: Car Check'}
    if car and car.get('label') and car.get('at'):
        out['car'] = {'title': car.get('title') or 'Unreadable', 'urgency': car.get('urgency_label', ''),
                      'advice': (car.get('advice') or '')[:120], 'at': car['at']}
    return out


WALK_COLOUR = {'ok': '#047857', 'monitor': '#0369A1', 'soon': '#B45309', 'stop': '#C81E1E'}
NEXT_STEP = {'front_left': 'front left tyre', 'front_right': 'front right tyre', 'rear_left': 'rear left tyre',
             'rear_right': 'rear right tyre'}


def walkaround_screen(walk):
    """Car Walkaround on the board: progress while checking, then the verdict."""
    summary, done = walk['summary'], walk['summary']['done']
    progress = f"Tyres {done['tyres']}/4 - Dash {'yes' if done['dashboard'] else 'no'} - Engine {'yes' if done['engine'] else 'no'}"
    if walk['step'] == 'done':
        problems = summary['problems']
        return {'state': 'walkaround', 'title': 'CAR CHECKED', 'color': WALK_COLOUR[summary['level']],
                'line': (problems[0] if problems else summary['verdict'])[:60],
                'verdict': progress, 'hint': 'Tap: start trip'}
    if walk['step'] == 'tyres':
        nxt = next((NEXT_STEP[p] for p in NEXT_STEP if p not in walk['tyres']), 'tyre')
        line = f'Hold me at the {nxt}'
    elif walk['step'] == 'dashboard':
        line = 'Point me at the dashboard'
    else:
        line = 'Engine on, hold me near the bonnet'
    return {'state': 'walkaround', 'title': 'CAR WALKAROUND', 'color': WALK_COLOUR.get(summary['level'], '#0369A1'),
            'line': line, 'verdict': progress, 'hint': 'Tap or say "ready"'}


# ---- Bahasa Melayu on the board (driver language set by the agent's setDriverLanguage tool) -------------
# ASCII only: the board's built-in font has no other glyphs, and Malay needs none.
MS = {
    'PRE-DRIVE CHECK': 'SEMAKAN AWAL', "Answer Kopilot's 4 questions": 'Jawab 4 soalan Kopilot',
    'READY TO DRIVE': 'SEDIA MEMANDU', 'BREAK FIRST': 'REHAT DULU', "DON'T DRIVE": 'JANGAN MEMANDU',
    'TRIP DONE': 'PERJALANAN TAMAT', 'ALERT': 'BERJAGA', 'TIRED': 'MENGANTUK', 'EYES CLOSED': 'MATA TERTUTUP',
    'NO FACE': 'TIADA WAJAH', 'WAKE UP': 'BANGUN', 'CAR CHECK': 'SEMAKAN KERETA',
    'TYRE TAP': 'KETUK TAYAR', 'TYRE TAP DONE': 'RAKAMAN TAMAT',
    'Compare on laptop': 'Banding pada komputer', 'Tap: exit Tyre Tap': 'Sentuh: keluar',
    'Tap: retry': 'Sentuh: cuba lagi', 'Tap: record 3 taps': 'Sentuh: mula 3 ketukan',
    'Hold still': 'Pegang dengan stabil',
    'CAR WALKAROUND': 'PERIKSA KERETA', 'CAR CHECKED': 'KERETA DIPERIKSA',
    'Contact alerted (demo). Pull over.': 'Kenalan dimaklumkan (demo). Berhenti di tepi.',
    'Show the warning light, tap screen': 'Tunjuk lampu amaran, sentuh skrin',
    'Take a 15-min break soon': 'Rehat 15 minit tidak lama lagi', 'Face the camera': 'Hadap kamera',
    'Driving': 'Memandu', 'Parked': 'Diletak',
    'Point me at the dashboard': 'Halakan saya ke papan pemuka',
    'Engine on, hold me near the bonnet': 'Hidupkan enjin, pegang dekat bonet',
    'Tap: skip & start': 'Sentuh: langkau & mula', 'Tap: start trip': 'Sentuh: mula perjalanan',
    'Tap: new trip': 'Sentuh: perjalanan baru', 'Tap: I am OK': 'Sentuh: saya okay',
    'Tap: Car Check': 'Sentuh: semak kereta', 'Tap or say "ready"': 'Sentuh atau cakap "sedia"',
    'All checks look fine.': 'Semua nampak baik.', 'Drive gently and book a check soon.': 'Pandu perlahan, buat pemeriksaan segera.',
    'Do not drive until this is checked.': 'Jangan memandu sehingga diperiksa.',
    'Mostly fine; some checks need another look.': 'Kebanyakannya baik; ada yang perlu disemak.',
}
TYRE_MS = {'front left': 'depan kiri', 'front right': 'depan kanan', 'rear left': 'belakang kiri',
           'rear right': 'belakang kanan'}


def _ms(text):
    if not isinstance(text, str) or not text:
        return text
    if text in MS:
        return MS[text]
    m = re.fullmatch(r'Say "I am OK" or tap the screen \((\d+)s\)', text)
    if m:
        return f'Cakap "saya okay" atau sentuh skrin ({m.group(1)}s)'
    m = re.fullmatch(r'(\d+) min [^\d]+ (\d+) alerts', text)
    if m:
        return f'{m.group(1)} min - {m.group(2)} amaran'
    m = re.fullmatch(r'(Front Left|Front Right|Rear Left|Rear Right) - take ([12])/2', text)
    if m:
        return f'{TYRE_MS[m.group(1).lower()].title()} - rakaman {m.group(2)}/2'
    m = re.fullmatch(r'Hold me at the (.+) tyre', text)
    if m:
        return f'Pegang saya di tayar {TYRE_MS.get(m.group(1), m.group(1))}'
    m = re.fullmatch(r'Tyres (\d)/4 - Dash (yes|no) - Engine (yes|no)', text)
    if m:
        yn = {'yes': 'ya', 'no': 'belum'}
        return f'Tayar {m.group(1)}/4 - Papan {yn[m.group(2)]} - Enjin {yn[m.group(3)]}'
    return text                       # plans, verdicts and advice from the agent's tools stay as they are


def screen_for(s, car=None):
    """What the board's screen shows. In Bahasa Melayu when the driver's language is ms."""
    out = _screen_en(s, car)
    if s.get('lang') != 'ms':
        return out
    out = dict(out)
    for key in ('title', 'line', 'hint', 'verdict'):
        if key in out:
            out[key] = _ms(out[key])
    if isinstance(out.get('car'), dict):
        out['car'] = dict(out['car'])
    return out
