# Demo runbook

For whoever films and presents. The driver only ever touches the ESP-Mosaico: its voice, screen and AI button.
The laptop runs BUCKL's backend and stays out of the shot (or in the corner as "the brain", never as the UI).

## Pages on the laptop (localhost only)

| Page | Use |
|---|---|
| `http://localhost:8000/buckl/preflight` | **Run before every take.** Green = ready; each red line says how to fix it |
| `http://localhost:8000/buckl/board` | Board screen preview, drawn from the same JSON the firmware polls; has the AI button |
| `http://localhost:8000/buckl/carcheck-sheet` | 6 warning lights + 1 blank. Print it, or tap a card to show it full screen on a phone |
| `http://localhost:8000/buckl/` | Debug dashboard: camera, metrics, trip controls, events, Laptop voice fallback |

## 15 minutes before filming

1. `python -m uvicorn buckl.server:app --host 0.0.0.0 --port 8000` and `cloudflared tunnel --url http://localhost:8000`.
   If the tunnel URL changed: update `BUCKL_PUBLIC_URL`, restart, and update the tools in Agent Studio.
2. Open **Preflight** → everything required is green.
3. Board on Claw with `buckl_probe.lua` running; `.env` has `BUCKL_FRAME_SOURCE=board`, `BUCKL_BOARD_URL`.
   Dashboard → **Laptop voice** → hear the greeting. Put the laptop speaker next to the board.
4. Board screen shows blue **PRE-DRIVE CHECK** (preflight: board camera, IMU, screen link green).
5. Car Check: try two cards from the sheet; note hits for the slide ("5 of 6 read correctly").
6. Dashboard → Trip → **New trip** so the take starts clean.

## Shot list (target 2:30)

| # | Time | On camera (board in frame) | Says / does | Board screen |
|---|---|---|---|---|
| 1 | 0:00 | Board on the dash mount, driver sits | Board: "Hi, I'm BUCKL. Before we drive: how many hours did you sleep?" | blue PRE-DRIVE CHECK |
| 2 | 0:15 | Driver answers 4 questions (say 5 h, 16 h, a bit tired, over 2 h) | Board reads the result + plan | amber BREAK FIRST |
| 3 | 0:40 | "OK, let's go." | Board: "Let's go. I'll keep an eye on you." | green ALERT |
| 4 | 0:55 | Driver closes eyes 2+ s | Board: "You closed your eyes… Are you OK?" | red WAKE UP + countdown, flashing |
| 5 | 1:10 | Driver: "I'm OK" (or presses AI) | | back to green |
| 6 | 1:25 | Hold the oil card to the camera, press AI | Board reads the advice | blue CAR CHECK → result |
| 7 | 1:50 | "We've arrived." | Board reads the trip summary | purple TRIP DONE |
| 8 | 2:05 | Cut to architecture slide | Voice-over: on-device voice (Agora RTSA), board UI, laptop vision, simulated SMS | |

**Optional extra take (safety net):** at shot 4, say nothing for 10 s → board: "I have alerted your emergency
contact" (simulated; nothing is sent). Say "simulated" in the voice-over.

## If something breaks mid-take

| Symptom | Do |
|---|---|
| Voice silent | Dashboard → stop and start **Laptop voice**; allow the mic; check the speaker volume |
| Board screen frozen / NO LINK | Same Wi-Fi? Firewall prompt? Otherwise film `/buckl/board` and say "board UI preview" |
| Agent doesn't call tools | Check the tunnel (preflight). The board's AI button drives the whole journey without voice |
| Car Check says "could not read" | Hold the card flat, 20–30 cm away, light off the screen glare; press again. Use oil/check engine (most reliable) |
| Alert won't clear | Eyes must open first, then "I'm OK"/AI. Ending a trip is refused while an alert runs (by design) |

## What we can honestly claim

- **Plan C+ (decided 12:40):** the ESP-Mosaico runs Mosaico Claw and is BUCKL's camera, motion sensor (harsh
  braking, lift), AI button and screen. Voice is an **Agora Conversational AI agent** using the laptop's mic and
  speaker (Agents SDK); BUCKL makes it speak first on alerts and it calls BUCKL's tools over the tunnel.
- On-device Agora voice (Agent Studio firmware) is **future work**: the firmware build passed and the factory
  image is backed up, but the port didn't fit before the freeze. Say this; it shows we tried the real route.
- Eye-closure detection runs on the laptop (MediaPipe) from the board's frames. "Moving" starts with the trip
  (no vehicle speed); harsh braking comes from the board's real IMU. Emergency texts are simulated.
- Car Check: a free offline matcher (OpenCV shape matching, on the laptop) recognises the 6 standard symbols on our
  test sheet; it is not a general vision model. Only the label is machine-picked; the advice comes from our own
  table and says "possible cause, not a diagnosis". If the Agent Studio agent can see the board camera, it can
  name the light through `reportWarningLight`, with the same advice table.
