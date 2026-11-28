# BUCKL · Eyes on you. Eyes on your car.

**Physical AI Hackathon Malaysia 2026** · Agora × Espressif · Track: **Social Impact** (road safety)

BUCKL turns the ESP-Mosaico into a dashboard co-pilot. Mounted facing the driver it watches for
drowsiness and microsleeps and feels harsh braking. Press the AI Button and it reads a dashboard warning
light. An **Agora Conversational AI** voice agent talks the driver through every event, from a spoken pre-drive
check to a trip summary.

> Status: laptop backend, journey, Agora voice + tools and Car Check are working and tested (17 tests); the
> board side (Claw + `buckl_probe.lua`) is tested against a simulated board. Built today = shown in the video.

## Start here

| Document | For |
|---|---|
| [`docs/CLAUDE_CODE_HANDOFF.md`](docs/CLAUDE_CODE_HANDOFF.md) | Coding agents (Claude Code): rules, event handbook, workshop deck, task list |
| [`docs/BUCKL_MOSAICO_PLAN.md`](docs/BUCKL_MOSAICO_PLAN.md) | Build plan, timeline, demo script, scoring map |
| [`docs/BUCKL_MOSAICO_ARCHITECTURE.md`](docs/BUCKL_MOSAICO_ARCHITECTURE.md) | Architecture, Agora integration, AWS, data and privacy |
| [`device/README.md`](device/README.md) | Run book: board → laptop → Agora voice → Car Check |
| [`docs/SUBMISSION.md`](docs/SUBMISSION.md) | Submission form text, presentation outline |
| [`docs/DEMO_RUNBOOK.md`](docs/DEMO_RUNBOOK.md) | Filming: preflight, shot list, fallbacks, what we can claim |
| [`docs/DEVICE_HANDOVER.md`](docs/DEVICE_HANDOVER.md) | **Start here today:** plan C+ (board on Claw = camera, IMU, button, screen); steps for the board and the laptop |
| [`docs/AGORA_DEVICE_INTEGRATION_PLAN.md`](docs/AGORA_DEVICE_INTEGRATION_PLAN.md) | Agora voice on the device (workshop Part 4): options, integration, what to do meanwhile |

## Board (ESP-Mosaico + Mosaico Claw, IDEA code 100000)

`device/buckl_probe.lua` serves:

| Route | Returns |
|---|---|
| `/api/lua/buckl/shot` | one camera JPEG |
| `/api/lua/buckl/imu` | raw accelerometer/gyro |
| `/api/lua/buckl/button` | AI Button click count |
| `POST /api/lua/buckl/screen` | the laptop pushes BUCKL's screen state; drawn on the 480×480 display |

`python device/buckl_fps.py http://BOARD_IP` measures frame rate and saves `shot.jpg`.

## Run it

```bash
pip install -r requirements.txt
cp .env.example .env          # fill in
python -m uvicorn buckl.server:app --host 0.0.0.0 --port 8000
# open http://localhost:8000/buckl/preflight, then /buckl/ (debug view) and /buckl/board (screen preview)
python -m pytest tests -q
```

**Current setup (plan C+).** The ESP-Mosaico runs Mosaico Claw with `device/buckl_probe.lua`: the laptop reads
its camera, IMU and AI Button and pushes BUCKL's screen to it (`BUCKL_FRAME_SOURCE=board`, `BUCKL_BOARD_URL`).
Voice is an Agora Conversational AI agent started with the Agents SDK, using the laptop mic and speaker
(`BUCKL_VOICE=laptop`); BUCKL makes it speak first and it calls BUCKL's tools over an HTTPS tunnel. Car Check
runs offline (OpenCV matcher, no key); a vision model is optional. Without the board: `BUCKL_FRAME_SOURCE=webcam`.

Next (built, not in the demo): Agora voice on the board itself with the Agent Studio device firmware
(`BUCKL_VOICE=device`, `/buckl/device/*` endpoints). See [`docs/AGORA_DEVICE_INTEGRATION_PLAN.md`](docs/AGORA_DEVICE_INTEGRATION_PLAN.md).

| Path | What |
|---|---|
| `buckl/server.py` | Entry point |
| `buckl/device/` | EyeEngine, motion, Car Check, Agora voice (device link + Agents SDK), service, routes, dashboard |
| `buckl/core/` | Pre-drive readiness model and scoring (from the BUCKL phone app) |
| `device/` | Mosaico Claw Lua script + frame-rate test (used only when the board runs Claw) |
| `assets/face_landmarker.task` | MediaPipe face model |
| `tests/` | Unit tests |

## Prior work

BUCKL started at the Dormathon hackathon (24 h, 4 people) as a phone app. The ESP-Mosaico device build,
motion logic, Car Check classification and Agora voice integration are new for this event.
