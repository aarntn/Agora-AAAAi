# KopiLot

**A bilingual driving companion for Malaysian roads.** KopiLot checks driver readiness before a trip, alerts the driver when the camera detects prolonged eye closure, and explains common dashboard warning lights in English or Bahasa Melayu.

Physical AI Hackathon Malaysia 2026 · Agora × Espressif · Social Impact

![KopiLot cover in English and Bahasa Melayu](docs/cover.png)

[Try the demo](#try-it) · [Architecture](#architecture) · [Evidence and limits](#evidence-and-limits) · [Demo runbook](docs/DEMO_RUNBOOK.md)

## Why Malaysia

Malaysia recorded **646,154 road crashes and 6,482 road deaths in 2025** in the Department of Statistics Malaysia's compendium, using police data. These figures cover all crash causes and road users. The Ministry of Transport's road safety plan targets a 50% reduction in road deaths by 2030. [DOSM, Compendium of Environment Statistics 2026, Table 4.1](https://www.dosm.gov.my/uploads/release-content/file_20261126094044.pdf) · [Malaysia Road Safety Plan 2022–2030](https://www.mot.gov.my/en/land/safety/road-safety-plan-2021-2030)

The fatigue evidence is more specific. A Malaysian Institute of Road Safety Research study of heavy-vehicle drivers on expressways identified insufficient rest breaks, long driving hours, and heavy traffic among the most frequently reported factors. This informs our focus on trip duration and rest. The study sampled heavy-vehicle drivers, so its results cannot establish how common fatigue is among Malaysian private-car drivers. [MIROS, *Fatigue Among Heavy Vehicle Drivers on Expressway*](https://ijrs.my/journal/article/view/85)

| Malaysian use case | How KopiLot fits |
| --- | --- |
| **Long expressway trips, including balik kampung** | A short readiness check covers sleep, hours awake, alertness, and trip length. If the driver is tired, the agent can suggest stopping at an R&R. PLUS operates rest and service areas and lay-bys across its network. [PLUS facilities](https://www.plus.com.my/our-facilities/) |
| **English and Bahasa Melayu in the same vehicle** | Agora speech recognition is configured for both languages. The board and built-in spoken alerts can switch to Bahasa Melayu, Malaysia's national and official language. The browser interface is in English. [MyGovernment](https://www.malaysia.gov.my/en/government/kenali-malaysia/bahasa-rasmi) |
| **Drivers bringing their own car** | The prototype uses an external display and camera without a vehicle-bus connection or factory integration. JPJ reports **16.1 million cumulative car-category registrations since 2000** through October 2026, including MPVs, jeeps, and trucks. This measures registrations rather than active vehicles or addressable customers. [JPJ registration dashboard](https://data.gov.my/dashboard/vehicle-registrations/car) |
| **Trips with intermittent mobile data** | Eye analysis, the laptop alarm, and trip state run locally. The board works over the local network. Voice depends on internet access, with a physical board tap available to acknowledge alerts while the local link is working. |

**First audience to test:** private-car drivers who regularly take long interstate trips, with a passenger or a parked operator running the laptop during the pilot. A consumer version would need to remove the laptop, test fit across vehicles, and measure installation time, reliability, willingness to pay, and bilingual speech performance.

## What KopiLot does

| Stage | Driver experience |
| --- | --- |
| **Before driving** | Answer four readiness questions by voice or in the browser. A parked walkaround guides the driver through four tyre positions, a dashboard warning-light scan, and an experimental engine sound and vibration check. |
| **During the trip** | When prolonged eye closure triggers a microsleep alert, the laptop sounds an alarm, the ESP-Mosaico flashes and buzzes, and the Agora agent asks if the driver is OK. Say “I'm OK” or tap the board. If nobody acknowledges the alert within 10 seconds, KopiLot simulates a message to the emergency contact. |
| **When a warning light appears** | While parked, hold the symbol up to the camera. Car Check matches one of six supported symbols and explains the possible issue, urgency, and next action. Unreadable images get a retry prompt. |
| **After the trip** | See the duration, fatigue alerts, microsleeps, vehicle checks, and detected harsh-braking events. |

**What makes it distinct:** the camera detects a change, the board makes it visible and tactile, and the conversation can act on real trip state. The same board, voice tools, and browser share progress, so a walkaround started by voice continues on the physical device or in the browser.

## Architecture

~~~mermaid
flowchart LR
    subgraph Local["In the vehicle"]
        C["Laptop webcam"] --> E["MediaPipe Face Landmarker / EyeEngine"]
        E --> F["FastAPI / trip state and countdown"]
        F --> A["Browser alarm and Drive Watch"]
        F -->|"Screen state"| B["ESP-Mosaico / display, buzz, touch"]
        B -->|"Tap, IMU, camera and sound spectrum"| F
        F <--> V["Car Check and walkaround / fixed urgency tables"]
        UI["Browser controls"] <--> F
    end
    F -->|"Start agent and speak first"| G["Agora Conversational AI"]
    G <-->|"RTC audio via laptop mic and speaker"| UI
    G -->|"Authenticated tool calls over HTTPS"| F
    V -.->|"Optional still-image classification"| M["Configured vision provider"]
~~~

- **Sensing and alerts.** MediaPipe processes driver frames on the laptop. EyeEngine uses eye closure duration, a PERCLOS-style measure, and yawns. The browser alarm requires audio to be enabled once. The board Lua jobs handle display, vibration, taps, and a **NO LINK** warning when updates stop.
- **Conversation.** The Agents SDK starts an Agora agent, and the dashboard joins RTC using the laptop microphone and speaker. The agent can speak first on safety events and call authenticated tools to read trip context, record readiness answers, guide a walkaround, and acknowledge alerts. The default bilingual configuration uses Agora ARES ASR, Agora-managed gpt-4o-mini, and MiniMax TTS.
- **Classification and advice.** The OpenCV warning-light matcher works offline in local mode. Optional vision providers classify individual stills. The service maps supported labels to a fixed urgency and advice table. The engine check uses rules over the board's microphone spectrum and IMU features.
- **Data boundaries.** Driver-monitoring video stays on the local camera and dashboard path. Agora processes conversation audio and tool data. Optional vision providers receive a still image for a requested check. Tool calls over the tunnel require a token. Browser controls are local-only.

[Detailed architecture](docs/BUCKL_MOSAICO_ARCHITECTURE.md) · [Board setup](#esp-mosaico-and-voice) · [Browser design](design.md)

## Evidence and limits

| Evidence | What it supports |
| --- | --- |
| **Eye closure research** | A U.S. Department of Transportation study validated percentage of eyelid closure as an indicator of lapses in visual attention under its test conditions. KopiLot uses a related signal. Its webcam and thresholds still need validation across drivers, lighting, glasses, and camera angles. [NHTSA final report, DOT HS 808 762](https://rosap.ntl.bts.gov/view/dot/2518) |
| **Software behavior** | The test suite exercises the alert countdown and acknowledgment, trip transitions, warning-light classification, walkaround progression, and language selection. [Test suite](tests/test_device.py) |
| **Hardware observations** | The board camera ran at about **0.8 fps over the demo hotspot**, so eye tracking uses the laptop webcam. The board provides the physical display, touch controls, and walkaround sensors. Engine-sound thresholds still need calibration on real vehicles. |
| **Simulation and configuration** | Starting a trip simulates vehicle movement. Emergency texts are simulated and never sent. The readiness model was trained on simulated cases. Tyre image interpretation requires an optional vision key. |

KopiLot's effect on crashes and its real-road false-alert rate are unmeasured. The next validation milestone is a parked or simulator study measuring alert latency, missed detections, false alerts per hour, and acknowledgment rates in both languages. Vehicle findings are prompts for inspection. The engine check remains experimental.

## Try it

### Laptop

From the repository root with Python 3.12:

~~~bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
~~~

On Windows PowerShell, activate with `.\.venv\Scripts\Activate.ps1` and copy with `Copy-Item .env.example .env`.

Set `BUCKL_FRAME_SOURCE=webcam` in the environment file. To force offline warning-light matching, set `BUCKL_CARCHECK=local`. Then run:

~~~bash
python -m uvicorn buckl.server:app --host 0.0.0.0 --port 8000
~~~

1. Open [Preflight](http://localhost:8000/buckl/preflight) to check the features you plan to use, then open [KopiLot](http://localhost:8000/buckl/).
2. In **Setup**, enable alarm sound. Try **Start drive watch** or open **Car** to scan a symbol from the [printable test sheet](http://localhost:8000/buckl/carcheck-sheet). Run the demo parked or in a simulator.

### ESP-Mosaico and voice

1. Install Mosaico Claw on the board and connect it and the laptop to the same Wi-Fi network or phone hotspot. In Claw's file manager, upload [buckl_probe.lua](device/buckl_probe.lua) and [buckl_screen.lua](device/buckl_screen.lua) to the same `/scripts` directory.
2. Run the probe from Claw using `lua --run-async --path /nand/scripts/buckl_probe.lua`. It starts the screen job. To launch it at boot, use the `startup/boot_completed` event with a `run_script` action for the same path and `async: true`.
3. Set `BUCKL_BOARD_URL=http://BOARD_IP` and restart the laptop server. In **Setup**, confirm that ESP-Mosaico shows **Connected**.
4. Set `BUCKL_VOICE=laptop`, `AGORA_APP_ID`, and `AGORA_APP_CERTIFICATE`. Run `cloudflared tunnel --no-autoupdate --url http://localhost:8000` and set `BUCKL_PUBLIC_URL` to the HTTPS URL. Configure separate random tool and device tokens in `.env`, restart the server, and use **Setup → Start voice**.
5. Keep `.env` private and leave secrets out of Git. Use the HTTPS URL for the authenticated agent tools and localhost for the app.

~~~bash
python -m pytest tests -q
~~~

## Repository map

| Path | Role |
| --- | --- |
| [buckl/server.py](buckl/server.py) and [router.py](buckl/device/router.py) | FastAPI entry point, local UI routes, and authenticated agent tools |
| [service.py](buckl/device/service.py) and [eyes.py](buckl/device/eyes.py) | Trip state, eye analysis, alarm countdown, and device coordination |
| [carcheck.py](buckl/device/carcheck.py) and [walkaround.py](buckl/device/walkaround.py) | Classifiers, supported labels, and fixed advice |
| [agora.py](buckl/device/agora.py) | Agent startup, RTC configuration, prompt, tool declarations, and languages |
| [dashboard.html](buckl/device/dashboard.html) | Mobile-first browser UI |
| [device/](device/) | ESP-Mosaico Lua jobs, board setup, and engine-sound calibration |

KopiLot began as a phone prototype at Dormathon under the name BUCKL. The readiness and eye engine came from that prototype. This build adds ESP-Mosaico integration, Agora voice and tools, bilingual alerts, and vehicle checks.
