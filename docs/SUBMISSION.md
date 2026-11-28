# Submission form: Kopilot

Copy each field into https://hackathon.convoai.club/sign-in. Fields marked **TODO** need a link you create
today. Change the Description only after something is shown on video ("they rate what is shown").

---

## Project Title
Kopilot

## Track
Social Impact

## Tagline
Eyes on you. Eyes on your car. A talking dashboard co-pilot that catches microsleeps and explains warning lights.

## Description

**The problem.** Microsleep, nodding off for a few seconds at the wheel, is linked to about **1 in 5 road
crashes in Malaysia** (MIROS, Feb 2026). It peaks on long drives: balik kampung trips, night e-hailing shifts,
long-haul lorry routes. Most cars on Malaysian roads have no driver monitoring, and when a warning light comes
on, many drivers don't know whether to keep driving, book a service or stop now.

**What Kopilot does.** Kopilot turns the ESP-Mosaico into a talking dashboard co-pilot that watches the driver,
checks the car, and explains both by voice in **English or Bahasa Melayu**. The board is the driver's
interface: its 480×480 screen shows Kopilot's state, a tap answers alerts, its motor buzzes, and it turns grey
("NO LINK") if Kopilot goes blind. A trip runs as one journey:

- **Pre-drive check.** The agent asks four questions (sleep, hours awake, alertness, trip length) and the board
  shows Ready / Break first / Don't drive.
- **Car Walkaround (new).** Kopilot guides the driver around the car: four tyre photos from the board camera,
  the dashboard warning lights, then the board listens to the engine for 4 seconds, **sound and vibration
  together** from its microphone and motion sensor, with live spectrum bars on its screen. One verdict:
  fine / book a check / don't drive. The sound check is experimental and says so.
- **Driver Watch.** A camera feeds eye-closure detection (MediaPipe face landmarks + our EyeEngine: PERCLOS,
  blink length, yawns). A microsleep triggers a local alarm at once: the board flashes red and buzzes, and the
  agent asks "You closed your eyes for 2 seconds. Are you OK?". No answer → a 10-second countdown alerts an
  emergency contact (simulated). The agent knows the trip ("You've driven 90 minutes on 5 hours of sleep")
  and suggests a real break at the next R&R, not just "stay alert".
- **Car Check.** Hold a warning light to the camera: an offline matcher picks one of six symbols or says "try
  again"; our own advice table, not generated text, sets the urgency.
- **Trip summary** read aloud on arrival.

**Agora at the centre.** Agora Conversational AI is the driver's whole interface. The backend starts the agent
with the Agora Agents SDK and the laptop joins the RTC channel as the voice device. Kopilot makes the agent speak
first on safety events, and the agent calls **15 custom tools** over an HTTPS tunnel: pre-drive scoring, start
and end trip, driver state, trip context, cancel alert, Car Check and the five walkaround steps. For Bahasa
Melayu and mixed speech we use Agora's own ARES recogniser with en-US + ms-MY turn detection. We also studied,
backed up and built the toolchain for the Agent Studio on-device firmware (voice directly on the board): next.

**Why it's new.** Fleet driver-monitoring cameras (Seeing Machines, Nauto, Samsara) beep at truck drivers;
engine-sound apps (Škoda's recognises ~10 patterns, Škoda only) are one-off phone checks; inspection gates
(UVeye) are fixed stations. Kopilot combines driver watching, a sound + vibration car check and a conversation,
on one low-cost device, in the driver's own language.

**Safety by design.** The alarm never waits for the cloud. Classifiers only pick a label from a fixed list;
urgency and advice come from our tables. Kopilot says "possible" and "may", never diagnoses. An alert can't be
silenced by ending the trip. Face video stays on the laptop.

**Real vs simulated.** Real: board screen, tap, vibration, NO LINK, motion sensor, microphone spectrum and
camera; eye-closure detection; alarm; Agora voice and tools. Simulated or limited: vehicle movement (starting
the trip counts as moving), emergency text (never sent), harsh braking (board moved by hand). The board camera
manages ~0.8 frames/s over a hotspot, so eye tracking uses the laptop webcam. The engine sound check uses
explainable rules not yet calibrated on a running car; tyre photos are judged only with a vision-model key.
The readiness model was trained on 30,000 simulated drivers.

**Prior work.** Kopilot (formerly BUCKL) began as a phone app at the Dormathon hackathon. The ESP-Mosaico build, Car Check, Car
Walkaround, Agora voice and tools, and Bahasa Melayu support were built for this event.

## Built with
ESP-Mosaico (ESP32-S31), Mosaico Claw, Lua (display, audio spectrum, camera, IMU, thread), BMI270 IMU,
camera module, Agora Conversational AI, Agora Agents SDK (Python), Agora ARES ASR, Deepgram, MiniMax TTS,
Agora Web SDK (RTC), MediaPipe Face Landmarker, OpenCV, Python, FastAPI, cloudflared, ESP-IDF (firmware study)

## Repository URL
https://github.com/aarntn/Agora-AAAAi
*(Repository must be public.)*

## Demo URL
**TODO**: Kopilot needs the physical board, so there is no public live demo. Options:
- leave blank / "Hardware demo: see video", or
- the dashboard served through a tunnel during judging only (don't leave it running afterwards).

## Demo Video URL
**TODO**: YouTube (unlisted) or Google Drive link, max 2:00. Shot list: `docs/DEMO_RUNBOOK.md`.

## Presentation URL
**TODO**: slide deck link (Canva/Google Slides, "anyone with the link can view"). Outline below.

## Cover Image
`docs/cover.png` (1600×900; source `docs/cover.svg`). Replace with a photo of the real device
on a dashboard mount if you have time: real hardware scores better than a graphic.

## Extra Links
- Architecture: https://github.com/aarntn/Agora-AAAAi/blob/main/docs/BUCKL_MOSAICO_ARCHITECTURE.md
- Run book: https://github.com/aarntn/Agora-AAAAi/blob/main/device/README.md
- Demo runbook: https://github.com/aarntn/Agora-AAAAi/blob/main/docs/DEMO_RUNBOOK.md
- Original Kopilot phone app (prior work): https://github.com/aarntn/Dormathon-LaPeace-Taylors

---

## Presentation outline (Round 2: 3 min pitch + 2 min Q&A)

1. **Hook** (20 s): "Two seconds with your eyes closed at 110 km/h is about 60 metres driven blind."
2. **Problem** (25 s): drowsy driving on long Malaysian trips; older cars have no driver monitoring; warning lights confuse drivers. One cited stat.
3. **Kopilot** (20 s): one device, two modes, a voice that talks to you.
4. **Live demo** (75 s): pre-drive verdict on the board → Car Walkaround (tyre, engine bars) → "jom gerak" → microsleep → red flash + buzz → agent asks → "saya okay" → warning light → advice → trip summary.
5. **How it works** (25 s): architecture slide; Agora agent speaks first and calls tools; safety path is local.
6. **Impact + next** (15 s): e-hailing and lorry fleets; everything on the board (Lua logic, ESP-DL eye model, Agora RTSA voice on-device); calibrated engine-sound model; real emergency SMS.
Q&A prep: false alarms (calibration + movement gate), privacy (no video leaves the car), why not just a phone (always-on mount, physical modes, hardware cost), Agora's role, what's simulated.
