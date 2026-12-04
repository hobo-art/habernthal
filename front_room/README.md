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

- **The Brain (`€0` — already owned!):** **`LAPTOP-AUJ7GHQJ`** (Govind's personal **Acer Aspire 7 `A715-42G-R0DS`** — Ryzen 5 5500U, GTX 1650 4 GB CUDA, 512 GB NVMe, 8 GB DDR4, Gigabit Ethernet, Intel AX200 Wi-Fi 6/BT 5.1) running **pure headless Linux** (Ubuntu 24.04 LTS Server). Replaces the €195 Intel N100 / Raspberry Pi 5 from the earlier blueprint.
  - **Architectural rule — No HDMI tether:** The Brain lives silently near the router (`kabelbox.local`) / TV cabinet on Gigabit Ethernet and serves the UI over the local network (`http://habernthal.local:8080`). Displays connect **over Wi-Fi/LAN**, never by running HDMI from the Aspire 7.
- **The 15.6" Glass (Networked Thin Client — Wi-Fi + single power cord):**
  - **Option A — All-in-One Wi-Fi / Android Kiosk Display** (15.6" matte IPS / Android tablet or web-kiosk display opening `http://habernthal.local:8080` fullscreen), **or**
  - **Option B — 15.6" Matte IPS VESA 75×75 Panel + Hidden Thin Client:** e.g. UPERFECT 15.6" FHD Matte IPS touch (~€105–€139) or non-touch (~€70–€95) paired with a tiny **Raspberry Pi Zero 2 W** (~€18–€25) mounted behind the VESA plate running fullscreen kiosk pointed at the Brain over `IchWill` Wi-Fi.
  - *Buying checks:* Explicitly verify **"Matt / entspiegelt"** coating, and mount with short **`M4×4 mm` VESA screws** so screws don't press into the IPS panel.
- **Optional Phase 1.5 Polish (`€15–€25`):** ESP32-C3 + `HLK-LD2410C` mmWave presence + `BH1750` lux sensor (auto-wake on approach, night zero-lux sleep) + slim oak/beech shadow-box trim.

## Software Stack (Planned)

- **Backend (on Headless Brain):** Lightweight Python **FastAPI + SQLite (WAL)** + WebSockets + 30s VRN tram poller + 5m calendar poller served at `http://habernthal.local:8080`.
- **Frontend (on Networked Glass / Phones):** Calm, paper-like `1920×1080` single-page web UI (auto-dark/amber mode after `21:00`) loaded fullscreen over `IchWill` Wi-Fi.

## Front-Door Experience & Workflows (Design Notes — Dec 2026)

- **Placement = Right by the front door (the 15–30 second threshold):** Designed for glanceable leaving/arriving rituals while putting on shoes or dropping keys — never dense paragraphs or long touch sessions.
- **Keep WhatsApp for chatting; add a "House Drop" for durable items:** Don't try to replace WhatsApp with a custom chat app. Instead, add a tiny shared capture path (HomeOS Mobile PWA home-screen icon + Android/iOS Share Sheet, or a private Telegram/Signal bot) that catches things that get buried in WhatsApp scrollback — shopping items, Kita dates, and weekend exploration ideas — and surfaces them directly at the door.
- **Family Exploration (Not Just Chores & Friction):**
  - **Weekend Adventure / Curiosity Card:** Quietly surfaces nearby Heidelberg / Dossenheim / Odenwald outings or saved family pins matched to upcoming weather and transit time from Dossenheim Nord.
  - **Curiosity Window:** Rotating small sparks — a bird/plant to look for outside, tonight's visible constellation/moon phase, a Malayalam/German word, or an "on this day" family photo.
- **Playful 10-Second Doorway Moments for a ~6yo (zero screen-addiction):**
  - **Live Mini-Tram on a Track:** An animated RNV Line 5 tram icon visibly chugs toward *Dossenheim Nord* as minutes count down.
  - **Doorway Weather Mascot:** A small illustrated character (or his own drawing) wearing today's exact outdoor gear (*Matschhose*, rain boots, scarf, sun hat) so he spots what to grab from the coat rack himself.
  - **Mini Explorer Quest / "How Many Sleeps?" Dots:** One tiny departure/arrival prompt (*"Spot 2 yellow bikes today!"* or *"4 sleeps until…"*) plus optional physical magnet/NFC coin on the wooden frame to flip himself from *"Out Exploring"* → *"Home Safe"*.
