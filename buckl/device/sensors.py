"""Talking to the ESP-Mosaico (device/buckl_probe.lua) and reading eyes from its frames."""
import os
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
FACE_MODEL = ROOT / 'assets' / 'face_landmarker.task'


class Board:
    """HTTP client for the Lua routes served by Mosaico Claw."""

    def __init__(self, base_url=None, http=None):
        self.base = (base_url or os.environ.get('BUCKL_BOARD_URL', '')).rstrip('/')
        self.http = http or httpx.Client(timeout=4)

    @property
    def configured(self):
        return bool(self.base)

    def _get(self, path):
        response = self.http.get(f'{self.base}/api/lua/buckl{path}')
        response.raise_for_status()
        return response

    def shot(self) -> bytes:
        # Claw's Lua callbacks can't send binary (body is cut at the first 0x00), so /shot saves
        # the frame and returns {"ok": true, "url": "/lua/buckl/shot.jpg"}; the file is static.
        response = self._get('/shot')
        content = response.content
        if not content.startswith(b'\xff\xd8'):
            data = response.json() if content.startswith(b'{') else {}
            if not data.get('ok') or not data.get('url'):
                raise RuntimeError('Board did not return a JPEG: ' + response.text[:200])
            image = self.http.get(f"{self.base}{data['url']}")
            image.raise_for_status()
            content = image.content
            if not content.startswith(b'\xff\xd8'):
                raise RuntimeError('Board file is not a JPEG')
        return content

    def imu(self):
        accel = self._get('/imu').json()['accel']
        return (float(accel['x']), float(accel['y']), float(accel['z']))

    def button_presses(self) -> int | None:
        data = self._get('/button').json()
        return int(data['presses']) if data.get('ok') else None

    def listen(self, ms: int = 4000, *, mode: str = 'engine') -> dict:
        """Car Walkaround: the board's microphone spectrum + IMU for `ms` (Lua route /listen)."""
        try:
            response = self.http.get(f'{self.base}/api/lua/buckl/listen', params={'ms': int(ms), 'mode': mode},
                                     timeout=ms / 1000 + 10)
            response.raise_for_status()
        except httpx.HTTPError as error:
            raise RuntimeError('Board audio request failed.') from error
        data = response.json()
        if not data.get('ok'):
            raise RuntimeError(data.get('error') or 'listen failed')
        return data

    def show(self, screen: dict) -> dict:
        """Push the screen JSON to the board (Lua route POST /screen draws it). Returns the board's reply."""
        # Only what the LCD draws: no metrics, no pre-drive reasons, over the plain-HTTP LAN link.
        drawn = {k: screen.get(k) for k in ('state', 'title', 'line', 'color', 'alarm', 'countdown', 'hint')}
        if screen.get('car'):
            drawn['car'] = {k: screen['car'].get(k) for k in ('title', 'urgency', 'at')}
        response = self.http.post(f'{self.base}/api/lua/buckl/screen', json=drawn)
        response.raise_for_status()
        return response.json()


class Webcam:
    """Fallback frame source (decision gate in docs/BUCKL_MOSAICO_PLAN.md): the laptop camera."""

    def __init__(self, index=0):
        import cv2
        self.cv2, self.cap = cv2, cv2.VideoCapture(index)

    def shot(self) -> bytes:
        ok, frame = self.cap.read()
        if not ok:
            raise RuntimeError('Webcam frame failed')
        return self.cv2.imencode('.jpg', frame)[1].tobytes()


class PushFrames:
    """Frame source for BUCKL_FRAME_SOURCE=push: the ESP-Mosaico firmware POSTs JPEGs to
    /buckl/device/frame and shot() hands each new one to the frame loop (or Car Check)."""

    def __init__(self, timeout_s=1.0):
        import threading
        self.cond = threading.Condition()
        self.jpeg, self.seq, self.timeout_s = b'', 0, timeout_s

    def push(self, jpeg: bytes):
        with self.cond:
            self.jpeg, self.seq = jpeg, self.seq + 1
            self.cond.notify_all()

    def shot(self) -> bytes:
        with self.cond:
            start = self.seq
            if not self.cond.wait_for(lambda: self.seq > start, timeout=self.timeout_s):
                raise RuntimeError('No frames from the board (is it POSTing to /buckl/device/frame?)')
            return self.jpeg


class FaceReader:
    """MediaPipe Face Landmarker -> (eye_closed, jaw_open, face_visible), as model.worker.ts does."""

    def __init__(self, model_path=FACE_MODEL):
        import mediapipe as mp
        from mediapipe.tasks.python import vision
        from mediapipe.tasks.python.core.base_options import BaseOptions
        self.mp = mp
        self.landmarker = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(model_path)),
            running_mode=vision.RunningMode.VIDEO, num_faces=1, output_face_blendshapes=True))

    def read(self, jpeg: bytes, t_ms: int):
        import io
        import numpy as np
        from PIL import Image
        rgb = np.asarray(Image.open(io.BytesIO(jpeg)).convert('RGB'))
        result = self.landmarker.detect_for_video(self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=rgb), t_ms)
        if not result.face_blendshapes:
            return 0.0, 0.0, False
        scores = {c.category_name: c.score for c in result.face_blendshapes[0]}
        left, right, jaw = scores.get('eyeBlinkLeft'), scores.get('eyeBlinkRight'), scores.get('jawOpen')
        if left is None or right is None or jaw is None:
            return 0.0, 0.0, False
        return (left + right) / 2, jaw, True
