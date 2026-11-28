# Agora agent on the ESP-Mosaico: integration plan

> **Decision 11:43: one kit, and it runs the Agora device firmware (deck p.18).** That is situation **B**
> below. Code for it is in `buckl/device/agora.py` (`DeviceAgentLink`, `BUCKL_VOICE=device`) and the
> dashboard's **Link board voice** button. Eyes = laptop webcam. No motion sensor on the board in this setup.

Written 11:40, Sat 28 Nov. Source: workshop deck Part 4 ("Put Agora voice AI on your device"), the three
repositories it names, and our BUCKL design (`docs/BUCKL_MOSAICO_ARCHITECTURE.md`).

---

## 1. What the workshop's on-device route actually is

The deck's prompt for the coding agent:

> Help me set up an ESP-Mosaico CoreBoard V1.2 with an Agora Agent Studio voice assistant using RTSA and
> Signaling. Use these three repositories as references … First inspect my kit and explain the installation
> and flashing steps. Back up its existing firmware before making changes, and help me connect it to my own
> Agent Studio bot.

| Repo | What it is (from its README) |
|---|---|
| `AgoraIO-Community/agent-studio-device-firmware` | C SDK for devices: 16 kHz voice to a **cloud Agent Studio agent** over Agora RTSA, **optional camera JPEG uplink for visual recognition**, pairing by code, button/LCD states, cloud MCP device commands (volume only). Needs a compatible device server (Agent Studio). |
| `AgoraIO-Community/agora-esp32-devkit` | Runs that SDK on ESP32-S3 boards (porting reference) |
| `junlon2006/mybot-esp32s31` | Firmware for **ESP-Mosaico CoreBoard V1.2**, ESP-IDF **v6.1**. Built as a **translation** product (Chinese↔English) on the MyBot API; **video disabled**; AI key = maintenance (hold 3 s = Wi-Fi setup, 10 s = erase). |

So the groupmate's coding agent is combining these into "Mosaico + my own Agent Studio bot". Expect it to:
1. install ESP-IDF v6.1 (slow on venue Wi-Fi), 2. build from `mybot-esp32s31`, swapping the translation
scene for the Agent Studio conversation flow, 3. flash, 4. pair the device to the Agent Studio project with a code.

### The hard constraint
**This firmware replaces the Mosaico firmware.** While it is installed there is no Vibe Mode, no Mosaico Claw,
and none of our camera/IMU/AI-Button Lua routes. Recovery = re-flash official firmware at
mosaico.ai/en/firmware, reinstall Claw (code 100000), re-upload `buckl_probe.lua` (~15 min).

---

## 2. Decision: how many boards?

**Action now (you): ask the organisers / Agora mentors for a second ESP-Mosaico kit.** Up to 40 kits were
brought for the event; "Kits are for use at the event only" does not say one per team.

| Situation | Setup | Story for judges |
|---|---|---|
| **A. Two boards (best)** | **Board 1 "Voice"**: Agora device firmware, the driver talks to the dashboard itself. **Board 2 "Eyes"**: Mosaico Claw + `buckl_probe.lua` (camera, IMU, AI Button) → laptop backend. | Real device voice + real sensing. Strongest Physical AI (25%) and Agora (15%). |
| **B. One board, device voice works by 12:45** | Board runs Agora firmware. Eyes = **laptop webcam** (`BUCKL_FRAME_SOURCE=webcam`). Car Check via the firmware's **camera uplink** to the agent (only if the build enables video) or laptop webcam. Motion: none on board (say so). | Voice is on the device; sensing moves to the laptop. Weaker Physical AI. |
| **C. One board, device voice not working by 12:45** | Re-flash official firmware → Claw → our plan as written (laptop is the voice device, exactly as the workshop's Part 4 diagram). | Board senses, laptop talks. Matches the workshop default. |

**Hard cut-off: 12:45.** If device voice isn't talking by then, go to C. Don't let the firmware build eat the
afternoon: judges score what is on video.

---

## 3. How BUCKL plugs into an Agent Studio device agent (A or B)

The device firmware connects to **an agent configured in Agent Studio** (Agora Console). The agent runs in Agora
Cloud, so we integrate at the agent, not on the board:

### 3.1 Configure the Agent Studio bot
- **System prompt**: copy `SYSTEM_PROMPT` from `buckl/device/agora.py` (calm, short, never diagnose,
  `cancelAlert` on "I'm OK", pre-drive questions → `submitPredriveAnswers`).
- **Greeting**: "Hi, I'm BUCKL. Before we drive: how many hours did you sleep last night?"
- **Custom tools / MCP**: if Agent Studio exposes tool or MCP settings, point them at our backend through the
  HTTPS tunnel, using the same five tools (`GET /buckl/agent/tools?public_url=<tunnel>` prints the exact
  declarations: URL, method, header `X-BUCKL-Token`, JSON schema).
  If Agent Studio has no custom-tool UI, use its MCP option or skip tools (fallback below).
- **Vision**: if the firmware build enables camera uplink, choose an image-capable LLM so the agent can read a
  warning light it is shown. Advice must still come from our table: prompt it to call `getCarCheck`, or keep
  Car Check on Board 2.

### 3.2 Let BUCKL make the device agent speak first
Our backend speaks with Agora's REST `speak` API, which needs the **agent ID**. Agent Studio allocates the agent
per conversation, so the backend must find it:
1. `GET https://api.agora.io/api/conversational-ai-agent/v2/projects/{appid}/agents?state=2` (list running
   agents; filter by channel if the device's channel name is known), auth: Basic with Agora customer ID/secret
   (Console → RESTful API).
2. `POST …/agents/{agentId}/speak` `{"text": "...", "priority": "INTERRUPT"}` (max 512 bytes; not with MLLM).

**Done:** `DeviceAgentLink` lists RUNNING agents (Basic auth, `AGORA_CUSTOMER_ID/SECRET`, optional
`AGORA_DEVICE_CHANNEL` / `AGORA_DEVICE_AGENT_ID`), picks the newest, and calls `speak`; on 404 it looks again.
`POST /buckl/voice/device` (dashboard: **Link board voice**) finds the agent and says a test line.
**Still to verify on the real device session:** that the board's agent appears in the list and accepts `speak`.

### 3.3 Fallback if neither tools nor speak-into-device works
Keep the device agent for conversation (greeting, pre-drive questions, "what does this light mean?") and keep
safety alerts on the laptop: local alarm + laptop voice session. Say so in the README; don't claim device-side
alerts.

---

## 4. What you can do right now (while the groupmate builds firmware)

The board is busy, so work on everything that does not need it. In order:

| # | Task | Time | Done when |
|---|---|---|---|
| 1 | **Ask for a second kit** (section 2). | 5 min | Yes/no from organisers |
| 2 | **Tell the groupmate**: back up / note recovery steps; the AI key is a maintenance key in mybot (hold 3 s = Wi-Fi setup); report progress at 12:15 and 12:45. | 2 min | Agreed |
| 3 | **Laptop backend on webcam**: `pip install -r requirements.txt`, `.env` with Agora App ID + Certificate, `BUCKL_FRAME_SOURCE=webcam`, `uvicorn buckl.server:app --port 8000`, open `/buckl/`. | 15 min | Banner shows Alert/Tired/Eyes closed from your face |
| 4 | **Agora voice from the laptop**: press Start voice, hear the greeting, toggle "Vehicle moving", close eyes 2 s → alarm + agent speaks. | 10 min | Works end to end (plan C is already demo-able) |
| 5 | **Tunnel + tools**: `cloudflared tunnel --url http://localhost:8000`, set `BUCKL_PUBLIC_URL`, restart, say "I'm OK" → countdown cancels. | 10 min | Agent calls `cancelAlert` |
| 6 | **Car Check**: set `BEDROCK_VISION_MODEL_ID` + AWS keys, print 6 warning icons + 1 blank, test on webcam. | 15 min | Readable result + hit rate |
| 7 | **Move the backend into Agora-AAAAi** (submission repo) so it runs on its own. | 20 min (Claude Code) | `pytest` passes in the new repo |
| 8 | **Find one cited stat** (MIROS / JKJR on drowsy driving) for `docs/SUBMISSION.md` and the slides. | 10 min | Link in the file |
| 9 | **Slides** from the outline in `docs/SUBMISSION.md`, cover from `docs/cover.png`. | 20 min | Share link |
| 10 | Lunch 12:00–13:00: eat, but keep one person on the build. | | |

Tasks 3–6 make the demo work **without** the board, so whatever happens to the firmware you have a video.

---

## 5. Timeline

| Time | You | Groupmate |
|---|---|---|
| 11:40–12:00 | Ask for 2nd kit; backend on webcam; laptop voice | ESP-IDF 6.1 + firmware build |
| 12:00–13:00 | Lunch; tunnel + tools; Car Check | Flash, pair to Agent Studio bot |
| **12:45** | | **Go / no-go on device voice → choose A, B or C** |
| 13:00–14:00 | Integrate per choice (attach/speak, Agent Studio prompt + tools) | Board 2 (or re-flash) with Claw + `buckl_probe.lua` |
| **14:00** | **Freeze** | **Freeze** |
| 14:00–15:15 | Video, README, architecture statuses, slides | Rehearse demo takes |
| 15:15–15:30 | Submit | |

---

## 6. Update the docs to match the choice

- `docs/BUCKL_MOSAICO_ARCHITECTURE.md`: if A or B, change "voice runs on the laptop" to "voice runs on the
  ESP-Mosaico with Agora RTSA (Agent Studio device firmware)", and add the device firmware to the diagram.
- `docs/SUBMISSION.md` "Built with": add Agora RTSA, Agent Studio, ESP-IDF 6.1 if used.
- README: credit the three workshop repositories.

## 7. Unverified (check before relying on it)
- Whether Agent Studio supports custom HTTP tools / MCP servers for device agents.
- Whether the groupmate's build enables camera uplink (mybot disables video).
- The list-agents query parameters and auth for finding the device agent's ID.
- That two kits are available.
