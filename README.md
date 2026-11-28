# BUCKL · Eyes on you. Eyes on your car.

**Physical AI Hackathon Malaysia 2026** · Agora × Espressif · Track: **Social Impact** (road safety)

BUCKL turns the ESP-Mosaico into a dashboard co-pilot. Mounted facing the driver it watches for
drowsiness and microsleeps and feels harsh braking. Flip the camera or press the AI Button and it reads a
dashboard warning light. An **Agora Conversational AI** voice agent talks the driver through every event.

> Status: documents and board script first. Nothing has been shown working on the board yet.
> Code ready = written and unit-tested off-board. Built today = shown in the demo video.

## Start here

| Document | For |
|---|---|
| [`docs/CLAUDE_CODE_HANDOFF.md`](docs/CLAUDE_CODE_HANDOFF.md) | Coding agents (Claude Code): rules, event handbook, workshop deck, task list |
| [`docs/BUCKL_MOSAICO_PLAN.md`](docs/BUCKL_MOSAICO_PLAN.md) | Build plan, timeline, demo script, scoring map |
| [`docs/BUCKL_MOSAICO_ARCHITECTURE.md`](docs/BUCKL_MOSAICO_ARCHITECTURE.md) | Architecture, Agora integration, AWS, data and privacy |
| [`device/README.md`](device/README.md) | Run book: board → laptop → Agora voice → Car Check |
| [`docs/SUBMISSION.md`](docs/SUBMISSION.md) | Submission form text, presentation outline |
| [`docs/DEMO_RUNBOOK.md`](docs/DEMO_RUNBOOK.md) | Filming: preflight, shot list, fallbacks, what we can claim |
| [`docs/DEVICE_HANDOVER.md`](docs/DEVICE_HANDOVER.md) | **Start here today:** the ESP-Mosaico is the UI (screen, AI button, voice, camera); firmware tasks + laptop run book |
| [`docs/AGORA_DEVICE_INTEGRATION_PLAN.md`](docs/AGORA_DEVICE_INTEGRATION_PLAN.md) | Agora voice on the device (workshop Part 4): options, integration, what to do meanwhile |

## Board (ESP-Mosaico + Mosaico Claw, IDEA code 100000)

`device/buckl_probe.lua` serves:

| Route | Returns |
|---|---|
| `/api/lua/buckl/shot` | one camera JPEG |
| `/api/lua/buckl/imu` | raw accelerometer/gyro |
| `/api/lua/buckl/button` | AI Button click count |

`python device/buckl_fps.py http://BOARD_IP` measures frame rate and saves `shot.jpg`.

## Run it

```bash
pip install -r requirements.txt
cp .env.example .env          # fill in
uvicorn buckl.server:app --port 8000
# open http://localhost:8000/buckl/
python -m pytest tests -q
```

**One kit, voice on the board (current setup, workshop deck p.18).** The ESP-Mosaico runs the Agora device
firmware and is the driver's voice device, connected to our Agent Studio bot. The laptop watches the driver
with its webcam (MediaPipe + EyeEngine), runs the alarm and countdown, and makes the board's agent speak
first (`BUCKL_VOICE=device`: list running agents → `speak`). The agent calls BUCKL's tools over an HTTPS tunnel.
See [`docs/AGORA_DEVICE_INTEGRATION_PLAN.md`](docs/AGORA_DEVICE_INTEGRATION_PLAN.md).

Fallback: `BUCKL_VOICE=laptop` starts an agent with the Agora Agents SDK and the dashboard uses the laptop
mic/speaker; `BUCKL_FRAME_SOURCE=board` reads the camera/IMU from Mosaico Claw instead.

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
