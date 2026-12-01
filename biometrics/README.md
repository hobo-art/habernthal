# Watch Biometrics & Sleep Pipeline

Dedicated workspace for Fastrack `FT_A2900_6603` overnight sleep analysis, daytime HR/HRV-stress tracking, and long-term trend pipelines.

## Current Baselines

| Night | Window | Duration | Avg HR (min) | Avg HRV-Stress (min) | SpO₂ Avg (range) | Overnight Steps | Dataset & Chart |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Nov 29 → Nov 30, 2026** | `~23:55–06:46` | `6h 51m` | `66.8 bpm` | `34.1 / 100` | — | `22` | `data/sleep_biometrics_7h.json`, `reports/sleep_biometrics_7h.html` |
| **Nov 30 → Dec 1, 2026** | `22:50–08:01` | `9h 11m` | `63.9 bpm` (`55` @ `06:01`, brief `99` arousal @ `06:31`) | `28.4 / 100` (`12` @ `05:50`, 40% `<25`) | `97.7%` (`96–99%`, zero `<96%`) | `0` | `data/sleep_2026_12_01.json`, `reports/sleep_2026_12_01_chart.html` |

## Safe Pull Workflow (Important!)

`wrist-hub.service` holds the exclusive BLE link to `78:02:B7:16:66:03`. Always stop it briefly before calling `hhgg_watch.py metrics`, then start it back up:

```bash
systemctl --user stop wrist-hub.service
python3 /home/govind/.t3/projects/habernthal/hhgg_watch.py metrics   --out /home/govind/.t3/projects/habernthal/biometrics/data/sleep_$(date +%Y_%m_%d).json
systemctl --user start wrist-hub.service
```

## High-Value Next Steps

1. **Zero-Disconnect Metrics Pull (`wristctl metrics`):** Add an RPC command in `wrist_hub/hub.py` that pulls 24h metrics directly over the already-open BLE link (no daemon stop/start needed).
2. **Unlock Native Sleep-Stage Table (`01 c6 aa 04`):** Currently returns `0` records on the watch — investigate whether a BLE config/enable flag activates on-watch sleep staging alongside our inferred HR/HRV-stress/SpO₂ pipeline.
3. **Automated Morning Sync + Multi-Night Dashboard:** Build a repeatable script (or scheduled morning job) that pulls nightly JSONs into `biometrics/data/`, tracks rolling 7-day/30-day recovery trends (RHR, HRV-stress floor, sleep midpoint, arousal count), and renders an interactive inline HTML dashboard via `html_preview` → `html_render`.
4. **Biometric → Room Automations (v2 hook into `wrist_hub`):** Feed live evening HR drop + stillness into the planned **Couch-Coma Auto-Off** (fade TCL TV + darken laptop) and **"Don't Panic" Focus Shield**.
