# Sub-Etha Wrist Hub — Living Roadmap & Ideas

This project evolves incrementally as daily wrist ergonomics reveal themselves.
Add quick ideas anytime via: `wristctl idea "your thought here"` — or speak them straight into a new T3 thread via `Voice -> T3 Pad`.

## Shipped in v1
- [x] Always-on single-owner `wrist-hub.service` (replaces `hhgg-watch-daemon.service`, eliminates BLE/Classic BT disconnects)
- [x] Direct BlueZ `Media1.RegisterPlayer` AVRCP target (zero root, zero accidental desktop hijack in TV Mode)
- [x] Persistent `tv_bridge.py` TLS link to TCL 55T8A (<20ms keypress latency, live app/volume readout on watch)
- [x] Dual-mode TV Command Deck <-> Laptop Remote (Find Phone switches mode cleanly)
- [x] Hot-reloadable `~/.config/wrist-hub/config.toml` (no hardcoded brittle macros)
- [x] Night Raise-to-Wake auto-suppression (`22:30`–`07:30`, editable) so tossing and turning doesn't light up your face
- [x] Instant (<0.2s) T3 Code & Zulip wrist alerts + watch-speaker chimes (with night quiet chimes)
- [x] On-demand live Weather push when swiping to the watch's Weather screen
- [x] Local Voice-to-T3 Think Pad (`faster-whisper` + `t3 thread start`) triggered from Command Deck, Camera shutter, CLI, or HFP mic

## Next Up (v2+)
- [ ] **Biometric "Couch-Coma" Auto-Off** — Evening HR drop + stillness -> gently fade TCL TV volume, sleep TV, darken laptop display, leave a morning note on wrist
- [ ] **"Don't Panic" Biometric Focus Shield** — Hold non-urgent Zulip/agent chatter during naps or deep focus, deliver digest on stand-up
- [ ] **Live "Guide Cover" Ambient Status Dial** — Re-render & push the 466x466 HHGG watchface on meaningful mode transitions (Morning / Deep Work / Couch / Waiting Agent)
- [ ] **Personal Telemetry & "Stuck in a Bug" Lab** — Tag 1-min HR/stress/naps with room context (coding, TV, away) + gentle high-HR water nudge
- [ ] **Optional `plugdev` udev fallback** — Only if live wrist testing reveals `+`/`-` volume buttons use AVRCP 1.3 passthrough instead of Absolute Volume

## Captured Ideas
