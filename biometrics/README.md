# Watch Biometrics & Sleep Pipeline

Dedicated workspace for Fastrack `FT_A2900_6603` overnight sleep analysis, daytime HR/HRV-stress tracking, and long-term trend pipelines.

## Current Baselines

| Night | Window | Duration | Avg HR (min) | Avg HRV-Stress (min) | SpO₂ Avg (range) | Overnight Steps | Dataset & Chart |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Nov 29 → Nov 30, 2026** | `~23:55–06:46` | `6h 51m` | `66.8 bpm` | `34.1 / 100` | — | `22` | `data/sleep_biometrics_7h.json`, `reports/sleep_biometrics_7h.html` |
| **Nov 30 → Dec 1, 2026** | `22:50–08:01` | `9h 11m` | `63.9 bpm` (`55` @ `06:01`, brief `99` arousal @ `06:31`) | `28.4 / 100` (`12` @ `05:50`, 40% `<25`) | `97.7%` (`96–99%`, zero `<96%`) | `0` | `data/sleep_2026_12_01.json`, `reports/sleep_2026_12_01_chart.html` |
| **Dec 1 → Dec 2, 2026** | `22:39–00:59` *(partial; unworn `00:51–08:30`)* | `2h 20m` *(native: 32m D · 89m L · 19m REM)* | `70.6 bpm` (`58` @ `22:49`, `85` REM peak @ `23:49`) | `38.6 / 100` (`20` @ `22:50`, peak `72` @ `00:20`, 7% `<25`) | `97.2%` (`96–99%`, zero `<96%`) | `0` | `data/sleep_2026_12_02.json`, `reports/daily_2026_12_02.html` |
| **Dec 2 → Dec 3, 2026** | `22:39–07:10` *(+`07:11–08:19` quiet rest)* | `8h 31m` *(native: 82m D · 356m L · 73m REM · 0m Aw)* | `63.5 bpm` (`52` @ `06:50`, `53` trough `05:20–05:41`, brief `98` stir @ `23:11`) | `28.4 / 100` (`17` @ `02:50`, peak `43` @ `22:50`, 39% `<25`) | `97.5%` (`96–99%`, zero `<96%`) | `0` | `data/sleep_2026_12_03.json`, `reports/daily_2026_12_03.html` |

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
