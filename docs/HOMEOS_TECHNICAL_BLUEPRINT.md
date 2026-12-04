# HomeOS (GV Family Command Center v4) — Technical Architecture & Hardware Blueprint

**Date:** November 11, 2026  
**Baseline Audited:** `/home/govind/Desktop/family-command-center-ui` (v3 PWA + Local TV Agent) & `/home/govind/Desktop/FMC` (v1 Prototype)  
**Target Budget:** €1,000 EUR maximum (initial hardware + framing + sensing envelope)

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

**The Mandate for HomeOS v4:** Keep the spatial calm, kid-legible iconography, and zero-latency reliability of that wooden magnetic board—while giving it a dedicated local brain, memory, passive life-telemetry, and dynamic "limelight" spaces that evolve as your family grows.

---

## 2. Core Design Philosophy: What Makes It an "Operating System" (Not a Chore App)

Most "smart home dashboards" fail within 6 weeks because they are static grids of weather + toggles, or rigid chore charts that nag like middle managers. For HomeOS to **breathe alongside your family**, it should be built on five OS primitives:

1. **Local-First, Cloud-Peripheral:** An always-on silent SBC/mini-PC inside your apartment owns the database (SQLite in WAL mode), the local WebSocket bus, and the LAN device drivers (`tv-control`, presence sensors, printers/scanners). Screens render in `< 30 ms` even if your internet router is unplugged. Cloud APIs (Google Calendar, Gmail, weather, transit, Tailscale remote access) sync asynchronously in the background on the server—never blocking the UI.
2. **Temporal Breathing (Circadian UI Modes):** The wall display is not a static billboard. Driven by a €5 ambient light + mmWave human presence sensor, it shifts posture across four daily phases (*Morning Launchpad*, *Daytime Paper Calm*, *Evening Hearth*, *Night Zero-Lux Sleep*) and completely turns off its backlight whenever the room is empty.
3. **Life "Chapters" (Dynamic Limelight):** Fulfilling the original vision in `PROJECT_BRIEF.md` (*"one category hogging the limelight for weeks"*). Instead of 11 equal boxes forever, HomeOS introduces **Chapters**—temporary workspaces that pin related dates, bookmarks, checklists, documents, and notes together (e.g., *"6th Birthday Party"*, *"Summer Kerala Trip"*, *"Residence Permit / Contract 2027"*, *"Apartment Move"*). When a chapter concludes, it collapses into a browsable **Family Archive / Timeline** rather than deleted rows.
4. **Dual-Layer Legibility (Kid Surface + Parent Depth):** Every event, routine, or countdown has both a **Glyph/Stamp** (soccer ball, swim waves, stay-home house, birthday cake, sleep-dots) visible from 3 meters away for a 6-year-old, and a **Context Drawer** (PDF attachment from Kita, Google Maps pin, packing note, saved link) when a parent taps it.
5. **Mirror, Never Warden (Consent-First Telemetry):** TV watching and parent phone-usage tracking exist to give honest self-awareness and gentle nudges—not surveillance or guilt. Every personal telemetry stream operates under a revocable **Privacy Lease** (one-tap or physical-token opt-out for an evening, a weekend, or indefinitely, rendered neutrally with zero shame).

---

## 3. Hardware Architecture & Form-Factor Decisions (Updated Dec 2026)

> **Scope decisions locked in (Dec 4, 2026):**
> 1. **Core Brain = Existing Acer Aspire 7 (`LAPTOP-AUJ7GHQJ`, €0)** converted to pure headless Linux (**Ubuntu 24.04 LTS Server**) — replaces the €195 Intel N100 / Pi 5.
> 2. **Zero HDMI tether:** The Brain lives silently near the router/TV cabinet on Gigabit Ethernet and serves the UI over LAN (`http://habernthal.local:8080`). Displays connect strictly **over Wi-Fi/LAN** as networked thin clients.
> 3. **Projection mapping dropped:** The LED gimbal projector, matte projection whiteboard film (`ASLAN WBM 72`), and co-axial board camera / OpenCV ink-subtraction phase are permanently removed from scope.

### 3.1 Critical Engineering Decision: Separate "The Brain" from "The Glass"
Do **not** buy a locked smart display (Echo Show, Skylight, Google Nest Hub) and do **not** tether wall displays to the server with HDMI cables. Separate the system into:
1. **The HomeOS Core Brain (`LAPTOP-AUJ7GHQJ`):** Headless Linux server tucked silently near `kabelbox.local` / TV cabinet on Gigabit Ethernet (Ryzen 5 5500U, GTX 1650 4 GB CUDA, 512 GB NVMe, 8 GB DDR4, Intel AX200 Wi-Fi 6/BT 5.1).
2. **Networked Wall Displays (The Glass):** Matte IPS display(s) connected over `IchWill` Wi-Fi (just a single power cord at the wall), loading `http://habernthal.local:8080` fullscreen — starting with the **15.6" Front-Room Launchpad** ([`front_room/README.md`](../front_room/README.md)).
3. **Physical / Tangible Bridges:** Presence + lux sensor (`ESP32` + `HLK-LD2410C` + `BH1750`), NFC cassette/magnet dock (`ESP32` + `PN532`), optional Shelly Plus Plug S, and existing **spare Google Pixel 7** for the Paper Inbox.

### 3.2 Primary Wall Anchor: Framed Matte IPS Display (Networked Thin Client)
Whether starting at **15.6" (Front-Room Launchpad)** or later upgrading to **21.5"**, the physical aesthetic stays the same:
* **Matte anti-glare IPS panel** (eliminates shiny glass "TV in the hallway" reflections).
* **Wireless thin client:** Either an all-in-one Wi-Fi/Android kiosk display, or a VESA 75×75 matte panel paired with a tiny **Raspberry Pi Zero 2 W** (~€18–€25) hidden behind the mount.
* **Color-temperature LUT + ambient lux sensor:** Warm paper white in daytime, warm 2200K candlelit dark mode at dusk, and backlight **OFF (`0 W`)** when the room is empty or after bedtime.
* **Optional oak/beech shadow-box trim + hidden neodymium magnets** so physical Kita slips and magnets still live right on the frame.

---

### 3.3 Updated Lean Hardware Bill of Materials

With `LAPTOP-AUJ7GHQJ` serving as the €0 Brain and projection mapping removed, the full hardware envelope drops from €953 to **~€215–€365**:

| Subsystem | Specific Hardware Specification | Est. Cost (EUR) | Role in HomeOS |
| :--- | :--- | ---: | :--- |
| **1. Core Brain** | **Existing Acer Aspire 7 (`LAPTOP-AUJ7GHQJ`)** — Ryzen 5 5500U, GTX 1650 4 GB CUDA, 512 GB NVMe, 8 GB DDR4 *(optional +8 GB DDR4 stick ~€18)* | **€0** | Headless Ubuntu 24.04 LTS Server near router: HomeOS backend, SQLite, `wrist-hub`, TV daemon, local Whisper/OCR on CUDA, Tailscale. |
| **2. Front-Room Glass (Phase 1)** | **15.6" Matte IPS Display** (networked Wi-Fi/Android kiosk display, **or** 15.6" VESA matte IPS + hidden **Raspberry Pi Zero 2 W**) | **€100 – €165** | Primary Front-Room Launchpad: Calendar, Shopping List, live Dossenheim Nord RNV Line 5 trams, Limelight Chapters. |
| **3. Framing & Cabling** | Slim oak/beech trim, flat VESA mount (`M4×4 mm` screws), braided power channel, hidden frame magnets | **€35 – €45** | Turns display into calm household furniture matching the physical whiteboard. |
| **4. Presence & Light Node** | **ESP32-C3/S3** + **HLK-LD2410C** (24 GHz mmWave human presence) + **BH1750** (digital lux sensor) | **€18** | Instant wake-on-approach, true still-person detection, auto color-temp & 0-lux night sleep. |
| **5. Tangible NFC Dock** | **ESP32** + **PN532 NFC module** + **25× NTAG215 stickers** inside magnets/wooden coins/cassettes | **€25** | Kid taps cassette/magnet to start music/TV routine; parents lift personal token for instant Phone Stats Opt-Out. |
| **6. Paper/Capture Satellite** | **Existing Spare Google Pixel 7** + overhead desk stand + right-angle USB-C power | **€15** | Zero-button "Paper Inbox": drop a Kita letter, receipt, or kid drawing under it to digitize & extract dates. |
| **7. Smart Plug (TV Power Sense)** | **Shelly Plus Plug S** (local MQTT/HTTP power metering in EU Schuko socket) | **€17** | Ground-truth watt-level TV/console power sensing even if Android TV ADB is asleep. |
| **TOTAL** | **Complete Lean HomeOS (No Projection Mapping)** | **~€210 – €285** | Massive budget headroom; zero clutter, zero video cables. |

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

## 5. Software Stack & Migration Path from `family-command-center-ui`

You do **not** need to throw away your v3 React codebase—roughly **65–70% of it ports directly**, while shedding the cloud fragility:

| Layer | v3 (`family-command-center-ui`) | HomeOS v4 (Recommended Local-First Stack) | Why Change / Keep |
| :--- | :--- | :--- | :--- |
| **Frontend UI** | React 19 + Vite 7 + Tailwind v4 + `react-grid-layout` | **Keep React 19 + Vite + Tailwind v4**; upgrade layout into **4 Circadian Views + Month Stamp Grid + Chapters** | Reuses your components, modals, `SleepDots`, and design tokens; adds touch-first 48px targets and warm paper/amber themes. |
| **Backend & DB** | Vercel Serverless (`/api/*`) + Supabase Cloud Postgres | **Local FastAPI / Node daemon on `LAPTOP-AUJ7GHQJ` (Ubuntu 24.04 LTS Server)** + **SQLite (WAL mode)** | Eliminates cloud auth timeouts and local-dev `/api` gaps. Sub-millisecond reads; local GTX 1650 CUDA ready for Whisper & OCR; single encrypted `.db` backup. |
| **Realtime Sync** | Supabase Realtime WebSockets | **Local WebSocket / SSE Event Bus** (`habernthal.local`) | Wall display, phones, TV daemon, watch hub, and ESP32 sensors sync in `< 10 ms` on LAN. |
| **Remote Access** | Public Vercel URL + Google OAuth | **Tailscale** (tailnet HTTPS + MagicDNS) | Both parents' phones reach HomeOS securely from work or travel with zero open router ports and zero OAuth token-expiry spinners. |
| **TV & Sensors** | `local-agent/tv-control.js` on work laptop | **Built-in HomeOS Hardware Worker** (`systemd` services on the Brain: `wrist-hub`, `tvctl`/ADB, MQTT for ESP32s) | Retires work-laptop daemons; adds passive TV state listeners + Shelly plug + ESP32 mmWave/NFC. |
| **Wall Glass Client** | N/A | **Wireless thin client over `IchWill` Wi-Fi** (Android/web kiosk display or Pi Zero 2 W + `cage`/Chromium) | Zero HDMI cables from the Brain; single power cord at the wall; `ddcutil`/backlight controlled by presence sensor. |

---

## 6. Build Stages (Lean Roadmap — No Projection Mapping)

| Stage | Milestone | Est. Cost | Immediate Payoff |
| :--- | :--- | ---: | :--- |
| **Stage 1 (Active Now)** | Convert **`LAPTOP-AUJ7GHQJ`** (Acer Aspire 7) to headless **Ubuntu 24.04 LTS Server** (`ASPIRE_BACKUP` → clean install → lid-closed 24/7 provisioning → migrate `wrist-hub` & `tvctl`) | **€0** *(optional +8 GB DDR4 ~€18)* | Permanent local HomeOS Brain on Ethernet; retires work ThinkPad from home services; unlocks GTX 1650 CUDA for Whisper/OCR. |
| **Stage 2** | **HomeOS Core Service + 15.6" Wireless Front-Room Display** (Calendar, Shopping List, live Dossenheim Nord RNV Line 5 trams at `http://habernthal.local:8080`) | **~€100 – €165** | Zero-click front-room launchpad on `IchWill` Wi-Fi (no HDMI tether); watch voice notes & phones sync live. |
| **Stage 3** | **Presence, Lux & Framing Polish** (`ESP32` + `HLK-LD2410C` mmWave + `BH1750` lux + slim oak/beech frame + hidden magnets) + **Shelly Plus Plug S** | **~€70 – €80** | Auto-wake on approach, night zero-lux sleep, warm furniture look, and watt-level TV telemetry. |
| **Stage 4** | **Tangible NFC Dock** (`ESP32` + `PN532` + NTAG215 stickers in cassettes/magnets) + **Paper Inbox** (spare Pixel 7 stand) + Phone Privacy-Lease companion | **~€40** | Kid cassette tap-to-play, one-lift Privacy Lease opt-out, and zero-button Kita/letter scanning. |
