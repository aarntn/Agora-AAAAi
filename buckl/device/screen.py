"""What the ESP-Mosaico screen shows: one flat, short JSON per journey stage (fits small LCD fonts)."""


SCREEN = {  # state -> (title, colour) for the ESP-Mosaico screen
    'alert': ('ALERT', '#22C58B'), 'tired': ('TIRED', '#F5A524'), 'microsleep': ('EYES CLOSED', '#FF4D5E'),
    'lost': ('NO FACE', '#64748B'), 'alarm': ('WAKE UP', '#FF4D5E'), 'car_check': ('CAR CHECK', '#0A9DFF'),
}


VERDICT = {'safe': ('READY TO DRIVE', '#22C58B'), 'caution': ('BREAK FIRST', '#F5A524'),
           'high': ("DON'T DRIVE", '#FF4D5E')}


def screen_for(s, car=None):
    """Everything the board's screen needs, flat and short (fits small LCD fonts)."""
    phase = s.get('phase', 'driving')
    base = {'phase': phase, 'alarm': False, 'countdown': None, 'perclos': s['perclos'], 'fps': s['fps']}
    walk = s.get('walkaround')
    if walk and walk.get('started') and phase != 'driving' and s['mode'] != 'car_check':
        return base | walkaround_screen(walk)
    if s['mode'] != 'car_check' and phase == 'predrive':
        return base | {'state': 'predrive', 'title': 'PRE-DRIVE CHECK', 'color': '#0A9DFF',
                       'line': "Answer BUCKL's 4 questions", 'hint': 'Tap: skip & start'}
    if s['mode'] != 'car_check' and phase == 'ready':
        level = (s.get('predrive') or {}).get('level', 'safe')
        title, colour = VERDICT.get(level, VERDICT['safe'])
        return base | {'state': 'ready', 'title': title, 'color': colour, 'level': level,
                       'line': ((s.get('predrive') or {}).get('plan') or '')[:60], 'hint': 'Tap: start trip'}
    if s['mode'] != 'car_check' and phase == 'summary':
        m = s.get('summary') or {}
        return base | {'state': 'summary', 'title': 'TRIP DONE', 'color': '#6C5CFF',
                       'line': f"{m.get('minutes', 0)} min · {m.get('alerts', 0)} alerts", 'hint': 'Tap: new trip',
                       'verdict': m.get('verdict', '')}
    key = 'car_check' if s['mode'] == 'car_check' else 'alarm' if s['alarm'] else s['driver_state']
    title, colour = SCREEN.get(key, (key.upper(), '#64748B'))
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


WALK_COLOUR = {'ok': '#22C58B', 'monitor': '#0A9DFF', 'soon': '#F5A524', 'stop': '#FF4D5E'}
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
    return {'state': 'walkaround', 'title': 'CAR WALKAROUND', 'color': WALK_COLOUR.get(summary['level'], '#0A9DFF'),
            'line': line, 'verdict': progress, 'hint': 'Tap or say "ready"'}
