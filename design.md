# KopiLot design system

The [Dormathon Figma](https://www.figma.com/design/YQotwkLvWP68ht9GzTbpf0/Dormathon?node-id=36-943) is the current visual reference. The browser UI lets an operator run the existing KopiLot trip flow while the ESP-Mosaico shows the physical driver display.

## Foundation

- Geist for interface text, with a system fallback. Display status uses up to 44 px bold type. Section headings and metadata scale down with their roles.
- Navy `#1b2a4e` for primary actions and the wordmark, sky `#cfe3f7` for supporting accents, awake green `#3bc48d`, and alarm red `#ef4f44`. Light screens use `#fcfcfe` and white. The driving view uses `#0b1220` and `#141e30`.
- 18 px corners and 56 px primary buttons. State labels accompany color. Keyboard focus stays visible.
- The wordmark icon, eye illustration, and alarm icon use the original Figma exports embedded as image resources. Pages stay self-contained for the existing FastAPI file routes.

## Screens and existing data

| UI | Figma frame | Implementation |
| --- | --- | --- |
| Header and standby | [Home](https://www.figma.com/design/YQotwkLvWP68ht9GzTbpf0/Dormathon?node-id=28-2) | KopiLot mark, original car illustration, real connection status, Start drive watch, and grouped shortcuts. |
| Pre-drive and readiness | [Before you drive](https://www.figma.com/design/YQotwkLvWP68ht9GzTbpf0/Dormathon?node-id=140-1323) | Existing four questions and scoring. Sleep and awake hours remain numeric to preserve the scoring inputs. Alertness and trip length use selectable options. |
| Active drive | [Driving](https://www.figma.com/design/YQotwkLvWP68ht9GzTbpf0/Dormathon?node-id=28-176) | Night surfaces, an eye-status ring with the live camera inside. State and duration come from KopiLot. The ring indicates status without implying a computed percentage. |
| Microsleep and countdown | [Microsleep alarm](https://www.figma.com/design/YQotwkLvWP68ht9GzTbpf0/Dormathon?node-id=29-116) | Red panel with the original alarm mark, live countdown, and the existing acknowledgment action. |
| Trip summary | [Trip summary](https://www.figma.com/design/YQotwkLvWP68ht9GzTbpf0/Dormathon?node-id=29-153) | Metric row uses the recorded trip duration, fatigue alerts, and microsleeps, followed by Car Checks and harsh brakes. |
| Car Check | [Warning light result](https://www.figma.com/design/YQotwkLvWP68ht9GzTbpf0/Dormathon?node-id=142-1483) | Title and urgency panel use the existing classifier result and advice. The unreadable result retains the retry guidance. |

The dashboard uses a 430 px mobile app layout on every viewport. Home, Car, and Setup share a full-width bottom tab bar with Material Symbols Rounded beside the labels. The Home action opens pre-drive, resumes an active drive, or opens its summary. An urgent alert takes over the display until acknowledged. Car Check keeps its live camera on the scan screen. Setup holds the voice, alarm and diagnostic controls. Preflight, board preview, and the printable Car Check sheet use the same visual foundation. The LCD preview still renders the physical board payload. Board firmware, classifier behavior, voice actions, endpoints, and scoring follow the existing implementation. Maps, sign-up, vehicle profiles, speed, and workshop lookup are Figma concepts outside the current backend.

## Demo checks

Check pre-drive, readiness, live monitoring, alert acknowledgment, summary, and both readable and unreadable Car Check results. Verify layouts on desktop and phone widths. Use the physical board and Agora tunnel for the end-to-end tap and voice pass. Vehicle motion and emergency texts are simulated.

## Setup

Connections, voice and alarm, and demo tools sit in three groups. Connection states appear next to the component they describe. Detailed metrics and events expand inline. [WHOOP device settings](https://mobbin.com/screens/1a5a7f2e-81bb-4097-916a-57f6af79f117) ? [Eight Sleep device settings](https://mobbin.com/screens/d1b47489-67fd-43fc-a436-8752cc7d57a3) ? [ChatGPT settings](https://mobbin.com/screens/2785ae35-2da2-4f5c-b8a1-9efbbdd64ea0)

## Trip

Trip shares Setup's grouped cards and divided rows. The form groups sleep and rest separately from drive details. Readiness has its own result card, and the trip summary pairs each recorded metric with its value.

## Drive actions

Session controls use 56 px buttons. Start drive and pre-drive actions use 46 px. Compact controls in Setup use 44 px. Drive details show four choices in a 2 by 2 grid. The selected card has a tinted background and a check mark. Drive Watch active is a status label. End drive uses an outline so it stays distinct from starting or resuming a drive. [Runna](https://mobbin.com/screens/d016e28e-df59-456a-8635-51345b522294) ? [Any Distance](https://mobbin.com/screens/4fb24e3e-db0e-42b4-a586-7371ae40fffe)

## Car Check flow

The Car tab opens a live camera with a framing guide. Scan warning light shows progress while the existing classifier reads the image. The result screen displays the warning title, urgency, advice, and a rescan action. An unreadable image or failed scan includes retry guidance. The latest board or voice result is available from the scan screen.

## Motion and feedback

Drive Watch plots the last 12 seconds of measured eye closure. Missing face samples leave gaps. The wake-up alert takes over immediately and puts keyboard focus on the acknowledgment button. Screen changes use a short entrance, and the scanner line moves only while a scan is running. Reduced-motion users get immediate transitions and a stationary scanner line. Start, end, and readiness actions guard against duplicate submissions and surface failures. This follows the visibility-of-system-status heuristic. [Nielsen Norman Group](https://www.nngroup.com/articles/visibility-system-status/)

## Walkaround and alert language

Car includes a parked walkaround for four tyres, a dashboard warning light, and the board's engine-sound check. The panel shares progress and findings with the board and voice agent. Setup offers English and Bahasa Melayu for board and spoken alerts. The browser interface is in English.

## Car Check home

The Car tab uses the Dormathon Car Check home and listening flow as references. It opens separate warning-light, tyre-photo, and experimental engine-sound checks. Standalone tyre and engine checks leave guided walkaround progress unchanged. Engine listening uses the board's mic and IMU; tyre inspection uses a still photo. [Car Check](https://www.figma.com/design/YQotwkLvWP68ht9GzTbpf0/Dormathon?node-id=29-245) ? [Listening screen](https://www.figma.com/design/YQotwkLvWP68ht9GzTbpf0/Dormathon?node-id=30-280)

## Tyre Tap Replay

A parked four-wheel recording uses the ESP-Mosaico microphone spectrum and accelerometer. Each wheel advances after two similar three-tap takes. The board shows the current wheel and accepts a touchscreen tap to start recording. The browser shows the latest amplitude trace for each wheel and compares repeated peak-frequency measurements. The board API returns features, so replay is visual. The thresholds are experimental and do not estimate tyre pressure.
