"""Deadpan Dispatches, Live Dossenheim <-> Kochi Contrast & Kid Slapstick for Habernthal.

Zero inspirational wall-decal copy, zero therapist prompts, zero artificial warmth.
Every line on the 55" TV earns its rent: either real telemetry, real dual-latitude
weather contrast, live cricket scores, or genuinely absurd 6yo-vs-dad slapstick.
"""
from __future__ import annotations

import datetime as dt
from typing import Any
from zoneinfo import ZoneInfo

BERLIN = ZoneInfo("Europe/Berlin")
KOCHI = ZoneInfo("Asia/Kolkata")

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


def kochi_contrast(
    now: dt.datetime,
    weather: dict[str, Any],
    kochi_weather: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Live Dossenheim <-> Kochi contrast using actual weather on both ends."""
    k_now = now.astimezone(KOCHI)
    kw = kochi_weather or {}
    k_temp = kw.get("temp_int")
    k_hum = kw.get("humidity")
    k_label = (kw.get("label") or "").strip()

    d_temp = weather.get("temp_int")
    d_label = (weather.get("label") or "").lower()

    delta = (k_temp - d_temp) if (k_temp is not None and d_temp is not None) else None

    # Honest, dry contrast verdict — zero haiku
    d_shokam = (d_temp is not None and d_temp <= 8) and any(
        w in d_label for w in ("overcast", "fog", "mist", "rain", "drizzle", "snow", "cloud")
    )
    if d_shokam and k_temp is not None and k_temp >= 25:
        verdict = f"Dossenheim: Shokam · Kochi: {k_temp}° & {k_hum}% RH" if k_hum else f"Dossenheim: Shokam · Kochi: {k_temp}°"
    elif delta is not None and delta >= 18:
        verdict = f"Latitude gap: +{delta}°C toward Kerala"
    elif k_temp is not None and k_hum is not None:
        verdict = f"Kochi {k_temp}°C · {k_hum}% RH · {k_label or 'IST'}"
    else:
        verdict = "IST +4:30"

    return {
        "city": "Kochi",
        "time": k_now.strftime("%H:%M"),
        "temp_int": k_temp,
        "humidity": k_hum,
        "label": k_label,
        "temp_hint": f"{k_temp}°" if k_temp is not None else "—",
        "delta_c": delta,
        "verdict": verdict,
        "dossenheim_shokam": d_shokam,
    }


def build_wire_line(
    *,
    now: dt.datetime,
    weather: dict[str, Any],
    kochi: dict[str, Any],
    sky: dict[str, Any],
    bus: dict[str, Any],
    telemetry: dict[str, Any],
    cricket: dict[str, Any] | None = None,
    radio: dict[str, Any] | None = None,
    offset: int = 0,
) -> dict[str, str]:
    """One tight, factual wire line (or dry one-liner) for the bottom hairline."""
    lines: list[tuple[str, str]] = []

    # 1. Live cricket flash if a match is actually live
    feat = (cricket or {}).get("featured")
    if (cricket or {}).get("has_live") and feat:
        ov = f" ({feat['overs']} ov)" if feat.get("overs") and feat["overs"] != "—" else ""
        summary = f" · {feat['summary']}" if feat.get("summary") else ""
        lines.append(("PAVANAI", f"{feat['batting_abbr']} {feat['batting_score']}{ov} v {feat['bowling_abbr']}{summary}"))

    # 2. Honest Dossenheim <-> Kochi contrast
    if kochi.get("verdict"):
        lines.append(("DUAL-LAT", kochi["verdict"]))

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
    kochi_weather: dict[str, Any] | None = None,
    sky: dict[str, Any],
    trams: dict[str, Any],
    countdown: dict[str, Any],
    bus: dict[str, Any],
    telemetry: dict[str, Any] | None = None,
    cricket: dict[str, Any] | None = None,
    radio: dict[str, Any] | None = None,
    offset: int = 0,
) -> dict[str, Any]:
    """Assemble de-cringed time band, live Kochi contrast, wire line, and slapstick deck."""
    kochi = kochi_contrast(now, weather, kochi_weather)
    wire = build_wire_line(
        now=now,
        weather=weather,
        kochi=kochi,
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
        "kochi": kochi,
        "wire": wire,
        "sub_etha": wire["text"],  # backwards compatibility
        "current": rotated[0],
        "sparks": rotated[:8],
    }
