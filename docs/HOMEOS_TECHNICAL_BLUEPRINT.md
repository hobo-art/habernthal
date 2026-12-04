# HomeOS (Habernthal Architecture v5) — Technical Blueprint & Living Magazine Spec

**Date:** December 4, 2026 *(v5 Architectural Revision — Two-Process Modular Spine + Editorial Living Magazine)*  
**Baseline Audited:** `/home/govind/Desktop/family-command-center-ui` (v3 PWA), `/home/govind/Desktop/FMC` (v1), and Live Habernthal Stage 1–2 (`habernthal.local` on Ubuntu 24.04.5 LTS Server)  
**Target Budget:** ~€235–€310 EUR lean envelope *(Acer Aspire 7 Brain = €0; +8 GB DDR4 stick ~€25)*

---

## 0. v5 Architectural Mandate (Dec 4, 2026 Step-Back)

After Stage 1 (`habernthal.local` live on Gigabit Ethernet + GTX 1650 CUDA) and the first Stage 2 demos on the 55" TCL TV, a multi-agent architectural review identified the true direction of Habernthal and the exact structural seams to lock in before adding more feeds or displays:

### 0.1 The True North Star: A House with Taste & Exploratory Wonder
Habernthal is **not** a static chore dashboard or a browser-tab widget grid. It is a **calm, spatially grounded household consciousness** for Wohnung 4 (Govind, Amrita, and their 6-year-old son):
- **Exploratory wonder without contextual overload:** One **Living Editorial Spotlight** at a time paired with a quiet ambient perimeter (live 720p Heidelberg Altstadt window, animated RNV Line 5 tram, Wohnung 4 West-balcony sky & sunset arc, shared board).
- **Zero-effort ambient awareness (zero Wi-Fi snooping, zero brittle scrapers):** Never snoop LAN/Wi-Fi traffic (blind under HTTPS/DoH and creepy) and never depend on unofficial Instagram scrapers (constant Meta breakage). Achieve proactive personal & family surprise through a **3-Channel Context Loop**:
  1. **Durable, boring feeds (autonomous pulse):** VRN Line 5 RapidJSON, Open-Meteo, Heidelberg/Rhein-Neckar municipal event APIs/ICS, live 720p Heidelberg Altstadt HLS window, Wohnung 4 astronomical sky/ISS propagation (`sky.py`), and cinema/watchlist release windows.
  2. **Editable Household Taste Graph (`homeos/interests.yaml` + `tv/watchlist.md`):** Standing family & personal obsessions (*Dune: Part Three*, *Harry Potter* pop-ups/series, *6yo science/castles*, *Kerala/Malayalam*, *dry British comedy*) curated nightly at `03:00` by local `qwen2.5vl:3b` so weeks-ahead events auto-promote when a real delta or booking window hits.
  3. **1-Tap Zero-Form Capture:** Phone PWA **Web Share Target** (`Share → Habernthal` from Instagram, Chrome, Maps, YouTube) + Push-to-Talk Voice + Flyer/Whiteboard Camera Drop + optional private Telegram inbox.
- **Appliance craft, zero browser chrome:** Move the 55" TCL TV off `TV Bro` onto a minimal native Android TV `DreamService` / locked WebView APK (`tv/habernthal-frame-apk/`) built once so the TV behaves like a living architectural frame.

### 0.2 The Two-Process Modular Spine (Sunday-Night Safe)
No microservices, no Redis, and no premature MQTT broker until ESP32-S3/mmWave nodes physically land. Everything on `habernthal.local` runs across **exactly two disciplined processes**:

```text
  AUTONOMOUS DURABLE FEEDS                   ZERO-FORM HUMAN CAPTURE
  • Heidelberg events / VRN Line 5           • 1-tap Phone Share Target (/share)
  • Live 720p Heidelberg Altstadt HLS        • Voice & Flyer/Whiteboard drops
  • Wohnung 4 West-balcony sky & ISS         • Fastrack Watch voice triggers
  • homeos/interests.yaml + tv/watchlist.md  • (Future: private Telegram bot)
                     \                           /
                      v                         v
      +---------------------------------------------------------+
      |         habernthal.local (2-Process Core Spine)         |
      |                                                         |
      |  [1] homeos.service (Modular Monolith · FastAPI+SQLite) |
      |      • Unified `items` + `notes` + `horizon_radar` DB   |
      |      • Serialized AI Gate:                              |
      |        - 1× shared faster-whisper (/internal/transcribe)|
      |        - Lazy-loaded RapidOCR (fallback only)           |
      |        - Priority-locked Ollama qwen2.5vl:3b (4GB VRAM) |
      |      • Salience Director (One Hero + Whispered Context) |
      |      • 03:00 Nightly Curator (low-priority GPU slot)    |
      |                    ^              |                     |
      |       /internal/transcribe    UNIX socket RPC           |
      |                    |              v                     |
      |  [2] wrist-hub.service (Hardware Bus Owner)             |
      |      • Exclusive Watch BLE + non-disruptive `metrics`   |
      |      • Persistent TCL 55T8A TLS bridge (<20 ms)         |
      |      • (Later: MQTT bridge once ESP32/mmWave land)      |
      +---------------------------------------------------------+
               /                 |                    \
              v                  v                     v
     55" TCL Living TV     15.6" Door Glass      Watch & Cassette
    (DreamService APK /    (Habit-gated /door    (Eyes-free triggers
     Living Magazine:       threshold lens:       + tactile Kerala
     Hero + Live Window)    Line 5 + gear)        audio mood)
```

### 0.3 Hard Resource & Habit Rules
1. **8 GB RAM / 4 GB VRAM discipline:** Never run two `faster-whisper` models; never eagerly pin `RapidOCR` when Ollama Vision is healthy; serialize all GTX 1650 calls behind a priority lock (`interactive voice/photo/share` preempts `03:00 nightly curation`). Recommended hardware upgrade: **+8 GB DDR4 stick (~€25)** in the Aspire 7's empty RAM slot (`8 → 16 GB`).
2. **30-Day Habit Gate for Stage 3+ hardware:** Prove effortless daily family enjoyment on the **55" TCL Living Magazine + 1-tap Share/Voice/Photo loop** before purchasing/wiring the 15.6" hallway display, mmWave/lux sensors, or NFC dock.

---

## 1. Audit of Earlier Work & Why the Wall Whiteboard Won

### 1.1 What Already Exists in Your Codebase
You built two distinct iterations earlier in 2026:

1. **Prototype v1 (`/home/govind/Desktop/FMC`)** — A warm dark-and-gold kitchen-tablet concept centered around three emotionally grounded ideas: **"How many sleeps?"** (dot-matrix visual countdowns legible to a young child), **Categorized Deadlines** (`home`, `immigration`, `work`, `family`, `kid`), and **Document Submission Tracking** (`pending` → `submitted` → `waiting` → `approved`).
2. **Production Web App + Local Agent v3 (`/home/govind/Desktop/family-command-center-ui`)** — A full React 19 + Vite 7 + Tailwind v4 PWA deployed on Vercel, backed by Supabase (Google OAuth, Postgres with RLS, Realtime channels) and 11 resizable `react-grid-layout` widgets (`SmartSummary`, `SleepWidget`, `WeatherWidget`, `CalendarWidget`, `CountdownWidget`, `DocumentsWidget`, `GmailWidget`, `NotesWidget`, `FinanceWidget`, `LinksWidget`, `RoutinesWidget`) with a single-widget **Focus ("Limelight") mode**.
3. **The TV Remote & Automation Thread (`local-agent/agent.js` & `local-agent/tv-control.js`)** — A PM2-managed Node.js process running on your laptop that connected to your **TCL Smart TV Pro (`192.168.0.204`)** using `androidtv-remote` (ports `6466`/`6467` with `.tv-cert.json`) for power/wake/app-launching (`Disney+`, `Netflix`, `YouTube`, `Prime Video`, `Spotify`, `Apple TV+`) and network **ADB (`port 5555`)** for deep-link episode playback (`am start -a android.intent.action.VIEW -d "<url>"`) plus `node-cron` scheduled routines.

### 1.2 Honest Post-Mortem: What Held v3 Back
Looking at the final ~12 commits in `/home/govind/Desktop/family-command-center-ui` alongside the photo of your **wooden-framed November 2026 magnetic whiteboard calendar**, the core architectural tension becomes obvious:

* **Cloud Hairpinning for a Local Living Room:** Pressing "Power Off TV" or checking today's Kita event required a round-trip from Phone → Vercel → Supabase Auth/Postgres → Supabase Realtime → Laptop Node.js → LAN → TCL TV. Whenever OAuth tokens expired, mobile Safari cached a stale service worker, or your laptop lid was closed, the system stalled on a spinner or showed `Agent Offline`.
* **Phone-First Means Attention-Trap First:** Putting the family dashboard inside a phone PWA forces a parent to unlock their phone—the exact portal where WhatsApp, email, and algorithmic feeds hijack attention.
* **What Your Physical November 2026 Whiteboard Does Right:**
  * **Zero-click peripheral presence:** Walking past the wall instantly reveals the month's topology—no login, no spinner, no backlight glare at midnight.
  * **Dual-literacy visual grammar:** Your ~6-year-old son can read the board without reading German prose: cozy "stay-home" drawings on Saturdays/Sundays, soccer balls on Wednesdays, music notes (`♫`) + swimming waves (`≈`) on Thursdays, scissors on haircut day (Nov 6), `BDAY` on Nov 21, and `Kita GB` on Nov 23–24.
  * **Tactile state:** The round white magnet sitting directly on **Wednesday, Nov 11 (`St. Martin Frühst`)** acts as a physical "You Are Here" token that moves through time.

**The Mandate for HomeOS v5:** Keep the spatial calm, kid-legible iconography, and zero-latency reliability of that wooden magnetic board—while giving it a dedicated local brain, taste-driven memory, living local visuals, and dynamic **Editorial Spotlight** pacing that breathes alongside your family.

---

## 2. Core Design Philosophy: What Makes It an "Operating System" (Not a Chore App)

Most "smart home dashboards" fail within 6 weeks because they are static grids of weather + toggles, or rigid chore charts that nag like middle managers. For HomeOS to **breathe alongside your family**, it is built on five OS primitives:

1. **Local-First, Cloud-Peripheral:** The always-on headless Brain (`habernthal.local`) owns SQLite (WAL mode), the local WebSocket bus, the serialized local AI Gate (Whisper + Ollama Vision on GTX 1650), and LAN device drivers (`wrist-hub`, `tv_bridge`, ADB, HLS livecam proxy). Screens render in `< 30 ms` over LAN; external feeds sync asynchronously in the background.
2. **Temporal & Spatial Breathing (Salience Director + Circadian Modes):** The display is never a static 6-box billboard. Driven by time of day, weather, and Wohnung 4's exact coordinates & orientation (`49.4508°N, 8.6717°E` — West glass balcony `200°–340°` overlooking Rhine sunset, East dining/kitchen toward Odenwald), the **Salience Director** shifts posture across four daily phases (*Morning Threshold*, *Daytime Calm*, *Balcony Twilight*, *Evening Hearth*) and promotes **one living hero** at a time.
3. **Life "Chapters" & Multi-Horizon Radar:** Fulfilling the original vision of *"one category hogging the limelight for weeks."* Instead of only showing today's chores, `interests.yaml` + `tv/watchlist.md` + `items` track both immediate weekend outings and weeks-ahead milestones (*Dune: Part Three*, *HP Weihnachtsmarkt*, *School/Kita seasons*), auto-promoting them on real deltas (final weekend, booking windows, clear skies).
4. **Dual-Layer Legibility (Kid Surface + Parent Depth):** Every event, routine, or countdown has both a **Glanceable Signal** (animated Line 5 tram, glowing sleep-dots, doorway weather gear, live Heidelberg view) legible from across the room for a 6-year-old, and **Context Depth** (translated Kita flyer, transit time, shareable source) on the phone companion.
5. **Mirror, Never Warden (Consent-First Telemetry):** Zero Wi-Fi sniffing, zero hidden surveillance. Any future TV or phone wellbeing telemetry operates under an explicit, revocable **Privacy Lease** rendered neutrally with zero shame.

---

## 3. Hardware Architecture & Form-Factor Decisions (Updated Dec 2026)

> **Scope decisions locked in (Dec 4, 2026):**
> 1. **Core Brain = Existing Acer Aspire 7 (`habernthal.local`, €0)** running pure headless **Ubuntu 24.04.5 LTS Server** with NVIDIA GTX 1650 CUDA live (recommended upgrade: **+8 GB DDR4 ~€25**).
> 2. **Zero HDMI tether:** The Brain lives silently near `kabelbox.local` on Gigabit Ethernet (`192.168.0.56` · Tailscale `100.72.5.126`) and serves surfaces over LAN/Tailscale.
> 3. **Projection mapping permanently dropped.**
> 4. **30-day habit gate** on Stage 3+ hardware (15.6" doorway glass, mmWave/lux, NFC dock) until the 55" Living Magazine + 1-tap Share loop proves effortless daily family use.

### 3.1 Critical Engineering Decision: Separate "The Brain" from "The Glass"
Do **not** buy a locked smart display (Echo Show, Skylight, Google Nest Hub) and do **not** tether wall displays to the server with HDMI cables. Separate the system into:
1. **The HomeOS Core Brain (`habernthal.local`):** Headless Ubuntu 24.04.5 LTS Server parked silently near the router on Gigabit Ethernet (Ryzen 5 5500U, GTX 1650 4 GB CUDA, 512 GB NVMe, 8 GB DDR4 + 1 empty slot, Intel AX200 Wi-Fi 6/BT 5.1).
2. **Purpose-Tuned Glass Surfaces:**
   - **55" TCL 55T8A Living Room TV (Active Now):** Living Magazine (`/frame`) wrapped in a tiny native Android TV `DreamService`/WebView APK (`tv/habernthal-frame-apk/`, replacing `TV Bro`).
   - **15.6" Front-Door Matte Display (Habit-Gated Stage 3):** Networked Wi-Fi thin client loading the stripped-down doorway lens (`/door`) — Line 5 + Doorway Gear + Shared Board + 1 Daily Spark.
3. **Tangible & Wearable Bridges:** Fastrack Smartwatch (`wrist-hub.service`), Retro Cassette Radio (`cassette_radio/` ESP32-S3), and future presence/lux (`HLK-LD2410C` + `BH1750`), NFC dock (`PN532`), and Shelly Plus Plug S.

### 3.2 Primary Wall Anchor: Framed Matte IPS Display (Networked Thin Client)
Whether starting at **15.6" (Front-Room Launchpad)** or later upgrading to **21.5"**, the physical aesthetic stays the same:
* **Matte anti-glare IPS panel** (eliminates shiny glass "TV in the hallway" reflections).
* **Wireless thin client:** Either an all-in-one Wi-Fi/Android kiosk display, or a VESA 75×75 matte panel paired with a tiny **Raspberry Pi Zero 2 W** (~€18–€25) hidden behind the mount loading `http://habernthal.local:8080/door`.
* **Color-temperature LUT + ambient lux sensor:** Warm paper white in daytime, warm 2200K candlelit dark mode at dusk, and backlight **OFF (`0 W`)** when the room is empty or after bedtime.
* **Optional oak/beech shadow-box trim + hidden neodymium magnets** so physical Kita slips and magnets still live right on the frame.

---

### 3.3 Updated Lean Hardware Bill of Materials

With `habernthal.local` live at €0 and projection mapping removed, the full lean hardware envelope is **~€235–€310**:

| Subsystem | Specific Hardware Specification | Est. Cost (EUR) | Role in HomeOS |
| :--- | :--- | ---: | :--- |
| **1. Core Brain** | **Live Acer Aspire 7 (`habernthal.local`)** — Ryzen 5 5500U, GTX 1650 4 GB CUDA, 512 GB NVMe, 8 GB DDR4 **+ recommended 8 GB DDR4 stick** | **€0 (+€25 RAM)** | Headless Ubuntu 24.04.5 LTS Server: `homeos.service` (FastAPI, SQLite, AI Gate, Salience Director, Livecam proxy) + `wrist-hub.service` (BLE, persistent TV TLS). |
| **2. Living Room TV Shell** | **Existing 55" TCL 55T8A Google TV** + minimal `habernthal-frame-apk` DreamService/WebView wrapper | **€0** | Primary Living Magazine surface: 720p Heidelberg window, Editorial Spotlight, animated Line 5, balcony sky, shared board. |
| **3. Front-Door Glass (Habit-Gated)** | **15.6" Matte IPS Display** (Wi-Fi/Android kiosk or VESA matte IPS + hidden **Raspberry Pi Zero 2 W**) | **€100 – €165** | Stripped-down `/door` threshold lens: Line 5 trams, doorway gear, shared board, 1 daily spark. |
| **4. Framing & Cabling** | Slim oak/beech trim, flat VESA mount (`M4×4 mm` screws), braided power channel, hidden frame magnets | **€35 – €45** | Turns doorway display into calm household furniture matching the physical whiteboard. |
| **5. Presence & Light Node** | **ESP32-C3/S3** + **HLK-LD2410C** (24 GHz mmWave human presence) + **BH1750** (digital lux sensor) | **€18** | Instant wake-on-approach, true still-person detection, auto color-temp & 0-lux night sleep. |
| **6. Tangible NFC Dock** | **ESP32** + **PN532 NFC module** + **25× NTAG215 stickers** inside magnets/wooden coins/cassettes | **€25** | Kid taps cassette/magnet to start music/TV routine; parents lift personal token for instant Phone Stats Opt-Out. |
| **7. Paper/Capture Satellite** | **Existing Spare Google Pixel 7** + overhead desk stand + right-angle USB-C power | **€15** | Zero-button "Paper Inbox": drop a Kita letter, receipt, or kid drawing under it to digitize & extract dates. |
| **8. Smart Plug (TV Power Sense)** | **Shelly Plus Plug S** (local MQTT/HTTP power metering in EU Schuko socket) | **€17** | Ground-truth watt-level TV/console power sensing even if Android TV ADB is asleep. |
| **TOTAL** | **Complete Lean HomeOS v5** | **~€235 – €310** | Zero cloud fees, zero HDMI clutter, Sunday-night maintainable. |

---

## 4. Deep-Dive Software & Telemetry Subsystems

### 4.1 Revitalizing & Extending the TV Thread: Control + Passive Watching Stats
Your existing `local-agent/tv-control.js` already solved the hardest part—certificate pairing with the TCL Android TV (`androidtv-remote` on ports 6466/6467) and ADB intent launching (`port 5555`). Moving this daemon onto the always-on HomeOS Brain unlocks **bidirectional TV intelligence**:

1. **Zero-Latency Local Control:**
   * Tapping *Disney+*, *Volume Wind-Down*, or *Power Off* on the wall canvas or phone hits the local HomeOS API over LAN (`< 50 ms`) instead of round-tripping through Supabase.
   * **Gradual Wind-Down Routine (from your v3 wishlist):** Instead of brutally cutting power at 19:25 (which triggers toddler/6yo pushback), HomeOS can inject a gentle on-screen toast (`"5 minutes left!"`), step volume down by 1 tick every 45 seconds over the last 3 minutes, and then send `KEYCODE_SLEEP`.
2. **Passive TV Telemetry Pipeline (How It Actually Works):**
   * **Layer 1 — Event-Driven Socket (`0% CPU overhead`):** `androidtv-remote` already emits `remote.on("powered", boolean)` and `remote.on("current_app", packageName)` over the persistent TLS socket! Even with ADB turned off, HomeOS immediately knows *exact* TV on/off timestamps and foreground app switches (`com.google.android.youtube.tv`, `com.disney.disneyplus`, `com.netflix.mediaclient`, etc.).
   * **Layer 2 — Media Session Verification (`ADB every 45s ONLY while TV is ON`):** A common bug in naive TV trackers is counting 2 hours of "Netflix" when the TV was actually paused on an ambient screensaver while everyone ate dinner. When `powered === true`, a lightweight ADB poll (`dumpsys media_session` + `dumpsys power`) checks `PlaybackState` (`state=3` = `PLAYING` vs `PAUSED`/`IDLE`). Only active playback accrues `active_watch_seconds`.
   * **Layer 3 — Shelly Plug Fallback (€17):** If an Android TV OS update ever resets Developer Mode ADB, power draw on the Shelly plug (`< 12 W` standby vs `55–110 W` panel active) guarantees uninterrupted total-screen-time logging.
3. **Automatic Viewer Context ("Who's Watching?"):**
   * No annoying "Select profile" popups required. A simple deterministic rule engine tags sessions automatically (with 1-tap correction on the dashboard):
     * *Scheduled Routine Window / Kid Apps / 16:30–19:45* → `Family / Kid`
     * *20:00–22:15 Shared Streaming* → `Shared Evening`
     * *After 22:15 YouTube / Solo Streaming* → `Late-Night Drift`
   * **What HomeOS Does With TV Stats:** Surfaces calm weekly patterns—e.g., *"Kid TV stayed within routine 6/7 days this week"*, *"Late-night YouTube added 4.5 hrs past 22:30 this week"*, or linking a watched movie into the family journal.

---

### 4.2 Parents' Phone Usage Stats — With First-Class Opt-Out Architecture
Linking parents' phone usage to a shared Family OS is a bold, genuinely meaningful idea—*provided* the architecture treats privacy and autonomy as structural guarantees rather than afterthoughts.

#### How Data Is Collected Technically
* **On Android (e.g., your phone):**
  * Web browsers cannot read other apps' screen time. You install a tiny **HomeOS Companion APK** (either configuring **ActivityWatch for Android** to sync to your local HomeOS server, **Home Assistant Companion's** `usage_stats` sensor, or a ~250-line Kotlin app using Android's `UsageStatsManager.queryEvents()`).
  * Every 20 minutes while on home Wi-Fi (or Tailscale), the phone computes **local aggregates first** and sends *only* summary buckets to HomeOS:
    * `total_screen_minutes`
    * `unlock_count` (pickup frequency—often more revealing than duration!)
    * `evening_presence_ratio` (e.g., screen-free percentage during prime family hours `17:30–20:00`)
    * `post_2230_minutes` (sleep-disrupting scroll window)
    * Optional coarse category split (`Social/Video`, `Messaging`, `Reading/Utility`)—**never** app titles you mark private, URLs, notifications, or message metadata.
* **On iOS (if either parent uses an iPhone):**
  * Because Apple restricts raw `DeviceActivity` APIs behind special FamilyControls entitlements, the most reliable zero-maintenance approach is an **iOS Shortcut Automation** triggered automatically (e.g., at `21:00` and `When connected to charger`) or an open-source TestFlight ScreenTime relay that `POST`s daily screen minutes + pickups to `https://homeos.tailnet/api/wellbeing`.

#### Designing the Opt-Out ("Unplugged / Off-the-Record" Lease)
To make opting out effortless from time to time without creating friction between partners:
1. **Client-Side Kill Switch (Source Blocking, Not Just UI Hiding):**
   * Each parent has a **Privacy Lease** controlled from their phone widget *or* by lifting their personal NFC magnet off the HomeOS wooden frame:
     * `Active` (normal sync)
     * `Snooze Tonight` (auto-resumes at 07:00 tomorrow)
     * `Snooze Weekend / High-Stress Week` (auto-resumes Monday)
     * `Indefinite Pause` (manual resume)
   * When paused, the phone agent **stops collecting and transmitting** for that window—so there is no hidden database backlog accumulated while opted out.
2. **Zero-Stigma Visual Design:**
   * Never show a red warning or `"Data Missing"` gap. When opted out, that parent's ring simply turns into a calm neutral emblem (*"Off-the-record · Resting"*).
   * Frame the shared metric positively around **Shared Presence** rather than policing—e.g., celebrating *"4 evenings of low-phone family time (17:30–20:00) this week"* rather than shaming a high-screen Tuesday.

---

### 4.3 Context, Organize, Explore & Bookmark ("The Household Memory Graph")

Your v3 app had separate silos (`LinksWidget`, `DocumentsWidget`, `NotesWidget`, `CountdownWidget`). In real family life, those things are **connected around concrete situations**. HomeOS unifies them into a single **Item + Context Graph**:

1. **Zero-Friction Capture ("Throw It at HomeOS"):**
   * **Private Family Telegram / Signal / WhatsApp Bridge + PWA Share Sheet:** Either parent forwards a link, a Kita PDF, a screenshot of train tickets, a voice memo (*"Remind us to buy indoor shoes for Kita before Monday"*), or a restaurant recommendation.
   * **Physical Paper Dropzone (Spare Pixel 7):** Slide a German letter from the *Stadtverwaltung*, *Finanzamt*, *Kita*, or doctor under the Pixel 7 cradle. HomeOS snaps a clean perspective-corrected scan, runs OCR + LLM extraction, files the PDF locally, translates/summarizes any dense *Behördendeutsch*, and proposes a one-tap Deadline + Checklist on the wall screen.
2. **Smart Bookmarking ("Save Now, Explore Together Later"):**
   * Saved URLs aren't dumped as bare blue links like `LinksWidget` v3. HomeOS fetches OpenGraph cover art, extracts metadata (price, map coordinates/distance from Heidelberg, opening hours, recipe ingredients, or video duration), and auto-tags them into **Collections**:
     * *Weekend Outings & Parks* (auto-highlighted on Friday evening if Saturday's forecast in Heidelberg is sunny!)
     * *Watch Together Queue* (one tap sends the saved link straight into `tv-control.js` → TCL TV!)
     * *Home & DIY Ideas*
     * *Official Portals & Bureaucracy* (`Ausländerbehörde`, `Kita`, `Elster`, banking)
3. **The Calendar Evolution (Bridging `12352.jpg` into Digital):**
   * **Default Wall View = The Iconic Month + Today Strip:** Directly honors your photo! A clean 7-column monthly grid where recurring rhythms show **custom hand-drawn/SVG stamps** (your son can literally draw your family's custom soccer ball, swim waves, music note, and "stay-home" weekend icons once on paper, scan them via the Pixel 7, and HomeOS uses *his actual drawings* as the recurring calendar icons!).
   * **"How Many Sleeps?" Integrated Inline:** Tapping any starred event (`BDAY` Nov 21, `Kita GB` Nov 24, Grandma visiting) expands the tactile dot-countdown right on the wall so your son can count the remaining sleeps visually.

---

### 4.4 Real-World Extensions: Where This Naturally Grows in Your Household

Thinking ahead 1–3 years as your son moves from Kita into *Grundschule* (primary school, where schedules, *Stundenpläne*, homework, and clubs multiply rapidly in Germany):

1. **Heidelberg / Local Civic Feeds (Set-and-Forget):**
   * **Müllkalender (Waste Pickup ICS):** Import your street's local *Abfallkalender* `.ics` once; every Tuesday/Thursday evening before pickup, a tiny trash/yellow-sack/paper stamp quietly appears in the Evening Hearth bar.
   * **Weather-to-Kita-Gear Translator:** Instead of raw `"9°C, 70% precip"`, Morning Launchpad translates Open-Meteo hourly forecasts at Kita drop-off (`08:15`) and pickup (`15:30`) into concrete kid icons: *Rain pants (Matschhose)*, *Fleece*, or *Sun hat*.
   * **RNV / Deutsche Bahn Departure Pill:** Live tram/bus/S-Bahn departures for your nearest stop (`transport.rest` public API) during the morning commute window, hidden the rest of the day.
2. **Tangible Cassette / Magnet Media Player (Kid Agency Without Screens):**
   * Tying directly into your cassette DIY interest: stick €0.40 NFC tags inside 5–8 old cassette shells (or wooden magnets) on a shelf under the wall frame.
   * Your son drops a cassette onto the wooden NFC tray → HomeOS plays a curated Spotify album/Malayalam songs/audiobook on the living room speaker or launches a pre-approved 25-minute show on the TCL TV—giving him physical agency over music and stories without ever handing him YouTube's algorithm or a touchscreen browser.
3. **Long-Horizon Admin Radar ("Anti-Anxiety Bureaucracy Engine"):**
   * Contracts, visa renewals, passport expirations, car *TÜV*, tax deadlines, and recurring subscriptions (`expenses` table from v3) live quietly in the background database. They **never clutter the daily screen** until their lead-time window opens (e.g., `T-90 days` for `Ausländerbehörde` documents, `T-14 days` for a cancellation notice period), automatically spawning a focused **Chapter** with the exact prior year's documents already linked.

---

## 5. Software Stack & Two-Process Architecture (HomeOS v5 — Live)

Instead of carrying a heavy React build pipeline + cloud database, HomeOS v5 runs as a zero-build, ultra-fast **two-process local stack** on `habernthal.local`:

| Layer | v3 (`family-command-center-ui`) | HomeOS v5 (Live Local-First Stack) | Why It Wins |
| :--- | :--- | :--- | :--- |
| **Frontend Surfaces** | React 19 + Vite + `react-grid-layout` | **Zero-build editorial HTML/CSS/SVG + HLS.js** (`/frame` Living Magazine, `/door` threshold lens, `/app` standalone PWA with Web Share Target) | `< 30 ms` LAN loads, crisp Instrument Serif + Plus Jakarta Sans typography, 720p live Heidelberg video, zero JS build-chain rot. |
| **Core Monolith (`homeos.service`)** | Vercel Serverless + Supabase Postgres | **FastAPI + SQLite (WAL mode)** on `habernthal.local` (`homeos/app.py`, `services/ai.py`, `services/salience.py`, `services/discovery.py`, `services/sky.py`, `services/livecam.py`, `services/hardware.py`) | Sub-millisecond local reads, single `.sqlite` backup, unified `items` + `notes` + `horizon_radar`, `homeos/interests.yaml` + `tv/watchlist.md` taste spine. |
| **Serialized AI Gate** | Cloud APIs | **Single shared `faster-whisper`** (`/internal/transcribe`), **lazy `RapidOCR`**, and **priority-locked Ollama `qwen2.5vl:3b`** (`asyncio.Semaphore(1)`) on GTX 1650 | Prevents OOM on 8 GB RAM and eliminates 4 GB VRAM collisions between interactive voice/photo drops and `03:00` nightly curation. |
| **Hardware Bus (`wrist-hub.service`)** | `local-agent/tv-control.js` on work laptop | **Single bus owner (`wrist_hub/hub.py`)**: exclusive Watch BLE + non-disruptive `wristctl metrics` + persistent `<20 ms` TCL TV TLS (`tv_bridge.py`) via `/run/user/1000/wrist-hub.sock` | Retires `subprocess.run` TV wake flakiness and stops `biometrics/` from ever killing `wrist-hub.service`. |
| **Remote & Share Capture** | Public Vercel URL + Google OAuth | **Tailscale Serve HTTPS** (`https://habernthal.taileed2aa.ts.net`) + **PWA Web Share Target (`/share`)** + `POST /api/share` | 1-tap `Share → Habernthal` from Instagram, Chrome, Maps, or YouTube; zero open router ports; works for both Govind & Amrita. |
| **TV & Wall Glass** | N/A | **55" TCL TV:** minimal Android TV `DreamService`/WebView APK (`tv/habernthal-frame-apk/`, with `TV Bro` fallback). **15.6" Door Glass (Stage 3):** wireless `/door` thin client. | Appliance-grade zero-chrome living surface on TV; zero HDMI tether anywhere in the apartment. |

---

## 6. Build Stages (Ordered Execution Roadmap — v5)

| Stage | Milestone | Est. Cost | Status / Gate |
| :--- | :--- | ---: | :--- |
| **Stage 1** | Convert Acer Aspire 7 (`habernthal.local`) to pure-headless **Ubuntu 24.04.5 LTS Server**, GbE, Tailscale, GTX 1650 CUDA + Ollama `qwen2.5vl:3b`, migrate `wrist-hub` | **€0** *(+€25 for 8 GB DDR4 stick)* | **Complete** |
| **Stage 2A (Brain Spine)** | Deduplicate `faster-whisper` (`/internal/transcribe`), lazy `RapidOCR`, priority-locked Ollama VRAM gate, `homeos` → `wrist-hub.sock` TV bridge, non-disruptive `wristctl metrics` RPC | **€0** | **Implementing now** |
| **Stage 2B (Living Magazine Leap)** | Unified `items` + `homeos/interests.yaml` (synced with `tv/watchlist.md`), ~150-line **Salience Director** (*One Living Hero + Whispered Context*), `03:00` nightly curator, 1-tap **Web Share Target (`/share`)**, `/door` preview lens, and `tv/habernthal-frame-apk/` Android TV `DreamService` shell | **€0** | **Implementing now** |
| **Stage 3 (30-Day Habit Gate)** | Only after 30 days of effortless daily family enjoyment on the 55" TV + 1-tap Share loop: mount **15.6" Matte IPS Front-Door Glass** (`/door`), add `ESP32` + `HLK-LD2410C` mmWave + `BH1750` lux + oak frame + **Shelly Plus Plug S**, and enable local MQTT once ESP32 nodes land | **~€170 – €245** | **Habit-gated** |
| **Stage 4 (Tangible Magic)** | **Tangible NFC Dock** (`ESP32` + `PN532` + cassette/magnet coins) + **Paper Inbox** (spare Pixel 7 stand) + Retro Cassette Radio integration + Phone Privacy-Lease companion | **~€40** | **Planned** |
