# Front-Room 15.6" Launchpad (HomeOS Phase 1)

Programmable **15.6" front-room wall screen** — the lean, high-utility Phase 1 MVP of **Habernthal HomeOS** (separating *The Glass* from *The Brain*, building on `../docs/HOMEOS_TECHNICAL_BLUEPRINT.md`).

## Core Panels

1. **Calendar (Today + 7-Day Strip):** Local SQLite cache synced from Google Calendar / CalDAV every 5 min; supports kid-legible glyphs (soccer, swim, Kita, stay-home) alongside parent details.
2. **Shopping List:** Local SQLite table editable from:
   - Tap-to-check on the 15.6" touchscreen,
   - Quick mobile web page on `IchWill` Wi-Fi, and
   - Future **Fastrack watch voice capture** (`wrist_hub/voice_bridge.py`).
3. **Upcoming Trams — Dossenheim Nord (RNV Line 5):**
   - **Verified Live Endpoint (Zero API Key, 2,500 req/hr):**
     ```text
     https://trias.vrn.de/vrn/XML_DM_REQUEST?commonMacro=dm&outputFormat=RapidJSON&name_dm=de:08226:5742&type_dm=any&useRealtime=1&locationServerActive=1&mode=direct
     ```
   - **Stop:** `Dossenheim, Nord` (`DHID: de:08226:5742`, local stop `5742`)
   - **Platforms:** `G1` → **Heidelberg Bismarckplatz / Mannheim**, `G2` → **Weinheim**
   - **Fields:** `departureTimePlanned` vs `departureTimeEstimated` (second-level real-time delay tracking; tested live on 2026-12-03).

## Hardware Plan

- **The Brain (`€0` — already owned!):** **`LAPTOP-AUJ7GHQJ`** (Govind's personal **Acer Aspire 7 `A715-42G-R0DS`** — Ryzen 5 5500U, GTX 1650 4 GB CUDA, 512 GB NVMe, 8 GB DDR4, Gigabit Ethernet, HDMI 2.0, Intel AX200 Wi-Fi 6/BT 5.1) once migrated from Windows to minimal Linux (Ubuntu 24.04 LTS / Debian). Replaces the €195 Intel N100 / Raspberry Pi 5 from the earlier blueprint.
  - *Note:* If the Aspire 7 is tucked near the front room, it can drive the 15.6" monitor directly over **HDMI 2.0 + USB** (zero extra SBC needed). If tucked near the router/TV cabinet, the 15.6" screen only needs a minimal thin client pointing at the Aspire 7's local web server.
- **The 15.6" Glass (`€80–€140` on Amazon.de):**
  - **With Touch:** **UPERFECT 15.6" FHD Matte IPS 10-pt Touchscreen (VESA 75×75)** (~€105–€139).
  - **Without Touch:** Any **15.6" FHD Matte IPS portable monitor with VESA 75×75** (~€70–€95).
  - *Buying checks:* Explicitly verify **"Matt / entspiegelt"** coating, and mount with short **`M4×4 mm` VESA screws** so screws don't press into the IPS panel.
- **Optional Phase 1.5 Polish (`€15–€25`):** ESP32-C3 + `HLK-LD2410C` mmWave presence + `BH1750` lux sensor (auto-wake on approach, night zero-lux sleep) + slim oak/beech shadow-box trim.

## Software Stack (Planned)

- **Backend:** Lightweight Python **FastAPI + SQLite (WAL)** + WebSockets + 30s VRN tram poller + 5m calendar poller.
- **Frontend:** Calm, paper-like `1920×1080` single-page kiosk UI (auto-dark/amber mode after `21:00`) running fullscreen in `cage` + Chromium `--kiosk`.
