# Habernthal HomeOS (v5 — Two-Process Modular Spine + Editorial Living Magazine)

Pure-local family operating system running on `habernthal.local` (Acer Aspire 7, Ubuntu 24.04.5 LTS Server, Ryzen 5 5500U, GTX 1650 4 GB VRAM, 8 GB RAM).

## Architecture Spine
`habernthal.local` runs **two cleanly separated user services**:
- **`homeos.service` (Living Magazine & Intelligence Core)**: FastAPI + SQLite + WebSocket on `:8080`, single shared `faster-whisper` (`/internal/transcribe`), lazy `RapidOCR`, priority-serialized Ollama `qwen2.5vl:3b` GPU gate, deterministic Salience Director (`services/salience.py`), and `03:00` nightly curator.
- **`wrist-hub.service` (Hardware Bus)**: Persistent Watch BLE/AVRCP + persistent `<20ms` TCL TV TLS socket exposed via `/run/user/1000/wrist-hub.sock` (`status`, `tv_wake`, `tv_key`, `metrics`, `notify`). Delegates voice transcription to `homeos.service`'s `/internal/transcribe` so only one Whisper model lives in RAM.

## Surfaces
- **55" Living Room Frame (`/frame`)**: Museum-grade 16:9 poster for the **TCL 55T8A Google TV** (launched via `wrist-hub` persistent TLS wake + native `de.habernthal.frame` APK or `TV Bro` fallback):
  - **Salience Director (`services/salience.py`)**: Ranks fresh family shares, live Heidelberg/Rhein-Neckar events (with real event photography), `homeos/interests.yaml` + auto-parsed `tv/watchlist.md` horizon picks, and **Wohnung 4 West-balcony** ISS/planet passes by circadian phase.
  - **Live 720p Heidelberg Altstadt Window** (HLS video stream + Alte Brücke toggle) with glowing **"How Many Sleeps?"** countdown overlay.
  - Real-time **RNV Line 5** tram tracker (*Dossenheim, Nord* via VRN RapidJSON) with animated mini-tram, live **Dossenheim** weather & Kita doorway gear, lunar phase + **Malayalam · German · English** word spark, and real-time WebSocket family board.
- **15.6" Front-Door Threshold Lens (`/door`)**: Calm, zero-video doorway view (Line 5 + Doorway Gear + Shared Board + Word & Sky) built for the future Pi Zero 2 W matte wall frame.
- **Standalone Phone Companion (`/app` & `/share`)**: Zero-browser-chrome PWA (`display: standalone`) with:
  - **1-Tap OS Share Sheet (`POST /share` & `/api/share`)**: Share any link, Instagram reel, cinema listing, or screenshot from Android/iOS directly into Habernthal — extracted locally via OpenGraph + priority-0 `qwen2.5vl:3b` and spotlighted immediately on the Frame.
  - **Push-to-Talk Voice Drop** (100% local `faster-whisper`, EN + DE) & **Flyer Camera Drop** (priority-0 `qwen2.5vl:3b` + lazy `RapidOCR`).
  - **1-tap "Cast to TV"** (instant wake through `wrist-hub.sock` + native `de.habernthal.frame` / `TV Bro`).

## Editing Household Tastes & Horizons
Edit [`interests.yaml`](interests.yaml) (hot-reloads automatically — no restart required) or add dated unchecked lines to `../tv/watchlist.md`.

## Running on `habernthal.local`
```bash
systemctl --user status homeos.service wrist-hub.service
journalctl --user -u homeos.service -f
curl -s http://127.0.0.1:8080/api/bus | jq .
```

## Real HTTPS for Phone Mic & Standalone App Install
Enable Tailscale Serve once on `habernthal`:

```bash
sudo tailscale serve --bg 8080
```

Then open **`https://habernthal.taileed2aa.ts.net`** on both phones and tap **Add to Home Screen** (enables both mic access and Android's native **Share → Habernthal** target).
