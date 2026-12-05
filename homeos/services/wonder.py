"""Deadpan Dispatches, Live Dossenheim / TVM / Kannur Weather & Kid Slapstick for Habernthal.

Zero inspirational wall-decal copy, zero therapist prompts, zero forced slang.
Every line on the 55" TV earns its rent: real telemetry, live weather across
Dossenheim / Thiruvananthapuram / Kannur, live cricket scores, or short kid slapstick.
"""
from __future__ import annotations

import datetime as dt
from typing import Any
from zoneinfo import ZoneInfo

BERLIN = ZoneInfo("Europe/Berlin")
IST = ZoneInfo("Asia/Kolkata")

VALID_FRAME_MODES: set[str] = {
    "window",
    "plate",
    "observatory",
    "workbench",
    "tape",      # legacy alias -> workbench
    "cricket",
    "drift",
}

# Short, zero-moral slapstick hypotheticals (6yo + deadpan dad Venn diagram).
SLAPSTICK_PROMPTS: list[dict[str, str]] = [
    {
        "id": "tram-vs-auto",
        "kind": "VERSUS",
        "prompt": "Race to Bismarckplatz: RNV Line 5 or one very angry Trivandrum autorickshaw?",
        "whisper": "The auto takes the footpath at Handschuhsheim.",
    },
    {
        "id": "rewe-elephant",
        "kind": "LOGISTICS",
        "prompt": "An elephant walks into Dossenheim REWE. Which aisle does it knock over first?",
        "whisper": "Definitely the Pfand machine.",
    },
    {
        "id": "fanta-mentos-propulsion",
        "kind": "PHYSICS",
        "prompt": "How many bottles of Fanta + Mentos to launch a Toniebox over the Odenwald?",
        "whisper": "Show your work. No helmets allowed.",
    },
    {
        "id": "luttappi-heidelberg",
        "kind": "LOCAL NEWS",
        "prompt": "Luttappi's flying spear runs out of fuel over the Neckar. Who rescues him?",
        "whisper": "Not Mayavi. Mayavi is busy eating a Brezel.",
    },
    {
        "id": "pigeon-ceo",
        "kind": "BOARDROOM",
        "prompt": "A pigeon is elected mayor of Dossenheim. What is its first illegal law?",
        "whisper": "Mandatory bread crumbs at every tram stop.",
    },
    {
        "id": "dinosaur-boots",
        "kind": "WINTER GEAR",
        "prompt": "Try putting a Matschhose on a T-Rex. Explain why its arms are a problem.",
        "whisper": "Zipper stuck. T-Rex furious.",
    },
    {
        "id": "octopus-goalkeeper",
        "kind": "SPORTS",
        "prompt": "An octopus plays goalkeeper at football. Legal, or red card?",
        "whisper": "Four pairs of gloves is already suspicious.",
    },
    {
        "id": "gecko-wifi",
        "kind": "HOUSEHOLD",
        "prompt": "A wall gecko moves onto the router next to habernthal.local. What is its job title?",
        "whisper": "Chief Bug Officer.",
    },
    {
        "id": "crab-ticket",
        "kind": "TRANSIT",
        "prompt": "A giant crab checks tickets on Line 5 with its claws. Do you show your card or run?",
        "whisper": "No arguing with pinchers.",
    },
    {
        "id": "gravity-off",
        "kind": "CHAOS",
        "prompt": "Gravity switches off inside Wohnung 4 for 30 seconds. What hits the ceiling first?",
        "whisper": "All the loose LEGO, immediately.",
    },
    {
        "id": "cricket-giraffe",
        "kind": "PAVANAI XI",
        "prompt": "A giraffe bowls bouncers from 5 metres high. Where does the wicketkeeper stand?",
        "whisper": "Probably in Mannheim.",
    },
    {
        "id": "cat-boss",
        "kind": "CHAIN OF COMMAND",
        "prompt": "If a rooster had to wake up Darth Vader at 06:30, who wins that argument?",
        "whisper": "Rooster has zero fear.",
    },
]


def resolve_time_band(now: dt.datetime, weather: dict[str, Any]) -> dict[str, str]:
    """Crisp, factual time-band stamp — no pretentious poetry."""
    hour = now.hour + now.minute / 60.0
    day = now.strftime("%a").upper()
    is_fri_eve = now.weekday() == 4 and hour >= 17.0
    is_weekend = now.weekday() in (5, 6)

    if is_fri_eve and hour < 22.0:
        return {"title": "FRI · OFF-CLOCK", "note": ""}
    if 5.0 <= hour < 11.5:
        return {"title": f"{day} · MORNING", "note": ""}
    if 11.5 <= hour < 17.0:
        return {"title": f"{day} · AFTERNOON", "note": ""}
    if 17.0 <= hour < 21.5:
        return {"title": f"{day} · EVENING", "note": ""}
    return {"title": f"{day} · LATE" if not is_weekend else f"{day} · LATE NIGHT", "note": ""}


def kerala_snapshot(
    now: dt.datetime,
    weather: dict[str, Any],
    kerala_weather: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Live IST clock + Thiruvananthapuram (TVM) & Kannur weather."""
    ist_now = now.astimezone(IST)
    ist_time = ist_now.strftime("%H:%M")
    kw = kerala_weather or {}

    def _norm(raw: dict[str, Any] | None, city: str, full_name: str, lat: str) -> dict[str, Any]:
        c = raw or {}
        t = c.get("temp_int")
        h = c.get("humidity")
        lbl = (c.get("label") or "").strip()
        return {
            "city": city,
            "full_name": full_name,
            "lat": lat,
            "temp_int": t,
            "humidity": h,
            "label": lbl,
            "temp_hint": f"{t}°" if t is not None else "—",
            "ok": bool(c.get("ok")),
        }

    tvm = _norm(kw.get("tvm"), "TVM", "Thiruvananthapuram", "8.52°N")
    kannur = _norm(kw.get("kannur"), "Kannur", "Kannur", "11.87°N")

    parts: list[str] = []
    if weather.get("temp_int") is not None:
        parts.append(f"Dossenheim {weather['temp_int']}°")
    if tvm["temp_int"] is not None:
        parts.append(f"TVM {tvm['temp_int']}° ({tvm['humidity']}% RH)" if tvm["humidity"] is not None else f"TVM {tvm['temp_int']}°")
    if kannur["temp_int"] is not None:
        parts.append(f"Kannur {kannur['temp_int']}° ({kannur['humidity']}% RH)" if kannur["humidity"] is not None else f"Kannur {kannur['temp_int']}°")
    parts.append(f"IST {ist_time}")

    return {
        "time": ist_time,
        "tvm": tvm,
        "kannur": kannur,
        "summary": " · ".join(parts),
    }


def build_wire_line(
    *,
    now: dt.datetime,
    weather: dict[str, Any],
    kerala: dict[str, Any],
    sky: dict[str, Any],
    bus: dict[str, Any],
    telemetry: dict[str, Any],
    cricket: dict[str, Any] | None = None,
    radio: dict[str, Any] | None = None,
    offset: int = 0,
) -> dict[str, str]:
    """One tight, factual wire line for the bottom hairline."""
    lines: list[tuple[str, str]] = []

    # 1. Live cricket flash if a match is actually live
    feat = (cricket or {}).get("featured")
    if (cricket or {}).get("has_live") and feat:
        ov = f" ({feat['overs']} ov)" if feat.get("overs") and feat["overs"] != "—" else ""
        summary = f" · {feat['summary']}" if feat.get("summary") else ""
        lines.append(("PAVANAI", f"{feat['batting_abbr']} {feat['batting_score']}{ov} v {feat['bowling_abbr']}{summary}"))

    # 2. Live Dossenheim / TVM / Kannur weather line
    if kerala.get("summary"):
        lines.append(("WEATHER", kerala["summary"]))

    # 3. Live radio deck if playing
    if (radio or {}).get("playing") and radio.get("station"):
        lines.append(("TAPE DECK", f"Playing {radio['station']} via Muse M-152 RC"))

    # 4. Real Brain hardware telemetry
    ram_u = telemetry.get("ram_used_mb")
    ram_t = telemetry.get("ram_total_mb")
    gpu_t = telemetry.get("gpu_temp_c")
    up = telemetry.get("uptime")
    if ram_u is not None and ram_t is not None:
        gpu_part = f" · GTX 1650 {gpu_t}°C" if gpu_t is not None else ""
        up_part = f" · up {up}" if up else ""
        lines.append(("BRAIN", f"habernthal.local · RAM {ram_u}/{ram_t} MiB{gpu_part}{up_part}"))

    # 5. Real sky / West balcony planet or ISS
    planets = sky.get("planets") or []
    if planets:
        p = planets[0]
        lines.append(("SKY", f"{p['name']} at {p['el']}° {p['dir']}" + (" (West balcony)" if p.get("west_balcony") else "")))
    iss = sky.get("next_iss")
    if iss and iss.get("day_label"):
        lines.append(("ORBIT", f"ISS pass {iss['day_label']} {iss['time']} · max {iss['max_el']}°"))

    # 6. Stoßlüften check when cold
    temp = weather.get("temp_int")
    if temp is not None and temp <= 7:
        lines.append(("WOHNUNG 4", f"{temp}°C outside · Stoßlüften 5 min max"))

    # 7. Watch BLE link
    if bus.get("watch_ble"):
        lines.append(("WRIST-HUB", "Fastrack BLE linked · drink-water nag muted"))

    if not lines:
        lines.append(("HABERNTHAL", "Local-first · zero cloud."))

    tag, text = lines[(now.hour + now.minute // 5 + offset) % len(lines)]
    return {"tag": tag, "text": text}


def build_wonder_payload(
    *,
    now: dt.datetime,
    weather: dict[str, Any],
    kerala_weather: dict[str, Any] | None = None,
    sky: dict[str, Any],
    trams: dict[str, Any],
    countdown: dict[str, Any],
    bus: dict[str, Any],
    telemetry: dict[str, Any] | None = None,
    cricket: dict[str, Any] | None = None,
    radio: dict[str, Any] | None = None,
    offset: int = 0,
) -> dict[str, Any]:
    """Assemble de-cringed time band, live TVM/Kannur snapshot, wire line, and slapstick deck."""
    kerala = kerala_snapshot(now, weather, kerala_weather)
    wire = build_wire_line(
        now=now,
        weather=weather,
        kerala=kerala,
        sky=sky,
        bus=bus,
        telemetry=telemetry or {},
        cricket=cricket,
        radio=radio,
        offset=offset,
    )
    base_idx = (now.timetuple().tm_yday * 2 + now.hour + offset) % len(SLAPSTICK_PROMPTS)
    rotated = SLAPSTICK_PROMPTS[base_idx:] + SLAPSTICK_PROMPTS[:base_idx]
    return {
        "time_frame": resolve_time_band(now, weather),
        "kerala": kerala,
        "wire": wire,
        "sub_etha": wire["text"],
        "current": rotated[0],
        "sparks": rotated[:8],
    }
