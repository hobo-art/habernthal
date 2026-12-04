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
| `front_room/` | Phase 1 HomeOS 15.6" front-room display (Calendar, Shopping List, live Dossenheim Nord RNV Line 5 trams; wireless thin client talking to headless Brain over LAN) |
| `cassette_radio/` | Retro radio/cassette player DIY for Kerala FM & global community internet radio (€100 budget, standalone Wi-Fi streamer) |
| `tv/` | TCL 55T8A viewing rules & watchlist (`watchlist.md`) and ADB screen/input helper (`tv_adb.py`) |
| `docs/` | Apartment layout (`wohnung4-plan.jpg`) and long-term HomeOS architecture (`HOMEOS_TECHNICAL_BLUEPRINT.md`) |

## 2. Hard Safety Boundaries (Never Violate)

1. **Never touch smartwatch OTA / firmware flashing:** Do **not** write to the Actions OTA service (`e49a25e0`) or flash unverified firmware blobs to `FT_A2900_6603`. Safe customisations stay strictly on the documented BLE/watchface/photo/media/notification surface.
2. **Never scrape private cloud backends or bypass DRM / unauthorized streams:** Do not scrape Titan/Fastrack private servers, and never open or automate unauthorized third-party streaming sites on the TV.
3. **Never copy secrets into Git:** Keep TLS keys, ADB keys, VPN credentials, and Zulip tokens strictly in `~/.local/share/tcl-tv-control/`, `~/.config/wrist-hub/`, or `~/.zuliprc`.
4. **Leave WirePlumber guard intact:** Do **not** alter `~/.config/wireplumber/wireplumber.conf.d/51-ft-watch-priority.lua` (prevents the watch's BT speaker from stealing laptop audio).
5. **Keep work & personal machines separate:** `govind-ThinkPad-T14-Gen-4` is Govind's **work laptop** — never store personal backups there, and target permanent HomeOS server workloads at **`LAPTOP-AUJ7GHQJ`** (Acer Aspire 7, once on Linux).
6. **Respect viewing rules:** For cricket/sports on TV, live official match video only — **never** scoreboard + commentary streams (`tv/watchlist.md`).

## 3. Live Services & Common Operations

### Sub-Etha Wrist Hub (`wrist-hub.service`)
- **Unit file:** `~/.config/systemd/user/wrist-hub.service`
- **User config (hot-reloads in ~2s):** `~/.config/wrist-hub/config.toml`
- **CLI:** `wristctl` (symlinked at `~/.local/bin/wristctl` → `wrist_hub/wristctl.py`)
- **Check live status:** `wristctl status`
- **Restart after editing `wrist_hub/*.py` or `hhgg_watch.py`:**
  ```bash
  systemctl --user restart wrist-hub.service
  journalctl --user -u wrist-hub.service -n 40 --no-pager
  ```

### Pulling Watch Biometrics Safely (Exclusive BLE Rule!)
`wrist-hub.service` holds the watch's BLE connection (`78:02:B7:16:66:03`) continuously. Until a non-disruptive `wristctl metrics` RPC is built inside `hub.py`, **always stop the daemon briefly before running `hhgg_watch.py metrics`, and restart it immediately after:**
```bash
systemctl --user stop wrist-hub.service
python3 /home/govind/.t3/projects/habernthal/hhgg_watch.py metrics   --out /home/govind/.t3/projects/habernthal/biometrics/data/sleep_$(date +%Y_%m_%d).json
systemctl --user start wrist-hub.service
```

### TCL 55T8A TV Control
- **Fast remote / WoL CLI:** `~/.local/bin/tvctl on | off | status | key <KEY>`
- **Screen capture / UI automation (ADB port `5555`):** `tv/tv_adb.py` (keys in `~/.local/share/tcl-tv-control/adbkey`)
- **Laptop screen off (keep laptop awake for phone/watch use):**
  ```bash
  gdbus call --session --dest org.gnome.Mutter.DisplayConfig     --object-path /org/gnome/Mutter/DisplayConfig     --method org.freedesktop.DBus.Properties.Set     org.gnome.Mutter.DisplayConfig PowerSaveMode "<int32 3>"
  ```

## 4. Communication & Visual Preferences

- Keep replies warm, plain-English, concise, and jargon-light (slight *Hitchhiker's Guide* / Murakami flavour is welcome where natural).
- For any charts, sleep timelines, or multi-night comparisons, render interactive inline HTML via T3's `html_preview` → `html_render` (never leave a local web server running just to show a chart).
- When citing any T3 thread, always use its verbatim `<t3-thread://v2/...>` link from `DEVICES.md`.
