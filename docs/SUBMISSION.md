# Submission form: BUCKL

Copy each field into https://hackathon.convoai.club/sign-in. Fields marked **TODO** need a link you create
today. Change the Description only after something is shown on video ("they rate what is shown").

---

## Project Title
BUCKL

## Track
Social Impact

## Tagline
Eyes on you. Eyes on your car. A talking dashboard co-pilot that catches microsleeps and explains warning lights.

## Description

**The problem.** Drowsy driving is a known cause of road crashes, and it peaks on long Malaysian drives:
balik kampung trips, night e-hailing shifts and long-haul lorry routes. Most cars on Malaysian roads are
older models with no driver-monitoring system, and when a dashboard warning light comes on, many drivers
don't know whether to keep driving, book a service or stop now.
*(Add one cited statistic here, e.g. from MIROS or JKJR, before submitting.)*

**What BUCKL does.** BUCKL turns the ESP-Mosaico into a low-cost dashboard co-pilot with two modes,
switched physically:

- **Driver Watch** (mounted, camera facing the driver): the camera feeds eye-closure detection
  (MediaPipe face landmarks + our EyeEngine: PERCLOS, blink length, yawns). A microsleep triggers a local
  alarm immediately, then the Agora voice agent asks "You closed your eyes for 2 seconds. Are you OK?".
  If the driver doesn't answer, a 10-second countdown alerts an emergency contact (simulated in the demo).
  The motion sensor (BMI270) detects harsh braking.
- **Car Check** (camera flipped or AI Button pressed): the camera reads a dashboard warning light. A vision
  model returns exactly one label from a fixed list, and BUCKL's own advice table, not generated text,
  decides the urgency: Monitor, Book service soon, or Stop safely now. The agent explains it in plain words.

**Agora at the centre.** Agora Conversational AI is the driver's interface. The backend starts the agent with
the Agora Agents SDK, and the laptop joins the RTC channel as the voice device, as set up in the workshop.
BUCKL makes the agent speak first on safety events, and the agent calls our custom tools: read driver state,
cancel an alert when the driver says "I'm OK", run and read a Car Check, and score a spoken pre-drive
readiness check. Hands stay on the wheel.

**Safety by design.** The alarm never waits for the cloud. Face video stays on the laptop; only events and
the single Car Check photo leave it. BUCKL never diagnoses: it says "possible" and "may".

**Real vs simulated.** Real: board camera and motion sensor, eye-closure detection, alarm, Agora voice and
tools, Car Check classification (accuracy measured on printed icons: **TODO x/30**). Simulated for the office:
vehicle movement (toggle), braking (board moved by hand), emergency text (printed, never sent). The
pre-drive readiness model was trained on 30,000 simulated drivers.

**Prior work.** BUCKL began as a phone app at the Dormathon hackathon. The ESP-Mosaico device build, motion
logic, Car Check classification and Agora voice integration were built for this event.

## Built with
ESP-Mosaico (ESP32-S31), Mosaico Claw, Lua, BMI270 IMU, camera module, Agora Conversational AI,
Agora Agents SDK (Python), Agora Web SDK (RTC), MediaPipe Face Landmarker, Python, FastAPI,
Amazon Bedrock (Claude, vision), AWS, cloudflared, React, TypeScript

*(Remove Amazon Bedrock if Car Check ends up on another model.)*

## Repository URL
https://github.com/aarntn/Agora-AAAAi
*(Repository must be public. Move the backend here before submitting.)*

## Demo URL
**TODO**: BUCKL needs the physical board, so there is no public live demo. Options:
- leave blank / "Hardware demo: see video", or
- the dashboard served through a tunnel during judging only (don't leave it running afterwards).

## Demo Video URL
**TODO**: YouTube (unlisted) or Google Drive link, max 2:00. Script: `docs/BUCKL_MOSAICO_PLAN.md` §10.

## Presentation URL
**TODO**: slide deck link (Canva/Google Slides, "anyone with the link can view"). Outline below.

## Cover Image
`docs/cover.png` (1600×900; source `docs/cover.svg`). Replace with a photo of the real device
on a dashboard mount if you have time: real hardware scores better than a graphic.

## Extra Links
- Architecture: https://github.com/aarntn/Agora-AAAAi/blob/main/docs/BUCKL_MOSAICO_ARCHITECTURE.md
- Run book: https://github.com/aarntn/Agora-AAAAi/blob/main/device/README.md
- Original BUCKL phone app (prior work): https://github.com/aarntn/Dormathon-LaPeace-Taylors

---

## Presentation outline (Round 2: 3 min pitch + 2 min Q&A)

1. **Hook** (20 s): "Two seconds with your eyes closed at 110 km/h is about 60 metres driven blind."
2. **Problem** (25 s): drowsy driving on long Malaysian trips; older cars have no driver monitoring; warning lights confuse drivers. One cited stat.
3. **BUCKL** (20 s): one device, two modes, a voice that talks to you.
4. **Live demo** (75 s): microsleep → alarm → agent asks → "I'm OK" → cancelled; flip camera → warning light → advice.
5. **How it works** (25 s): architecture slide; Agora agent speaks first and calls tools; safety path is local.
6. **Impact + next** (15 s): e-hailing and lorry fleets; on-device models; Malay voice; real emergency SMS.
Q&A prep: false alarms (calibration + movement gate), privacy (no video leaves the car), why not just a phone (always-on mount, physical modes, hardware cost), Agora's role, what's simulated.
