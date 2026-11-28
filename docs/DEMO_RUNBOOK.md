# Demo runbook

For whoever films and presents. The driver only ever touches the ESP-Mosaico: its screen (tap) and Kopilot's
voice. The laptop is the brain: keep it out of the shot, or in a corner, never as the UI.

## Pages on the laptop (localhost only)

| Page | Use |
|---|---|
| `http://localhost:8000/buckl/preflight` | **Run before every take.** Green = ready; each red line says how to fix it |
| `http://localhost:8000/buckl/board` | Board screen preview (same JSON the board draws) |
| `http://localhost:8000/buckl/carcheck-sheet` | 6 warning lights + 1 blank. Print it, or show a card full screen on a phone |
| `http://localhost:8000/buckl/` | Debug dashboard: camera, trip controls, events, **Laptop voice** |

## Before every take: one command

```bash
.venv/bin/python device/demo_ready.py
```
Checks latest code, laptop + board on the same hotspot, board scripts (uploads and restarts the board if they
are out of date), server, tunnel reaching this laptop, Agora keys, preflight, board taps / buzz / microphone,
then resets to a fresh pre-drive with English alerts. Every FAIL line says what to do. Wait for
**READY FOR THE TAKE**, then dashboard → Enable alarm sound → Laptop voice.

## 15 minutes before filming

1. Board and laptop on the **same phone hotspot** (venue Wi-Fi blocks device-to-device). Board on Mosaico Claw;
   the scripts start by themselves on boot. Board screen shows blue PRE-DRIVE CHECK, or grey NO LINK until the
   laptop runs.
2. `cloudflared tunnel --url http://localhost:8000` → if the URL changed, set `BUCKL_PUBLIC_URL` in `.env`.
   `.env`: `BUCKL_BOARD_URL=http://<board IP>`, `BUCKL_FRAME_SOURCE=webcam`, `BUCKL_LANGUAGES=en-US,ms-MY`.
3. `.venv/bin/python -m uvicorn buckl.server:app --host 0.0.0.0 --port 8000` → **Preflight** all required green.
4. Dashboard → **Enable alarm sound** → **Laptop voice** → hear the greeting. Laptop speaker next to the board.
   Laptop webcam pointed at the driver's face, out of shot.
5. Quick checks: `curl http://<board IP>/api/lua/buckl/buzz?ms=300` (feel it); two Car Check cards.
6. Dashboard → Trip → **New trip** so the take starts clean.

## Shot list (max 2:00)

| # | Time | On camera (board in frame) | Says / does | Board screen |
|---|---|---|---|---|
| 1 | 0:00 | Title card + the stat | "Microsleep is linked to 1 in 5 crashes in Malaysia (MIROS)" | |
| 2 | 0:08 | Board on the dash, driver sits | Kopilot: "Hi, I'm Kopilot. You can talk to me in English or Bahasa Melayu…" | blue PRE-DRIVE CHECK |
| 3 | 0:15 | Driver answers in Malay: "Tidur lima jam… mengantuk sikit… balik kampung" | Kopilot reads the result in Malay | amber BREAK FIRST |
| 4 | 0:30 | "Check my car." Board held at a tyre, tap; then near the engine bay (or a running car) | Kopilot: tyre result; "Listening… engine sounds normal" | CAR WALKAROUND → live spectrum bars → CAR CHECKED |
| 5 | 0:50 | "Jom gerak." | "Let's go. I'll keep an eye on you." | green ALERT |
| 6 | 0:58 | Driver closes eyes 2+ s | "You closed your eyes… Are you OK?" | red WAKE UP, **flashing + buzzing** |
| 7 | 1:10 | Driver: "Saya okay" (or taps the screen) | Kopilot: OK, and suggests a break at the next R&R | back to green |
| 8 | 1:22 | Hold a warning-light card to the camera: "What's this light?" | Board reads the advice | CAR CHECK → result |
| 9 | 1:37 | "Dah sampai." | Trip summary read aloud | purple TRIP DONE |
| 10 | 1:45 | Architecture slide | Voice-over: Agora agent + 15 tools, board = screen/tap/buzz/mic/IMU, laptop = eyes; simulated: movement, SMS; engine sound check experimental | |

**Optional extra takes (safety net):** at shot 6 say nothing for 10 s → "I have alerted your emergency
contact" (simulated, say so). **NO LINK:** stop the laptop server → board goes grey and buzzes once.

## If something breaks mid-take

| Symptom | Do |
|---|---|
| Voice silent | Dashboard → stop and start **Laptop voice**; allow the mic; check the speaker volume |
| Malay not understood | Speak shorter sentences; fallback `BUCKL_LANGUAGES=en-US` + restart (English only) |
| Board grey NO LINK | Laptop server running? Same hotspot? `curl -X POST http://<board IP>/api/restart` (back in ~15 s) |
| Agent doesn't call tools | Check the tunnel in preflight. Taps on the board drive the whole journey without voice |
| Car Check "could not read" | Card flat, 20–30 cm, no glare; tap again. Oil / check engine are most reliable |
| Alert won't clear | Eyes open first, then "I'm OK" or a tap. Ending a trip is refused while an alert runs (by design) |
| Engine check says "knocking" in a noisy room | It is experimental; film it next to a running car, or skip the sound result and show the bars |

## What we can honestly claim

- The ESP-Mosaico runs Mosaico Claw with two Lua jobs: it is Kopilot's **screen, tap button, vibration, NO LINK
  watchdog, motion sensor, microphone (spectrum) and camera**. Voice is an **Agora Conversational AI agent** on the
  laptop's mic and speaker (Agents SDK); Kopilot makes it speak first on alerts and it calls 14 Kopilot tools over the
  tunnel. English + Bahasa Melayu via Agora's ARES recogniser.
- **Eye tracking runs on the laptop webcam**: the board camera manages ~0.8 frames/s over a hotspot, below our
  5 fps gate. Say so.
- **Engine sound check is experimental**: explainable rules on the board's spectrum and vibration, not a trained
  model, not yet calibrated on a running car. It names a *possible* cause and asks for a mechanic's check.
- Tyre photos are real; they are judged only with a vision-model key, otherwise Kopilot says "photo taken".
- On-device Agora voice (Agent Studio firmware) is **future work**: we backed up the factory flash, set up
  ESP-IDF and built the firmware for the S31; porting the Agent Studio flow didn't fit before the freeze.
- "Moving" starts with the trip (no vehicle speed); harsh braking is the board's real IMU moved by hand;
  emergency texts are simulated.
