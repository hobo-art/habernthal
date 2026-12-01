# Watch Mods, Faces & Wrist Hub

Dedicated workspace for the **Sub-Etha Wrist Hub** daemon (`../wrist_hub/`), safe `466×466` watchface/cosmetic mods, and `FT_A2900_6603` (`ATS3085S`) protocol exploration.

## Current State (Live & Working)

- **Always-on daemon:** `wrist-hub.service` running from `/home/govind/.t3/projects/habernthal/wrist_hub/hub.py`, CLI at `~/.local/bin/wristctl`, hot-reload config at `~/.config/wrist-hub/config.toml`.
- **Verified controls:**
  - Watch Music app scrolls the 8-item **TV Command Deck** (`Prev`/`Next` via BLE `33F2` `0x09`/`0x08`, `Play/Pause` executes, `Vol +/-` adjusts TV volume, `Find Phone` toggles TV ↔ Laptop mode).
  - AVRCP captured cleanly on GNOME/Wayland via `SessionMPRISPlayer` (`org.mpris.MediaPlayer2.wristhub`, zero root).
  - BLE link stable (no 30s timeout; handles ATT `0x02` MTU exchange, `0x23` multi-handle notify, and `01 e2 ab 07 01 01` ACKs; auto-reconnects after walking out of hallway range).
  - **Night Raise-to-Wake Shield:** automatically OFF `22:30–07:30`, ON at `07:30`.
  - **Alerts & Voice:** instant T3 Code / Zulip wrist chimes + local `faster-whisper` Voice → T3 Think Pad.
- **Custom watchface pipeline:** `render_hhgg_art.py` + `build_hhgg_bin.py` → `hhgg_guide_cover_466_v4.bin` (`466×466`), pushed via `hhgg_watch.py`.

## Hard Red Lines

- **Never** touch Actions OTA (`e49a25e0`) or flash raw firmware partitions.
- Keep `~/.config/wireplumber/wireplumber.conf.d/51-ft-watch-priority.lua` untouched.

## High-Value Next Steps (See `../wrist_hub/BACKLOG.md`)

1. **Dynamic "Guide Cover" Ambient Dial:** Re-render & push a fresh `466×466` watchface on meaningful state shifts (Morning / Deep Work / Couch / Waiting Agent / Night).
2. **Range Extension:** Hallway ESP32/RPi BLE proxy, Tailscale phone relay, or Pocket LoRa (868 MHz Meshtastic) bridge for multi-room / off-grid control.
3. **Biometric "Couch-Coma" Auto-Off (v2):** Coordinate with `../biometrics/` so evening HR drop + stillness fades out the TCL 55T8A, blanks the laptop, and leaves a morning note.
4. **Expanded Home Deck:** Wire Toniebox 2 cloud triggers, Canon TS3400 status, or `LAPTOP-AUJ7GHQJ` controls into `config.toml` macros.
