# Kopilot · Eyes on you. Eyes on your car.

**Physical AI Hackathon Malaysia 2026** · Agora × Espressif · Track: **Social Impact** (road safety)

Microsleep is linked to about **1 in 5 road crashes in Malaysia** (MIROS, Feb 2026). Most cars on Malaysian
roads have no driver monitoring, and many drivers don't know what a dashboard warning light means.

Kopilot turns the **ESP-Mosaico** into a talking dashboard co-pilot. It watches the driver for microsleeps,
checks the car before the trip (tyres, dashboard, engine sound and vibration), and an **Agora
Conversational AI** agent talks the driver through everything, in **English or Bahasa Melayu**.

> **Status words.** *On the board* = ran on the real ESP-Mosaico today. *Unit-tested* = covered by the 24 tests
> (`python -m pytest tests -q`). *Built today* = shown in the demo video (only after it is on video).

## What it does

| Feature | How | Status |
|---|---|---|
| **Pre-drive check** | Agent asks 4 questions by voice (sleep, hours awake, alertness, trip length) → Ready / Break first / Don't drive on the board | Unit-tested; screen on the board |
| **Driver Watch** | Laptop webcam → MediaPipe face landmarks → EyeEngine (PERCLOS, blink length, yawns). Microsleep → local alarm, board flashes red and **buzzes**, agent asks "Are you OK?"; no answer → 10 s countdown → emergency contact (**simulated**) | Unit-tested; webcam 28 fps, buzz on the board |
| **Answer an alert** | Say "I'm OK" / "saya okay", or **tap the board's screen** | Taps on the board (3/3 counted) |
| **Knows this trip** | `getTripContext` tool: minutes driven, Malaysia time and high-risk hour, alerts this trip, break due, pre-drive answers → "You've driven 90 minutes on 5 hours of sleep…" | Unit-tested; live through the tunnel |
| **Drowsy-driving and Malaysia knowledge** | Prompt: short replies while driving, nap + coffee, 2–6 am risk, R&R not the emergency lane, balik kampung, Ramadan, 999 | In the prompt; to hear in a test drive |
| **English + Bahasa Melayu** | Agora ARES speech recognition with `en-US` + `ms-MY` turn detection; replies in the driver's language; tool advice translated faithfully; Kopilot's own alert lines and the board screen switch to Malay (`setDriverLanguage`) | Starts on Agora; speech quality to verify |
| **Car Check** | Hold a warning light to the camera → offline matcher picks 1 of 6 symbols or "try again" → **our** advice table sets urgency (Monitor / Book service soon / Stop) | Unit-tested; matcher ready |
| **Car Walkaround** *(new)* | Before a trip, Kopilot guides the driver around the car: 4 tyre photos (board camera), dashboard, then **engine sound + vibration** from the board's mic and IMU with live spectrum bars on its screen → one verdict | On the board through the tunnel; **sound check experimental** |
| **NO LINK** | If the laptop goes quiet for 6 s, the board turns grey, says "Kopilot can't see you" and buzzes once | On the board |
| **Trip summary** | "We've arrived" → minutes, alerts, verdict on the board and read aloud | Unit-tested |

**Safety by design.** The alarm never waits for the cloud. Classifiers only pick a label from a fixed list;
urgency and advice come from our own tables, never generated text. Kopilot says "possible" and "may", never
diagnoses. An alert can't be silenced by ending the trip.

## Why it's new

| Exists today | Gap Kopilot fills |
|---|---|
| Fleet driver monitoring (Seeing Machines, Nauto, Samsara): camera alerts, for truck fleets | For ordinary drivers, low cost, and it **talks with** the driver instead of beeping |
| Engine-sound apps (Škoda Sound Analyser: ~10 patterns, Škoda only; EngineEar AI) | In the car, combined with **vibration** (research shows fusing both helps) and the trip |
| Drive-through inspection gates (UVeye, ProovStation) | A guided walkaround with one small device |

One device that watches the driver, checks the car and explains both by voice, in English or Bahasa Melayu.

## Architecture

```
 ESP-Mosaico (Mosaico Claw + Lua)                          Laptop (FastAPI, uvicorn)
 ┌──────────────────────────────────────┐  GET /shot /imu    ┌───────────────────────────────────┐
 │ buckl_probe.lua  camera, IMU, mic     │  /button /listen   │ webcam → MediaPipe → EyeEngine    │
 │                  spectrum, buzz       │ ◀───────────────── │ alarm, countdown, journey          │
 │ buckl_screen.lua 480×480 screen, tap, │  POST /screen      │ Car Check, Car Walkaround          │
 │                  flash, NO LINK       │ ◀───────────────── │ Agora Agents SDK (start, speak)    │
 └──────────────────────────────────────┘                    └──────────────▲────────────────────┘
          phone hotspot (venue Wi-Fi blocks device-to-device)               │ tools over HTTPS tunnel
                                                                             │ (cloudflared, token)
 Driver ◀── voice (Agora RTC, laptop mic + speaker) ──▶ Agora Conversational AI agent (ASR → LLM → TTS)
```

**Agora at the centre.** The backend starts an Agora Conversational AI agent with the Agents SDK; the laptop
joins the RTC channel as the voice device. Kopilot makes the agent speak first on safety events
(`session.say`, priority INTERRUPT), and the agent calls **15 custom tools** over the tunnel: pre-drive
scoring, start/end trip, driver state, trip context, cancel alert, Car Check, and the five walkaround steps.
English-only mode uses Deepgram nova-3; English + Malay uses Agora's own ARES recogniser. TTS: MiniMax.
LLM: Agora-managed gpt-4o-mini.

## Run it

### 1. Board (ESP-Mosaico)
1. Power on, hold **Power** → Vibe Mode → **Download** → code **100000** → install and run **Mosaico Claw**.
2. In Claw's settings join a **phone hotspot** (2.4 GHz). The laptop must be on the same hotspot.
3. Upload both scripts and the startup rule (Claw's web API; `BOARD` = the board's IP):
   ```bash
   curl -X POST -H 'Content-Type: application/json' -d '{"path":"/scripts"}' http://BOARD/api/files/mkdir
   for f in buckl_probe buckl_screen; do
     curl -X POST --data-binary @device/$f.lua "http://BOARD/api/files/upload?path=/scripts/$f.lua"; done
   ```
   Add a router rule on `startup/boot_completed` with action `run_script`, input
   `{"path": "/nand/scripts/buckl_probe.lua", "async": true}` to `/router_rules/router_rules.json`, then
   `curl -X POST http://BOARD/api/restart`. `buckl_probe.lua` starts `buckl_screen.lua` itself.

| Route (`/api/lua/buckl/…`) | Does |
|---|---|
| `GET /shot` | saves a JPEG and returns its URL (`/lua/buckl/shot.jpg`; Claw's Lua replies can't carry binary) |
| `GET /imu` | raw accelerometer/gyro |
| `GET /button` | screen taps since boot (Claw owns the AI Button's GPIO 7) |
| `POST /screen` | Kopilot's screen state → the screen job; buzzes during an alarm |
| `GET /listen?ms=4000` | mic spectrum (32 bands) + IMU for the walkaround; live bars on screen |
| `GET /buzz?ms=500` | test the vibration motor |

Calibrate the engine-sound rules on a real car (board near the bonnet, engine running):
`.venv/bin/python device/listen_calibrate.py http://BOARD 5`. It prints each run's features against the
thresholds in `buckl/device/walkaround.py` and saves them to `listen_runs.jsonl`.

### 2. Laptop
```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env        # AGORA_APP_ID, AGORA_APP_CERTIFICATE, BUCKL_BOARD_URL=http://BOARD,
                            # BUCKL_FRAME_SOURCE=webcam, tokens; optional ANTHROPIC_API_KEY for tyre photos
cloudflared tunnel --url http://localhost:8000      # put the https URL in BUCKL_PUBLIC_URL
.venv/bin/python -m uvicorn buckl.server:app --host 0.0.0.0 --port 8000
```
Open `http://localhost:8000/buckl/preflight` (all green = ready), then `/buckl/` → **Enable alarm sound** →
**Laptop voice**. `BUCKL_LANGUAGES=en-US` switches back to English-only speech.

## Real vs simulated

| Real | Simulated / limited |
|---|---|
| Board screen, tap, vibration, NO LINK, IMU, mic spectrum, camera | **Vehicle movement**: starting the trip counts as moving |
| Eye-closure detection on the laptop webcam (~28 fps) | **Emergency text**: printed, never sent |
| Agora voice, 15 tools, trip context, Malay/English config | **Board camera is ~0.8 frames/s** over a hotspot, so the eyes use the laptop webcam |
| Car Check on the 6 symbols of our test sheet | **Engine sound check is experimental**: rule-based, thresholds not yet calibrated on a running car |
| Walkaround flow end to end on the board | **Tyre photos are only judged with a vision key** (`ANTHROPIC_API_KEY`); otherwise "photo taken" |
| | Readiness model trained on 30,000 simulated drivers; harsh braking = board moved by hand |

## Next

1. Everything on the board: sound rules and trip logic in Lua, an ESP-DL eye-state model, then Agora RTSA
   voice on the board itself (Agent Studio device firmware; studied and backed up today, see
   [`docs/AGORA_DEVICE_INTEGRATION_PLAN.md`](docs/AGORA_DEVICE_INTEGRATION_PLAN.md)).
2. Calibrate the engine sound check on real cars; add a trained sound model.
3. Real emergency SMS; Malay for the remaining English text (advice tables, NO LINK screen).

## Code map

| Path | What |
|---|---|
| `device/buckl_probe.lua` | Board routes: camera, IMU, taps, screen, listen, buzz |
| `device/buckl_screen.lua` | Board screen job: drawing, alarm flash, NO LINK, tap detection |
| `device/listen_calibrate.py` | Engine-sound calibration on a real car |
| `buckl/server.py` | Entry point |
| `buckl/device/service.py` | Journey, alarm, Car Check, walkaround, trip context |
| `buckl/device/walkaround.py` | Sound rules, tyre labels, advice tables, verdict |
| `buckl/device/agora.py` | Agora agent (Agents SDK), prompt, 15 tool declarations, languages |
| `buckl/device/router.py`, `screen.py` | HTTP routes, tools, board screen content |
| `buckl/device/eyes.py`, `motion.py`, `carcheck.py`, `sensors.py` | Eye engine, motion, Car Check, board/webcam clients |
| `buckl/core/` | Pre-drive readiness model (from the Kopilot phone app) |
| `tests/test_device.py` | 24 tests |

More: [`docs/BUCKL_MOSAICO_ARCHITECTURE.md`](docs/BUCKL_MOSAICO_ARCHITECTURE.md) ·
[`docs/DEMO_RUNBOOK.md`](docs/DEMO_RUNBOOK.md) · [`docs/SUBMISSION.md`](docs/SUBMISSION.md) ·
[`docs/DEVICE_HANDOVER.md`](docs/DEVICE_HANDOVER.md)

## Sources
- MIROS, microsleep ≈ 20% of road crashes: [The Star, 20 Feb 2026](https://www.thestar.com.my/news/nation/2026/02/20/microsleep-accounts-for-20-of-road-accidents-says-miros)
- Škoda Sound Analyser: [BBC Science Focus](https://www.sciencefocus.com/news/this-new-app-from-skoda-can-hear-exactly-whats-wrong-with-your-car/)
- Audio + vibration fusion for engine faults: [arXiv 2403.11037](https://arxiv.org/html/2403.11037v1)
- Acoustic misfire detection: [arXiv 2205.09667](https://arxiv.org/abs/2205.09667v1)
- Fleet driver monitoring: [Samsara](https://www.samsara.com/products/cameras/drowsiness-detection), [IEEE Spectrum on Nauto](https://spectrum.ieee.org/ai-dashcam-driver-safety-nauto)

## Prior work

Kopilot (formerly BUCKL) started at the Dormathon hackathon (24 h, 4 people) as a phone app; the pre-drive readiness model and
eye-engine thresholds come from it. The ESP-Mosaico build, Car Check, Car Walkaround, Agora voice and tools,
and Bahasa Melayu support are new for this event.
