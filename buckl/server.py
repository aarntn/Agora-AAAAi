"""Kopilot device server: dashboard, device loop and Agora agent tools.

    uvicorn buckl.server:app --port 8000      then open http://localhost:8000/buckl/

Voice modes (BUCKL_VOICE):
  device  the ESP-Mosaico runs the Agora device firmware (workshop p.18) and is the voice device;
          Kopilot speaks through that agent (list-agents + speak REST).
  laptop  the backend starts an agent with the Agora Agents SDK and the dashboard joins with the
          laptop mic/speaker (workshop p.17 diagram).
Frames (BUCKL_FRAME_SOURCE): webcam (laptop camera), push (ESP-Mosaico firmware POSTs JPEGs to
/buckl/device/frame) or board (Mosaico Claw + device/buckl_probe.lua).
The ESP-Mosaico is the driver's UI: it polls /buckl/device/screen and posts its AI button to
/buckl/device/button. Run with --host 0.0.0.0 so the board can reach the laptop on the LAN.
"""
import os

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import RedirectResponse

load_dotenv()

from .device.router import build_router  # noqa: E402
from .device.sensors import Board, FaceReader, PushFrames, Webcam  # noqa: E402
from .device.service import BucklService  # noqa: E402


def create_app(service=None):
    app = FastAPI(title='Kopilot device server', docs_url='/docs')
    if service is None:
        board = Board()
        source = os.environ.get('BUCKL_FRAME_SOURCE', 'webcam')
        frames = (board if source == 'board' else PushFrames() if source == 'push'
                  else Webcam(int(os.environ.get('BUCKL_WEBCAM_INDEX', 0))))
        if frames is board and not board.configured:
            raise SystemExit('BUCKL_FRAME_SOURCE=board needs BUCKL_BOARD_URL')
        service = BucklService(board, face=FaceReader(), frame_source=frames)
        service.start()
    app.state.buckl = service
    app.include_router(build_router(service))

    @app.get('/', include_in_schema=False)
    def home():
        return RedirectResponse('/buckl/')

    return app


app = create_app() if os.environ.get('BUCKL_NO_AUTOSTART') != '1' else None
