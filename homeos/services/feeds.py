"""Live world feeds for Habernthal HomeOS.

- Real-time RNV Line 5 trams from Dossenheim, Nord (VRN EFA RapidJSON, zero key)
- Real-time Dossenheim weather & Kita outdoor gear guidance (Open-Meteo, zero key)
- Weather-aware Heidelberg / Dossenheim / Odenwald Weekend Explorer
- Real lunar phase + gentle Malayalam / German / English word & 6yo doorway quest
"""
from __future__ import annotations

import datetime as dt
import math
import time
from typing import Any
from zoneinfo import ZoneInfo

import httpx

BERLIN = ZoneInfo("Europe/Berlin")
VRN_URL = (
    "https://trias.vrn.de/vrn/XML_DM_REQUEST"
    "?commonMacro=dm&outputFormat=RapidJSON&name_dm=de:08226:5742"
    "&type_dm=any&useRealtime=1&locationServerActive=1&mode=direct"
)
WEATHER_URL = (
    "https://api.open-meteo.com/v1/forecast"
    "?latitude=49.4508&longitude=8.6717"
    "&current=temperature_2m,apparent_temperature,precipitation,weather_code,wind_speed_10m,is_day"
    "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset"
    "&timezone=Europe%2FBerlin&forecast_days=3"
)
KERALA_WEATHER_URL = (
    "https://api.open-meteo.com/v1/forecast"
    "?latitude=8.5241,11.8745&longitude=76.9366,75.3704"
    "&current=temperature_2m,relative_humidity_2m,weather_code,is_day"
    "&timezone=Asia%2FKolkata"
)

EXPLORER_IDEAS: list[dict[str, Any]] = [
    {
        "id": "schauenburg",
        "title": "Schauenburg Ruin & Quarry Overlook",
        "area": "Dossenheim Hills",
        "transit": "15 min walk uphill",
        "weather": "dry",
        "blurb": "Climb Dossenheim's own hilltop castle ruins, hunt for smooth stones, and spot the Rhine plain.",
        "kid_hook": "Can you find the highest stone wall for a lookout photo?",
    },
    {
        "id": "explo",
        "title": "EXPLO Heidelberg Science Lab",
        "area": "Heidelberg Bahnstadt",
        "transit": "Line 5 → Heidelberg, 25 min",
        "weather": "rainy",
        "blurb": "Hands-on mirrors, pulleys, optical illusions, and building experiments made for curious six-year-olds.",
        "kid_hook": "Try the giant shadow wall and build the tallest wooden bridge.",
    },
    {
        "id": "zoo",
        "title": "Heidelberg Zoo Morning Loop",
        "area": "Neuenheimer Feld",
        "transit": "Line 5 + bus, 22 min",
        "weather": "any",
        "blurb": "Elephants, red pandas, sea lions, and the big wooden adventure playground near the exit.",
        "kid_hook": "Count how many sleepy owls you can spot in the aviary.",
    },
    {
        "id": "exotenwald",
        "title": "Weinheim Exotenwald Giant Redwoods",
        "area": "Weinheim",
        "transit": "Line 5 → Weinheim, 16 min",
        "weather": "dry",
        "blurb": "Walk beneath 150-year-old California sequoias, then stop for warm pretzels in Weinheim's Schlosspark.",
        "kid_hook": "See if all three of you holding hands can hug one giant redwood.",
    },
    {
        "id": "altstadt-cocoa",
        "title": "Kurpfälzisches Museum & Hot Chocolate",
        "area": "Heidelberg Altstadt",
        "transit": "Line 5 → Bismarckplatz, 18 min",
        "weather": "rainy",
        "blurb": "Quiet old-town courtyards, ancient knights & Roman stones, followed by warm cocoa near Hauptstraße.",
        "kid_hook": "Find the oldest Roman carving in the courtyard gallery.",
    },
    {
        "id": "koenigstuhl",
        "title": "Bergbahn Funicular & Königstuhl Woods",
        "area": "Heidelberg",
        "transit": "Line 5 + Kornmarkt, 28 min",
        "weather": "dry",
        "blurb": "Ride the historic wooden funicular up the mountain for pine-forest trails and valley views.",
        "kid_hook": "Sit at the very front window of the climbing train.",
    },
    {
        "id": "luisenpark",
        "title": "Luisenpark Gondolettas & Greenhouse",
        "area": "Mannheim",
        "transit": "Line 5 direct, 35 min",
        "weather": "any",
        "blurb": "Warm tropical greenhouse full of butterflies & koi (great in cold weather) plus wide park paths.",
        "kid_hook": "Spot the brightest butterfly in the warm glasshouse.",
    },
    {
        "id": "ladenburg",
        "title": "Ladenburg Old Town & Neckar Walk",
        "area": "Ladenburg",
        "transit": "12 min drive or bike",
        "weather": "dry",
        "blurb": "Half-timbered lanes, the Carl Benz museum cars, and watching river barges glide past the Neckar.",
        "kid_hook": "Find the tiny carved stone animals hidden on old house corners.",
    },
    {
        "id": "tiefburg",
        "title": "Handschuhsheim Tiefburg & Market",
        "area": "Handschuhsheim",
        "transit": "Line 5 → 6 min south",
        "weather": "any",
        "blurb": "Just two stops away: a real moated castle courtyard, fresh bakery rolls, and Saturday market stalls.",
        "kid_hook": "Walk all the way around the moat and count the bridge arches.",
    },
    {
        "id": "sinsheim",
        "title": "Technik Museum Sinsheim — Concorde",
        "area": "Sinsheim",
        "transit": "35 min drive",
        "weather": "rainy",
        "blurb": "Walk straight inside a supersonic Concorde jet, classic steam locomotives, and giant indoor slides.",
        "kid_hook": "Slide down the big airplane chute from the wing!",
    },
    {
        "id": "waldspielplatz",
        "title": "Dossenheim Forest Trail & Pine-Cone Hunt",
        "area": "Dossenheim Odenwald Edge",
        "transit": "10 min walk",
        "weather": "dry",
        "blurb": "Zero-stress forest loop right above home — bring a thermos and collect moss, acorns, and pinecones.",
        "kid_hook": "Build a tiny fairy house out of twigs under an oak root.",
    },
    {
        "id": "schwetzingen",
        "title": "Schwetzingen Palace Gardens",
        "area": "Schwetzingen",
        "transit": "25 min drive",
        "weather": "dry",
        "blurb": "Crisp gravel paths, hidden stone temples, the jewel-box garden mosque, and swans on the pond.",
        "kid_hook": "Whisper across the echoing garden arches.",
    },
]

CURIOSITY_SPARKS: list[dict[str, str]] = [
    {
        "ml_script": "വണ്ടി",
        "malayalam": "Vandi",
        "german": "die Straßenbahn",
        "english": "Tram",
        "quest": "Wave to the Line 5 driver as it rolls into Dossenheim Nord.",
    },
    {
        "ml_script": "മഴ",
        "malayalam": "Mazha",
        "german": "der Regen",
        "english": "Rain",
        "quest": "Find the biggest shiny puddle — and jump cleanly over it.",
    },
    {
        "ml_script": "നക്ഷത്രം",
        "malayalam": "Nakshatram",
        "german": "der Stern",
        "english": "Star",
        "quest": "Look up after sunset and spot the very first bright star.",
    },
    {
        "ml_script": "കാട്",
        "malayalam": "Kadu",
        "german": "der Wald",
        "english": "Forest",
        "quest": "Spot three different leaf shapes on the walk outside.",
    },
    {
        "ml_script": "പക്ഷി",
        "malayalam": "Pakshi",
        "german": "der Vogel",
        "english": "Bird",
        "quest": "Listen quietly for 10 seconds at the door — how many birds?",
    },
    {
        "ml_script": "ചന്ദ്രൻ",
        "malayalam": "Chandran",
        "german": "der Mond",
        "english": "Moon",
        "quest": "Check the sky before bedtime — can you find tonight's moon?",
    },
    {
        "ml_script": "പുഴ",
        "malayalam": "Puzha",
        "german": "der Fluss",
        "english": "River",
        "quest": "Spot two yellow bicycles or cargo bikes today.",
    },
    {
        "ml_script": "മല",
        "malayalam": "Mala",
        "german": "der Berg",
        "english": "Hill",
        "quest": "Look east toward the Odenwald hills — are the treetops in mist?",
    },
    {
        "ml_script": "കാറ്റ്",
        "malayalam": "Kattu",
        "german": "der Wind",
        "english": "Wind",
        "quest": "Watch the balcony trees to tell which way the wind is blowing.",
    },
    {
        "ml_script": "സൂര്യൻ",
        "malayalam": "Sooryan",
        "german": "die Sonne",
        "english": "Sun",
        "quest": "Find your longest shadow on the sidewalk today.",
    },
    {
        "ml_script": "കടൽ",
        "malayalam": "Kadal",
        "german": "das Meer",
        "english": "Sea",
        "quest": "Imagine what floats past Monterey Bay while Dossenheim sleeps.",
    },
    {
        "ml_script": "സ്വപ്നം",
        "malayalam": "Swapnam",
        "german": "der Traum",
        "english": "Dream",
        "quest": "Invent a strange dream you'd like to visit tonight.",
    },
]


def wmo_info(code: int) -> tuple[str, str]:
    """Return (label, glyph_key) for a WMO weather code."""
    if code == 0:
        return ("Clear sky", "sun")
    if code in (1, 2):
        return ("Partly cloudy", "partly")
    if code == 3:
        return ("Overcast", "cloud")
    if code in (45, 48):
        return ("Misty & foggy", "fog")
    if code in (51, 53, 55, 56, 57):
        return ("Light drizzle", "rain")
    if code in (61, 63, 65, 66, 67, 80, 81, 82):
        return ("Rain", "rain")
    if code in (71, 73, 75, 77, 85, 86):
        return ("Snow", "snow")
    if code in (95, 96, 99):
        return ("Thunderstorm", "storm")
    return ("Changing skies", "cloud")


def kita_gear_guidance(temp: float, feels: float, rain_prob: int, code: int, wind: float) -> dict[str, Any]:
    """Translate raw Dossenheim weather into plain-English Kita doorway gear."""
    wet = rain_prob >= 40 or code in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99)
    snowy = code in (71, 73, 75, 77, 85, 86)

    gear: list[str] = []
    if feels <= 5:
        gear.extend(["Winter coat", "Beanie", "Warm gloves"])
        headline = "Crisp & chilly — bundle up warm"
    elif feels <= 11:
        gear.extend(["Warm jacket", "Light scarf"])
        headline = "Cool Bergstraße air — jacket weather"
    elif feels <= 17:
        gear.append("Light jacket")
        headline = "Mild & fresh — easy layering"
    elif feels <= 23:
        gear.append("T-shirt & light sweater")
        headline = "Lovely outdoor weather"
    else:
        gear.extend(["Sun hat", "Water bottle"])
        headline = "Warm & sunny — stay shaded"

    if snowy:
        gear.append("Snow boots")
        headline = "Snowy outside — waterproof & warm"
    elif wet:
        gear.extend(["Rain boots", "Matschhose"])
        headline = "Wet paths — boots & rain gear"
    elif wind >= 25:
        gear.append("Windbreaker")

    # Deduplicate preserving order
    seen: set[str] = set()
    clean_gear = [g for g in gear if not (g in seen or seen.add(g))]
    return {
        "headline": headline,
        "gear": clean_gear[:4],
        "is_wet": wet or snowy,
    }


def moon_phase_today(now: dt.datetime | None = None) -> dict[str, Any]:
    """Accurate simple synodic moon phase calculation."""
    now = now or dt.datetime.now(dt.timezone.utc)
    # Reference known new moon: 2000-01-06 18:14 UTC
    ref = dt.datetime(2000, 1, 6, 18, 14, tzinfo=dt.timezone.utc)
    days = (now.astimezone(dt.timezone.utc) - ref).total_seconds() / 86400.0
    cycle = 29.53058867
    phase = (days % cycle) / cycle  # 0..1

    if phase < 0.0625 or phase >= 0.9375:
        name = "New Moon"
    elif phase < 0.1875:
        name = "Waxing Crescent"
    elif phase < 0.3125:
        name = "First Quarter"
    elif phase < 0.4375:
        name = "Waxing Gibbous"
    elif phase < 0.5625:
        name = "Full Moon"
    elif phase < 0.6875:
        name = "Waning Gibbous"
    elif phase < 0.8125:
        name = "Last Quarter"
    else:
        name = "Waning Crescent"

    illumination = round((1 - math.cos(2 * math.pi * phase)) * 50)
    return {"phase": round(phase, 3), "name": name, "illumination": illumination}


def _parse_iso(ts: str | None) -> dt.datetime | None:
    if not ts:
        return None
    try:
        return dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


class FeedCache:
    """In-memory async cache for live VRN trams and Dossenheim weather."""

    def __init__(self) -> None:
        self._tram_data: dict[str, Any] = {
            "stop": "Dossenheim, Nord",
            "line": "5",
            "southbound": [],
            "northbound": [],
            "updated_at": None,
            "ok": False,
        }
        self._tram_ts = 0.0

        self._weather_data: dict[str, Any] = {
            "location": "Dossenheim",
            "temp": None,
            "feels_like": None,
            "label": "Checking sky…",
            "glyph": "cloud",
            "high": None,
            "low": None,
            "rain_prob": 0,
            "is_day": True,
            "sunrise": "08:00",
            "sunset": "16:30",
            "gear_headline": "Checking today's gear…",
            "gear": [],
            "is_wet": False,
            "updated_at": None,
            "ok": False,
        }
        self._weather_ts = 0.0
        self._kerala_data: dict[str, Any] = {
            "tvm": {"city": "TVM", "full_name": "Thiruvananthapuram", "lat": "8.52°N", "temp_int": None, "humidity": None, "label": "", "is_day": True, "ok": False},
            "kannur": {"city": "Kannur", "full_name": "Kannur", "lat": "11.87°N", "temp_int": None, "humidity": None, "label": "", "is_day": True, "ok": False},
            "ok": False,
        }
        self._kerala_ts = 0.0

    async def get_trams(self, force: bool = False) -> dict[str, Any]:
        now_m = time.monotonic()
        if not force and (now_m - self._tram_ts) < 25 and self._tram_data["ok"]:
            return self._tram_data
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                r = await client.get(VRN_URL)
                r.raise_for_status()
                raw = r.json()

            now_utc = dt.datetime.now(dt.timezone.utc)
            south: list[dict[str, Any]] = []
            north: list[dict[str, Any]] = []

            for ev in raw.get("stopEvents", []):
                tr = ev.get("transportation", {})
                num = str(tr.get("number") or tr.get("disassembledName") or "").strip()
                dest = str(tr.get("destination", {}).get("name") or "").strip()
                if not dest:
                    continue
                # Focus cleanly on RNV Line 5 (or keep all if another line appears)
                if "5" not in num:
                    continue

                planned = _parse_iso(ev.get("departureTimePlanned"))
                est = _parse_iso(ev.get("departureTimeEstimated")) or planned
                if not est:
                    continue

                sec_away = (est - now_utc).total_seconds()
                if sec_away < -30:
                    continue
                mins = max(0, int(round(sec_away / 60.0)))
                delay = 0
                if planned and est:
                    delay = int(round((est - planned).total_seconds() / 60.0))

                # Compute smooth track progress (0.08 far -> 0.96 arriving at stop)
                progress = round(max(0.06, min(0.96, 1.0 - (sec_away / 900.0))), 3)
                short_dest = dest.replace("Heidelberg Bismarckplatz - ", "HD · ").replace("Heidelberg", "Heidelberg")
                item = {
                    "line": "5",
                    "destination": short_dest,
                    "full_destination": dest,
                    "minutes": mins,
                    "seconds": max(0, int(sec_away)),
                    "delay_min": delay,
                    "clock": est.astimezone(BERLIN).strftime("%H:%M"),
                    "realtime": ev.get("departureTimeEstimated") is not None,
                    "progress": progress,
                }
                dlow = dest.lower()
                if any(k in dlow for k in ("weinheim", "schriesheim", "viernheim", "heddesheim")):
                    north.append(item)
                else:
                    south.append(item)

            south.sort(key=lambda x: x["seconds"])
            north.sort(key=lambda x: x["seconds"])
            self._tram_data = {
                "stop": "Dossenheim, Nord",
                "line": "5",
                "southbound": south[:4],
                "northbound": north[:3],
                "updated_at": dt.datetime.now(BERLIN).strftime("%H:%M:%S"),
                "ok": True,
            }
            self._tram_ts = now_m
        except Exception:
            pass
        return self._tram_data

    async def get_weather(self, force: bool = False) -> dict[str, Any]:
        now_m = time.monotonic()
        if not force and (now_m - self._weather_ts) < 600 and self._weather_data["ok"]:
            return self._weather_data
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                r = await client.get(WEATHER_URL)
                r.raise_for_status()
                raw = r.json()

            cur = raw.get("current", {})
            daily = raw.get("daily", {})
            temp = round(float(cur.get("temperature_2m", 0.0)), 1)
            feels = round(float(cur.get("apparent_temperature", temp)), 1)
            code = int(cur.get("weather_code", 3))
            wind = float(cur.get("wind_speed_10m", 0.0))
            is_day = bool(cur.get("is_day", 1))

            highs = daily.get("temperature_2m_max", [temp])
            lows = daily.get("temperature_2m_min", [temp])
            rains = daily.get("precipitation_probability_max", [0])
            sunrises = daily.get("sunrise", ["2026-01-01T08:00"])
            sunsets = daily.get("sunset", ["2026-01-01T16:30"])

            rain_prob = int(rains[0] or 0)
            label, glyph = wmo_info(code)
            guidance = kita_gear_guidance(temp, feels, rain_prob, code, wind)

            self._weather_data = {
                "location": "Dossenheim",
                "temp": temp,
                "temp_int": int(round(temp)),
                "feels_like": int(round(feels)),
                "label": label,
                "glyph": glyph,
                "high": int(round(float(highs[0]))),
                "low": int(round(float(lows[0]))),
                "rain_prob": rain_prob,
                "wind_kmh": int(round(wind)),
                "is_day": is_day,
                "sunrise": str(sunrises[0])[-5:],
                "sunset": str(sunsets[0])[-5:],
                "gear_headline": guidance["headline"],
                "gear": guidance["gear"],
                "is_wet": guidance["is_wet"],
                "updated_at": dt.datetime.now(BERLIN).strftime("%H:%M"),
                "ok": True,
            }
            self._weather_ts = now_m
        except Exception:
            pass
        return self._weather_data

    async def get_kerala_weather(self, force: bool = False) -> dict[str, Any]:
        now_m = time.monotonic()
        if not force and (now_m - self._kerala_ts) < 900 and self._kerala_data["ok"]:
            return self._kerala_data
        try:
            async with httpx.AsyncClient(timeout=7.0) as client:
                r = await client.get(KERALA_WEATHER_URL)
                r.raise_for_status()
                raw = r.json()
            items = raw if isinstance(raw, list) else [raw]

            def _parse_city(entry: dict[str, Any], city: str, full_name: str, lat: str) -> dict[str, Any]:
                cur = entry.get("current", {}) if isinstance(entry, dict) else {}
                temp = cur.get("temperature_2m")
                hum = cur.get("relative_humidity_2m")
                code = int(cur.get("weather_code", 1))
                label, _ = wmo_info(code)
                return {
                    "city": city,
                    "full_name": full_name,
                    "lat": lat,
                    "temp_int": int(round(float(temp))) if temp is not None else None,
                    "humidity": int(round(float(hum))) if hum is not None else None,
                    "label": label,
                    "is_day": bool(cur.get("is_day", 1)),
                    "ok": temp is not None,
                }

            tvm = _parse_city(items[0] if len(items) > 0 else {}, "TVM", "Thiruvananthapuram", "8.52°N")
            kannur = _parse_city(items[1] if len(items) > 1 else {}, "Kannur", "Kannur", "11.87°N")
            self._kerala_data = {
                "tvm": tvm,
                "kannur": kannur,
                "ok": bool(tvm["ok"] or kannur["ok"]),
            }
            self._kerala_ts = now_m
        except Exception:
            pass
        return self._kerala_data

    def pick_explorer(self, weather: dict[str, Any], offset: int = 0) -> dict[str, Any]:
        is_wet = bool(weather.get("is_wet"))
        preferred = [
            idea for idea in EXPLORER_IDEAS
            if idea["weather"] == "any" or (is_wet and idea["weather"] == "rainy") or (not is_wet and idea["weather"] == "dry")
        ]
        pool = preferred or EXPLORER_IDEAS
        doy = dt.datetime.now(BERLIN).timetuple().tm_yday
        idx = (doy + offset) % len(pool)
        chosen = dict(pool[idx])
        chosen["weather_fit"] = "Rainy-day pick" if is_wet else "Outdoor pick"
        return chosen

    def pick_spark(self, offset: int = 0) -> dict[str, Any]:
        now = dt.datetime.now(BERLIN)
        idx = (now.timetuple().tm_yday + offset) % len(CURIOSITY_SPARKS)
        spark = dict(CURIOSITY_SPARKS[idx])
        spark["moon"] = moon_phase_today(now)
        return spark
