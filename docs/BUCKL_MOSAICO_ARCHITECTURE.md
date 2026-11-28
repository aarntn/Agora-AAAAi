# KopiLot System Architecture

*Eyes on you. Eyes on your car.* Physical AI Hackathon Malaysia 2026 · Track: **Social Impact**

> Labels used in this document:
> **Code ready** = written and unit-tested in `buckl/device/`, not yet proven on the board.
> **Built today** = shown working in the demo video (change a row to this only after it is on video).
> **Stretch** = built today only if the core loop worked by 13:30.
> **Target** = production design, not built at the hackathon.

---

## 1. Design principles

1. **The safety path never waits for the cloud.** Microsleep detection and the alarm run locally. Agora handles conversation. The laptop alarm can run without internet access after the user enables browser audio. The physical display and buzz rely on the local board connection.
2. **Face video never leaves the car.** Eye-closure analysis runs locally (MediaPipe). Agora receives conversation audio and tool data. A configured vision provider receives stills for requested warning-light or tyre checks.
3. **The LLM classifies and talks. It never decides urgency.** For Car Check and the Car Walkaround, the classifier (offline matcher, sound rules, or an optional vision model) returns exactly one label from a fixed list. Urgency and advice come from our own table in code, not from generated text.
4. **One device, two modes, switched physically.** Mounted and facing the driver = Driver Watch. Camera flipped or AI Button pressed = Car Check. The IMU confirms the switch.

---

## 2. Hackathon build

The local FastAPI app serves the mobile dashboard, handles the alarm and countdown, and shares state across browser, board, and Agora actions. The browser can run the walkaround and choose the language for board messages and built-in spoken alerts. These browser routes use the local-only guard. Agora uses separate token-authenticated tool routes.

```mermaid
flowchart LR
  subgraph CAR["In the car: local, works without cloud"]
    subgraph DEV["ESP-Mosaico: Mosaico Claw + Lua"]
      PROBE["buckl_probe.lua<br/>camera, BMI270 IMU, mic spectrum,<br/>vibration motor"]
      SCR["buckl_screen.lua<br/>480x480 screen, tap, alarm flash,<br/>NO LINK"]
    end
    subgraph LAP["Laptop: FastAPI backend"]
      CAM["Webcam -> MediaPipe Face Landmarker<br/>EyeEngine: alert / tired / microsleep"]
      SVC["Journey, alarm, countdown,<br/>trip context"]
      CC["Car Check (offline matcher)<br/>Car Walkaround (tyres, dashboard,<br/>engine sound + vibration rules)"]
      API["Agent tools API (15 tools)"]
      WEB["Dashboard page<br/>Agora Web SDK: laptop mic + speaker"]
    end
  end
  subgraph AGORA["Agora Cloud"]
    AG["Conversational AI agent<br/>ARES or Deepgram ASR, gpt-4o-mini, MiniMax TTS"]
    RTC["Agora RTC channel"]
  end
  PROBE -->|"/imu, /button, /listen, /shot"| SVC
  SVC -->|"POST /screen (queue to screen job)"| SCR
  CAM --> SVC
  SVC --> CC
  SVC -->|"session.say, priority INTERRUPT"| AG
  AG -->|"custom tool calls over HTTPS tunnel"| API
  API --> SVC
  AG <--> RTC
  RTC <--> WEB
```

### Components

| Component | Runs on | What it does | Status |
|---|---|---|---|
| `buckl_probe.lua` | Board (Claw, auto-started by a router rule on boot) | `/shot` (JPEG saved and served as a static file: Claw's Lua replies cut binary at the first 0x00), `/imu`, `/button` (screen taps), `/screen`, `/listen` (32-band mic spectrum + IMU, 4 s), `/buzz` | On the board |
| `buckl_screen.lua` | Board (second Lua job, owns the display) | Draws Kopilot's state; alarm flash on a 500 ms timer; NO LINK after 6 s without updates; taps sampled every ~50 ms | On the board |
| Vibration | Board, Claw `system_control` capability | 600 ms per alarm push (pulses once a second); one short buzz on NO LINK; Claw's timer switches it off | On the board (felt) |
| EyeEngine | Laptop webcam (~28 fps) | MediaPipe blendshapes → alert / tired / microsleep / face lost | Unit-tested; board camera too slow (0.8 fps over hotspot) |
| Journey + alarm | Laptop | Pre-drive → ready → driving → summary; local alarm and 10 s countdown independent of Agora | Unit-tested |
| Car Check | Laptop, offline OpenCV matcher (vision model optional) | One of 6 warning symbols or "try again"; our ADVICE table sets urgency | Unit-tested |
| Car Walkaround | Laptop + board | 4 tyre photos (judged by Claude only with `ANTHROPIC_API_KEY`), dashboard via Car Check, engine sound + vibration → fixed labels (normal, squeal, knocking, rough running, too quiet) → fixed advice → worst-urgency verdict | On the board via the tunnel; **sound rules experimental, uncalibrated** |
| Agora agent | Agora Cloud via the **Agora Agents SDK** | Speaks first on events, runs the conversation, calls 15 tools; prompt holds drowsy-driving and Malaysia guidance; `BUCKL_LANGUAGES=en-US,ms-MY` uses Agora ARES ASR | Starts on Agora (RUNNING, both language modes) |
| Tools API via HTTPS tunnel | Laptop (cloudflared) | `getDriverState`, `getTripContext`, `setDriverLanguage`, `cancelAlert`, `startCarCheck`, `reportWarningLight`, `getCarCheck`, `submitPredriveAnswers`, `startTrip`, `endTrip`, `startWalkaround`, `checkTyre`, `checkDashboard`, `listenEngine`, `getWalkaround` | Live through the tunnel |
| Network | Phone hotspot | Venue Wi-Fi isolates clients (board and laptop could not reach each other) | Working |

**Why voice runs on the laptop and not on the board:** per the workshop setup, the laptop acts as the voice device. Running Agora voice on the board needs a firmware (`mybot-esp32s31`) that replaces Mosaico firmware and stops the camera and IMU scripts. We have one board, so this is future work.

---

## 3. Key flow: microsleep → conversation → cancel

```mermaid
sequenceDiagram
  participant B as ESP-Mosaico
  participant L as Laptop backend
  participant D as Driver
  participant A as Agora agent
  participant M as Agent LLM (gpt-4o-mini)
  L->>L: webcam frames; board IMU over the hotspot
  L->>L: EyeEngine detects eyes closed over the threshold, state MICROSLEEP
  L->>D: Local alarm (no cloud)
  L->>B: POST /screen alarm=true: red flash + buzz
  L->>A: POST /speak "You closed your eyes for 2 seconds. Are you OK?"
  A->>D: Speaks over RTC
  D->>A: "I'm fine"
  A->>M: LLM turn
  M-->>A: Call tool cancelAlert
  A->>L: cancelAlert (HTTPS)
  L-->>A: cancelled = true
  A->>D: "OK. If you feel sleepy, stop at the next R&R."
```

Car Check follows the same pattern: a tap or "what does this light mean?" → backend classifies the frame (offline matcher) → label → our advice table → agent explains it in plain words ("Possible overheating. Pull over when safe and let the engine cool.").

---

## 4. Agora integration

| Feature | How we use it |
|---|---|
| Agent speaks first | Backend calls `POST /v2/projects/{appid}/agents/{agentId}/speak` with `priority: INTERRUPT` on microsleep, harsh brake and Car Check results (max 512 bytes; not available with MLLM configs, so we use the ASR → LLM → TTS pipeline) |
| Custom tools | Declared in `llm.tools`; the agent reads live driver state, cancels alerts, triggers and reads Car Check, scores the pre-drive questions |
| Agent start | Backend `VoiceAgent.start()` with the Agora Agents SDK (`agora-agents`): tokens from App ID + Certificate, `idle_timeout` 60 s, `leave` on Stop voice |
| LLM on Amazon Bedrock (optional, `BUCKL_LLM=bedrock`) | Agora's built-in Amazon Bedrock LLM vendor (`style: "bedrock"`, Bedrock `converse-stream` URL for our model). See Agora docs: Models → LLM → Amazon Bedrock |
| RTC | Driver's voice in, agent's voice out, through the `/buckl/` dashboard (Agora Web SDK 4.24) on the laptop |

Bedrock LLM block (shape only; **unverified**: copy the exact fields from the Agora docs page, and confirm the model ID is enabled in ap-southeast-1 in the Bedrock console):

```json
"llm": {
  "url": "https://bedrock-runtime.ap-southeast-1.amazonaws.com/model/<MODEL_OR_INFERENCE_PROFILE_ID>/converse-stream",
  "style": "bedrock",
  "system_messages": [
    {"role": "system", "content": "You are Kopilot, a calm co-pilot. Be brief. Never diagnose. Use 'may' and 'possible'. Advice text comes from tool results only."}
  ]
}
```

---

## 5. AWS services

### Optional prototype configuration

The default demo uses Agora-managed gpt-4o-mini for conversation and can run Car Check with the local OpenCV matcher. The code also supports an optional Bedrock LLM and an optional Bedrock vision classifier. Tyre image interpretation uses a separately configured Anthropic classifier. See the configuration template for the relevant variable names.

### Target production architecture (not built today)

```mermaid
flowchart LR
  subgraph VEH["Vehicle"]
    DV["Kopilot device<br/>on-device eye + motion model<br/>local alarm"]
  end
  subgraph AWSP["AWS"]
    IOT["AWS IoT Core<br/>MQTT, per-device certificates"]
    L1["AWS Lambda<br/>event processor"]
    DDB["Amazon DynamoDB<br/>trips, events, driver state"]
    S3["Amazon S3<br/>Car Check photos, short retention"]
    APIGW["Amazon API Gateway<br/>agent tool endpoints"]
    L2["AWS Lambda<br/>tool handlers"]
    BR["Amazon Bedrock<br/>Claude + Guardrails"]
    SNS["Amazon SNS<br/>SMS to emergency contact"]
    CW["Amazon CloudWatch<br/>logs, alarms"]
    COG["Amazon Cognito<br/>fleet manager login"]
  end
  subgraph AGP["Agora"]
    AGENT["Conversational AI agent"]
  end
  FLEET["Fleet dashboard<br/>S3 + CloudFront"]
  DV -->|"MQTT events, no video"| IOT
  IOT --> L1
  L1 --> DDB
  L1 --> SNS
  L1 --> CW
  L1 -->|"/speak"| AGENT
  DV -->|"pre-signed upload"| S3
  AGENT -->|"LLM"| BR
  AGENT -->|"tool calls"| APIGW
  APIGW --> L2
  L2 --> DDB
  L2 --> BR
  FLEET --> COG
  FLEET --> APIGW
```

What changes from today:
- **Laptop disappears.** Eye and motion models run on the device; the device publishes events over MQTT (AWS IoT Core) instead of HTTP polling.
- **Tunnel disappears.** Agent tools live on API Gateway + Lambda, with state in DynamoDB.
- **Emergency SMS becomes real** through Amazon SNS, only to contacts the driver registered, after the countdown.
- **Bedrock Guardrails** enforce the "never diagnose" wording.
- **Fleet dashboard** (Cognito login) lets bus and lorry operators see fatigue events per trip, not video.

---

## 6. Data and privacy

| Data | Where it goes | Kept |
|---|---|---|
| Face video | Laptop/device memory only | Not stored, never uploaded |
| Driver state and events | Backend (today), DynamoDB (target) | Per trip |
| Car Check and tyre stills | Local matcher for supported warning lights, or the configured vision provider for image classification | Short S3 retention is a production proposal |
| Voice | Agora RTC + ASR | Not stored by us |
| Emergency contacts | Not used today (SMS simulated) | Registered by the driver in the target design |

---

## 7. Real vs simulated in the demo

| Part | Status |
|---|---|
| Board screen, tap, vibration, NO LINK, IMU, mic spectrum, camera | Real (on the board) |
| Eye-closure detection, local alarm | Real, on the laptop webcam |
| "Vehicle moving" | Simulated: starting the trip counts as moving |
| Harsh braking | Real IMU data, board moved by hand |
| Car Check | Offline matcher on our printed test sheet |
| Engine sound check | Real board data; **rule thresholds not calibrated on a running car** (experimental) |
| Tyre check | Photos real; judged only with a vision-model key, otherwise "photo taken" |
| Pre-drive readiness score | Model trained on 30,000 simulated drivers |
| Alarm → 10-second countdown → emergency text | Countdown real; the text is simulated (printed); "I'm OK" by voice or a tap cancels it |
| Bahasa Melayu | Agent starts with Malay config; recognition quality to be verified by speaking |

---|---|
| Camera frames, eye-closure detection, local alarm | Real |
| IMU mode switch and harsh-brake spike | Real board data (jerked by hand; no real vehicle) |
| "Vehicle moving" | Simulated toggle (office setting) |
| Car Check | Real Bedrock classification on printed warning icons; accuracy measured and reported in README |
| Pre-drive readiness score | Model trained on 30,000 simulated drivers |
| Alarm → 10-second countdown → emergency text | Countdown real; the text is simulated (printed in the terminal); "I'm OK" by voice (`cancelAlert`) or button cancels it |
| Emergency SMS | Simulated; no real contacts are messaged |

---

## 8. Cost controls (target: RM0 for the hackathon)

| Service | How we keep it at zero |
|---|---|
| Amazon Bedrock | Event credits, or a new AWS account on the **Free plan** (no charges unless upgraded; credits cover Bedrock). Never upgrade the plan. On any paid account: AWS Budgets alert at USD 1 (alerts only, not a cap) |
| AWS IAM | Hackathon-only user, Bedrock invoke rights only, deleted after the event |
| Agora Conversational AI | Stay inside the free monthly minutes; `idle_timeout` set on every agent; `leave` called after each test; no recording, Cloud Proxy or other add-ons |
| Agora RTC | Inside the free monthly minutes |
| AWS stretch services (API Gateway, Lambda, DynamoDB) | Only on a Free plan or credit-funded account; otherwise not built |
| cloudflared, MediaPipe, GitHub | Free |

## 9. Limits

- Eye detection runs on the laptop because the board's on-device examples cover face and object detection, not eye closure.
- Malay speech recognition is not verified today; the demo is in English.
- Kopilot is a driver aid, not a fitness-to-drive certification and not a vehicle diagnostic tool.

## 10. Code map

| Path | What |
|---|---|
| `device/buckl_probe.lua` | Runs on the board under Mosaico Claw: `/shot`, `/imu`, `/button` |
| `device/buckl_fps.py` | Measures board frame rate (decision gate) |
| `buckl/server.py` | Entry point: standalone demo API + device loop |
| `buckl/device/eyes.py` | EyeEngine (Python port of `apps/web/src/eyewatch/engine.ts`) |
| `buckl/device/motion.py` | Mode switch and harsh brake from the IMU |
| `buckl/device/carcheck.py` | OpenCV warning-light matcher, optional vision providers, and fixed advice table |
| `buckl/device/agora.py` | `/speak` client, system prompt, tool declarations |
| `buckl/device/service.py` | Loops, alarm, countdown, events |
| `buckl/device/router.py` + `dashboard.html` | `/buckl/` page and agent tool endpoints |
| `tests/test_device.py` | Unit tests for the above |
