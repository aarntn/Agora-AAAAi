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
