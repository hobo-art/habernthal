#!/usr/bin/env python3
"""
Fetch and live-verify Kerala, Malayalam diaspora, global community,
and Heidelberg/German radio streams, then export:
  1. playlists/playlist.csv      (yoRadio / ehRadio tab-separated format)
  2. playlists/kerala_global.m3u (VLC / mpv format to audition today)

Uses only the Python 3 standard library.
"""

from __future__ import annotations

import concurrent.futures
import json
import os
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

USER_AGENT = "HeidelbergKeralaRetroRadio/1.0"
RADIO_BROWSER_BASE = "https://de1.api.radio-browser.info/json/stations/search"

# Curated global community & local German streams (direct MP3/AAC, ESP32-friendly)
CURATED_GLOBAL_STATIONS = [
    ("Global - Radio Paradise Main", "http://stream.radioparadise.com/aac-128", "Global"),
    ("Global - Radio Paradise Mellow", "http://stream.radioparadise.com/mellow-128", "Global"),
    ("Global - SomaFM Groove Salad", "http://ice1.somafm.com/groovesalad-128-mp3", "Global"),
    ("Global - SomaFM Lush", "http://ice1.somafm.com/lush-128-mp3", "Global"),
    ("Global - FIP France", "http://icecast.radiofrance.fr/fip-midfi.mp3", "Global"),
    ("Global - Radio Swiss Jazz", "http://stream.srg-ssr.ch/m/rsj/mp3_128", "Global"),
    ("Global - KEXP Seattle", "https://kexp-mp3-128.streamguys1.com/kexp128.mp3", "Global"),
    ("Heidelberg - SWR3", "https://liveradio.swr.de/sw282p3/swr3/play.mp3", "Germany"),
    ("Heidelberg - SWR1 BW", "https://liveradio.swr.de/sw282p3/swr1bw/play.mp3", "Germany"),
    ("Germany - Deutschlandfunk", "https://st01.sslstream.dlf.de/dlf/01/128/mp3/stream.mp3", "Germany"),
]

# Preferred Kerala/Malayalam keywords to avoid unrelated entries tagged "malayalam"
BLOCKLIST_SUBSTRINGS = (
    "planet black",
    "asianet",  # video/TV stream
    "kairaly tv",  # video/TV stream
)


@dataclass
class Station:
    name: str
    url: str
    group: str
    codec: str = ""
    bitrate: int = 0
    is_hls: bool = False
    ok: bool = False
    status_note: str = ""


def clean_oled_name(raw: str, max_len: int = 34) -> str:
    """Keep names clean ASCII so 0.96\" SSD1306 OLED & yoRadio CSV parse cleanly."""
    text = re.sub(r"\s*\([^)]*Added By[^)]*\)", "", raw, flags=re.IGNORECASE)
    text = re.sub(r"[\t\r\n]+", " ", text)
    text = text.encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"\s+", " ", text).strip(" -|")
    if len(text) > max_len:
        text = text[: max_len - 1].rstrip()
    return text or "Kerala Radio"


def fetch_radio_browser(params: dict[str, str]) -> list[dict]:
    query = urllib.parse.urlencode(params)
    url = f"{RADIO_BROWSER_BASE}?{query}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=12) as resp:
        return json.loads(resp.read().decode("utf-8"))


def probe_stream(station: Station, timeout: float = 6.0) -> Station:
    """Verify the stream responds with HTTP 200 and audio/HLS payload."""
    ctx = ssl.create_default_context()
    req = urllib.request.Request(
        station.url,
        headers={
            "User-Agent": USER_AGENT,
            "Icy-MetaData": "1",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            code = getattr(resp, "status", 200)
            ctype = (resp.headers.get("Content-Type") or "").lower()
            chunk = resp.read(256)
            if code < 400 and len(chunk) > 0:
                if "text/html" in ctype:
                    station.ok = False
                    station.status_note = f"HTML page ({ctype})"
                else:
                    station.ok = True
                    station.status_note = f"HTTP {code} ({ctype or 'stream'})"
            else:
                station.ok = False
                station.status_note = f"HTTP {code}, empty body"
    except urllib.error.HTTPError as e:
        station.ok = False
        station.status_note = f"HTTP {e.code}"
    except Exception as e:
        station.ok = False
        station.status_note = type(e).__name__
    return station


def gather_kerala_stations() -> list[Station]:
    raw_entries: list[dict] = []
    queries = [
        {"state": "kerala", "hidebroken": "true", "order": "clickcount", "reverse": "true", "limit": "25"},
        {"language": "malayalam", "hidebroken": "true", "order": "clickcount", "reverse": "true", "limit": "35"},
    ]
    for q in queries:
        try:
            raw_entries.extend(fetch_radio_browser(q))
        except Exception as exc:
            print(f"[warn] Radio Browser query {q} failed: {exc}")

    seen_urls: set[str] = set()
    seen_names: set[str] = set()
    stations: list[Station] = []

    for item in raw_entries:
        url = (item.get("url_resolved") or item.get("url") or "").strip()
        raw_name = (item.get("name") or "").strip()
        if not url or not raw_name:
            continue
        if any(b in raw_name.lower() for b in BLOCKLIST_SUBSTRINGS):
            continue

        norm_url = url.split("?")[0].rstrip("/")
        if norm_url in seen_urls:
            continue

        name = clean_oled_name(raw_name)
        name_key = re.sub(r"[^a-z0-9]", "", name.lower())
        if name_key in seen_names:
            continue

        is_hls = bool(item.get("hls")) or ".m3u8" in url.lower()
        codec = (item.get("codec") or "").upper()
        bitrate = int(item.get("bitrate") or 0)

        seen_urls.add(norm_url)
        seen_names.add(name_key)

        prefix = "Kerala HLS" if is_hls else "Kerala"
        stations.append(
            Station(
                name=f"{prefix} - {name}" if not name.lower().startswith("kerala") else name,
                url=url,
                group="Kerala (HLS)" if is_hls else "Kerala (Direct MP3/AAC)",
                codec=codec or ("HLS" if is_hls else "STREAM"),
                bitrate=bitrate,
                is_hls=is_hls,
            )
        )

    # Order direct MP3/AAC streams first (most reliable on ESP32-S3), then HLS
    stations.sort(key=lambda s: (s.is_hls, -s.bitrate, s.name.lower()))
    return stations


def export_playlists(working: list[Station], out_dir: str) -> tuple[str, str]:
    os.makedirs(out_dir, exist_ok=True)
    csv_path = os.path.join(out_dir, "playlist.csv")
    m3u_path = os.path.join(out_dir, "kerala_global.m3u")

    # yoRadio / ehRadio format: <Name>\t<URL>\t<Ovol> (no header row!)
    with open(csv_path, "w", encoding="utf-8", newline="\n") as f:
        for s in working:
            safe_name = clean_oled_name(s.name, max_len=40)
            f.write(f"{safe_name}\t{s.url}\t0\n")

    # Standard M3U format for VLC / mpv auditioning
    with open(m3u_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("#EXTM3U\n")
        for s in working:
            f.write(f'#EXTINF:-1 group-title="{s.group}",{s.name}\n')
            f.write(f"{s.url}\n")

    return csv_path, m3u_path


def main() -> None:
    print("Fetching Kerala & Malayalam stations from Radio Browser...")
    kerala_candidates = gather_kerala_stations()
    global_candidates = [
        Station(name=n, url=u, group=g, codec="MP3/AAC", is_hls=False)
        for n, u, g in CURATED_GLOBAL_STATIONS
    ]
    all_candidates = kerala_candidates + global_candidates
    print(f"Probing {len(all_candidates)} streams live...\n")

    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(probe_stream, all_candidates))

    working = [s for s in results if s.ok]
    failed = [s for s in results if not s.ok]

    print(f"LIVE ({len(working)}):")
    for idx, s in enumerate(working, 1):
        tag = "HLS" if s.is_hls else "DIRECT"
        print(f"  {idx:2d}. [{tag:6s}] {s.name:<38s} | {s.status_note}")

    if failed:
        print(f"\nSKIPPED / OFFLINE ({len(failed)}):")
        for s in failed:
            print(f"   - {s.name:<38s} | {s.status_note}")

    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_dir = os.path.join(project_root, "playlists")
    csv_path, m3u_path = export_playlists(working, out_dir)
    print(f"\nWrote:\n  - {csv_path}\n  - {m3u_path}")


if __name__ == "__main__":
    main()
