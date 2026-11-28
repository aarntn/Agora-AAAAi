# BUCKL on ESP-Mosaico — Build Plan

**Physical AI Hackathon Malaysia 2026 · Sat 28 Nov · AWS Office, Mid Valley**
Tagline: *Eyes on you. Eyes on your car.*
Track: **Social Impact** (road safety)

> Status: plan only. Nothing here has run on the board yet. Every item marked
> UNTESTED must be proven before the team relies on it.

---

## 1. Rules that shape this plan (from the Participant Handbook)

| Fact | What it means for us |
|---|---|
| Build time 11:00–15:30, lunch 12:00–13:00 | ~3.5 real hours of building. Feature freeze at 14:00. |
| Submit by **15:30**: repo, README, demo video (max 2 min), architecture overview, Agora explanation, one track | Video and README are deliverables, not afterthoughts. Start them at 14:00. |
| Round 1: judges review each submission alone, about **3 min 15 s**, **no live pitch, code is not run** | The **video and README decide whether we reach the top 10**. The demo must be visible and clear on video. |
| "They rate what is shown, not what is claimed" | Show every feature working on camera. Don't list features we can't show. |
| Top 10: 3 min pitch + 2 min Q&A, live demo | Rehearse a live demo with a fallback recording. |
| Same 6 criteria for every track | See section 9. |
| Kits stay at the event | Don't plan anything that needs the board after today. |
| Agora Agents SDK: Python / Node.js / Go; CLI `agora init --template nextjs` | Use the Python SDK next to our FastAPI backend, or the Next.js template if Person C prefers. |

### What the workshop deck changes (v2)

| Workshop says | Change to this plan |
|---|---|
| Install Mosaico Claw with IDEA code **100000** (Vibe Mode → Wi-Fi on whiteboard → Download → enter code) | Setup in §5 now uses this instead of hunting in IDEA Center |
| Agora voice: "Your device… **Today, this is your laptop.**" | Laptop mic/speaker for the agent is the expected path, not a compromise. Say "per workshop setup" in the README |
| On-device Agora voice (`mybot-esp32s31` + `agent-studio-device-firmware`) **replaces** Mosaico firmware; Vibe Mode and IDEAs stop working | **Not doing it.** We need Claw for camera + IMU and have one board. Listed as future work only |
| Camera module **flips front/rear and rotates** | Car Check = flip camera to rear-facing (dashboard side) instead of lifting the whole board. Motion still confirms the switch |
| **AI Button**: each IDEA decides what it does | AI Button = "check this warning light now" (Lua `button` module). Clear physical trigger on video |
| Device restarts when battery is low (65 mAh) | Keep it on USB-C power the whole time, including the video |
| Official custom-app path = Vibe Coding (`esp-mosaico-vibe`, `.irisfw`, simulator, needs Python ≥3.10, Git ≥2.28) | Optional stretch: a BUCKL status screen on the 480×480 display. Only after the core loop works; Lua in Claw stays the sensing layer |
| Re-flashing official firmware **may erase IDEAs** | If anyone re-flashes, reinstall Claw (100000) and re-upload `buckl_probe.lua` |
| Interaction Module (PIR, ambient light, LEDs) exists | Not needed; don't spend time on it |

---

## 2. The product in one paragraph

BUCKL is a dashboard co-pilot for Malaysian drivers. Mounted facing the driver,
the ESP-Mosaico watches for drowsiness and microsleeps, feels harsh braking
through its motion sensor, and a voice agent talks the driver through it ("You
closed your eyes for two seconds. Are you OK?"). Lift it off the mount and point
it at the dashboard, and it switches to **Car Check**: it reads a warning light
and the agent explains in plain words whether to keep driving, book a service, or
stop now.

**One device, two modes, switched by motion.** That is the physical-AI hook.

---

## 3. What we reuse from the Dormathon repo

Repo: `aarntn/Dormathon-LaPeace-Taylors` (React 19/Vite/TS + FastAPI).

| BUCKL feature | New build | Reuse from repo | Honest state |
|---|---|---|---|
| Drowsiness watch | Board camera → laptop MediaPipe → `EyeEngine` | `apps/web/src/eyewatch/engine.ts` (pure TS, takes `eyeClosed/jawOpen/faceVisible` per frame), `model.worker.ts`, calibration | Engine real; needs a new frame source |
| Movement gate | Board IMU or demo "moving" toggle replaces GPS speed | `MovementGate`, `pretendMoving` | In an office, movement is **simulated** — say so |
| Pre-drive check | Agent asks the 4 questions aloud | `backend/app/readiness.py`, `readiness_model.json` | Model trained on **30,000 simulated drivers** — say so |
| "Are you OK?" | Agent asks, voice reply cancels the countdown | Emergency countdown, `/trips/{id}/emergency/cancel` | Keep SMS **simulated** (standalone mode); never text real contacts |
| Harsh braking | IMU spike → event → brake trend | `/trips/{id}/events`, `/patterns` | New code; demo by jerking the board by hand |
| Warning light | Board camera → vision model → fixed advice table | `ScanAWarningLight.tsx`, `DASHBOARD_SCENARIOS` advice text | **Today it's scripted (`stub: True`). No model exists.** Must build. |
| Engine crank sound | **Cut** | `crank.ts` | Audio analysis, outside "voice AI, motion, camera". Ask organisers if you want it back. |
| Alarm | Laptop speaker + board vibration if easy | `alarm.ts` | Alarm must not depend on the cloud |

---

## 4. Architecture

```
┌──────────── ESP-Mosaico (Mosaico Claw, Lua) ────────────┐
│  camera (left slot)   BMI270 IMU   [vibration, screen]  │
│  GET /api/lua/buckl/shot  -> JPEG                       │
│  GET /api/lua/buckl/imu   -> accel/gyro                 │
└──────────────────────────┬──────────────────────────────┘
                           │ Wi-Fi (same 2.4 GHz hotspot)
┌──────────────────────────▼──────────────────────────────┐
│ Laptop: FastAPI backend (Dormathon standalone + new)    │
│  • board poller: frames + IMU                            │
│  • MediaPipe Face Landmarker -> EyeEngine (alert/tired/ │
│    microsleep/lost)                                      │
│  • mode switch: mounted = Driver Watch, lifted = Car    │
│    Check (IMU orientation/motion)                        │
│  • harsh-brake detector (IMU spike)                      │
│  • /car-check: frame -> vision LLM -> one of 7 labels   │
│    -> advice table (urgency from our code, not the LLM) │
│  • local alarm                                           │
│  • calls Agora /speak on events                          │
│  • exposes tools for the agent (via HTTPS tunnel)        │
└───────┬──────────────────────────────────┬──────────────┘
        │ cloudflared tunnel (HTTPS)       │ REST
┌───────▼──────────────┐        ┌──────────▼──────────────┐
│ Agora Conversational │◄──────►│ BUCKL web app (browser) │
│ AI agent (ASR-LLM-   │  RTC   │ mic + speaker, status,  │
│ TTS), custom tools   │        │ alerts, car report      │
└──────────────────────┘        └─────────────────────────┘
```

**Why voice runs on the laptop, not the board:** the workshop's own Agora setup uses
the laptop as the device mic and speaker. The on-device route (`mybot-esp32s31`,
BotStation) flashes a firmware that replaces Mosaico's, so Vibe Mode, Claw, camera
and IMU scripts stop working. One board can't do both today. State this in the README.

**Why eye detection runs on the laptop:** the board's on-device examples give face
and object detection (`ai_model_gallery`), not eye closure. MediaPipe blendshapes
(`eyeBlinkLeft/Right`, `jawOpen`) are what `EyeEngine` already expects.

### Agora integration (15% of score — make it central)

1. **Agent speaks first on events** — `POST https://api.agora.io/api/conversational-ai-agent/v2/projects/{appid}/agents/{agentId}/speak`
   with `{"text": "...", "priority": "INTERRUPT"}`. Max 512 bytes. Not supported
   with `mllm` configs, so use the ASR-LLM-TTS pipeline.
2. **Custom tools** (HTTPS absolute URL, declared in `llm.tools`):
   - `get_driver_state` → `{state, closed_seconds, tired_minutes, moving}`
   - `cancel_alert` → cancels the countdown when the driver says they're fine
   - `start_car_check` / `get_car_check` → latest warning-light result and advice
   - `submit_predrive_answers` → readiness score from the 4 questions
3. **System prompt** keeps the agent short, calm, never diagnosing: "may", "possible",
   "pull over when safe". Advice text comes from our table, not invented by the LLM.

Malay speech recognition is unverified. Demo in English, mention BM as next step.

---

## 5. Board side (Mosaico Claw + Lua)

Files delivered: `buckl_probe.lua`, `buckl_fps.py`.

`buckl_probe.lua` (UNTESTED) keeps the camera open at 320×240 and serves:
- `GET /api/lua/buckl/shot` — one JPEG
- `GET /api/lua/buckl/imu` — one raw sample (raw chip units, not g)

Setup (per workshop):
1. Power **off**. Camera module into the **left slot**, connectors aligned. Plug in USB-C power.
2. Press and **hold Power** → Vibe Mode. Settings → Wi-Fi → join the network on the
   whiteboard (laptop on the same network).
3. Home → **Download** (or swipe left → Add IDEA) → code **100000** → Mosaico Claw →
   download → View IDEA → run. No Download button = old firmware → re-flash at
   mosaico.ai/en/firmware (hold Boot, press Power, Connect Device, Latest Official).
4. Open Claw's web page from the laptop; note the board's IP.
5. Upload `buckl_probe.lua` via the Files page; console: `lua --run-async --path <file>`.
6. Laptop: `python buckl_fps.py http://BOARD_IP` → frames/s, latency, saves `shot.jpg`.
7. Exit/switch IDEA: power off → hold Power → Vibe Mode → swipe left.

AI Button (add after the probe works, UNTESTED): Claw has a Lua `button` module.
Map an AI Button press to a flag the backend polls (`/api/lua/buckl/button`) and
trigger Car Check from it. Check the button's device name in Claw's board config.

Note: camera shares GPIO33/34 with USB Serial/JTAG — expect the USB console to
misbehave with the camera in; use the web console or UART.

---

## 6. Decision gate at 11:30

Check `shot.jpg` with a face at ~50 cm and a printed warning icon at ~25 cm.

| Result | Decision |
|---|---|
| ≥ 5 frames/s and face sharp | Board camera does both modes |
| < 5 frames/s | **Laptop webcam watches eyes**; board does Car Check + motion. Say so in the video |
| Focus can't serve both distances | Set focus for the face (V1.4 module is manual focus; V1.2 OV3640 is fixed); Car Check holds the icon at the same distance |
| Flipped camera gives upside-down/mirrored frames | `camera.set_vflip` / `set_hmirror` in Lua, or rotate on the laptop |
| Probe still broken at 11:45 | Ask a mentor. Meanwhile build voice + Car Check on the webcam so nothing stalls |

The 5 frames/s cutoff is an estimate: `EyeEngine` treats a frame gap over 500 ms
(`maxFrameGapMs`) as "face lost", so slow or jittery frames cause false alarms. If
frames are slow but steady, raising `maxFrameGapMs` and `microsleepMs` is a valid
tuning — note it.

---

## 7. Components to build

### 7.1 Frame bridge (Person A)
- Python loop polling `/shot`; feed frames to MediaPipe Face Landmarker (Python
  `mediapipe` Tasks API, same `face_landmarker.task` file from `apps/web/public/eyewatch/`).
- Port `EyeEngine` logic to Python, **or** push signals to the browser over
  WebSocket and keep the TS engine. Porting ~130 lines is likely faster than
  wiring a socket — pick one by 12:00.
- Keep `eyeConfig` thresholds; recalibrate per person (look 5 s, blink twice).

### 7.2 Motion (Person A)
- Poll `/imu` at ~10–20 Hz.
- **Mode switch:** primary trigger = **AI Button** press or camera flipped to rear
  (workshop: the module flips front/rear). Motion confirms: mounted (stable) vs
  lifted (orientation change), ~1 s debounce. Record raw readings for both first; thresholds come
  from data, not guesses.
- **Harsh brake:** short accel spike on the forward axis above a threshold →
  `POST /trips/{id}/events` → agent: "That was a hard stop."
- **Moving flag:** demo toggle stays the honest default in an office.

### 7.3 Car Check (Person B)
- Endpoint takes the latest frame, sends it to an image-capable LLM with a
  constrained prompt: answer exactly one of
  `oil | battery | temperature | check_engine | brake | tyre_pressure | unreadable`.
- Map label → urgency + advice from a fixed table (extend `DASHBOARD_SCENARIOS`).
- Return `stub: False` **only** on this real path; keep `stub: True` for scripted
  demo scenarios.
- Test set: print the 6 icons (plus one blank) on paper / show on a phone screen.
  Run each 5 times; write the hit rate in the README. Even 5/6 is a real number.

### 7.4 Voice agent (Person C)
- Agora agent with the custom tools in §4, tunnel up via cloudflared.
- Event → `/speak` hook from the backend.
- "I'm OK" flow: agent asks → user answers → agent calls `cancel_alert` → countdown stops.
- Pre-drive: 4 questions → `submit_predrive_answers` → Safe / Caution / High risk spoken back.

### 7.5 App (Person C, light touch)
- Reuse the BUCKL screens; add a "Device" status card (connected, mode, frames/s).
- Big state banner: Alert / Tired / Microsleep / Car Check.

---

## 8. Timeline

| Time | Person A — board | Person B — AI | Person C — voice & app |
|---|---|---|---|
| 11:00–11:30 | Probe, fps test, focus check | Car Check endpoint skeleton, print icons | Agora agent up, tunnel running |
| 11:30 | **Decision gate (§6)** | | |
| 11:30–12:00 | Frame bridge → MediaPipe | Vision prompt + label table | `/speak` from backend |
| 12:00–13:00 | Lunch (eat; one person keeps things running) | | |
| 13:00–14:00 | EyeEngine on live frames; IMU mode switch; brake spike | Accuracy test, numbers into README | Tools: cancel, car check, pre-drive |
| **14:00** | **Feature freeze.** Integrate, fix only | | |
| 14:00–14:45 | Full run-through ×3 | Architecture diagram + README | Record video takes |
| 14:45–15:15 | Edit video ≤ 2:00, final README, Agora explanation | | |
| 15:15–15:30 | Push public repo, submit, pick **Social Impact** | | |

---

## 9. Scoring map

| Criterion | Weight | How we earn it on video |
|---|---|---|
| Physical AI & Technical Execution | 25% | Board visibly sensing: camera frames, motion switches mode, brake spike — real, not mocked |
| Agora Integration | 15% | Agent speaks first on a microsleep; agent calls tools (cancel alert, read car check) |
| Functionality & Reliability | 15% | One unbroken take end to end; show the alarm works even if voice lags |
| Innovation & Creativity | 15% | Drowsiness detection isn't new — the novelty is one motion-switched device that watches driver *and* car, and talks |
| Social Impact | 15% | Malaysian road deaths, fatigue on long drives (balik kampung, e-hailing, lorry drivers); cheap add-on for older cars without driver monitoring. **Find a cited stat before using any number.** |
| Presentation & Demo | 15% | Tight 2-minute story, captions, clear "simulated" labels |

---

## 10. Demo script (~90 s inside the 2-min video)

1. **0:00–0:15** Problem: tired drivers, older cars, no co-pilot. One line, one stat (cited).
2. **0:15–0:35** Pre-drive: agent asks how you slept → "Caution".
3. **0:35–1:00** Driving (moving toggle on, labelled *simulated movement*): close eyes →
   alarm → agent: "Are you OK?" → "I'm fine" → countdown cancels.
4. **1:00–1:10** Jerk the board → "Hard stop noted."
5. **1:10–1:35** Flip the camera / press the AI Button → Car Check → point at temperature light →
   "Possible overheating. Pull over when safe and let the engine cool."
6. **1:35–2:00** Architecture in one frame + what's real vs simulated + Social Impact close.

Record a clean fallback take of every step in case live fails in Round 2.

---

## 11. Honesty & submission checklist

- [ ] **Prior work disclosed**: BUCKL started at Dormathon (24 h, 4 people). Check the
      rules on existing code, get teammates' OK, and list in the README what was
      built today (board bridge, motion, Car Check model, Agora voice).
- [ ] Labelled as simulated: movement/speed, braking in office, SMS, readiness model
      training data.
- [ ] Car Check accuracy reported as measured, on printed icons.
- [ ] No real emergency contacts texted.
- [ ] No secrets committed (Agora App ID/Certificate, LLM keys in `.env`, gitignored).
- [ ] README sections: problem, demo video link, architecture diagram, **Agora
      explanation** (agent, `/speak`, tools), hardware setup, how to run, limits, track.
- [ ] Public repo; video ≤ 2:00; exactly one track: **Social Impact**.

---

## 12. Risks

| Risk | Fallback |
|---|---|
| Board frames too slow | Webcam for eyes, board for Car Check + motion |
| Mosaico Claw won't install / Lua errors | Mentor; `wifi_http_cam` firmware gives `/jpg` and `/stream` but no IMU — needs ESP-IDF 6.2 build, likely too slow today |
| Venue Wi-Fi blocks device-to-laptop | Phone hotspot (2.4 GHz) |
| Tunnel fails | Agent still speaks via `/speak` (outbound only); tools degrade |
| Vision model misreads | Constrained labels + "unreadable" path; demo with best-lit icon |
| Agent latency in demo | Local alarm fires first, voice follows |
| Board keeps restarting | Low battery: keep USB-C power connected |
| Someone flashes the Agora/MyBot firmware | Claw and our scripts vanish. Re-flash official firmware, reinstall Claw (100000), re-upload Lua — costs ~15 min |
| Venue Wi-Fi isolates devices | Use the whiteboard network first; phone hotspot second |

## Future work (say in README, don't build today)

- Agora voice on the device itself (`agent-studio-device-firmware` / `mybot-esp32s31`) once one firmware can run voice, camera and IMU together.
- BUCKL screen as a proper `.irisfw` IDEA via esp-mosaico-vibe.
- Malay speech, real vehicle motion from OBD-II/GPS.

---

## References

- Agora speak API: https://docs.agora.io/en/api-reference/api-ref/conversational-ai/speak
- Agora custom tools: https://docs.agora.io/en/ai/build/tools/custom-tools
- Agora Agents SDK (Python): https://github.com/AgoraIO/agora-agents-python
- Mosaico guide: https://mosaico.ai/en/guide · install: /en/guide/install · develop: /en/guide/develop · firmware: https://mosaico.ai/en/firmware
- Workshop deck: "ESP-Mosaico + Agora" (Trivendran, Agora)
- Vibe Coding: https://github.com/esp-mosaico/esp-mosaico-vibe
- On-device voice (future): https://github.com/AgoraIO-Community/agent-studio-device-firmware, https://github.com/junlon2006/mybot-esp32s31
- Mosaico Claw: https://github.com/esp-mosaico/esp-mosaico-claw
- BSP examples (`wifi_http_cam`, `ai_model_gallery`, `imu_gesture`): https://github.com/esp-mosaico/esp-mosaico-bsp
- Our repo: https://github.com/aarntn/Dormathon-LaPeace-Taylors
- Support: Derek Zheng (derek@agora.io), Hennessy Solis (hennessy.solis@agora.io), Discord https://discord.gg/Y8uamt6KNc
