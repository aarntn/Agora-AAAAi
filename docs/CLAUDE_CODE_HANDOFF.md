# BUCKL on ESP-Mosaico: Claude Code handoff

Read this file first. It is the full brief for a coding agent (Claude Code, Codex) picking up the
Physical AI Hackathon build. Branch: `buckl-mosaico-hackathon`. Also read `AGENTS.md` (repo rules),
`docs/BUCKL_MOSAICO_PLAN.md` (plan) and `docs/BUCKL_MOSAICO_ARCHITECTURE.md` (architecture).

---

## 0. Ground rules for the agent

- **Today is Sat 28 Nov 2026. Submission closes 15:30 (UTC+8). Feature freeze 14:00.** Prefer small, working changes.
- Round 1 judges **do not run code**. They watch the ≤2-min video and read the README, architecture and repo (~3 min 15 s per team). Anything not shown on video does not score.
- Never claim something works until it has run on the real board. Status words: **Code ready** (tested off-board) → **Built today** (shown on video).
- Label simulations everywhere: vehicle movement (toggle), emergency SMS (printed), readiness model (trained on 30,000 simulated drivers), braking (board jerked by hand).
- Never commit secrets. `.env` and `.env.*` are gitignored; the template is `device/buckl.env.example`.
- Never text real contacts. Standalone mode refuses to start with real Twilio/Supabase credentials. Keep it that way.
- **Use `esp-mosaico-vibe` only as a fallback** (Claw fails by 11:45) or for a stretch status screen. It is a full C/ESP-IDF build with a pinned IDF commit, and its first install (`iris system-update`) may replace Mosaico Claw. If used, keep the same three routes (`/api/lua/buckl/shot`, `/imu`, `/button`).
- Do **not** flash the Agora on-device voice firmware (`mybot-esp32s31`): it replaces the Mosaico firmware and kills Mosaico Claw, the camera and IMU scripts. One board only.
- `AGENTS.md` says ask before adding a dependency. Device packages live only in `backend/requirements-device.txt`.
- The LLM never decides urgency. Car Check: model returns one label, `ADVICE` table in code gives urgency and advice. Wording says "possible"/"may", never a diagnosis.
- Commit messages end with:
  ```
  Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_015SvebC1ZkVc4DnHmaEgX9e
  ```

---

## 1. Event facts (Participant Handbook, Canva)

**Physical AI Hackathon Malaysia** — "Conversational AI meets Physical AI". Sat 28 Nov 2026, 9:00–18:00,
AWS Office, Level 35, Mid Valley City, Kuala Lumpur. Agora × Espressif; up to 40 ESP-Mosaico kits, **event use only, not taken home**.

### Agenda
| Time | Item |
|---|---|
| 9:00–9:30 | Check-in |
| 9:30–9:45 | Opening and briefing |
| 9:45–10:00 | Partner tech talks |
| 10:00–11:00 | Hands-on workshop |
| **11:00–15:30** | **Build time** (lunch 12:00–13:00) |
| **15:30** | **Project submission** |
| 15:30–16:30 | Judging (Round 1) |
| 16:30–17:30 | Finalist presentations |
| 17:30–18:00 | Wrap-up |

### Tracks (pick exactly one; cannot change after deadline)
- **Social Impact** — use Conversational AI, hardware and sensors on a real social/environmental problem; safer, easier, more accessible or sustainable lives. ← **BUCKL's track (road safety)**
- **Best Innovation** — originality, new use case, unexpected combination of technologies.
- **Best Human-AI Experience** — help city council officers capture evidence and record findings while inspecting a shop (licences, hygiene, signboards; link each finding to its photo).

### Submission (by 15:30)
Public repo, README, demo video (**max 2 min**), architecture overview, **Agora explanation**, one track.
Submit at https://hackathon.convoai.club/sign-in

### Judging
- Round 1: two groups of 20 teams, 2–3 judges each, ~3 min 15 s per submission, **no live pitch, code not run**.
- Top 10 announced → Round 2: 5 min each (**3 min pitch + 2 min Q&A**), live to all judges.
- Top finalist per track wins. 3 winners, no overall champion. Ties go to the higher average on the track's criterion.
- Each judge scores 0–5 per criterion. "They rate what is shown, not what is claimed."

| Criterion | Weight | Meaning |
|---|---|---|
| Physical AI & Technical Execution | 25% | AI, software and devices that sense, respond or act in the real world, built well |
| Integration & Use of Agora Technologies | 15% | Agora Conversational AI and/or RTC is central to the experience |
| Functionality & Reliability | 15% | Works end to end, little manual help |
| Innovation & Creativity | 15% | Original idea or unexpected mix of technologies |
| Social Impact & Real-World Value | 15% | Real problem, clear users, clear benefit |
| Presentation & Demo | 15% | Clear story, strong demo |

### Agora starter (from handbook)
- Agents SDK: Python https://github.com/AgoraIO/agora-agents-python · Node/TS https://github.com/AgoraIO/agora-agents-ts · Go https://github.com/AgoraIO/agora-agents-go
- Loop: ASR (ears) → LLM (brain) → TTS (mouth), streamed in an Agora RTC channel.
- Quickstart:
  ```bash
  curl -fsSL https://raw.githubusercontent.com/AgoraIO/cli/main/install.sh | sh
  agora login
  agora init my-test --template nextjs   # choose "Create a new project"
  cd my-test && npm install
  agora project env write server/.env.local
  npm install agora-agents
  npm run dev
  ```
- Prereqs: Luma registration, Agora Discord https://discord.gg/Y8uamt6KNc, Agora Console account https://console.agora.io
- Support: Derek Zheng (derek@agora.io), Hennessy Solis (hennessy.solis@agora.io), Nigel Tan, Nathan Hor (Agora ambassadors).

---

## 2. Device facts (Workshop deck: "ESP-Mosaico + Agora", Trivendran, Agora)

### Hardware
- ESP32-S31 board, 480×480 touch display, microphone + speaker, motion sensor (BMI270), Wi-Fi 6, Bluetooth 5.4, USB-C, small built-in battery.
- Buttons: **Power** (short press on/off; short press when off = run installed IDEA; **hold when off = Vibe Mode**), **AI Button** (each IDEA decides what it does; GPIO 7 active-low per Mosaico Claw board config), **Boot** (with Power for firmware update).
- Charging light: orange charging, white full. **Device keeps restarting = low battery → plug in.**
- Expansion modules (**power off before inserting/removing**, align connectors):
  - **Camera module**: DVP camera, **flips for front- or rear-facing capture, rotates to adjust angle, LEFT slot only**.
  - Interaction module: LEDs, touch pads, key switch sockets, IR emitter, PIR motion, ambient light (not used by BUCKL).

### Terms
- **IDEA** = an app that runs on ESP-Mosaico (`.irisfw` file format).
- **Vibe Mode** = where you install, develop and manage IDEAs.
- **Idea Run** = short-press Power to run the installed IDEA.
- **Coding agent** = Codex, Claude Code, OpenCode or Trae, building IDEAs from the laptop ("Vibe Coding").

### Update firmware first
1. Laptop → https://mosaico.ai/en/firmware
2. Device off, USB data cable to laptop.
3. Hold **Boot**, press **Power** once.
4. Click **Connect Device** → **Latest Official Firmware** → **Start Flashing**. Keep the cable in; press nothing.
5. Done → device off → hold Power → Vibe Mode.
- Old firmware has **no Download button** in Vibe Mode. Updating **may erase installed IDEAs**: reinstall after.

### Install an IDEA
1. Device off → hold Power → Vibe Mode → Settings → Wi-Fi → **join the network on the whiteboard**.
2. Home → **Download** (or swipe left → Add IDEA).
3. Enter the 6-digit code → confirm → download → View IDEA → run.
- Codes: IDEA Center https://mosaico.ai/en/software. **Mosaico Claw (Chat Coding) = code `100000`** ← BUCKL needs this.
- Exit/switch: power off → hold Power → Vibe Mode → swipe left for IDEA list.
- Short press opens Vibe Mode instead of the IDEA → install was interrupted; keep powered and reinstall.

### Develop an IDEA (Vibe Coding, optional stretch for BUCKL)
- Needs: laptop with a coding agent, USB data cable, device in Vibe Mode, **Python ≥ 3.10, Git ≥ 2.28**.
- First prompt (empty folder): "Download the code from https://github.com/esp-mosaico/esp-mosaico-vibe and set up the development environment. Then build this IDEA: [describe]." Plan must include: build the `.irisfw`, install on device, validate on device. Ask for a plan before building.
- Refine in the **simulator** ("Open the simulator. I want to preview the screens."), then: "Follow the esp-mosaico-vibe documentation to build, check and install the IDEA on my device. Report what passed, and what I still need to test on the device."
- Build failed → give the full log to the agent. Install failed → authorise the agent, check Vibe Mode, keep USB connected.

### Agora voice (workshop Part 4) — how BUCKL follows it
Coding is done with Claude (Claude Code). The **runtime voice is Agora**: the backend starts an Agora
Conversational AI agent with the Agents SDK and the laptop joins the RTC channel as the voice device.
- Device side of the agent: **"Today, this is your laptop"** (laptop mic + speaker in the RTC channel). ← BUCKL follows this.
- On-device route (do **not** use today): `AgoraIO-Community/agent-studio-device-firmware`, `AgoraIO-Community/agora-esp32-devkit`, `junlon2006/mybot-esp32s31` (CoreBoard V1.2, RTSA + Signaling). It **replaces Mosaico firmware**; Vibe Mode and IDEAs stop working until official firmware is re-flashed.

---

## 3. What BUCKL is

*Eyes on you. Eyes on your car.* A dashboard co-pilot for Malaysian drivers. Mounted facing the driver
it watches for drowsiness and microsleeps (**Driver Watch**) and feels harsh braking. Flip the camera /
lift it / press the AI Button and it reads a dashboard warning light (**Car Check**). An Agora voice agent
talks the driver through every event. One device, two modes, switched physically.

Origin: the Dormathon BUCKL phone app (this repo, 24 h, 4 people). Hackathon-new code: `device/`,
`backend/app/buckl/`, `backend/app/buckl_server.py`, the docs listed here. Disclose this in the README and video.

---

## 4. Architecture (as built on this branch)

```
ESP-Mosaico (Mosaico Claw + device/buckl_probe.lua)
  /api/lua/buckl/shot   JPEG 320x240
  /api/lua/buckl/imu    raw accel/gyro
  /api/lua/buckl/button AI Button click count
        │ Wi-Fi HTTP (polled)
Laptop: uvicorn backend.app.buckl_server:app --port 8000
  standalone demo API (existing, in-memory, simulated SMS)
  + BucklService (backend/app/buckl/service.py)
      frame loop → FaceReader (MediaPipe, apps/web/public/eyewatch/face_landmarker.task)
                 → EyeEngine (eyes.py, port of engine.ts) → alarm / 10 s countdown / simulated SMS
      IMU loop   → MotionTracker (motion.py): lifted ⇄ mounted, harsh_brake
                 → AI Button count ↑ → run_car_check
      Car Check  → BedrockClassifier (carcheck.py, Converse API) → 1 of 7 labels → ADVICE table
      Voice      → Speaker (agora.py) POST .../agents/{id}/speak, priority INTERRUPT
  /buckl/            local dashboard (alarm sound, frame, toggles) — refuses tunnelled requests
  /buckl/tools/*     Agora custom tools, header X-BUCKL-Token
        │ cloudflared HTTPS tunnel
Agora Conversational AI agent, started by the backend with the Agora Agents SDK (agora-agents, Python)
  from the dashboard "Start voice" button ⇄ RTC ⇄ dashboard page (Agora Web SDK, laptop mic/speaker)
LLM: Agora-managed gpt-4o-mini by default (BUCKL_LLM=agora); BUCKL_LLM=bedrock uses Amazon Bedrock (UNVERIFIED)
```

### Files
| Path | Role |
|---|---|
| `device/buckl_probe.lua` | Board routes. Syntax-checked, **never run on hardware** |
| `device/buckl_fps.py` | Frames/s + latency + saves `shot.jpg` |
| `device/README.md` | Run book (board → laptop → Agora → Car Check → tuning) |
| `device/buckl.env.example` | Env template |
| `backend/app/buckl_server.py` | Entry point; puts `/buckl` routes ahead of the SPA catch-all |
| `backend/app/buckl/eyes.py` | `EyeEngine`, `EyeConfig`, `Signal` |
| `backend/app/buckl/motion.py` | `MotionTracker`, `MotionConfig` |
| `backend/app/buckl/carcheck.py` | `LABELS`, `ADVICE`, `parse_label`, `finding_for`, `BedrockClassifier` |
| `backend/app/buckl/sensors.py` | `Board`, `Webcam`, `FaceReader` |
| `backend/app/buckl/agora.py` | `VoiceAgent` (Agents SDK: start/stop/speak), `SYSTEM_PROMPT`, `tools()` |
| `backend/app/buckl/service.py` | `BucklService` (loops, countdown, events, state) |
| `backend/app/buckl/router.py`, `dashboard.html` | HTTP routes and the local page |
| `backend/tests/test_buckl_device.py` | 7 tests (all 71 repo tests pass) |

### Agent tools (names: letters/digits only, per Agora)
| Tool | Method | Does |
|---|---|---|
| `getDriverState` | GET | state, alarm, countdown, PERCLOS, harsh brakes, mode |
| `cancelAlert` | POST | silence alarm, stop countdown |
| `startCarCheck` | POST | photo → Bedrock → advice |
| `getCarCheck` | GET | latest Car Check result |
| `submitPredriveAnswers` | POST | slept, awake, alert_self, trip_length → Safe/Caution/High risk (no tap test or face reading in voice mode) |

Voice: dashboard → **Start voice** → `POST /buckl/voice/start` starts the agent (tools attached only when
`BUCKL_PUBLIC_URL` is an HTTPS tunnel URL) and returns app id, channel, uid and client token; the page joins with
the Agora Web SDK. **Stop voice** → `POST /buckl/voice/stop` (leave). `GET /buckl/agent/tools` shows the declarations.

### Env
`BUCKL_BOARD_URL`, `BUCKL_FRAME_SOURCE` (board|webcam), `BUCKL_MAX_FRAME_GAP_MS` (500),
`BUCKL_TOOL_TOKEN`, `BUCKL_PUBLIC_URL`, `AGORA_APP_ID`, `AGORA_APP_CERTIFICATE`, `AGORA_AREA` (AP),
`BUCKL_LLM` (agora|bedrock), `BEDROCK_LLM_MODEL_ID`, `AWS_REGION` (ap-southeast-1), `BEDROCK_VISION_MODEL_ID`, AWS credentials.

---

## 5. Task list for the agent (in order)

1. **Prove the board (gate 11:30).** Help the team upload `device/buckl_probe.lua`, run it, then `python device/buckl_fps.py http://BOARD_IP`. Fix Lua errors from the real console output (likely spots: `camera.open` format list, `image.convert`/`frame:data()` for non-JPEG frames, `button.new(7, 0)` if GPIO 7 is already claimed → return `ok=false` and fall back to motion/dashboard trigger).
   - ≥ 5 fps and sharp face → board camera. Slower → `BUCKL_FRAME_SOURCE=webcam`, record that in the README. Steady-but-slow → raise `BUCKL_MAX_FRAME_GAP_MS`.
   - Flipped camera upside-down/mirrored → `camera.set_vflip(true)` / `set_hmirror(true)` in the Lua, or rotate in `FaceReader.read`.
2. **Run the laptop server** (`pip install -r backend/requirements-device.txt`, `.env`, `uvicorn backend.app.buckl_server:app --port 8000`), open `/buckl/`, confirm frames, eye state, tilt, button events. Check `FaceReader` on a real face (blendshape keys `eyeBlinkLeft/Right`, `jawOpen`).
3. **Tune motion** from real readings (`MotionConfig`: `lift_angle_deg`, `lift_hold_ms`, `brake_ratio`). Re-zero via the dashboard after mounting.
4. **Agora**: set App ID + Certificate, start the tunnel, set `BUCKL_PUBLIC_URL`, press **Start voice**. Verify: greeting plays, pre-drive questions → `submitPredriveAnswers`, microsleep → agent speaks first, "I'm OK" → `cancelAlert`. If Agora-managed Deepgram/MiniMax/gpt-4o-mini are rejected for this account, switch vendors in `VoiceAgent.build_agent` (BYOK) and note it. Bedrock LLM is optional (`BUCKL_LLM=bedrock`).
5. **Car Check**: set `BEDROCK_VISION_MODEL_ID` (model with image input enabled in the Region; confirm in the Bedrock console). Print 6 icons + 1 blank, 5 runs each, write the hit rate into the README.
6. **14:00 freeze.** Then: update `docs/BUCKL_MOSAICO_ARCHITECTURE.md` status rows (Code ready → Built today only for what is on video), README section (problem, video link, architecture, Agora explanation, setup, real vs simulated, limits, track), record the video, push, submit.
7. **Stretch only if all above works**: BUCKL status screen on the 480×480 display (Lua `display`/`lvgl` module or a Vibe-Coded IDEA), board vibration on alarm, AWS API Gateway + Lambda for tools.

---

## 6. Demo video script (≤ 2:00)

1. 0:00–0:15 Problem: tired drivers on long Malaysian trips; older cars have no driver monitoring. One **cited** stat.
2. 0:15–0:35 Pre-drive by voice → readiness result.
3. 0:35–1:00 "Vehicle moving (simulated)" on → close eyes → alarm → agent "Are you OK?" → "I'm OK" → countdown cancelled.
4. 1:00–1:10 Jerk the board → "That was a hard stop."
5. 1:10–1:35 Flip camera / press AI Button → Car Check → temperature icon → "Possible engine overheating. Stop safely now…"
6. 1:35–2:00 Architecture frame, real vs simulated, Social Impact close.
Keep USB power in. Record a clean fallback take of every step for Round 2.

---

## 7. Known limits / open questions

- Nothing has run on hardware yet; Lua is syntax-checked only.
- MediaPipe face reader verified to load and run on a blank image only.
- Agora Bedrock LLM config and Claude model availability in ap-southeast-1 not verified.
- Malay ASR not verified; demo in English.
- Crank-sound battery check from the phone app is out of scope (sensing limited to voice, motion, camera).
- Prior work: BUCKL came from Dormathon. Confirm the event allows building on it and get teammates' agreement.

## 8. References
- Mosaico guide https://mosaico.ai/en/guide · firmware https://mosaico.ai/en/firmware · IDEA Center https://mosaico.ai/en/software
- Mosaico Claw https://github.com/esp-mosaico/esp-mosaico-claw · BSP https://github.com/esp-mosaico/esp-mosaico-bsp · Vibe https://github.com/esp-mosaico/esp-mosaico-vibe
- Agora speak API https://docs.agora.io/en/api-reference/api-ref/conversational-ai/speak
- Agora custom tools https://docs.agora.io/en/ai/build/tools/custom-tools
- Figma (BUCKL) file key `YQotwkLvWP68ht9GzTbpf0`
