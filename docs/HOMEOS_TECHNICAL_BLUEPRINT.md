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

## 3. Hardware Architecture & Form-Factor Tradeoffs (€1,000 Max Budget)

### 3.1 Critical Engineering Decision: Separate "The Brain" from "The Glass"
Do **not** buy a locked Android all-in-one smart display (Echo Show, Skylight, Google Nest Hub) and do **not** bolt an SBC permanently inside a single monitor where upgrading one means replacing both. Separate the system into:
1. **The HomeOS Core Brain** (tucked silently near your router/TV cabinet on Ethernet).
2. **Display & Projection Surfaces** (thin clients running full-screen Wayland/Chromium kiosk or projection receivers).
3. **Physical / Tangible Bridges** (presence sensor, NFC token reader, and your existing **spare Google Pixel 7**).

### 3.2 Evaluating SBCs & Compute Options (2026)

| Compute Option | Est. Price (DE/EU) | Idle Power | Pros | Cons / Verdict |
| :--- | :--- | :--- | :--- | :--- |
| **Intel N100 / N150 Fanless Mini-PC** (16 GB RAM, 512 GB NVMe, e.g., Beelink EQ13 / Asus NUC / MeLE Quieter4C) | **€175 – €215** | 6 – 8 W | **Best Brain.** x86 Docker compatibility, NVMe reliability, fast enough to run local OCR/vision on German Kita PDFs, local Whisper voice notes, HomeOS backend, and Tailscale effortlessly. | Needs a tiny €6 ESP32 over Wi-Fi if you want GPIO sensors at the wall frame (which is cleaner anyway!). **Recommended Core Brain.** |
| **Raspberry Pi 5 (8 GB)** + Official M.2 NVMe HAT + 256 GB SSD + Case/PSU | **€135 – €155** | 4 – 5 W | Native GPIO, compact, huge Linux kiosk community, great if mounted directly behind a display. | Once you add NVMe HAT + SSD + 27W PSU + case (mandatory—never run a multi-year family DB on microSD, which corrupts!), it costs nearly as much as an N100 with ~1/3 the CPU/AI headroom. **Best single-box behind-screen option.** |
| **Used Lenovo ThinkCentre Tiny / Dell Wyse** | **€90 – €130** | 8 – 11 W | Bulletproof enterprise hardware, cheap. | Slightly larger footprint; used fan bearings vary. |

### 3.3 Evaluating Display vs. Projector vs. E-Ink Surfaces

Because you love **projection mapping** and tangible Bret Victor-style interfaces, it is tempting to make a projector the *only* display. Here is the honest physics and ergonomics breakdown for a German apartment:

1. **Why a Projector Alone Struggles as a 24/7 Primary Wall Calendar:**
   * **Daylight contrast:** Even a 500–800 ANSI lumen LED projector washes out on a light wall at 07:45 on a bright morning unless blinds are drawn.
   * **Acoustic & thermal wear:** Most compact projectors run a 26–30 dB cooling fan. In a quiet morning or late evening, audible fan hum breaks the "calm object" illusion.
   * **Body occlusion:** When your son walks up to touch or inspect Wednesday's icon on a front-projected wall, his shadow blocks the projection unless you mount an expensive Ultra-Short-Throw (UST) unit right above/below the board (€750+ alone, eating the entire budget).
2. **Where a Projector *Shines* in HomeOS ("Ritual, Explore & Play Surface"):**
   * A **compact battery/USB-C LED pocket projector** (~€260–€320, e.g., Anker Nebula Capsule series / XGIMI MoGo / Asus ZenBeam) is phenomenal as **Surface #2**:
     * **Evening/Weekend "Explore" Mode:** Project a saved travel map, apartment floorplans, family photo timeline, or story world onto the dining table or living room wall when exploring together.
     * **Kid Hybrid Experiences:** Directly powers tabletop/wall setups like your **Paper Party Mailbox** birthday project with your spare Pixel 7—turning drawings and physical cards into interactive projected worlds on demand, zero permanent wall clutter.
3. **The Ideal Primary Wall Anchor: Wood-Framed Matte Capacitive Touch Canvas (21.5" IPS):**
   * An industrial/open-frame or ultra-slim **21.5" 1080p IPS 10-point capacitive touchscreen with an anti-glare (matte) optical coating** (~€210–€250, e.g., Iiyama ProLite T2252MSC-B2 / Waveshare / Beetronics / ViewSonic TD2223—prefer **PCAP capacitive**, avoid IR touch frames if framing flush) encased in a **custom DIY mitred oak/ash wood frame** (~€35–€45 from Baumarkt/Bauhaus) looks astonishingly close to framed paper art when paired with:
     * **Matte anti-glare film** (eliminates shiny glass "TV in the hallway" reflections).
     * **Color-temperature LUT + ambient lux sensor** (matches warm 3000K paper white in daytime, shifts to warm 2200K candlelit dark mode at dusk, and powers completely **OFF (`0 W` backlight)** when the room is empty or after bedtime).
     * **Magnetic wood bezel strip:** Embed cheap neodymium magnets hidden behind the bottom/side oak frame so real physical magnets, Kita slips, or your white "Today" magnet can still live right on the wooden frame!

---

### 3.4 Recommended €1,000 Budget Allocation ("Path B: Full HomeOS Hybrid")

This recommended bill of materials gives you **both** rock-solid 24/7 wall utility **and** projection/tangible magic while keeping **~€155 in reserve**:

| Subsystem | Specific Hardware Specification | Est. Cost (EUR) | Role in HomeOS |
| :--- | :--- | ---: | :--- |
| **1. Core Brain** | Fanless **Intel N100 Mini-PC** (16 GB RAM, 512 GB NVMe, Dual LAN/Wi-Fi 6) | €195 | Runs HomeOS server, SQLite, TV daemon, local OCR/VLM, Tailscale, backups 24/7 near router. |
| **2. Wall Client & Touch Display** | **21.5" Matte PCAP Touchscreen** (1080p IPS, HDMI + USB touch, VESA) + **Raspberry Pi Zero 2 W / Pi 4 / Thin HDMI-over-wall** *(or mount N100 directly behind screen!)* | €245 | Primary Family Calendar, Limelight Chapters, Bookmarks & Kid Glyph Wall. *(€0 extra client if N100 mounts behind VESA plate!)* |
| **3. Framing & Cabling** | Oak/Beech timber profiles (Bauhaus/Obi), recessed VESA flat mount, right-angle HDMI/USB-C, braided white/linen cable channel, hidden neodymium frame magnets | €45 | Turns industrial tech into warm household furniture matching your current Nov 2026 board. |
| **4. Presence & Light Node** | **ESP32-C3/S3** + **HLK-LD2410C** (24 GHz mmWave human presence) + **BH1750** (digital lux sensor) | €18 | Instant 300 ms wake-on-approach, true still-person detection, auto color-temp & 0-lux night sleep. |
| **5. Tangible NFC Dock** | **ESP32** + **PN532 NFC module** + **25× NTAG215 stickers** embedded inside magnets, wooden coins, or repurposed **old music cassette shells** | €25 | Kid taps a cassette/magnet to start music/TV routine; parents flip/remove personal token for instant Phone Stats Opt-Out. |
| **6. Studio Projector (Upgraded)** | **1080p LED Gimbal Projector** (~400+ ISO lumens, ToF auto-keystone, `< 28 dB`, e.g., XGIMI Elfin Flip / Halo+ class) mounted high (~2.0m) | €345 | Steep downward throw minimizes body shadow; projects onto the matte whiteboard for teaching, brainstorming & weekend Explore. |
| **7. Matte Projection Whiteboard** | **Matte Dry-Erase Projection Film + Ferro Sheet** (~135 × 100 cm, e.g., **ASLAN WBM 72** matte whiteboard film) + dry-erase highlighters/markers | €73 | True zero-hotspot projection canvas + real physical marker/highlighter writing + magnet support on one wall surface. |
| **8. Co-Axial Board Camera** | **8MP / 2K Fixed-Focus USB Camera** (mounted beside projector, wired/USB-over-Cat6 to N100) | €35 | Captures physical marker strokes via projector-frame subtraction; saves & re-projects wiped brainstorms into Life Chapters. |
| **9. Paper/Capture Satellite** | **Existing Spare Google Pixel 7** + simple wooden/LEGO overhead desk cradle + USB-C right-angle power | €15 *(stand/cable)* | Zero-button "Paper Inbox": drop a Kita letter, receipt, or kid drawing under it to digitize & extract dates into HomeOS. |
| **10. Smart Plug (TV Power Sense)** | **Shelly Plus Plug S** (local MQTT/HTTP power metering in EU Schuko socket) | €17 | Ground-truth watt-level TV/console power sensing even if Android TV ADB is asleep. |
| **TOTAL** | **Complete Path B + Interactive Projection Whiteboard Studio** | **€953** | **€47 buffer remaining** under your €1,000 cap. |

*(Note: If you prefer starting purely with the Wall Canvas + Brain + Sensors/NFC before adding the Projection Whiteboard Studio, **Path A** lands around **~€515**.)*

---

### 3.5 The "Chalkboard of Light": Integrating a Writeable Projection Canvas into Path B

Shining a projector onto a wall where you and your son can sketch, brainstorm ("free-ball" ideas), and teach concepts with real physical highlighters/markers fits **Path B** hand-in-glove—*if* three real-world optical traps are solved up front:

1. **Optical Trap #1: Never Project onto a Standard Glossy Whiteboard.**
   * Standard dry-erase boards have a smooth, specular acrylic/melamine finish. Projecting onto them creates a blinding mirror-like "hotspot" reflection right in your eyes and washes out projected contrast. Conversely, markers permanently ruin fabric projector screens.
   * **The Material Fix:** Apply a **low-gain (~1.0) matte dry-erase projection film** directly to a smooth wall or thin MDF/ferro-magnetic backing—specifically **ASLAN WBM 72 (Matt Whiteboard Film)**, manufactured in Germany for exactly this dual purpose (~€50–€60 for a `137 × 100 cm` sheet). It diffuses projected light evenly across a 160° viewing cone with **zero specular glare** while wiping clean with standard dry-erase markers, board highlighters, or damp-wipe *Stabilo Woody 3-in-1* pencils.
2. **Optical Trap #2: Body Shadows While Writing.**
   * If a pocket projector sits low on a coffee table 2.5m back, stepping up to write with a highlighter casts your torso's shadow directly over the words you are writing.
   * **The Geometry Fix:** Mount a slim gimbal projector (like the **XGIMI Elfin Flip**, which folds flat like a hardcover book and has built-in tilt + automatic ToF keystone) **high on a shelf or wall bracket (~2.0–2.1m high, ~1.5–1.7m from the wall)** angled steeply downward. Your head and shoulders stay below the beam; only a tiny shadow falls *under* your hand, leaving the canvas bright and unobstructed while keeping a portable 3-screw quick-release for taking the projector to a restaurant or bedroom.
3. **Closing the Digital ↔ Physical Ink Loop (Co-Axial Camera + Frame Subtraction):**
   * Mount a €35 fixed-focus 2K/4K USB camera right next to the projector lens pointing at the same `135 × 100 cm` matte whiteboard.
   * **How HomeOS Sees Your Marker Strokes:** Because the N100 Brain knows the exact pixel buffer `P(x,y)` it is projecting, OpenCV warps `P(x,y)` via a one-time 4-corner homography matrix and subtracts the projected light from the camera frame `C(x,y)`. What remains is a clean, isolated layer of **your physical marker and highlighter ink**!
   * **Three Seamless Workflows This Unlocks:**
     1. **Save, Wipe & Re-Project ("Time-Traveling Whiteboard"):** Sketch out a system idea, apartment layout, or story constellation with real highlighters on top of projected reference cards. Before wiping the board clean, tap *"Snapshot to Chapter"*: HomeOS saves your physical ink layer cleanly into SQLite. Next week, you can **project your wiped marker strokes back onto the wall** in faint cyan/amber light and keep building with fresh markers.
     2. **Interactive Teaching & Concept Playgrounds (6yo & Beyond):** Project faint letter/number guides, Malayalam script, world maps, solar systems, or half-finished logic/circuit puzzles onto the matte board. Your son draws solutions, bridges, or labels with real physical highlighters—and at 1–2 fps when his hand steps back, HomeOS can animate water, light beams, or critters reacting directly to his drawn marker lines.
     3. **Highlighter Color Semantics:** Drawing a **fluorescent orange/pink box** around a handwritten note on the board tells HomeOS during snapshot extraction (via local VLM/OCR on the N100) to turn that boxed snippet straight into a **Calendar Event**, **Shopping List item**, or **Saved Bookmark** on the 21.5" Oak Wall Canvas.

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
| **Backend & DB** | Vercel Serverless (`/api/*`) + Supabase Cloud Postgres | **Single Node.js / Bun (Fastify or Hono) daemon on N100/Pi5** + **SQLite (WAL mode + Drizzle/Kysely)** | Eliminates 4s Supabase auth timeouts, RLS service-key headaches, and local-dev `/api` gaps. Sub-millisecond reads; backup is a single nightly encrypted `.db` snapshot to Cloudflare R2 / Nextcloud. |
| **Realtime Sync** | Supabase Realtime WebSockets | **Local WebSocket / SSE Event Bus** (`homeos.local`) | Wall display, phones, TV daemon, and ESP32 sensors sync in `< 10 ms` on LAN. |
| **Remote Access** | Public Vercel URL + Google OAuth | **Tailscale** (tailnet HTTPS + MagicDNS) | Both parents' phones reach HomeOS securely from work or travel with zero open router ports and zero OAuth token-expiry spinners. |
| **TV & Sensors** | `local-agent/tv-control.js` on laptop | **Built-in HomeOS Hardware Worker** (runs under `systemd` / Docker on the Brain) + **MQTT** for ESP32s | Reuse `tv-control.js` (`androidtv-remote` + ADB) verbatim, extended with passive state listeners + Shelly plug + ESP32 mmWave/NFC. |
| **Wall Kiosk OS** | N/A | **Debian 13 / Raspberry Pi OS Lite + Cage (Wayland single-app compositor) + Chromium `--kiosk`** | Boots straight into HomeOS in 6 seconds; zero desktop popups; `ddcutil` / backlight sysfs controlled directly by the mmWave presence sensor. |

---

## 6. Procurement & Build Chunks: Ranked by "Easy-to-Implement vs. Woah! Factor"

Rather than ordering €950 of hardware at once, build HomeOS in **six self-contained procurement chunks** ordered so your son's **Nov 21 birthday setup** seamlessly graduates into the permanent HomeOS hardware:

| Chunk | What You Procure | Est. Cost | Ease | "Woah!" | Immediate Payoff |
| :--- | :--- | ---: | :---: | :---: | :--- |
| **Chunk 1 (Start Now)** | Right-angle USB-C cable + overhead arch / heavy base clamp stand (~22–26 cm height) for **existing Spare Pixel 7** | **~€15** | 5 / 5 | 5 / 5 | Runs **Paper Party Mailbox** on Nov 21; on Nov 22 moves to the kitchen counter as your **Zero-Button Paper Inbox** (auto-scans Kita letters, receipts & your son's hand-drawn calendar stamps). |
| **Chunk 2** | **1080p Gimbal LED Projector** (e.g. XGIMI Elfin Flip class) + **ASLAN WBM 72** matte dry-erase projection film (`137 × 100 cm`) + liquid-chalk highlighters | **~€418** | 4 / 5 | 5 / 5 | Powers the birthday wall if needed, then peels-and-sticks onto your home wall for instant **glowing-chalk brainstorming & teaching** with zero glare hotspot. |
| **Chunk 3** | **Fanless Intel N100 Mini-PC** (16 GB / 512 GB NVMe) + **Shelly Plus Plug S** | **~€212** | 4 / 5 | 3 / 5 *(Quiet Magic)* | Retires your laptop agent forever. Instant `< 30 ms` LAN speed, Tailscale access, 24/7 TCL TV routines, and passive TV watching stats. |
| **Chunk 4** | **ESP32 + PN532 NFC Reader** + **25× NTAG215 stickers** (inside old cassettes & magnets) + Phone Companion | **~€25** | 3.5 / 5 | 4.5 / 5 | Tactile cassette tap-to-play for your son + physical lift-magnet **Privacy Lease** opt-out for parent phone usage stats. |
| **Chunk 5** | **21.5" Matte PCAP Touch IPS** + Bauhaus oak frame timber + **ESP32 HLK-LD2410C mmWave + BH1750 lux** | **~€308** | 2.5 / 5 *(Woodwork)* | 5 / 5 | The permanent hallway/kitchen centerpiece: circadian Month Stamp Calendar, `Sleeps` dots, Life Chapters, and 0-lux night sleep. |
| **Chunk 6** | **2K Fixed-Focus USB Camera** mounted beside projector lens | **~€35** | 2.5 / 5 *(OpenCV)* | 4.5 / 5 | Frame-subtraction ink capture: snapshot, wipe clean, and re-project physical highlighter brainstorms weeks later. |
