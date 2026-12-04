"""Editorial Salience Director & Household Taste Loader for Habernthal HomeOS.

Reads:
  - homeos/interests.yaml (hot-reloaded by mtime — standing tastes & multi-horizon anchors)
  - tv/watchlist.md (auto-extracts dated upcoming releases like Cliff Booth Dec 23)
  - Live candidates (Heidelberg local events, SQLite shared items, horizon radar, Wohnung 4 balcony sky)

Outputs an editorial choreography object:
  - phase / phase_label (Morning Threshold, Daytime Calm, Balcony Twilight, Evening Hearth)
  - ambient_cue (one quiet spatial whisper grounded in Wohnung 4)
  - hero (the single highest-salience Living Spotlight moment right now)
  - deck (salience-ranked, diversity-interleaved carousel list)
"""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

BERLIN = ZoneInfo("Europe/Berlin")
BASE_DIR = Path(__file__).resolve().parent.parent
INTERESTS_PATH = BASE_DIR / "interests.yaml"
WATCHLIST_PATH = BASE_DIR.parent / "tv" / "watchlist.md"

_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}

_DATE_IN_LINE_RE = re.compile(
    r"\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:t|tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+(\d{1,2})(?:,\s*(\d{4}))?\b",
    re.I,
)


class TasteStore:
    """Hot-reloading loader for homeos/interests.yaml + tv/watchlist.md."""

    def __init__(self) -> None:
        self._interests_mtime: float = 0.0
        self._watchlist_mtime: float = 0.0
        self._data: dict[str, Any] = {}
        self._watchlist_horizon: list[dict[str, Any]] = []

    def _reload_if_changed(self) -> None:
        if INTERESTS_PATH.exists():
            mt = INTERESTS_PATH.stat().st_mtime
            if mt != self._interests_mtime:
                try:
                    loaded = yaml.safe_load(INTERESTS_PATH.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict):
                        self._data = loaded
                        self._interests_mtime = mt
                except Exception:
                    pass

        if WATCHLIST_PATH.exists():
            mt = WATCHLIST_PATH.stat().st_mtime
            if mt != self._watchlist_mtime:
                self._watchlist_horizon = self._parse_watchlist(WATCHLIST_PATH)
                self._watchlist_mtime = mt

    def _parse_watchlist(self, path: Path) -> list[dict[str, Any]]:
        """Extract unchecked dated items from tv/watchlist.md so watchlist stays single source of truth."""
        out: list[dict[str, Any]] = []
        today = dt.datetime.now(BERLIN).date()
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                stripped = line.strip()
                if not stripped.startswith("- [ ]"):
                    continue
                m_date = _DATE_IN_LINE_RE.search(stripped)
                if not m_date:
                    continue
                mon = _MONTHS.get(m_date.group(1).lower(), 0)
                day = int(m_date.group(2))
                year = int(m_date.group(3)) if m_date.group(3) else today.year
                try:
                    target = dt.date(year, mon, day)
                except ValueError:
                    continue
                if target < today:
                    continue
                m_title = re.search(r"\*\*([^*]+)\*\*", stripped)
                title = m_title.group(1).strip() if m_title else stripped[5:].split("—")[0].strip()
                parts = stripped.split("—", 1)
                detail = re.sub(r"\*\*", "", parts[1]).strip() if len(parts) > 1 else "From your TV Watchlist"
                art = ""
                low_t = title.lower()
                if "cliff booth" in low_t:
                    art = "/static/art/cliff_booth.jpg"
                elif "dune" in low_t:
                    art = "/static/art/dune_three.jpg"
                elif "harry potter" in low_t:
                    art = "/static/art/hp_hbo.jpg"
                out.append(
                    {
                        "id": f"watchlist-{re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')}",
                        "title": title,
                        "blurb": detail[:150],
                        "location": "From tv/watchlist.md · 55\" TCL",
                        "target_date": target.isoformat(),
                        "category_label": "WATCHLIST RADAR",
                        "badge_override": "",
                        "image_url": art,
                        "tags": ["watchlist", "cinema", "tv"],
                        "boost": 13,
                    }
                )
        except Exception:
            pass
        return out

    def interest_rules(self) -> list[dict[str, Any]]:
        self._reload_if_changed()
        raw = self._data.get("interests")
        return raw if isinstance(raw, list) else []

    def yaml_horizon(self) -> list[dict[str, Any]]:
        self._reload_if_changed()
        out: list[dict[str, Any]] = []
        for entry in (self._data.get("horizon") or []):
            if isinstance(entry, dict) and entry.get("title") and entry.get("target_date"):
                out.append(entry)
        seen = {str(x.get("title", "")).lower() for x in out}
        for w in self._watchlist_horizon:
            if w["title"].lower() not in seen:
                out.append(w)
                seen.add(w["title"].lower())
        return out


taste_store = TasteStore()


def resolve_circadian_phase(now: dt.datetime, sky: dict[str, Any]) -> tuple[str, str]:
    hour = now.hour + now.minute / 60.0
    sky_phase = (sky or {}).get("phase", "")
    if 6.0 <= hour < 9.75:
        return ("morning_threshold", "Morning Threshold")
    if sky_phase in ("golden", "twilight") or 16.0 <= hour < 19.25:
        return ("balcony_twilight", "Balcony Twilight")
    if 9.75 <= hour < 16.0:
        return ("daytime_calm", "Daytime Calm")
    return ("evening_hearth", "Evening Hearth")


def _interest_score(text: str, rules: list[dict[str, Any]]) -> tuple[float, str]:
    low = text.lower()
    best_bonus = 0.0
    best_topic = ""
    for rule in rules:
        weight = float(rule.get("weight", 1.0) or 1.0)
        kws = rule.get("keywords") or []
        hits = sum(1 for kw in kws if str(kw).lower() in low)
        if hits:
            bonus = min(22.0, hits * 7.5 * weight)
            if bonus > best_bonus:
                best_bonus = bonus
                best_topic = str(rule.get("topic") or "")
    return best_bonus, best_topic


def _ambient_cue(
    phase: str,
    trams: dict[str, Any],
    weather: dict[str, Any],
    sky: dict[str, Any],
    bus: dict[str, Any],
) -> str:
    south = (trams or {}).get("southbound") or []
    next_min = south[0].get("minutes") if south else None
    iss = (sky or {}).get("next_iss")
    planets = (sky or {}).get("planets") or []
    west_planets = [p for p in planets if p.get("west_balcony")]

    if phase == "morning_threshold" and next_min is not None and next_min <= 14:
        gear = (weather or {}).get("gear_headline") or "Check coat rack"
        return f"Line 5 to Heidelberg in {next_min} min · {gear}"
    if iss and iss.get("day_label") in ("Tonight", "This morning") and iss.get("west_balcony"):
        return f"West glass balcony · Bright ISS pass {iss['day_label'].lower()} at {iss['time']} ({iss['max_el']}°)"
    if phase in ("balcony_twilight", "evening_hearth") and west_planets and (weather or {}).get("rain_prob", 0) < 60:
        p = west_planets[0]
        return f"West glass balcony · {p['name']} ({p['spot_hint']})"
    if (sky or {}).get("balcony_note"):
        return str(sky["balcony_note"])
    if bus.get("watch_ble") and bus.get("tv_app"):
        return f"Habernthal spine live · Watch synced · TV on {bus['tv_app']}"
    return "Wohnung 4 · Dossenheim Nord · Calm & local"


def direct_editorial(
    *,
    now: dt.datetime,
    local_cards: list[dict[str, Any]],
    radar_rows: list[dict[str, Any]],
    shared_items: list[dict[str, Any]],
    trams: dict[str, Any],
    weather: dict[str, Any],
    sky: dict[str, Any],
    bus: dict[str, Any],
) -> dict[str, Any]:
    """Score & rank all live signals into One Living Hero + a balanced editorial deck."""
    phase, phase_label = resolve_circadian_phase(now, sky)
    today = now.date()
    rules = taste_store.interest_rules()
    is_rainy = bool((weather or {}).get("rain_prob", 0) >= 50 or (weather or {}).get("glyph") in ("rain", "storm"))
    is_weekend_window = now.weekday() in (4, 5, 6)  # Fri–Sun

    candidates: list[dict[str, Any]] = []
    seen_titles: set[str] = set()

    def _add(card: dict[str, Any], base_score: float, reason: str) -> None:
        tkey = re.sub(r"\s+", " ", (card.get("title") or "").strip().lower())
        if not tkey or tkey in seen_titles:
            return
        seen_titles.add(tkey)
        blob = f"{card.get('title', '')} {card.get('blurb', '')} {card.get('footer', '')} {' '.join(card.get('tags', []))}"
        affinity, matched_topic = _interest_score(blob, rules)
        score = round(base_score + affinity, 1)
        out = dict(card)
        out["salience"] = score
        out["reason"] = reason or (f"Matches {matched_topic}" if matched_topic else phase_label)
        candidates.append(out)

    # 1. Freshly shared human drops (highest freshness — someone in the family just threw it at the house!)
    for item in shared_items:
        if item.get("kind") in ("kita", "shopping"):
            continue  # those belong primarily on the Shared Board
        age_hours = 72.0
        try:
            created = dt.datetime.fromisoformat(item["created_at"])
            age_hours = max(0.0, (now - created).total_seconds() / 3600.0)
        except Exception:
            pass
        fresh_boost = 34.0 if age_hours <= 36 else 18.0
        badge = item.get("due_label") or ("JUST SHARED" if age_hours <= 12 else "SAVED BY FAMILY")
        _add(
            {
                "id": f"item-{item['id']}",
                "kind": "shared",
                "eyebrow": f"SHARED · {item.get('author', 'FAMILY').upper()}",
                "badge": badge.upper(),
                "tone": "live" if age_hours <= 24 else "radar",
                "title": item["title"],
                "blurb": item.get("blurb") or "",
                "footer": item.get("location") or item.get("url") or "Shared from phone",
                "image_url": item.get("image_url") or "",
                "tags": item.get("tags") or [],
            },
            base_score=55.0 + fresh_boost,
            reason="Fresh family share",
        )

    # 2. Live Heidelberg / Rhein-Neckar events
    for idx, ev in enumerate(local_cards):
        base = 62.0 - idx * 3.0
        if ev.get("tone") == "live":
            base += 16.0
        elif ev.get("tone") == "soon":
            base += 9.0
        if is_weekend_window:
            base += 8.0
        if is_rainy and any(k in f"{ev.get('title','')} {ev.get('blurb','')} {ev.get('footer','')}".lower() for k in ("theater", "museum", "explo", "halle", "saal", "kino", "indoor", "puppen")):
            base += 7.0
        if ev.get("image_url"):
            base += 5.0
        _add(ev, base_score=base, reason="Live in Heidelberg" if ev.get("tone") == "live" else "Rhein-Neckar pick")

    # 3. Multi-horizon personal & watchlist radar (YAML + tv/watchlist.md + SQLite overrides)
    yaml_by_title = {str(y.get("title", "")).lower(): dict(y) for y in taste_store.yaml_horizon()}
    merged_horizon: list[dict[str, Any]] = []
    for row in radar_rows:
        item = dict(row)
        y_match = yaml_by_title.get(str(item.get("title", "")).lower())
        if y_match:
            if not item.get("image_url") and y_match.get("image_url"):
                item["image_url"] = y_match["image_url"]
            if not item.get("tags") and y_match.get("tags"):
                item["tags"] = y_match["tags"]
            if not item.get("boost") and y_match.get("boost"):
                item["boost"] = y_match["boost"]
        merged_horizon.append(item)
    existing_h = {str(r.get("title", "")).lower() for r in merged_horizon}
    for y in taste_store.yaml_horizon():
        if str(y.get("title", "")).lower() not in existing_h:
            merged_horizon.append(dict(y))
            existing_h.add(str(y.get("title", "")).lower())

    for r in merged_horizon:
        try:
            target = dt.date.fromisoformat(str(r["target_date"]))
        except Exception:
            continue
        sleeps = (target - today).days
        if sleeps < 0:
            continue
        if r.get("badge_override"):
            badge = str(r["badge_override"]).upper()
        elif sleeps == 0:
            badge = "TODAY!"
        elif sleeps == 1:
            badge = "TOMORROW"
        elif sleeps <= 2:
            badge = f"FINAL {sleeps + 1} DAYS"
        else:
            badge = f"IN {sleeps} SLEEPS · {target.strftime('%d %b').upper()}"

        # Horizon delta curve: spike on final weekend (<=3d), booking window (7-16d), and evening hearth
        base = 52.0 + float(r.get("boost", 10) or 10)
        if sleeps <= 3:
            base += 22.0
            reason = "Final window — don't miss it"
        elif sleeps <= 16:
            base += 12.0
            reason = "Coming up — booking window"
        else:
            reason = "On your horizon"
        if phase == "evening_hearth":
            base += 6.0

        _add(
            {
                "id": str(r.get("id") or f"horizon-{target.isoformat()}"),
                "kind": "radar",
                "eyebrow": str(r.get("category_label") or "ON THE HORIZON").upper(),
                "badge": badge,
                "tone": "live" if sleeps <= 2 else "radar",
                "title": r["title"],
                "blurb": r.get("blurb") or "",
                "footer": r.get("location") or f"Coming {target.strftime('%a, %d %B')}",
                "image_url": r.get("image_url") or "",
                "tags": r.get("tags") or [],
                "sleeps": sleeps,
            },
            base_score=base,
            reason=reason,
        )

    # 4. Spatial Sky Spotlight (only when a genuinely special West-balcony event is imminent!)
    iss = (sky or {}).get("next_iss")
    if iss and iss.get("day_label") in ("Tonight", "Tomorrow") and iss.get("west_balcony"):
        sky_base = 82.0 if (phase == "balcony_twilight" and not is_rainy) else 66.0
        _add(
            {
                "id": f"sky-iss-{iss['time']}",
                "kind": "sky",
                "eyebrow": "WOHNUNG 4 · WEST BALCONY SKY",
                "badge": f"{iss['day_label'].upper()} · {iss['time']}",
                "tone": "live" if iss["day_label"] == "Tonight" else "soon",
                "title": f"Space Station Visible From Your Balcony ({iss['max_el']}°)",
                "blurb": f"Step onto the West glass balcony: ISS glides {iss['from_dir']} → {iss['to_dir']} for {iss['duration_min']} min.",
                "footer": f"Exact Dossenheim pass · {sky.get('balcony_note', '')}",
                "tags": ["space", "iss", "balcony"],
            },
            base_score=sky_base,
            reason="Wohnung 4 West-balcony flyover",
        )

    candidates.sort(key=lambda x: x["salience"], reverse=True)
    # Keep top 7 with natural variety (don't let one kind monopolize every slot)
    deck: list[dict[str, Any]] = []
    kind_counts: dict[str, int] = {}
    for c in candidates:
        k = c.get("kind", "local")
        limit = 3 if k in ("local", "radar") else 2
        if kind_counts.get(k, 0) >= limit:
            continue
        deck.append(c)
        kind_counts[k] = kind_counts.get(k, 0) + 1
        if len(deck) >= 7:
            break

    hero = deck[0] if deck else None
    return {
        "phase": phase,
        "phase_label": phase_label,
        "ambient_cue": _ambient_cue(phase, trams, weather, sky, bus),
        "hero": hero,
        "deck": deck,
    }
