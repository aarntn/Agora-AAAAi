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
| [`docs/AGORA_DEVICE_INTEGRATION_PLAN.md`](docs/AGORA_DEVICE_INTEGRATION_PLAN.md) | Agora voice on the device (workshop Part 4): options, integration, what to do meanwhile |

## Board (ESP-Mosaico + Mosaico Claw, IDEA code 100000)

`device/buckl_probe.lua` serves:

| Route | Returns |
|---|---|
| `/api/lua/buckl/shot` | one camera JPEG |
| `/api/lua/buckl/imu` | raw accelerometer/gyro |
| `/api/lua/buckl/button` | AI Button click count |

`python device/buckl_fps.py http://BOARD_IP` measures frame rate and saves `shot.jpg`.

## Laptop backend

The backend (EyeEngine, motion, Car Check, Agora Agents SDK voice, dashboard) currently lives on branch
[`buckl-mosaico-hackathon`](https://github.com/aarntn/Dormathon-LaPeace-Taylors/tree/buckl-mosaico-hackathon)
of the Dormathon repo (`backend/app/buckl/`, `backend/app/buckl_server.py`). It will be moved here.

## Prior work

BUCKL started at the Dormathon hackathon (24 h, 4 people) as a phone app. The ESP-Mosaico device build,
motion logic, Car Check classification and Agora voice integration are new for this event.
