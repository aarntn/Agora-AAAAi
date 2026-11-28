"""Calibrate the Car Walkaround engine-sound rules on a real car.

Hold the ESP-Mosaico near the bonnet with the engine running and run:

    .venv/bin/python device/listen_calibrate.py http://BOARD_IP [runs] [ms]

Each run asks the board to listen (mic spectrum + IMU), then prints the measured features, the label the
current rules give, and the thresholds in buckl/device/walkaround.py they are compared with. Record a few
runs of a normal engine first: thresholds should sit clearly above what a healthy engine produces.
Saves every run to listen_runs.jsonl in the current directory for later tuning.
"""
import json
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from buckl.device import walkaround as wa  # noqa: E402

base = (sys.argv[1] if len(sys.argv) > 1 else 'http://172.20.10.3').rstrip('/')
runs = int(sys.argv[2]) if len(sys.argv) > 2 else 3
ms = int(sys.argv[3]) if len(sys.argv) > 3 else 4000

print(f'thresholds: quiet<{wa.QUIET_RMS} rms | squeal peak>={wa.SQUEAL_HZ} Hz in >={wa.SQUEAL_SHARE:.0%} of frames, '
      f'spread<={wa.SQUEAL_SPREAD} | knock >={wa.KNOCK_MIN} spikes >{wa.KNOCK_RATIO}x median, '
      f'irregularity<={wa.KNOCK_REGULAR} | rough vibration>={wa.ROUGH_G} g')
with open('listen_runs.jsonl', 'a') as log:
    for i in range(1, runs + 1):
        data = httpx.get(f'{base}/api/lua/buckl/listen', params={'ms': ms}, timeout=ms / 1000 + 10).json()
        if not data.get('ok'):
            print(f'run {i}: board error: {data.get("error")}')
            continue
        label, f = wa.classify_sound(data)
        log.write(json.dumps({'t': time.time(), 'label': label, 'features': f, 'data': data}) + '\n')
        print(f"run {i}: {label:14s} rms={f['median_rms']:>6} peak={f['peak_hz_median']}Hz "
              f"high_share={f['high_peak_share']} spikes={f['spikes']} irregular={f['spike_irregularity']} "
              f"vibration={f['vibration_g']} g")
        time.sleep(1)
