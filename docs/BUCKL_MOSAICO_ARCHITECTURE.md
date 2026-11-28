# BUCKL: System Architecture

*Eyes on you. Eyes on your car.* Physical AI Hackathon Malaysia 2026 · Track: **Social Impact**

> Labels used in this document:
> **Code ready** = written and unit-tested in `backend/app/buckl/`, not yet proven on the board.
> **Built today** = shown working in the demo video (change a row to this only after it is on video).
> **Stretch** = built today only if the core loop worked by 13:30.
> **Target** = production design, not built at the hackathon.

---

## 1. Design principles

1. **The safety path never waits for the cloud.** Microsleep detection and the alarm run locally. Agora and AWS add conversation and explanation, but the alarm fires even when the network is slow or down.
2. **Face video never leaves the car.** Eye-closure analysis runs locally (MediaPipe). Only events (`microsleep`, `harsh_brake`, `mode=car_check`) and the single Car Check photo are sent to the cloud.
3. **The LLM classifies and talks. It never decides urgency.** For Car Check, Bedrock returns exactly one label from a fixed list. Urgency and advice come from our own table in code, not from generated text.
4. **One device, two modes, switched physically.** Mounted and facing the driver = Driver Watch. Camera flipped or AI Button pressed = Car Check. The IMU confirms the switch.

---

## 2. Today's build

```mermaid
flowchart LR
  subgraph CAR["In the car: local, works without cloud"]
    DEV["ESP-Mosaico<br/>Mosaico Claw + Lua<br/>camera, BMI270 IMU, AI Button"]
    subgraph LAP["Laptop: FastAPI backend"]
      POLL["Board poller<br/>frames + IMU"]
      EYE["MediaPipe Face Landmarker<br/>EyeEngine: alert / tired / microsleep"]
      MOT["Motion logic<br/>mode switch, harsh brake"]
      ALARM["Local alarm<br/>no cloud needed"]
      API["Events + agent tools API"]
    end
    WEB["BUCKL web app<br/>mic + speaker, status banner"]
  end
  subgraph AGORA["Agora Cloud"]
    AG["Conversational AI agent<br/>ASR, LLM, TTS"]
    RTC["Agora RTC channel"]
  end
  subgraph AWS["AWS: Amazon Bedrock, ap-southeast-1"]
    BRL["Claude Haiku 4.5<br/>agent reasoning + tool calls"]
    BRV["Claude vision model<br/>Car Check: 1 of 7 labels"]
  end
  DEV -->|"HTTP over Wi-Fi: /shot, /imu"| POLL
  POLL --> EYE
  POLL --> MOT
  EYE --> ALARM
  EYE --> API
  MOT --> API
  API -->|"Converse API + JPEG"| BRV
  API -->|"POST /speak, priority INTERRUPT"| AG
  AG -->|"LLM requests, style: bedrock"| BRL
  AG -->|"custom tool calls over HTTPS tunnel"| API
  AG <--> RTC
  RTC <--> WEB
```

### Components

| Component | Runs on | What it does | Status |
|---|---|---|---|
| ESP-Mosaico + Mosaico Claw (`buckl_probe.lua`) | Board | Serves camera JPEG (`/api/lua/buckl/shot`) and IMU samples (`/api/lua/buckl/imu`) over Wi-Fi | Code ready |
| Board poller | Laptop | Pulls frames and IMU at a fixed rate; measures frames/s and latency | Code ready |
| EyeEngine | Laptop | MediaPipe blendshapes → alert / tired / microsleep / face lost, calibrated per driver | Code ready (Python port of the Dormathon engine, same thresholds) |
| Motion logic | Laptop | Mode switch (mounted vs lifted/flipped) and harsh-brake spike detection | Code ready |
| Local alarm | Laptop speaker (+ board vibration if exposed) | Fires immediately on microsleep, independent of Agora/AWS | Code ready |
| Car Check | Laptop → **Amazon Bedrock** | Sends one frame to a Claude vision model and gets back exactly one of `oil, battery, temperature, check_engine, brake, tyre_pressure, unreadable`; our table maps the label to urgency + advice | Code ready |
| Agora agent | Agora Cloud, started by our backend with the **Agora Agents SDK**; laptop joins the RTC channel via the dashboard (workshop setup) | Speaks first on events (`session.say` → `/speak`), runs the conversation, calls our tools. LLM: Agora-managed gpt-4o-mini by default, Amazon Bedrock optional | Code ready |
| Tools API via HTTPS tunnel | Laptop (cloudflared) | `getDriverState`, `cancelAlert`, `startCarCheck`, `getCarCheck`, `submitPredriveAnswers` (Agora tool names allow letters and digits only) | Code ready |
| Tools on API Gateway + Lambda + DynamoDB | AWS | Replaces the tunnel with a stable HTTPS endpoint | Stretch |

**Why voice runs on the laptop and not on the board:** per the workshop setup, the laptop acts as the voice device. Running Agora voice on the board needs a firmware (`mybot-esp32s31`) that replaces Mosaico firmware and stops the camera and IMU scripts. We have one board, so this is future work.

---

## 3. Key flow: microsleep → conversation → cancel

```mermaid
sequenceDiagram
  participant B as ESP-Mosaico
  participant L as Laptop backend
  participant D as Driver
  participant A as Agora agent
  participant M as Bedrock Claude
  B->>L: camera frames + IMU over Wi-Fi
  L->>L: EyeEngine detects eyes closed over the threshold, state MICROSLEEP
  L->>D: Local alarm (no cloud)
  L->>A: POST /speak "You closed your eyes for 2 seconds. Are you OK?"
  A->>D: Speaks over RTC
  D->>A: "I'm fine"
  A->>M: LLM turn (converse-stream)
  M-->>A: Call tool cancelAlert
  A->>L: cancelAlert (HTTPS)
  L-->>A: cancelled = true
  A->>D: "OK. If you feel sleepy, stop at the next R&R."
```

Car Check follows the same pattern: AI Button or camera flip → backend sends the frame to Bedrock → label → our advice table → agent explains it in plain words ("Possible overheating. Pull over when safe and let the engine cool.").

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
    {"role": "system", "content": "You are BUCKL, a calm co-pilot. Be brief. Never diagnose. Use 'may' and 'possible'. Advice text comes from tool results only."}
  ]
}
```

---

## 5. AWS services

### Used today

| Service | Use | Notes |
|---|---|---|
| **Amazon Bedrock**: Claude Haiku 4.5 | LLM behind the Agora agent (fast replies and tool calling) | Called by Agora through the Bedrock vendor |
| **Amazon Bedrock**: Claude vision model | Car Check: one image → one label | Called from FastAPI with the Converse API (boto3), image bytes + constrained prompt |
| **AWS IAM** | One hackathon-only user with only `bedrock:InvokeModel` and `bedrock:InvokeModelWithResponseStream` | Keys in `.env` (gitignored); deleted after the event |

Region: **ap-southeast-1 (Singapore)**, the nearest Region with in-Region Claude access. The Malaysia Region (ap-southeast-5) reaches Claude only through global cross-Region inference, which may process data outside Malaysia. This is a PDPA consideration for production.

### Target production architecture (not built today)

```mermaid
flowchart LR
  subgraph VEH["Vehicle"]
    DV["BUCKL device<br/>on-device eye + motion model<br/>local alarm"]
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
| Car Check photo | Bedrock for one classification | Not stored today; short S3 retention in target |
| Voice | Agora RTC + ASR | Not stored by us |
| Emergency contacts | Not used today (SMS simulated) | Registered by the driver in the target design |

---

## 7. Real vs simulated in the demo

| Part | Status |
|---|---|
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
- BUCKL is a driver aid, not a fitness-to-drive certification and not a vehicle diagnostic tool.

## 10. Code map

| Path | What |
|---|---|
| `device/buckl_probe.lua` | Runs on the board under Mosaico Claw: `/shot`, `/imu`, `/button` |
| `device/buckl_fps.py` | Measures board frame rate (decision gate) |
| `backend/app/buckl_server.py` | Entry point: standalone demo API + device loop |
| `backend/app/buckl/eyes.py` | EyeEngine (Python port of `apps/web/src/eyewatch/engine.ts`) |
| `backend/app/buckl/motion.py` | Mode switch and harsh brake from the IMU |
| `backend/app/buckl/carcheck.py` | Bedrock vision classification + fixed advice table |
| `backend/app/buckl/agora.py` | `/speak` client, system prompt, tool declarations |
| `backend/app/buckl/service.py` | Loops, alarm, countdown, events |
| `backend/app/buckl/router.py` + `dashboard.html` | `/buckl/` page and agent tool endpoints |
| `backend/tests/test_buckl_device.py` | Unit tests for the above |
