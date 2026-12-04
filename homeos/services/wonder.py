"""Un-Clocked Evening Engine, Character-Arc Sparks & Sub-Etha Dispatches for Habernthal.

Built for Friday evenings (and any evening where progress is optional):
- Poetic, non-urgent time-of-evening frames ("What is an evening time frame, after all?")
- Live Dossenheim <-> Kochi dual-world light & clock tether
- Off-script character-arc provocations & 6yo-plus-parent sideways questions (zero textbook morals)
- Telemetry-grounded deadpan Sub-Etha dispatches tailored to Wohnung 4
"""
from __future__ import annotations

import datetime as dt
from typing import Any
from zoneinfo import ZoneInfo

BERLIN = ZoneInfo("Europe/Berlin")
KOCHI = ZoneInfo("Asia/Kolkata")

VALID_FRAME_MODES: set[str] = {"window", "plate", "observatory", "tape", "drift"}

# Curated non-saccharine prompts that spark laughter, weird stories, and off-script character arcs.
WONDER_SPARKS: list[dict[str, str]] = [
    {
        "id": "detour-arc",
        "kind": "OFF-SCRIPT ARC",
        "accent": "amber",
        "prompt": "Every hero in a book has a neat three-act character arc. What is a small, gloriously pointless detour worth taking this weekend?",
        "whisper": "No progress required on a Friday evening.",
    },
    {
        "id": "line5-underwater",
        "kind": "COUCH FABLE · 6YO + PARENTS",
        "accent": "cyan",
        "prompt": "If RNV Line 5 missed the curve at Dossenheim Nord and rolled straight into the ocean, which sea creature would check the tickets?",
        "whisper": "Bonus points if it wears a tiny cap.",
    },
    {
        "id": "mind-change",
        "kind": "CHARACTER GROWTH · SIDEWAYS",
        "accent": "terra",
        "prompt": "What is one thing you were completely sure about a year ago that you would happily change your mind on tonight?",
        "whisper": "Changing your mind is just shedding an old jacket.",
    },
    {
        "id": "saturn-vinyl",
        "kind": "COSMIC QUESTION",
        "accent": "amber",
        "prompt": "Suppose Saturn's rings are actually a giant spinning vinyl record. What song is playing 35° above the Odenwald tonight?",
        "whisper": "Akashvani Kochi counts. So does Futurama synth.",
    },
    {
        "id": "villain-tired",
        "kind": "STORY INVERT",
        "accent": "plum",
        "prompt": "Pick a villain from any story we know. What if they weren't evil at all — just deeply tired of one specific annoyance?",
        "whisper": "Even Darth Vader probably hated wet socks.",
    },
    {
        "id": "unfair-superpower",
        "kind": "FRIDAY INVENTION",
        "accent": "sage",
        "prompt": "Invent a mildly unfair superpower that only works on cold December Fridays between 18:00 and bedtime.",
        "whisper": "Examples banned: flying, invisibility. Get stranger.",
    },
    {
        "id": "sound-envelope",
        "kind": "TIME CAPSULE",
        "accent": "amber",
        "prompt": "If you could fold one sound from tonight's living room into an envelope and mail it to yourself ten years from now, which sound goes in?",
        "whisper": "Kettle hiss, rain, laughter, or cassette click.",
    },
    {
        "id": "shoe-rack-worry",
        "kind": "HALLWAY RITUAL",
        "accent": "sage",
        "prompt": "Name one small worry or unfinished errand you can leave in the hallway shoe rack tonight so it is not allowed onto the couch.",
        "whisper": "Monday can pick up its own boots.",
    },
    {
        "id": "small-island-mayor",
        "kind": "ABSURDITY CHECK",
        "accent": "terra",
        "prompt": "Who in Wohnung 4 is most likely to accidentally become mayor of a very small island — and what would their first ridiculous law be?",
        "whisper": "Compulsory afternoon pancakes is already on the ballot.",
    },
    {
        "id": "jellyfish-radio",
        "kind": "SUB-ETHA THOUGHT",
        "accent": "cyan",
        "prompt": "If the sea nettles in Monterey Bay could hear Malayalam radio drifting out of a black cassette deck, would they swim faster or slower?",
        "whisper": "Scientists have suspiciously failed to test this.",
    },
    {
        "id": "ichwill-incense",
        "kind": "INVISIBLE ROOM",
        "accent": "sage",
        "prompt": "If our apartment's Wi-Fi waves were visible like glowing incense smoke, which corner of the room would be the brightest aurora?",
        "whisper": "Hint: the laptop by the router is doing heavy lifting.",
    },
    {
        "id": "dossenheim-guide",
        "kind": "HITCHHIKER'S ENTRY",
        "accent": "amber",
        "prompt": "Write a two-sentence Hitchhiker's Guide to the Galaxy entry for Dossenheim. Must include at least one tram and one dubious compliment.",
        "whisper": "Mostly harmless. Surprisingly good pretzels.",
    },
    {
        "id": "borrowed-habit",
        "kind": "QUIET SPARK",
        "accent": "plum",
        "prompt": "What is a tiny habit or phrase you accidentally stole from someone you love — and never plan to give back?",
        "whisper": "The best parts of us are hand-me-downs.",
    },
    {
        "id": "dragon-breakfast",
        "kind": "6YO FIELD STUDY",
        "accent": "terra",
        "prompt": "A sleepy dragon curls up on the Schauenburg ruins tonight. What does it ask for breakfast tomorrow morning?",
        "whisper": "Warm Brezeln and mildly toasted pinecones.",
    },
    {
        "id": "wrong-map",
        "kind": "OFF-SCRIPT ARC",
        "accent": "amber",
        "prompt": "Think of a time a wrong turn, a missed train, or a broken plan turned out better than the real plan. Why did the detour win?",
        "whisper": "Maps only know the roads that already exist.",
    },
    {
        "id": "strange-museum",
        "kind": "CURATOR GAME",
        "accent": "cyan",
        "prompt": "If Wohnung 4 opened a tiny museum of ordinary things from this week, what three objects would sit under glass with brass plaques?",
        "whisper": "One polished Nikolaus boot is practically guaranteed.",
    },
]


def resolve_evening_frame(now: dt.datetime, weather: dict[str, Any], sky: dict[str, Any]) -> dict[str, str]:
    """Return a poetic, un-clocked time frame rather than a productivity timestamp."""
    hour = now.hour + now.minute / 60.0
    weekday = now.weekday()  # 4=Fri, 5=Sat, 6=Sun
    is_friday_eve = weekday == 4 and hour >= 16.5
    is_weekend = weekday in (5, 6)
    temp = weather.get("temp_int")
    w_label = (weather.get("label") or "").lower()

    if 5.0 <= hour < 9.5:
        return {
            "title": "THE FIRST LIGHT PAUSE",
            "note": "Kettle warmth before the Bergstraße wakes up.",
        }
    if 9.5 <= hour < 13.0:
        return {
            "title": "OPEN HOURS · MID-MORNING",
            "note": "Wide daylight across the Rhine plain." if not is_weekend else "Unscheduled weekend drift.",
        }
    if 13.0 <= hour < 16.5:
        return {
            "title": "THE SLANTING AFTERNOON",
            "note": "Light leaning toward the West glass balcony.",
        }
    if is_friday_eve and hour < 20.5:
        return {
            "title": "THE UNHURRIED FIFTH",
            "note": "Friday's rules expire at dusk · No progress required.",
        }
    if 16.5 <= hour < 19.25:
        if "fog" in w_label or "overcast" in w_label:
            return {
                "title": "VELVET & ODENWALD FOG",
                "note": f"The hills are tucked in at {temp}° · Lamps low, minds wandering." if temp is not None else "Lamps low, minds wandering.",
            }
        return {
            "title": "HOUR OF THE DRIFTING NETTLE",
            "note": "Sunset has clocked out · Evening time has no ruler.",
        }
    if 19.25 <= hour < 21.5:
        return {
            "title": "THE LONG EXHALE",
            "note": "Stories stretch out · Nobody owes the calendar a thing.",
        }
    return {
        "title": "SECOND WIND · LATE DRIFT",
        "note": "Quiet flat, low frequencies, strange essays welcome.",
    }


def kochi_tether(now: dt.datetime) -> dict[str, str]:
    """Live Kerala companion clock & atmospheric mood so both latitudes share the wall."""
    k_now = now.astimezone(KOCHI)
    kh = k_now.hour
    if 5 <= kh < 9:
        vibe = "Coconut-mist morning"
    elif 9 <= kh < 16:
        vibe = "Bright backwater sun"
    elif 16 <= kh < 19:
        vibe = "Arabian Sea dusk"
    elif 19 <= kh < 23:
        vibe = "Warm Kerala night"
    else:
        vibe = "Deep tropical hush"
    return {
        "city": "Kochi",
        "time": k_now.strftime("%H:%M"),
        "vibe": vibe,
        "temp_hint": "27°",
    }


def build_sub_etha_line(
    now: dt.datetime,
    weather: dict[str, Any],
    sky: dict[str, Any],
    trams: dict[str, Any],
    countdown: dict[str, Any],
    bus: dict[str, Any],
    offset: int = 0,
) -> str:
    """Craft one dry, Wohnung-4-specific Sub-Etha field note from live apartment telemetry."""
    lines: list[str] = []
    temp = weather.get("temp_int")
    w_label = (weather.get("label") or "changing skies").lower()
    planets = sky.get("planets") or []
    iss = sky.get("next_iss")
    sleeps = int((countdown or {}).get("sleeps", 0) or 0)
    cd_title = (countdown or {}).get("title") or ""
    south = (trams or {}).get("southbound") or []
    next_tram = south[0]["minutes"] if south else None

    if now.weekday() == 4 and now.hour >= 17:
        lines.append("Friday evening protocol: abandon all progress metrics; consult your towel.")
    if temp is not None and temp <= 7:
        lines.append(f"{temp}°C Bergstraße {w_label} · Stoßlüften 5 min max — the floor slab remembers.")
    if planets:
        p = planets[0]
        lines.append(f"{p['name']} is hanging {p['el']}° {p['dir']} — zero subscription required.")
    if sleeps > 0 and cd_title:
        s_word = "sleep" if sleeps == 1 else "sleeps"
        lines.append(f"{sleeps} {s_word} until {cd_title}. Boots by the door, timetables optional.")
    if iss and iss.get("day_label"):
        lines.append(f"ISS passes overhead {iss['day_label']} at {iss['time']} ({iss['max_el']}°) — wave vaguely upward.")
    if bus.get("watch_ble"):
        lines.append("Sub-Etha Wrist Hub linked · Fastrack watch standing by in low-orbit mode.")
    if next_tram is not None:
        lines.append(f"RNV Line 5 glides past Dossenheim Nord in {next_tram} min (unless it detours to Arrakis).")
    lines.append("Hitchhiker's entry for Wohnung 4: Mostly harmless; high density of good tea and stray LEGO.")

    idx = (now.hour + now.minute // 10 + offset) % len(lines)
    return lines[idx]


def build_wonder_payload(
    *,
    now: dt.datetime,
    weather: dict[str, Any],
    sky: dict[str, Any],
    trams: dict[str, Any],
    countdown: dict[str, Any],
    bus: dict[str, Any],
    offset: int = 0,
) -> dict[str, Any]:
    """Assemble the complete Evening Wonder, Character-Arc & Sub-Etha state payload."""
    # Rotate smoothly every ~20 minutes by default, plus manual offset bumps
    base_idx = (now.timetuple().tm_yday * 3 + now.hour + offset) % len(WONDER_SPARKS)
    rotated = WONDER_SPARKS[base_idx:] + WONDER_SPARKS[:base_idx]
    return {
        "time_frame": resolve_evening_frame(now, weather, sky),
        "kochi": kochi_tether(now),
        "sub_etha": build_sub_etha_line(now, weather, sky, trams, countdown, bus, offset=offset),
        "current": rotated[0],
        "sparks": rotated[:8],
    }
