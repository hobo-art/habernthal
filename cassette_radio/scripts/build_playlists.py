#!/usr/bin/env python3
"""
Kerala + Global Retro Radio — Station Procurement, Deep Uptime Verifier & Playlist Builder.

Verifies real continuous audio flow (not just HTTP 200) and HLS media-segment
availability for every station, tracks historical uptime in
`playlists/uptime_report.json`, and exports:
  1. playlists/playlist.csv      (ehRadio / yoRadio tab-separated, ESP32-S3-safe MP3/AAC/HLS only)
  2. playlists/kerala_global.m3u (VLC / mpv auditioning playlist)

Zero external dependencies (Python 3 stdlib only).
"""

from __future__ import annotations

import concurrent.futures
import datetime
import json
import os
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

USER_AGENT = "HeidelbergKeralaRetroRadio/2.0"

# Curated, verified Kerala terrestrial FM, Akashvani (AIR), Malayali diaspora,
# global community, and Heidelberg/German stations.
CURATED_STATIONS: list[tuple[str, str, str]] = [
    # --- 1. Real Kerala Terrestrial Community FM (Direct Icecast MP3 — fastest & most reliable on ESP32-S3) ---
    ("Radio Benziger 107.8 FM Kollam", "https://icecast.octosignals.com/benziger", "Kerala FM"),
    ("Radio Macfast 90.4 FM Thiruvalla", "https://icecast.octosignals.com/radiomacfast", "Kerala FM"),
    ("Radio Mattoli 90.4 FM Wayanad", "https://cast1.my-control-panel.com/proxy/radiomattoli/stream", "Kerala FM"),
    ("Ahalia FM 90.4 Palakkad", "https://cast1.my-control-panel.com/proxy/ahaliafm/stream", "Kerala FM"),
    ("Ente Radio 91.2 FM Kollam", "https://cast1.my-control-panel.com/proxy/enteradio/stream", "Kerala FM"),
    ("Radio Tirur Malappuram", "https://sonic01.instainternet.com/8002/stream", "Kerala FM"),
    ("Radio Kochi 90.0 FM", "https://d3caeelfr0kslf.cloudfront.net/radiokochi.m3u8", "Kerala FM"),
    ("Radio Malabar", "https://d98pmgd7by0qx.cloudfront.net/radiomalabar.m3u8", "Kerala FM"),
    ("Radio Media Village 90.8", "https://443-1.autopo.st/183/stream", "Kerala FM"),  # OGG (VLC ok; excluded from ESP32 CSV)

    # --- 2. Akashvani / All India Radio (Kerala HLS — requires ESP32-S3 OPI PSRAM) ---
    ("AIR Kochi Main Akashvani", "https://radio.wavespb.com/live/70400e7510e87cdf/70400e7510e87cdf.m3u8", "Kerala AIR"),
    ("AIR Kannur Akashvani", "https://radio.wavespb.com/live/b82c91a395fc4a7d/b82c91a395fc4a7d.m3u8", "Kerala AIR"),
    ("AIR Devikulam Akashvani", "https://radio.wavespb.com/live/e97acc829da9bf2a/e97acc829da9bf2a.m3u8", "Kerala AIR"),
    ("AIR Ananthapuri FM 101.9 TVM", "https://air.pc.cdn.bitgravity.com/air/live/pbaudio229/chunklist.m3u8", "Kerala AIR"),
    ("AIR Malayalam", "https://air.pc.cdn.bitgravity.com/air/live/pbaudio230/playlist.m3u8", "Kerala AIR"),

    # --- 3. Kerala Online, Classics & Malayalam Music ---
    ("Radio Digital Malayali", "https://radio.digitalmalayali.in/listen/stream/radio.mp3", "Kerala Online"),
    ("Radio Malayalam Trivandrum", "https://radiomalayalamfm.com/radio/8000/radio.mp3", "Kerala Online"),
    ("Aural Radio Kerala Thrissur", "https://live.auralradiokerala.in/auralradio/mp3", "Kerala Online"),
    ("Aural Oldies Trivandrum", "https://stream.zeno.fm/ecn7y019e2zuv", "Kerala Online"),
    ("Aural Melodies", "https://stream.zeno.fm/7fmywrmrga0uv", "Kerala Online"),
    ("Radio Onattukara", "https://stream.zeno.fm/fu94u25kqd0uv", "Kerala Online"),
    ("Radio Palakkad", "https://stream.zeno.fm/qgqrxfte41zuv", "Kerala Online"),
    ("Kaathoram Live", "https://c30.radioboss.fm/stream/560", "Kerala Online"),
    ("Kancheeravam Radio", "https://radiosavre.com:8020/radio.mp3", "Kerala Online"),
    ("Aaha FM Malayalam", "https://s2.radio.co/s3801784f1/listen", "Kerala Online"),
    ("Radio Beat Malayalam", "https://listen.openstream.co/3372/audio", "Kerala Online"),
    ("KJ Yesudas Hits", "https://stream.zeno.fm/9x1sw687nf9uv", "Kerala Music"),
    ("Chitra Hits Malayalam", "http://stream.zeno.fm/dubvcz3rkrhvv", "Kerala Music"),
    ("90s Malayalam Hits", "https://stream.zeno.fm/gm3g9amzm0hvv", "Kerala Music"),
    ("Retro Malayalam", "https://stream-154.zeno.fm/b6augfmdanzuv", "Kerala Music"),
    ("Pranayam Radio", "https://stream.zeno.fm/g2zves9gdwzuv", "Kerala Music"),
    ("Swaranjali", "https://stream.zeno.fm/x7mve2vt01zuv", "Kerala Music"),
    ("Kalabhavan Mani Radio", "https://stream.zeno.fm/s6hhy943w0hvv", "Kerala Music"),
    ("Mohanlal Hits", "http://stream.zeno.fm/5vva7u4ts0quv", "Kerala Music"),

    # --- 4. Gulf & Global Malayali Diaspora FM ---
    ("Radio Keralam AM 1476 Dubai", "https://ice31.securenetsystems.net/RADIOKERAL", "Malayali Diaspora"),
    ("98.6 FM Malayalam Doha", "https://stream.qfmradio.qa/986fm", "Malayali Diaspora"),
    ("Radio Suno 87.6 FM Bahrain", "https://osrnstream.olivesuno.com/suno876.mp3", "Malayali Diaspora"),
    ("London Malayalam Radio UK", "https://ais-edge105-live365-dal02.cdnstream.com/a50671", "Malayali Diaspora"),
    ("Radio Lime Malayalam UK", "https://s5.radio.co/s6e27496ef/listen", "Malayali Diaspora"),
    ("Radio Delhi Malayalam", "http://94.23.30.114:8043/rdm", "Malayali Diaspora"),

    # --- 5. Global Community & Heidelberg / German FM ---
    ("Radio Paradise Main", "http://stream.radioparadise.com/aac-128", "Global"),
    ("Radio Paradise Mellow", "http://stream.radioparadise.com/mellow-128", "Global"),
    ("SomaFM Groove Salad", "http://ice1.somafm.com/groovesalad-128-mp3", "Global"),
    ("SomaFM Lush", "http://ice1.somafm.com/lush-128-mp3", "Global"),
    ("FIP France", "http://icecast.radiofrance.fr/fip-midfi.mp3", "Global"),
    ("Radio Swiss Jazz", "http://stream.srg-ssr.ch/m/rsj/mp3_128", "Global"),
    ("KEXP Seattle", "https://kexp-mp3-128.streamguys1.com/kexp128.mp3", "Global"),
    ("SWR3 Heidelberg", "https://liveradio.swr.de/sw282p3/swr3/play.mp3", "Heidelberg"),
    ("SWR1 BW Heidelberg", "https://liveradio.swr.de/sw282p3/swr1bw/play.mp3", "Heidelberg"),
    ("Deutschlandfunk", "https://st01.sslstream.dlf.de/dlf/01/128/mp3/stream.mp3", "Heidelberg"),
]


@dataclass
class ProbeResult:
    name: str
    url: str
    group: str
    ok: bool = False
    esp32_ok: bool = False
    is_hls: bool = False
    ttfb_ms: int = 0
    codec: str = ""
    bitrate: str = ""
    note: str = ""


def clean_oled_name(raw: str, max_len: int = 38) -> str:
    text = re.sub(r"[\t\r\n]+", " ", raw)
    text = text.encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"\s+", " ", text).strip(" -|")
    return text[:max_len].rstrip() or "Kerala Radio"


def deep_probe(entry: tuple[str, str, str], stream_sample_sec: float = 1.5) -> ProbeResult:
    """Verify real streaming audio continuity (and live HLS segment download)."""
    name, url, group = entry
    res = ProbeResult(name=name, url=url, group=group)
    ctx = ssl.create_default_context()
    req = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Icy-MetaData": "1"},
    )
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=7.0, context=ctx) as resp:
            res.ttfb_ms = int((time.monotonic() - t0) * 1000)
            ctype = (resp.headers.get("Content-Type") or "").lower().split(";")[0].strip()
            clen = resp.headers.get("Content-Length")
            icy_br = (resp.headers.get("icy-br") or "").strip()
            final_url = resp.geturl()
            res.is_hls = ".m3u8" in url.lower() or "mpegurl" in ctype

            if res.is_hls:
                body = resp.read(16384).decode("utf-8", "ignore")
                if "#EXTM3U" not in body:
                    res.note = f"Invalid HLS ({ctype})"
                    return res
                lines = [l.strip() for l in body.splitlines() if l.strip() and not l.startswith("#")]
                if not lines:
                    res.note = "Empty HLS manifest"
                    return res
                seg_url = urllib.parse.urljoin(final_url, lines[-1])
                if ".m3u8" in seg_url.lower():
                    req2 = urllib.request.Request(seg_url, headers={"User-Agent": USER_AGENT})
                    with urllib.request.urlopen(req2, timeout=6.0, context=ctx) as r2:
                        b2 = r2.read(16384).decode("utf-8", "ignore")
                        l2 = [l.strip() for l in b2.splitlines() if l.strip() and not l.startswith("#")]
                        if not l2:
                            res.note = "Empty variant HLS"
                            return res
                        seg_url = urllib.parse.urljoin(r2.geturl(), l2[-1])
                req3 = urllib.request.Request(seg_url, headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(req3, timeout=6.0, context=ctx) as r3:
                    seg_bytes = r3.read(8192)
                    if len(seg_bytes) < 512:
                        res.note = f"Tiny HLS segment ({len(seg_bytes)}B)"
                        return res
                res.ok = True
                res.esp32_ok = True
                res.codec = "HLS-AAC"
                res.bitrate = icy_br or "HLS"
                res.note = f"HLS+seg OK ({res.ttfb_ms}ms)"
                return res

            if "text/html" in ctype:
                res.note = "HTML page (not audio)"
                return res
            if clen and int(clen) < 2_000_000:
                res.note = f"Static audio clip ({clen}B)"
                return res

            total = 0
            t_stream = time.monotonic()
            while time.monotonic() - t_stream < stream_sample_sec:
                chunk = resp.read(4096)
                if not chunk:
                    break
                total += len(chunk)
            elapsed = max(0.05, time.monotonic() - t_stream)
            est_kbps = int((total * 8) / (elapsed * 1000))
            if total < 2048:
                res.note = f"Stalled stream ({total}B)"
                return res

            res.ok = True
            res.codec = "MP3" if "mpeg" in ctype else ("AAC" if "aac" in ctype else ("OGG" if "ogg" in ctype else ctype.upper()))
            res.esp32_ok = res.codec in ("MP3", "AAC", "FLAC")
            res.bitrate = f"{icy_br}k" if icy_br else f"~{est_kbps}k"
            res.note = f"{res.codec} {res.bitrate} ({res.ttfb_ms}ms)"
            return res
    except urllib.error.HTTPError as e:
        res.ttfb_ms = int((time.monotonic() - t0) * 1000)
        res.note = f"HTTP {e.code}"
    except Exception as e:
        res.ttfb_ms = int((time.monotonic() - t0) * 1000)
        res.note = f"{type(e).__name__}: {str(e)[:40]}"
    return res


def update_uptime_report(results: list[ProbeResult], report_path: str) -> dict:
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    history: dict = {"runs": 0, "last_checked": now_iso, "stations": {}}
    if os.path.exists(report_path):
        try:
            with open(report_path, "r", encoding="utf-8") as f:
                history = json.load(f)
        except Exception:
            pass

    history["runs"] = int(history.get("runs", 0)) + 1
    history["last_checked"] = now_iso
    stations = history.setdefault("stations", {})

    for r in results:
        rec = stations.get(
            r.url,
            {
                "name": r.name,
                "group": r.group,
                "checks": 0,
                "ok_checks": 0,
                "uptime_pct": 0.0,
                "esp32_ok": r.esp32_ok,
                "codec": r.codec,
                "last_ttfb_ms": r.ttfb_ms,
                "last_status": r.note,
                "last_checked": now_iso,
            },
        )
        rec["name"] = r.name
        rec["group"] = r.group
        rec["checks"] = int(rec.get("checks", 0)) + 1
        rec["ok_checks"] = int(rec.get("ok_checks", 0)) + (1 if r.ok else 0)
        rec["uptime_pct"] = round(100.0 * rec["ok_checks"] / rec["checks"], 1)
        rec["esp32_ok"] = r.esp32_ok
        rec["codec"] = r.codec or rec.get("codec", "")
        rec["last_ttfb_ms"] = r.ttfb_ms
        rec["last_status"] = r.note
        rec["last_checked"] = now_iso
        stations[r.url] = rec

    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(history, f, indent=2, ensure_ascii=False)
    return history


def export_playlists(results: list[ProbeResult], out_dir: str) -> tuple[str, str, int, int]:
    os.makedirs(out_dir, exist_ok=True)
    csv_path = os.path.join(out_dir, "playlist.csv")
    m3u_path = os.path.join(out_dir, "kerala_global.m3u")

    live_all = [r for r in results if r.ok]
    live_esp = [r for r in live_all if r.esp32_ok]

    # yoRadio / ehRadio format: <Name>\t<URL>\t<Ovol> (no header row)
    with open(csv_path, "w", encoding="utf-8", newline="\n") as f:
        for r in live_esp:
            label = clean_oled_name(f"{r.group} - {r.name}" if r.group in ("Global", "Heidelberg") else r.name, max_len=38)
            f.write(f"{label}\t{r.url}\t0\n")

    # Standard M3U for VLC / mpv auditioning today
    with open(m3u_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("#EXTM3U\n")
        for r in live_all:
            f.write(f'#EXTINF:-1 group-title="{r.group}",{r.name}\n')
            f.write(f"{r.url}\n")

    return csv_path, m3u_path, len(live_esp), len(live_all)


def main() -> None:
    print(f"Deep-probing {len(CURATED_STATIONS)} Kerala & global stations (1.5s audio continuity + HLS segment check)...\n")
    with concurrent.futures.ThreadPoolExecutor(max_workers=14) as pool:
        results = list(pool.map(deep_probe, CURATED_STATIONS))

    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_dir = os.path.join(project_root, "playlists")
    report_path = os.path.join(out_dir, "uptime_report.json")
    history = update_uptime_report(results, report_path)
    csv_path, m3u_path, esp_cnt, all_cnt = export_playlists(results, out_dir)

    live = [r for r in results if r.ok]
    dead = [r for r in results if not r.ok]

    print(f"LIVE AUDIO VERIFIED: {len(live)}/{len(results)} (ESP32-S3 ready: {esp_cnt})")
    for idx, r in enumerate(live, 1):
        rec = history["stations"][r.url]
        tag = "HLS   " if r.is_hls else ("DIRECT" if r.esp32_ok else "VLC   ")
        print(f"  {idx:2d}. [{tag}] {r.group:<17s} | {r.name:<34s} | {r.note:<22s} | uptime={rec['uptime_pct']:5.1f}% ({rec['ok_checks']}/{rec['checks']})")

    if dead:
        print(f"\nOFFLINE / FAILED ({len(dead)}):")
        for r in dead:
            print(f"   - {r.group:<17s} | {r.name:<34s} | {r.note}")

    print(f"\nWrote:\n  - {csv_path} ({esp_cnt} ESP32-S3 stations)\n  - {m3u_path} ({all_cnt} VLC/mpv stations)\n  - {report_path} (run #{history['runs']})")


if __name__ == "__main__":
    main()
