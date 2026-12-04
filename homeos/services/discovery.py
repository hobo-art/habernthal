"""Live Heidelberg / Rhein-Neckar Family Discovery & Personal Horizon Radar Engine.

Combines:
1. Live upcoming family events from heidelberg-aktuell.de (The Events Calendar JSON API, zero key),
   deduplicated, transit-annotated from Dossenheim Nord (Line 5 / drive), and asynchronously translated
   + curated in crisp English by the local GTX 1650 Vision/Text LLM (qwen2.5vl:3b).
2. Personal & Household Horizon Radar items stored in SQLite (movies, series premieres, special
   regional pop-ups weeks ahead — e.g. Dune: Part Three, Munich HP Weihnachtsmarkt, HP HBO Series),
   dynamically badged with countdowns and automatically retired after their date passes.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import html
import json
import os
import re
import time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from services.ai import _call_ollama_json, _has_vision_llm

BERLIN = ZoneInfo("Europe/Berlin")
CACHE_PATH = Path(os.environ.get("HOMEOS_DISCOVERY_CACHE", "/srv/homeos/db/discovery_cache.json"))
HD_KINDER_API = "https://heidelberg-aktuell.de/wp-json/tribe/events/v1/events?categories=kinder&per_page=24"
BROWSER_UA = "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"

_VENUE_TRANSIT: list[tuple[str, str]] = [
    ("plappermaul", "Line 5 → Handschuhsheim · 10 min"),
    ("zwinger", "Line 5 → Altstadt · 22 min"),
    ("theater heidelberg", "Line 5 → Altstadt · 22 min"),
    ("alter saal", "Line 5 → Altstadt · 22 min"),
    ("marguerre", "Line 5 → Altstadt · 22 min"),
    ("kulturfenster", "Line 5 → Bergheim · 18 min"),
    ("halle02", "Line 5 → Bahnstadt · 20 min"),
    ("karlstorbahnhof", "Line 5 → Südstadt · 24 min"),
    ("explo", "Line 5 → Bahnstadt · 22 min"),
    ("kurpfälzisch", "Line 5 → Bismarckplatz · 18 min"),
    ("stadtbücherei", "Line 5 → Bergheim · 18 min"),
    ("zoo", "Line 5 + bus · 22 min"),
    ("königstuhl", "Line 5 + Bergbahn · 30 min"),
    ("astronomie", "25 min drive · Königstuhl"),
    ("schwetzingen", "25 min drive · Schwetzingen"),
    ("theater am puls", "25 min drive · Schwetzingen"),
    ("technoseum", "Line 5 direct · 35 min"),
    ("mannheim", "Line 5 direct · 35 min"),
    ("weinheim", "Line 5 north · 16 min"),
    ("neckargemünd", "20 min drive · Neckargemünd"),
]


def _clean_html(raw: str) -> str:
    txt = html.unescape(raw or "")
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt


def _transit_for_venue(venue: str, city: str) -> str:
    low = f"{venue} {city}".lower()
    for key, label in _VENUE_TRANSIT:
        if key in low:
            return label
    if "heidelberg" in low:
        return "Line 5 → Heidelberg · ~20 min"
    if city:
        return f"Rhein-Neckar · {city}"
    return "Heidelberg region"


def _event_when_badge(start_dt: dt.datetime, today: dt.date) -> tuple[str, str]:
    d = start_dt.date()
    diff = (d - today).days
    hhmm = start_dt.strftime("%H:%M")
    if diff == 0:
        if start_dt.hour >= 16:
            return (f"TONIGHT · {hhmm}", "live")
        return (f"TODAY · {hhmm}", "live")
    if diff == 1:
        return (f"TOMORROW · {hhmm}", "soon")
    if diff == 2 and d.weekday() == 6:
        return (f"SUN · {hhmm}", "soon")
    return (f"{start_dt.strftime('%a %d.%m')} · {hhmm}", "upcoming")


class DiscoveryEngine:
    def __init__(self) -> None:
        self._live_events: list[dict[str, Any]] = []
        self._curated_map: dict[str, dict[str, str]] = {}
        self._last_fetch: float = 0.0
        self._curating: bool = False
        self._load_disk_cache()

    def _load_disk_cache(self) -> None:
        try:
            if CACHE_PATH.exists():
                data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
                self._live_events = data.get("events", [])
                self._curated_map = data.get("curated", {})
        except Exception:
            pass

    def _save_disk_cache(self) -> None:
        try:
            CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
            CACHE_PATH.write_text(
                json.dumps(
                    {
                        "updated_at": dt.datetime.now(BERLIN).isoformat(timespec="seconds"),
                        "events": self._live_events,
                        "curated": self._curated_map,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
        except Exception:
            pass

    async def refresh_if_needed(self, force: bool = False) -> list[dict[str, Any]]:
        now_m = time.monotonic()
        if not force and self._live_events and (now_m - self._last_fetch) < 10800:  # 3 hours
            return self._live_events

        try:
            async with httpx.AsyncClient(timeout=12.0, headers={"User-Agent": BROWSER_UA}) as client:
                resp = await client.get(HD_KINDER_API)
                resp.raise_for_status()
                raw = resp.json()

            now_local = dt.datetime.now(BERLIN)
            today = now_local.date()
            horizon_end = today + dt.timedelta(days=8)

            grouped: dict[str, dict[str, Any]] = {}
            for ev in raw.get("events", []):
                start_s = ev.get("start_date", "")
                try:
                    start_dt = dt.datetime.strptime(start_s, "%Y-%m-%d %H:%M:%S").replace(tzinfo=BERLIN)
                except ValueError:
                    continue
                if start_dt < now_local - dt.timedelta(minutes=30):
                    continue
                if start_dt.date() > horizon_end:
                    continue

                title = _clean_html(ev.get("title", ""))
                if not title:
                    continue
                venue_obj = ev.get("venue") or {}
                venue = _clean_html(venue_obj.get("venue", ""))
                city = _clean_html(venue_obj.get("city", ""))
                desc = _clean_html(ev.get("description", ""))
                key = f"{title.lower()}|{venue.lower()}"

                if key not in grouped:
                    badge, tone = _event_when_badge(start_dt, today)
                    img_obj = ev.get("image") or {}
                    img_url = img_obj.get("url", "") if isinstance(img_obj, dict) else ""
                    grouped[key] = {
                        "key": key,
                        "id": f"hd-{ev.get('id')}",
                        "kind": "local_event",
                        "raw_title": title,
                        "title": title,
                        "venue": venue or city or "Heidelberg",
                        "city": city or "Heidelberg",
                        "transit": _transit_for_venue(venue, city),
                        "start_iso": start_dt.isoformat(timespec="minutes"),
                        "badge": badge,
                        "tone": tone,
                        "raw_desc": desc[:260],
                        "blurb": desc[:155].rsplit(" ", 1)[0] + ("…" if len(desc) > 155 else ""),
                        "extra_times": [],
                        "url": ev.get("url", ""),
                        "image_url": img_url,
                    }
                else:
                    # Record additional showtime cleanly
                    t_lbl = start_dt.strftime("%a %H:%M")
                    if t_lbl not in grouped[key]["extra_times"] and len(grouped[key]["extra_times"]) < 2:
                        grouped[key]["extra_times"].append(t_lbl)

            events = sorted(grouped.values(), key=lambda x: x["start_iso"])[:8]
            if events:
                self._live_events = events
                self._last_fetch = now_m
                self._save_disk_cache()
                # Trigger non-blocking GTX 1650 English curation if any events aren't curated yet
                uncached = [e for e in events if e["key"] not in self._curated_map]
                if uncached and not self._curating:
                    asyncio.create_task(self._curate_with_local_llm(uncached))
        except Exception:
            pass

        return self._live_events

    async def _curate_with_local_llm(self, events: list[dict[str, Any]]) -> None:
        """Translate & warm-curate German Heidelberg events into crisp English on the GTX 1650."""
        self._curating = True
        try:
            model = await asyncio.to_thread(_has_vision_llm)
            if not model:
                return
            brief = [
                {
                    "key": e["key"],
                    "title": e["raw_title"],
                    "venue": e["venue"],
                    "when": e["badge"],
                    "desc": e["raw_desc"][:200],
                }
                for e in events[:6]
            ]
            prompt = (
                "You curate a warm, editorial English home display for parents with a 6-year-old in Dossenheim (near Heidelberg, Germany).\n"
                "For each German local event below, return a crisp English title (keeping iconic German names like 'Heavysaurus' or 'Adventskalender' where charming) "
                "and a lively 1-sentence English blurb (max 115 characters) explaining why a 6-year-old & parents will love it.\n"
                'Return ONLY valid JSON: {"events": [{"key": "...", "title": "...", "blurb": "..."}]}\n\n'
                f"Input events:\n{json.dumps(brief, ensure_ascii=False)}"
            )
            res = await asyncio.to_thread(
                _call_ollama_json,
                model,
                prompt,
                None,
                45.0,
                priority=1,
                label="discovery-curation",
            )
            if isinstance(res, dict) and isinstance(res.get("events"), list):
                changed = False
                for item in res["events"]:
                    if not isinstance(item, dict):
                        continue
                    k = str(item.get("key") or "")
                    t = str(item.get("title") or "").strip()
                    b = str(item.get("blurb") or "").strip()
                    if k and t and b:
                        self._curated_map[k] = {"title": t[:72], "blurb": b[:145]}
                        changed = True
                if changed:
                    self._save_disk_cache()
        except Exception:
            pass
        finally:
            self._curating = False

    def get_local_cards(self) -> list[dict[str, Any]]:
        """Return live upcoming Heidelberg / Rhein-Neckar event cards (LLM-curated in English when warm)."""
        now_local = dt.datetime.now(BERLIN)
        today = now_local.date()

        local_cards: list[dict[str, Any]] = []
        for ev in self._live_events:
            try:
                start_dt = dt.datetime.fromisoformat(ev["start_iso"])
            except Exception:
                continue
            if start_dt < now_local - dt.timedelta(minutes=30):
                continue
            badge, tone = _event_when_badge(start_dt, today)
            cur = self._curated_map.get(ev["key"])
            title = cur["title"] if cur else ev["raw_title"]
            blurb = cur["blurb"] if cur else ev["blurb"]
            extra = f" · Also {', '.join(ev['extra_times'])}" if ev.get("extra_times") else ""
            local_cards.append(
                {
                    "id": ev["id"],
                    "kind": "local",
                    "eyebrow": "HEIDELBERG LIVE",
                    "badge": badge,
                    "tone": tone,
                    "title": title,
                    "blurb": blurb,
                    "footer": f"{ev['venue']} · {ev['transit']}{extra}",
                    "image_url": ev.get("image_url", ""),
                }
            )
        return local_cards

    def build_deck(self, radar_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Merge live Rhein-Neckar events + personal Horizon Radar into one living carousel deck."""
        now_local = dt.datetime.now(BERLIN)
        today = now_local.date()
        local_cards = self.get_local_cards()

        radar_cards: list[dict[str, Any]] = []
        for r in radar_rows:
            try:
                target = dt.date.fromisoformat(r["target_date"])
            except Exception:
                continue
            sleeps = (target - today).days
            if sleeps < 0:
                continue
            if r.get("badge_override"):
                badge = r["badge_override"]
            elif sleeps == 0:
                badge = "TODAY!"
            elif sleeps == 1:
                badge = "TOMORROW"
            elif sleeps <= 2:
                badge = f"FINAL {sleeps + 1} DAYS"
            else:
                badge = f"IN {sleeps} SLEEPS · {target.strftime('%d %b').upper()}"

            radar_cards.append(
                {
                    "id": f"radar-{r['id']}",
                    "kind": "radar",
                    "eyebrow": r.get("category_label") or "ON THE HORIZON",
                    "badge": badge,
                    "tone": "radar",
                    "title": r["title"],
                    "blurb": r["blurb"],
                    "footer": r["location"] or f"Coming {target.strftime('%a, %d %B')}",
                    "sleeps": sleeps,
                }
            )

        # Interleave live local weekend picks with personal horizon radar so every glance feels fresh
        deck: list[dict[str, Any]] = []
        li, ri = 0, 0
        # Lead with an urgent/tonight local pick or final-weekend radar item
        while len(deck) < 7 and (li < len(local_cards) or ri < len(radar_cards)):
            if li < len(local_cards):
                deck.append(local_cards[li])
                li += 1
            if li < len(local_cards) and len(deck) < 7:
                deck.append(local_cards[li])
                li += 1
            if ri < len(radar_cards) and len(deck) < 7:
                deck.append(radar_cards[ri])
                ri += 1

        return deck
