# DEVICES.md — Habernthal Apartment & Hardware Registry

Consolidated from all active Habernthal / home-IoT threads as of **2026-12-01**. Keep this file updated whenever an IP, MAC, service, or device changes.

---

## 1. Network & Apartment (`Wohnung 4`)

- **Router / Gateway:** `192.168.0.1` (`kabelbox.local`, subnet `192.168.0.0/24`)
- **Wi-Fi SSID:** `IchWill`
  - **2.4 GHz:** Channel `8` (`2447 MHz`), BSSID `40:2B:50:F3:58:50` *(note: overlaps Ch 6 & Ch 11 neighbors)*
  - **5 GHz:** Channel `60` (`5300 MHz`), BSSID `40:2B:50:F3:58:51`
  - **3D Wi-Fi wave mesh artifact:** `/home/govind/.t3/scratch/2026-11-24-can-we-create-a-mesh-84c3555b/wifi_wave_mesh.obj`
- **Apartment Layout (`Wohnung 4`):**
  - Open-plan living/dining/kitchen (`Wohnraum`): `35.43 m²` (`~6.4 m × 5.3 m`), asymmetric acoustics (glass balcony wall West, open dining/kitchen East).
  - Floor plan copy: `docs/wohnung4-plan.jpg` (canonical project source: `/home/govind/Projects/flat-defense/docs/stills/wohnung4-plan.jpg` & `src/shared/map.ts`).
  - **Heating & Ventilation:** Underfloor heating (*Fußbodenheizung*) + wall ventilation unit high in SW corner of `Wohnraum`. Prefer short *Stoßlüften* (5–10 min) or wall ventilation over cracking bedroom windows overnight (prevents *Schimmel* & slab heat loss).
  - **Long-term HomeOS / Family Command Center Blueprint:** `docs/HOMEOS_TECHNICAL_BLUEPRINT.md` (older UI prototypes in `/home/govind/Desktop/FMC` & `/home/govind/Desktop/family-command-center-ui`).

---

## 2. Computers & Phones

| Device | Network / ID | Key Details & Control Path |
| :--- | :--- | :--- |
| **Linux Workstation (this host)** | Wired `192.168.0.x` + Wi-Fi `wlp0s20f3` (`IchWill`) | Ubuntu + GNOME/Wayland, Intel Raptor Lake PCH CNVi. Displays: `eDP-1`, `DP-1` (`LG 23MB35`), `HDMI-1` (`Acer RS242Y`). Auto-suspend disabled. Hosts `wrist-hub.service`, `tvctl`, and T3 Code. |
| **Windows Laptop (`LAPTOP-AUJ7GHQJ`)** | IP `192.168.0.31`, MAC `b0:7d:64:f1:80:47` | Linked T3 environment `122f01eb-345e-4730-bd0e-ac576b8dc4da` (port `3773`, `approval-required`). Note: Wi-Fi Wake-on-LAN does **not** wake it from full shutdown. |
| **Pixel 10a** | IP `192.168.0.226` | Primary Android phone on `IchWill` (plus an iPhone and second Pixel on LAN). |

---

## 3. Wearables & Trackers

### Fastrack Smartwatch (`FT_A2900_6603`)
- **Hardware:** Actions `ATS3085S` SoC, firmware `AT281SBV000152`, `466×466` round AMOLED, BT MAC `78:02:B7:16:66:03`.
- **Radios:** Dual BLE + Classic BT (`A2DP`, `AVRCP`, `HFP`). Range drops in the apartment hallway; `wrist-hub` auto-reconnects when back in range.
- **Verified GATT Handles:**
  - `33F1` write: `0x0032`
  - `33F2` notify/CCCD: `0x0034` / `0x0035` *(music commands: `0x08` = next, `0x09` = prev; ACK with `01 e2 ab 07 01 01`; BT 5.2 ATT `0x23` multi-handle notifications supported)*
  - Voice notify/CCCD: `0x0028` / `0x0029`
  - **Do NOT subscribe to `0x0022` (`FFD2`)** — causes 30s ATT timeout disconnects.
- **AVRCP on GNOME/Wayland:** Handled via `SessionMPRISPlayer` (`org.mpris.MediaPlayer2.wristhub`) inside `wrist_hub/hub.py` without root.
- **Biometrics Caveat:** Native watch sleep-stage table (`01 c6 aa 04`) currently returns `0` records; sleep phases are inferred from 10-min HR, HRV-stress, SpO₂, and motion/kcal frames.

### ARTMU Smart Tag
- **Model:** ARTMU `Smart Tag 14` / `Strap Tag 16` (Shenzhen Enersmart, FCC `2BCTS`), `SN:HHIC2616000216GY`.
- **Hardware:** CR2032 replaceable coin cell, BLE-only dual Apple Find My / Google Find Hub tracker (no UWB, no LoRa).

---

## 4. Living Room & Family IoT Devices

### TCL 55T8A Google TV (`55T8AX2`, `Smart TV Pro`)
- **Network:** IP `192.168.0.204`, MAC `e0:01:c7:a3:9c:0d`, Serial `Z2345037542`, Networked Standby **enabled**.
- **Control Paths:**
  - **Android TV Remote TLS (`6466`):** Certs & venv in `~/.local/share/tcl-tv-control/`; CLI `~/.local/bin/tvctl`; persistent `<20ms` bridge in `wrist_hub/tv_bridge.py`.
  - **ADB (`5555`):** Approved from this host; keys in `~/.local/share/tcl-tv-control/adbkey`; helper in `tv/tv_adb.py`.
- **Connected Gear & Audio Notes:** PS5 on HDMI 1/2 (4K 144/120 Hz VRR). Built-in speakers are 2×15 W down-firing; soundbar recommended flush with front of TV lowboard (`~6 cm` under-bezel clearance on pedestal) + room calibration.
- **Apps & Watchlist:** Netflix, Disney+, Prime Video DE, YouTube TV, Bilibili, U (`u.co.uk` via Windscribe UK). Full viewing profile in `tv/watchlist.md`.

### Toniebox 2 (`toniebox2`)
- **Network:** IP `192.168.0.45`, MAC `d4:59:44:1d:75:da`.
- **Control Path:** No open local LAN ports (outbound encrypted Tonie Cloud API only).
- **Account / Figurine:** Household `Amrita Das’ household`; Wizard `Creative Tonie` ID `CFFA0028500304E0` (has *Thalamattum Kulam - Mayavi and Luttappi* uploaded, ~80m free).

### Retro Cassette Radio (Kerala FM / Global Streams — Active DIY)
- **Status:** In progress (`cassette_radio/README.md`, interactive LEGO/IKEA living manual at `cassette_radio/manual/index.html`) — **Muse M-152 RC** (black, AC 230V~50Hz 10W / DC 9V 6×C-cell bay), 3.5 mm AUX cable, & 60W soldering iron arrived; **2× Zylotec ESP32-S3-DevKitC-1 N16R8** (`B0H1CSYN8N`) arriving Saturday Dec 5, 2026 (1 for radio, 1 reserved for Fastrack smartwatch BLE range-extender bridge); remaining parts (PCM5102A DAC, KY-040, 0.96" White OLED, breadboard/wires) en route.
- **Target:** Standalone **ESP32-S3 N16R8 + PCM5102A I2S DAC** (`ehRadio`/`yoRadio`) on `IchWill` 2.4 GHz Wi-Fi feeding the Muse M-152 RC via 3.5 mm AUX-IN (stealth 6×C battery-bay fit + zero-drill "Smart Cassette" OLED); **48 ESP32-ready streams** (Kerala terrestrial community FM, Akashvani HLS, Malayali diaspora, global & Heidelberg) deep-verified live.

### Canon TS3400 Printer
- **Network:** Wi-Fi on `IchWill` (`ipp://c0B307500000.local:631/ipp/print`).
- **CUPS Queue:** `Canon_TS3400` / `Canon_TS3400_series`. (Ensure laptop is reachable on `IchWill` / mDNS when printing.)

---

## 5. Origin & Reference T3 Threads (Archive Index)

| Topic | T3 Thread Link | Notes |
| :--- | :--- | :--- |
| Watch reverse-engineering, Wrist Hub v1 & sleep pulls (origin) | <t3-thread://v2/0f530df5-c77d-4301-afc6-0bffe28ba35a/5b203b50-12b5-43eb-b094-eecc86770e08> | Split into Habernthal Biometrics & Watch Mods threads |
| TCL 55T8A TV setup, ADB, apps & watchlist (`TVHome`) | <t3-thread://v2/0f530df5-c77d-4301-afc6-0bffe28ba35a/a597e5cb-f6a4-4748-8f1e-a2f63b27a5f4> | Active TV control & streaming history |
| Toniebox 2, Creative-Tonie & `LAPTOP-AUJ7GHQJ` (`IoTHome`) | <t3-thread://v2/0f530df5-c77d-4301-afc6-0bffe28ba35a/54cc76a7-cc2c-4b3b-a29f-ef7da56306a2> | Toniebox Cloud upload + Windows laptop remote control |
| Sound system placement, acoustics & floor heating | <t3-thread://v2/0f530df5-c77d-4301-afc6-0bffe28ba35a/94053176-b530-4707-b4a1-1d390cbfcdb3> | Wohnung 4 acoustics & *Fußbodenheizung* advice |
| HomeOS / Family Command Center technical blueprint | <t3-thread://v2/0f530df5-c77d-4301-afc6-0bffe28ba35a/c737ff43-a667-4e6d-83ca-5c9193eb15fe> | Blueprint copied to `docs/HOMEOS_TECHNICAL_BLUEPRINT.md` |
| 3D Wi-Fi wave mesh reconstruction (`IchWill`) | <t3-thread://v2/0f530df5-c77d-4301-afc6-0bffe28ba35a/a197b001-1887-4613-a8a3-34d584c3555b> | RF/channel survey of Wohnung 4 |
| Canon TS3400 printer setup | <t3-thread://v2/0f530df5-c77d-4301-afc6-0bffe28ba35a/563307dd-018d-4e30-977c-4d5bba7766a9> | CUPS IPP configuration |
| Retro Cassette Player for Kerala FM (origin) | <t3-thread://v2/0f530df5-c77d-4301-afc6-0bffe28ba35a/6bfb007d-f39b-461d-9f85-42a34dadc964> | Migrated into `Habernthal` (`cassette_radio/`) |
