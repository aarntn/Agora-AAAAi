# Handover: the ESP-Mosaico is BUCKL's interface

## DECISION 12:40: plan C+ (board stays on Mosaico firmware). Do this, not the firmware port.

The Agent Studio port is 1–2 h and would land at or after the 14:00 freeze. Instead the board keeps Mosaico Claw
and becomes BUCKL's **eyes, motion sensor, button and screen**; Agora voice runs from the laptop (works today).
That is more real hardware on video than the port (camera + IMU + button + screen vs. mic/speaker only).

```
 ESP-Mosaico (Mosaico Claw + device/buckl_probe.lua)           Laptop (buckl/, uvicorn)
 ┌──────────────────────────────────────┐  GET /api/lua/buckl/shot  ┌───────────────────────────────┐
 │ camera 320x240 JPEG                   │ ◀──────────────────────── │ EyeEngine (MediaPipe)         │
 │ BMI270 IMU (harsh brake, lift)        │  GET /imu, /button        │ journey, alerts, countdown    │
 │ AI button (GPIO 7)                    │ ◀──────────────────────── │ Car Check (offline matcher)   │
 │ 480x480 screen: BUCKL state           │  POST /screen (JSON)      │ Agora voice agent (laptop mic │
 └──────────────────────────────────────┘ ◀──────────────────────── │ + speaker), tools via tunnel  │
                                                                     └───────────────────────────────┘
```

**Board person, now (≈20 min):**
1. Restore the factory image: the one-line esptool command in `~/esp/backups/RESTORE.txt` (or flash official
   firmware from mosaico.ai/en/firmware). Don't flash mybot.
2. Hold Power → Vibe Mode → Wi-Fi (same network as the laptop) → Download → code **100000** → Mosaico Claw → run.
3. Pull this repo. In Claw's web page: Files → upload `device/buckl_probe.lua` → console:
   `lua --run-async --path <uploaded path>`. It prints its URL; send the **board IP** to the laptop person.
4. Check: `python device/buckl_fps.py http://BOARD_IP` (≥ 5 fps, sharp face at ~50 cm).

**Board person's coding agent (≈30 min, the one open item):** `buckl_probe.lua` now has `POST /screen`. The
laptop pushes the screen JSON there every change. `draw()` guesses a `display` module API and reports
`drawn=false` with the reason if that is wrong. Implement `draw()` with **Claw's real display API** (480×480):
background = `color`, big centred `title`, `line` below, `countdown` as a big number when set, `hint` at the
bottom, flash while `alarm`. Reference rendering: `http://<laptop>:8000/buckl/board` (localhost only; ask the
laptop person for a screenshot). Optional: vibration on `alarm` (`buzz()`).
If the screen isn't drawing by **13:45**, film with the laptop's board preview in the corner and say so.

**Laptop person:** `.env` → `BUCKL_FRAME_SOURCE=board`, `BUCKL_BOARD_URL=http://BOARD_IP`, `BUCKL_VOICE=laptop`;
restart; open `/buckl/preflight` (board checks must be green); dashboard → **Laptop voice**; Trip → New trip.
Tested end to end against a simulated Claw board (same routes): 30 fps from `/shot`, IMU read, AI button
started the trip, screen pushes followed the journey, all preflight board checks green.

---

*Everything below is the earlier firmware-route plan (Agent Studio on the board). Not doing it today.*

Sat 28 Nov, 12:20. For whoever has the board (and their coding agent), and whoever runs the laptop.

**The rule:** the driver only uses the ESP-Mosaico. It talks (Agora voice), shows BUCKL's state on its screen,
takes the AI-button press, and (stretch goal) is the camera. The laptop is a backend with no screen
role: face model, alarm logic, Car Check and Agora tools. The laptop dashboard is a debug view only. Keep it
out of the demo video.

```
 ESP-Mosaico (Agora device firmware + BUCKL additions)            Laptop (buckl/, uvicorn)
 ┌──────────────────────────────────────┐   GET  /buckl/device/screen   ┌──────────────────────────┐
 │ mic/speaker ── Agora RTSA ── Agent    │ ───────────────────────────▶ │ EyeEngine (MediaPipe)    │
 │ LCD: state colour + title + line      │   POST /buckl/device/button   │ countdown, alerts        │
 │ AI button (short press)               │ ───────────────────────────▶ │ Car Check (Bedrock)      │
 │ camera JPEG (stretch)                 │   POST /buckl/device/frame    │ speak → board's agent    │
 └──────────────────────────────────────┘ ───────────────────────────▶ └──────────────────────────┘
          ▲  Agent Studio agent calls BUCKL tools over the HTTPS tunnel  ─────────────┘
```

## Status (verified 12:15)

| Piece | State |
|---|---|
| Laptop server with webcam face tracking | Working, about 25–30 fps |
| Agora App ID + certificate | Working: started an agent (laptop mode), with all 5 tools attached |
| HTTPS tunnel + tool token | Working: `getDriverState` answers through the tunnel; without the token → 401 |
| `/buckl/device/*` endpoints | Working over LAN and tunnel; tested |
| Board voice → BUCKL speaks first | Needs the **RESTful API customer ID + secret** (Console → Developer Toolkit → RESTful API) |
| Driver journey (pre-drive → ready → driving → summary) | Working end to end with the board's endpoints and the agent tools (tested live) |
| Car Check | Working, free: offline OpenCV matcher for the 6 symbols on `/buckl/carcheck-sheet` (84% read, 2% wrong in a stress test, rest "try again"). Optional: Agent Studio vision via the `reportWarningLight` tool |
| Board screen / button / camera | **Firmware tasks below** |

## What you need from the laptop person (never commit these)

- `BASE`: the laptop on the LAN, `http://<laptop IP>:8000` (currently `http://172.24.102.74:8000`).
  If venue Wi-Fi blocks device-to-device traffic, use the tunnel `https://….trycloudflare.com` (it changes
  whenever cloudflared restarts) or put both on a phone hotspot.
- `TOKEN`: `BUCKL_DEVICE_TOKEN` from the laptop's `.env`. Send it as header `X-BUCKL-Device-Token`.
  (Not the tool token: that one goes to Agora's cloud. The board endpoints refuse it.)
- Windows may show a firewall prompt for Python the first time the board connects. Allow it on private networks.

## 1. Agent Studio (5 min)

- **System prompt:** copy `SYSTEM_PROMPT` from `buckl/device/agora.py`.
- **Greeting:** `Hi, I'm BUCKL. Before we drive: how many hours did you sleep last night?`
- **Tools/MCP (if offered):** on the laptop, open `http://localhost:8000/buckl/agent/tools` to get the 5 tool
  definitions with the tunnel URL and token filled in.
- Tell the laptop person when a conversation is running, so they can press **Link board voice** (the board should
  say "BUCKL is connected.").

## 2. Firmware task A: screen + button (priority, ~45 min)

Add to the Agora device firmware (`mybot-esp32s31` base, ESP-IDF 6.1). Use `esp_http_client` and cJSON; for an
HTTPS tunnel URL, enable `esp_crt_bundle_attach`.

**Screen:** every 300 ms `GET {BASE}/buckl/device/screen` with header `X-BUCKL-Device-Token: {TOKEN}`:

```json
{"state":"alarm","title":"WAKE UP","line":"Say \"I am OK\" or press AI (8s)","color":"#FF4D5E",
 "alarm":true,"countdown":8,"perclos":0.41,"fps":24.1,
 "car":{"title":"Engine temperature","urgency":"Stop safely now","advice":"...","at":"2026-11-28T..."}}
```

Draw: full-screen background `color`, big `title`, small `line` underneath, and `hint` (what the AI button does
right now, e.g. `AI: start trip`) at the bottom. If `car` is present and its `at` changed,
show `car.title` + `car.urgency` for 10 s. If `alarm` is true, flash the screen (the agent's voice does the
talking). If the request fails 3 times in a row, show `NO LINK` in grey, because the driver has to know when BUCKL is
blind.

States, in journey order:

| `state` | Title | Colour | When |
|---|---|---|---|
| `predrive` | PRE-DRIVE CHECK | blue | Trip not started; the agent asks the 4 questions |
| `ready` | READY TO DRIVE / BREAK FIRST / DON'T DRIVE | green / amber / red | Answers scored (`level` = safe/caution/high) |
| `alert` · `tired` · `microsleep` · `alarm` · `lost` | ALERT · TIRED · EYES CLOSED · WAKE UP · NO FACE | green · amber · red · red · grey | Driving |
| `car_check` | CAR CHECK | blue | Reading a warning light |
| `summary` | TRIP DONE | purple | Trip ended; `line` = "34 min · 2 alerts", `verdict` = one sentence |

**AI button:** on a **short press** (under 1 s), `POST {BASE}/buckl/device/button` (same header, empty body).
The laptop decides what it means from the journey stage and answers with `action`:
`start_trip` (pre-drive or ready), `ok` (during an alert), `car_check` (driving, no alert), `new_trip` (summary).
The agent also has `startTrip` / `endTrip` tools, so "let's go" and "we've arrived" work by voice. Leave the firmware's long presses alone (in mybot: 3 s = Wi-Fi setup, 10 s = erase).

**Keep the LCD's own voice states** (listening/speaking) if they exist: put them in a corner, not over BUCKL's.

## 3. Firmware task B: board camera → laptop (stretch, after A works)

`POST {BASE}/buckl/device/frame`, header `X-BUCKL-Token`, `Content-Type: image/jpeg`, body = one JPEG
(QVGA 320×240, quality ~12 is enough), as fast as it goes (aim for ≥ 8 fps). The laptop then runs with
`BUCKL_FRAME_SOURCE=push` and the webcam is no longer used. If the laptop is still on the webcam it returns 409,
which is expected.
Mount the board facing the driver; Car Check uses the same camera (hold the warning light in front of it, press AI).

If the firmware's camera is only wired for the Agent Studio visual uplink and can't also POST to us, skip this:
the laptop webcam stays as the eyes, and the video says so.

## 4. Laptop person: run it

```bash
python -m uvicorn buckl.server:app --host 0.0.0.0 --port 8000     # --host so the board can reach it
cloudflared tunnel --url http://localhost:8000                     # then BUCKL_PUBLIC_URL=<https url> in .env, restart
```
`.env`: `BUCKL_VOICE=device`, `AGORA_APP_ID`, `AGORA_APP_CERTIFICATE`, `AGORA_CUSTOMER_ID`, `AGORA_CUSTOMER_SECRET`,
`BUCKL_TOOL_TOKEN`, `BUCKL_DEVICE_TOKEN`, a Car Check key (`ANTHROPIC_API_KEY`, or `BEDROCK_VISION_MODEL_ID` +
AWS keys), and `BUCKL_FRAME_SOURCE=push` once task B works.
Test without the board: `curl -H "X-BUCKL-Device-Token: $DEVICE_TOKEN" http://localhost:8000/buckl/device/screen`.
The debug dashboard has the same journey (Start/End trip, a pre-drive form if voice is down). Motion is simulated:
starting the trip counts as moving; there is no motion sensor in this setup.

## Demo script (what the video shows, all on the board)

1. Screen blue `PRE-DRIVE CHECK`. Board: "Hi, I'm BUCKL…". Driver answers the 4 questions by voice.
2. Screen shows the verdict (e.g. amber `BREAK FIRST`), board reads the plan. Driver: "Let's go" (or presses AI).
3. Screen green `ALERT`. Driver closes eyes 2 s → red `WAKE UP` + countdown, board asks "Are you OK?"
4. Driver presses AI (or says "I'm OK") → back to green.
5. Driver holds a printed warning light to the camera, presses AI → blue `CAR CHECK` → the board reads the advice.
6. Driver: "We've arrived." → purple `TRIP DONE`, board reads the summary.

## Cut-offs
- **12:45:** board voice not talking → laptop voice fallback (`BUCKL_VOICE=laptop`), screen task A continues.
- **13:45:** task A not drawing → film the laptop debug view and say the board UI is in progress. Don't pretend.
- **14:00:** freeze.
