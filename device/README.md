# Kopilot on ESP-Mosaico: run it

Physical AI Hackathon Malaysia 2026. Plan: `docs/BUCKL_MOSAICO_PLAN.md`. Architecture: `docs/BUCKL_MOSAICO_ARCHITECTURE.md`.

> `buckl_probe.lua` is syntax-checked but was written before it ran on a board. Test it first (step 2).

## 1. Board

1. Power **off**. Camera module into the **left slot**. Keep USB-C power connected (the battery is small).
2. Hold **Power** → Vibe Mode → Settings → Wi-Fi → join the network on the whiteboard.
3. Home → **Download** → code **100000** → Mosaico Claw → run it.
4. Open Claw's web page from the laptop. Files → upload `buckl_probe.lua`.
5. Claw console: `lua --run-async --path <uploaded path>`.

Routes the script serves:

| Route | Returns |
|---|---|
| `/api/lua/buckl/shot` | one JPEG (320×240) |
| `/api/lua/buckl/imu` | raw accel/gyro (chip units, not g) |
| `/api/lua/buckl/button` | AI Button single-click count (GPIO 7, active low) |

## 2. Decision gate (by 11:30)

```bash
python device/buckl_fps.py http://BOARD_IP
```

- ≥ 5 frames/s and a sharp `shot.jpg` of a face at ~50 cm → use the board camera.
- Slower → set `BUCKL_FRAME_SOURCE=webcam` and say so in the video. The laptop camera then watches the eyes and is also used for Car Check; the board still gives motion and the AI Button.
- Steady but slightly slow frames → raise `BUCKL_MAX_FRAME_GAP_MS` (e.g. 900) and note it in the README.

## 3. Laptop

```bash
pip install -r requirements.txt
cp .env.example .env      # fill in; .env is gitignored
uvicorn buckl.server:app --port 8000
```

Open <http://localhost:8000/buckl/> → **Enable alarm sound** → look at the camera.

- **Vehicle moving** toggle = simulated movement (office). The alarm only latches while moving, like the phone app.
- **Re-zero mount** after placing the board on its mount (motion baseline: 20 samples, ~1–2 s still).
- Emergency texts are **simulated** (printed in the terminal).

## 4a. Agora voice on the board (current setup, deck p.18)

1. Board runs the Agora device firmware, paired to your Agent Studio bot. In Agent Studio set the system prompt and
   greeting from `buckl/device/agora.py` (`SYSTEM_PROMPT`, `GREETING`), and tools/MCP if available (step 4 below).
2. `.env`: `BUCKL_VOICE=device`, `AGORA_APP_ID`, `AGORA_CUSTOMER_ID`, `AGORA_CUSTOMER_SECRET` (Console → RESTful API),
   `BUCKL_FRAME_SOURCE=webcam`.
3. Start a conversation on the board, then press **Link board voice** on the dashboard: the board should say
   "Kopilot is connected." From then on, microsleep / Car Check events make the board speak first.

## 4b. Agora voice on the laptop (fallback, deck p.17 diagram)

1. `.env`: `AGORA_APP_ID` + `AGORA_APP_CERTIFICATE` (Agora Console, or `agora project env write .env` with the Agora CLI).
2. Optional, for tools: `cloudflared tunnel --url http://localhost:8000` and put the `https://…trycloudflare.com` URL in `BUCKL_PUBLIC_URL`, then restart the server.
3. Dashboard → **Start voice (Agora)**. The backend starts the agent with the Agora Agents SDK (`agora-agents`):
   Deepgram STT → LLM → MiniMax TTS (Agora-managed, no vendor keys), new channel, tokens generated from the certificate.
   The page joins the same RTC channel with the Agora Web SDK, using the laptop mic and speaker. Allow the microphone.
4. The agent greets you and runs the pre-drive questions. Kopilot events (microsleep, harsh brake, Car Check) make it speak first (`session.say`, priority INTERRUPT).
5. With `BUCKL_PUBLIC_URL` set, the agent can call `getDriverState`, `cancelAlert`, `startCarCheck`, `getCarCheck`, `submitPredriveAnswers` ("I'm OK" by voice cancels the countdown). Without it, voice still works but the button gives "I'm OK".
6. **Stop voice** when done: it calls leave so Agora minutes stop. The agent also leaves after 60 s idle.

`BUCKL_LLM=bedrock` + `BEDROCK_LLM_MODEL_ID` + AWS keys switches the agent's LLM to Amazon Bedrock (unverified today).
The tunnel exposes the standalone demo API; `/buckl/` dashboard routes refuse tunnelled requests and `/buckl/tools/*` need `X-BUCKL-Token`. Stop the tunnel after the demo.

## 5. Car Check

Set `BEDROCK_VISION_MODEL_ID` (a Claude model or inference profile with image input enabled in your Region) and AWS credentials with `bedrock:InvokeModel` only. Trigger with the AI Button, the dashboard button, tilting the device (Car Check mode) and pressing the AI Button, or by voice ("check this light").

Measure accuracy: print the 6 icons + one blank, run each 5 times, record hits in the README.

## 6. Tune motion

`buckl/device/motion.py` → `MotionConfig`. Defaults: lift > 45° for 1 s; harsh brake when a sample jumps more than 0.5 × gravity. Watch `Tilt` on the dashboard and jerk the board to set them from real readings.

## Tests

```bash
python -m pytest tests/test_device.py -q
```
