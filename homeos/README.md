# Habernthal HomeOS

Pure-local family operating system running on `habernthal.local` (Acer Aspire 7 Ubuntu 24.04.5 LTS Server).

## Surfaces
- **Ambient Frame (`/frame`)**: Museum-grade 16:9 poster for the **55" TCL Google TV** (launched via `tvctl` + ADB) and the future **15.6" matte front-door wall display**.
  - Real-time **RNV Line 5** tram tracker (*Dossenheim, Nord* via VRN RapidJSON) with animated mini-tram
  - Live **Dossenheim** weather & plain-English Kita doorway gear
  - Weather-aware **Weekend Explorer** (Heidelberg / Dossenheim / Odenwald)
  - Live lunar phase + **Malayalam · German · English** word spark & 6yo doorway quest
  - Glowing **"How Many Sleeps?"** countdown dots & real-time WebSocket family board
- **Standalone Phone Companion (`/app`)**: Zero-browser-chrome PWA (`display: standalone`) with:
  - **Push-to-Talk Voice Drop** (100% local `faster-whisper` on Ryzen 5 5500U, EN + DE)
  - **Flyer / Note Camera Drop** (100% local `RapidOCR` + saved photo thumbnails)
  - **1-tap "Show on TV"** button (wakes the 55" TCL TV and opens `/frame` automatically)

## Running on `habernthal.local`
Installed as a persistent user systemd service (`~/.config/systemd/user/homeos.service`):

```bash
systemctl --user status homeos.service
journalctl --user -u homeos.service -f
```

## Real HTTPS for Phone Mic & Standalone App Install
Enable Tailscale Serve once on `habernthal`:

```bash
sudo tailscale serve --bg 8080
```

Then open **`https://habernthal.taileed2aa.ts.net`** on both phones and tap **Add to Home Screen**.
