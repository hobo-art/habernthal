# AGENTS.md — Habernthal Operating Manual

> **Repo = long-term brain. Threads = focused, disposable work streams.**
> Every thread inside **Habernthal** shares this repo as its source of truth. Whenever you discover a new device IP/MAC, change a service, learn a protocol quirk, or finish a milestone, update `DEVICES.md`, `wrist_hub/BACKLOG.md`, or the relevant subfolder `README.md` and commit it so future threads never start cold.

## 1. Repository Map

| Path | Purpose |
| :--- | :--- |
| `DEVICES.md` | Authoritative inventory of every device in Wohnung 4 (Watch, TCL TV, Toniebox 2, Canon TS3400, ARTMU tag, Linux & Windows laptops, Wi-Fi, apartment layout) + origin thread links |
| `hhgg_watch.py` | Core BLE protocol library & CLI for Fastrack `FT_A2900_6603` (metrics pull, watchface upload, notifications, weather, raise-to-wake) |
| `wrist_hub/` | Always-on Linux user daemon (`wrist-hub.service`) bridging Watch BLE/AVRCP ↔ TCL 55T8A TV, GNOME/Wayland laptop, T3 Code, Zulip, and local Whisper voice notes |
| `watch_mods/` | Safe `466×466` watchface builders (`build_hhgg_bin.py`, `render_hhgg_art.py`), firmware recon (`fw_recon.py`, `ats3085_firmware_map.html`), and BLE sniffers |
| `biometrics/` | Sleep & 24h watch telemetry datasets (`data/`) and interactive HTML trend charts (`reports/`) |
| `brain/` | Stage 1 headless HomeOS Brain (`LAPTOP-AUJ7GHQJ` → `habernthal.local`): Windows `ASPIRE_BACKUP` script, Ubuntu 24.04 LTS Server provisioning, and restore runbook |
| `homeos/` | **HomeOS v5 Living Magazine & Intelligence Core** (`homeos.service` on `habernthal.local:8080`): FastAPI + SQLite + WebSocket, single shared `faster-whisper` (`/internal/transcribe`), priority-gated `qwen2.5vl:3b`, deterministic Salience Director (`services/salience.py` + `interests.yaml`), 720p Heidelberg live window, `/frame`, `/door`, `/app`, and PWA Share Target (`/share`) |
| `front_room/` | Phase 2B/3 15.6" front-door wall display (thin client pointed at `http://192.168.0.56:8080/door` — zero video overhead) |
| `cassette_radio/` | Retro radio/cassette player DIY for Kerala FM & global community internet radio (€100 budget, standalone Wi-Fi streamer) |
| `tv/` | TCL 55T8A viewing rules & watchlist (`watchlist.md`, auto-parsed by `salience.py`), ADB helper (`tv_adb.py`), and native Android TV `DreamService`/WebView shell (`habernthal-frame-apk/`) |
| `docs/` | Apartment layout (`wohnung4-plan.jpg`) and authoritative **HomeOS v5** architectural blueprint (`HOMEOS_TECHNICAL_BLUEPRINT.md`) |

## 2. Hard Safety Boundaries (Never Violate)

1. **Never touch smartwatch OTA / firmware flashing:** Do **not** write to the Actions OTA service (`e49a25e0`) or flash unverified firmware blobs to `FT_A2900_6603`. Safe customisations stay strictly on the documented BLE/watchface/photo/media/notification surface.
2. **Never scrape private cloud backends or bypass DRM / unauthorized streams:** Do not scrape Titan/Fastrack private servers, and never open or automate unauthorized third-party streaming sites on the TV.
3. **Never copy secrets into Git:** Keep TLS keys, ADB keys, VPN credentials, and Zulip tokens strictly in `~/.local/share/tcl-tv-control/`, `~/.config/wrist-hub/`, or `~/.zuliprc`.
4. **Leave WirePlumber guard intact:** Do **not** alter `~/.config/wireplumber/wireplumber.conf.d/51-ft-watch-priority.lua` (prevents the watch's BT speaker from stealing laptop audio).
5. **Keep work & personal machines separate:** `govind-ThinkPad-T14-Gen-4` is Govind's **work laptop** — never store personal backups there, and target permanent HomeOS server workloads at **`LAPTOP-AUJ7GHQJ`** (`habernthal.local`, Acer Aspire 7).
6. **Respect viewing rules:** For cricket/sports on TV, live official match video only — **never** scoreboard + commentary streams (`tv/watchlist.md`).

## 3. Live Services & Common Operations (Two-Process Modular Spine)

`habernthal.local` runs **exactly two user services** communicating over localhost:
1. **`wrist-hub.service` (Hardware Bus):** Owns persistent Watch BLE/AVRCP + persistent `<20ms` TCL TV TLS socket. Exposes UNIX JSON RPC at `/run/user/1000/wrist-hub.sock` (`status`, `tv_wake`, `tv_key`, `metrics`, `notify`). Delegates voice transcription to `homeos.service`'s `/internal/transcribe` (single Whisper model on 8 GB RAM).
2. **`homeos.service` (Living Magazine & AI Core):** Owns SQLite (`items`, `notes`, `countdown`, `settings`), single shared `faster-whisper`, lazy `RapidOCR`, priority-serialized Ollama `qwen2.5vl:3b` GPU gate, deterministic Salience Director (`interests.yaml` + `tv/watchlist.md`), and WebSocket surfaces (`/frame`, `/door`, `/app`, `/share`).

### Checking & Restarting Services on `habernthal.local`
```bash
wristctl status
systemctl --user status homeos.service wrist-hub.service
systemctl --user restart wrist-hub.service homeos.service
journalctl --user -u homeos.service -u wrist-hub.service -n 40 --no-pager
```

### Pulling Watch Biometrics Safely (Non-Disruptive RPC)
`wrist-hub.service` now supports non-disruptive biometric pulls via `wristctl metrics` (cleanly pauses BLE, pulls metrics via `hhgg_watch.py`, caches the summary, and reconnects BLE automatically — **no need to stop `wrist-hub.service`**):
```bash
wristctl metrics --hours 24 --out /home/govind/habernthal/biometrics/data/sleep_$(date +%Y_%m_%d).json
```
*(Fallback only if `wrist-hub.service` is stopped: `python3 hhgg_watch.py metrics --out ...`)*

### TCL 55T8A TV Control
- **Fast remote / WoL CLI:** `~/.local/bin/tvctl on | off | status | key <KEY>` (or via `wristctl tv` / `POST /api/tv/frame`)
- **Screen capture / UI automation (ADB port `5555`):** `tv/tv_adb.py` (keys in `~/.local/share/tcl-tv-control/adbkey`)
- **Native Android TV Shell (`de.habernthal.frame`):** `tv/habernthal-frame-apk/build-and-install.sh 192.168.0.204`
- **Laptop screen off (keep laptop awake for phone/watch use):**
  ```bash
  gdbus call --session --dest org.gnome.Mutter.DisplayConfig     --object-path /org/gnome/Mutter/DisplayConfig     --method org.freedesktop.DBus.Properties.Set     org.gnome.Mutter.DisplayConfig PowerSaveMode "<int32 3>"
  ```

## 4. Communication & Visual Preferences

- Keep replies warm, plain-English, concise, and jargon-light (slight *Hitchhiker's Guide* / Murakami flavour is welcome where natural).
- For any charts, sleep timelines, or multi-night comparisons, render interactive inline HTML via T3's `html_preview` → `html_render` (never leave a local web server running just to show a chart).
- When citing any T3 thread, always use its verbatim `<t3-thread://v2/...>` link from `DEVICES.md`.
