"""Real astronomical & apartment-topology sky engine for Wohnung 4, Dossenheim.

Uses exact coordinates (49.4508 N, 8.6717 E) and Wohnung 4 orientation:
  - Glass balcony wall faces WEST (azimuth 200°–340°, overlooking the Rhine plain & sunset)
  - Open dining / kitchen faces EAST (toward the Odenwald ridge / Weißer Stein)

Computes 100% locally (zero API keys):
  - Live Sun elevation, azimuth, daylight arc progress, and Golden Hour / Sunset countdown
  - Real upcoming visible ISS flyovers via live CelesTrak TLE + SGP4 orbital propagation,
    explicitly flagging passes visible from the West glass balcony
  - Tonight's brightest visible naked-eye planets (Venus, Jupiter, Saturn, Mars) with
    real compass direction and West-balcony visibility
"""
from __future__ import annotations

import datetime as dt
import math
import time
from typing import Any
from zoneinfo import ZoneInfo

import httpx

BERLIN = ZoneInfo("Europe/Berlin")
LAT = 49.4508
LON = 8.6717
ALT_KM = 0.14
CELESTRAK_ISS_URL = "https://celestrak.org/NORAD/elements/gp.php?CATNR=25544&FORMAT=TLE"

# Wohnung 4 West glass balcony field of view (SSW through W to NNW)
WEST_BALCONY_MIN_AZ = 200.0
WEST_BALCONY_MAX_AZ = 340.0

_COMPAS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]


def compass_dir(az: float) -> str:
    idx = int(((az % 360.0) + 11.25) // 22.5) % 16
    return _COMPAS[idx]


def is_west_balcony(az: float) -> bool:
    a = az % 360.0
    return WEST_BALCONY_MIN_AZ <= a <= WEST_BALCONY_MAX_AZ


def _jd_utc(t: dt.datetime) -> float:
    t_utc = t.astimezone(dt.timezone.utc)
    y, m = t_utc.year, t_utc.month
    d = t_utc.day + (t_utc.hour + (t_utc.minute + t_utc.second / 60.0) / 60.0) / 24.0
    if m <= 2:
        y -= 1
        m += 12
    a = y // 100
    b = 2 - a + a // 4
    return int(365.25 * (y + 4716)) + int(30.6001 * (m + 1)) + d + b - 1524.5


def _gmst_rad(jd: float) -> float:
    t = (jd - 2451545.0) / 36525.0
    deg = 280.46061837 + 360.98564736629 * (jd - 2451545.0) + 0.000387933 * t * t
    return math.radians(deg % 360.0)


def _sun_eci_unit(jd: float) -> tuple[float, float, float]:
    n = jd - 2451545.0
    L = math.radians((280.460 + 0.9856474 * n) % 360.0)
    g = math.radians((357.528 + 0.9856003 * n) % 360.0)
    lam = L + math.radians(1.915) * math.sin(g) + math.radians(0.020) * math.sin(2.0 * g)
    eps = math.radians(23.439 - 0.0000004 * n)
    return (math.cos(lam), math.cos(eps) * math.sin(lam), math.sin(eps) * math.sin(lam))


def _eci_to_azel(r_eci: tuple[float, float, float], jd: float) -> tuple[float, float]:
    lat_r = math.radians(LAT)
    lon_r = math.radians(LON)
    lst = _gmst_rad(jd) + lon_r
    re = 6378.137
    ox = (re + ALT_KM) * math.cos(lat_r) * math.cos(lst)
    oy = (re + ALT_KM) * math.cos(lat_r) * math.sin(lst)
    oz = (re * 0.996647 + ALT_KM) * math.sin(lat_r)
    dx, dy, dz = r_eci[0] - ox, r_eci[1] - oy, r_eci[2] - oz
    sin_lat, cos_lat = math.sin(lat_r), math.cos(lat_r)
    sin_lst, cos_lst = math.sin(lst), math.cos(lst)
    south = sin_lat * cos_lst * dx + sin_lat * sin_lst * dy - cos_lat * dz
    east = -sin_lst * dx + cos_lst * dy
    up = cos_lat * cos_lst * dx + cos_lat * sin_lst * dy + sin_lat * dz
    rng = math.sqrt(south * south + east * east + up * up) or 1.0
    el = math.degrees(math.asin(max(-1.0, min(1.0, up / rng))))
    az = (math.degrees(math.atan2(east, -south)) + 360.0) % 360.0
    return az, el


def _sun_azel(jd: float) -> tuple[float, float]:
    sx, sy, sz = _sun_eci_unit(jd)
    return _eci_to_azel((sx * 1.496e8, sy * 1.496e8, sz * 1.496e8), jd)


def _is_sat_sunlit(r_eci: tuple[float, float, float], jd: float) -> bool:
    s = _sun_eci_unit(jd)
    dot = r_eci[0] * s[0] + r_eci[1] * s[1] + r_eci[2] * s[2]
    if dot > 0:
        return True
    px = r_eci[0] - dot * s[0]
    py = r_eci[1] - dot * s[1]
    pz = r_eci[2] - dot * s[2]
    return math.sqrt(px * px + py * py + pz * pz) > 6371.0


def _ra_dec_to_azel(ra_rad: float, dec_rad: float, jd: float) -> tuple[float, float]:
    lat_r = math.radians(LAT)
    lst = _gmst_rad(jd) + math.radians(LON)
    ha = lst - ra_rad
    sin_el = math.sin(dec_rad) * math.sin(lat_r) + math.cos(dec_rad) * math.cos(lat_r) * math.cos(ha)
    el = math.asin(max(-1.0, min(1.0, sin_el)))
    y = -math.sin(ha) * math.cos(dec_rad)
    x = math.sin(dec_rad) * math.cos(lat_r) - math.cos(dec_rad) * math.sin(lat_r) * math.cos(ha)
    az = (math.degrees(math.atan2(y, x)) + 360.0) % 360.0
    return az, math.degrees(el)


# Low-precision J2000 orbital elements (JPL Standish, accurate to ~1° — plenty for balcony spotting)
_PLANETS: dict[str, tuple[float, float, float, float, float, float, float, float, float, float, float, float]] = {
    # name: (a0, a_dot, e0, e_dot, I0, I_dot, L0, L_dot, wbar0, wbar_dot, Om0, Om_dot)
    "Earth": (1.00000261, 0.00000562, 0.01671123, -0.00004392, -0.00001531, -0.01294668, 100.46457166, 35999.37244981, 102.93768193, 0.32327364, 0.0, 0.0),
    "Venus": (0.72333566, 0.00000390, 0.00677672, -0.00004107, 3.39467605, -0.00078890, 181.97909950, 58517.81538729, 131.60246718, 0.00268329, 76.67984255, -0.27769418),
    "Mars": (1.52371034, 0.00001847, 0.09339410, 0.00007882, 1.84969142, -0.00813131, -4.55343205, 19140.30268499, -23.94362959, 0.44441088, 49.55953891, -0.29257343),
    "Jupiter": (5.20288700, -0.00011607, 0.04838624, -0.00013253, 1.30439695, -0.00183714, 34.39644051, 3034.74612775, 14.72847983, 0.21252668, 100.47390909, 0.20469106),
    "Saturn": (9.53667594, -0.00125060, 0.05386179, -0.00050991, 2.48599187, 0.00193609, 49.95424423, 1222.49362201, 92.59887831, -0.41897216, 113.66242448, -0.28867794),
}


def _helio_xyz(name: str, t_cy: float) -> tuple[float, float, float]:
    a0, ad, e0, ed, i0, idot, l0, ld, w0, wd, o0, od = _PLANETS[name]
    a = a0 + ad * t_cy
    e = e0 + ed * t_cy
    inc = math.radians(i0 + idot * t_cy)
    L = (l0 + ld * t_cy) % 360.0
    wbar = (w0 + wd * t_cy) % 360.0
    om = math.radians((o0 + od * t_cy) % 360.0)
    w = math.radians((wbar - (o0 + od * t_cy)) % 360.0)
    M = math.radians(((L - wbar) + 180.0) % 360.0 - 180.0)
    # Solve Kepler's equation E - e*sin(E) = M
    E = M
    for _ in range(6):
        E -= (E - e * math.sin(E) - M) / (1.0 - e * math.cos(E))
    xp = a * (math.cos(E) - e)
    yp = a * math.sqrt(max(0.0, 1.0 - e * e)) * math.sin(E)
    cw, sw = math.cos(w), math.sin(w)
    co, so = math.cos(om), math.sin(om)
    ci, si = math.cos(inc), math.sin(inc)
    x = (cw * co - sw * so * ci) * xp + (-sw * co - cw * so * ci) * yp
    y = (cw * so + sw * co * ci) * xp + (-sw * so + cw * co * ci) * yp
    z = (sw * si) * xp + (cw * si) * yp
    return x, y, z


def visible_evening_planets(now_local: dt.datetime) -> list[dict[str, Any]]:
    """Compute bright naked-eye planets visible tonight (at 20:00 or right now if already dark)."""
    jd_now = _jd_utc(now_local)
    _, sun_el_now = _sun_azel(jd_now)
    # If daytime, inspect tonight's 19:30 sky; if already dark, inspect right now
    if sun_el_now > -4.0:
        check_t = now_local.replace(hour=19, minute=30, second=0, microsecond=0)
        if check_t < now_local:
            check_t = now_local + dt.timedelta(hours=1)
        when_label = "Tonight 19:30"
    else:
        check_t = now_local
        when_label = "Right now"

    jd = _jd_utc(check_t)
    t_cy = (jd - 2451545.0) / 36525.0
    eps = math.radians(23.43928 - 0.0130042 * t_cy)
    ex, ey, ez = _helio_xyz("Earth", t_cy)

    results: list[dict[str, Any]] = []
    for name, vibe in (
        ("Venus", "dazzling evening star"),
        ("Jupiter", "brightest steady beacon"),
        ("Saturn", "warm golden glow"),
        ("Mars", "rust-red wanderer"),
    ):
        px, py, pz = _helio_xyz(name, t_cy)
        gx, gy, gz = px - ex, py - ey, pz - ez
        # Ecliptic to equatorial
        xq = gx
        yq = gy * math.cos(eps) - gz * math.sin(eps)
        zq = gy * math.sin(eps) + gz * math.cos(eps)
        ra = math.atan2(yq, xq) % (2.0 * math.pi)
        dec = math.atan2(zq, math.sqrt(xq * xq + yq * yq))
        az, el = _ra_dec_to_azel(ra, dec, jd)
        if el >= 10.0:
            west = is_west_balcony(az)
            results.append(
                {
                    "name": name,
                    "vibe": vibe,
                    "when": when_label,
                    "az": round(az),
                    "el": round(el),
                    "dir": compass_dir(az),
                    "west_balcony": west,
                    "spot_hint": (
                        f"West balcony · {compass_dir(az)} ({round(el)}° high)"
                        if west
                        else f"Look {compass_dir(az)} ({round(el)}° high)"
                    ),
                }
            )
    # Prioritize West balcony planets first, then highest elevation
    results.sort(key=lambda p: (not p["west_balcony"], -p["el"]))
    return results


class SkyEngine:
    """Cached ISS TLE propagator + live Dossenheim sun/sky/balcony telemetry."""

    def __init__(self) -> None:
        self._tle_lines: tuple[str, str] | None = None
        self._tle_at: float = 0.0
        self._passes: list[dict[str, Any]] = []
        self._passes_at: float = 0.0

    async def _refresh_tle(self) -> tuple[str, str] | None:
        now_m = time.monotonic()
        if self._tle_lines and (now_m - self._tle_at) < 21600:  # 6 hours
            return self._tle_lines
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(CELESTRAK_ISS_URL)
                resp.raise_for_status()
            lines = [ln.strip() for ln in resp.text.splitlines() if ln.strip()]
            if len(lines) >= 3 and lines[1].startswith("1 ") and lines[2].startswith("2 "):
                self._tle_lines = (lines[1], lines[2])
                self._tle_at = now_m
                return self._tle_lines
        except Exception:
            pass
        return self._tle_lines

    def _compute_iss_passes(self, l1: str, l2: str) -> list[dict[str, Any]]:
        try:
            from sgp4.api import Satrec, jday
        except Exception:
            return []

        sat = Satrec.twoline2rv(l1, l2)
        now_utc = dt.datetime.now(dt.timezone.utc).replace(second=0, microsecond=0)
        passes: list[dict[str, Any]] = []
        cur: dict[str, Any] | None = None

        # Scan next 5 days (7200 minutes) in 1-minute steps (~40ms total in C++ sgp4)
        for step in range(0, 5 * 24 * 60):
            t = now_utc + dt.timedelta(minutes=step)
            jd, fr = jday(t.year, t.month, t.day, t.hour, t.minute, 0)
            err, r, _v = sat.sgp4(jd, fr)
            if err != 0:
                continue
            az, el = _eci_to_azel(r, jd + fr)
            _, sun_el = _sun_azel(jd + fr)
            vis = el >= 12.0 and sun_el <= -4.0 and _is_sat_sunlit(r, jd + fr)
            if vis:
                if cur is None:
                    cur = {
                        "start": t,
                        "end": t,
                        "max_el": el,
                        "peak_az": az,
                        "start_az": az,
                        "end_az": az,
                        "west": False,
                    }
                cur["end"] = t
                cur["end_az"] = az
                if el > cur["max_el"]:
                    cur["max_el"] = el
                    cur["peak_az"] = az
                if is_west_balcony(az):
                    cur["west"] = True
            elif cur is not None:
                if cur["max_el"] >= 18.0:
                    start_loc = cur["start"].astimezone(BERLIN)
                    dur_min = max(1, int((cur["end"] - cur["start"]).total_seconds() // 60) + 1)
                    passes.append(
                        {
                            "iso": start_loc.isoformat(timespec="minutes"),
                            "day_label": _relative_day(start_loc),
                            "time": start_loc.strftime("%H:%M"),
                            "duration_min": dur_min,
                            "max_el": round(cur["max_el"]),
                            "from_dir": compass_dir(cur["start_az"]),
                            "to_dir": compass_dir(cur["end_az"]),
                            "peak_dir": compass_dir(cur["peak_az"]),
                            "west_balcony": cur["west"],
                        }
                    )
                    if len(passes) >= 4:
                        break
                cur = None
        return passes

    async def get_sky(self, weather: dict[str, Any]) -> dict[str, Any]:
        now_local = dt.datetime.now(BERLIN)
        jd = _jd_utc(now_local)
        sun_az, sun_el = _sun_azel(jd)

        # Daylight progress (0 at sunrise, 1 at sunset)
        sunrise_str = weather.get("sunrise", "08:00")
        sunset_str = weather.get("sunset", "16:30")
        day_progress = 0.5
        minutes_to_sunset: int | None = None
        try:
            sr_h, sr_m = [int(x) for x in sunrise_str.split(":")[:2]]
            ss_h, ss_m = [int(x) for x in sunset_str.split(":")[:2]]
            sr_t = now_local.replace(hour=sr_h, minute=sr_m, second=0, microsecond=0)
            ss_t = now_local.replace(hour=ss_h, minute=ss_m, second=0, microsecond=0)
            span = max(60.0, (ss_t - sr_t).total_seconds())
            day_progress = max(0.0, min(1.0, (now_local - sr_t).total_seconds() / span))
            minutes_to_sunset = int((ss_t - now_local).total_seconds() // 60)
        except Exception:
            pass

        if sun_el > 8:
            phase = "day"
        elif sun_el > -0.8:
            phase = "golden"
        elif sun_el > -6:
            phase = "twilight"
        else:
            phase = "night"

        # Refresh ISS passes every 30 minutes (TLE every 6 hours)
        now_m = time.monotonic()
        if (now_m - self._passes_at) > 1800 or not self._passes:
            tle = await self._refresh_tle()
            if tle:
                self._passes = self._compute_iss_passes(tle[0], tle[1])
                self._passes_at = now_m

        # Filter out passes that already started
        upcoming_iss = [p for p in self._passes if p["iso"] >= now_local.isoformat(timespec="minutes")]
        next_iss = upcoming_iss[0] if upcoming_iss else None
        planets = visible_evening_planets(now_local)
        top_planet = planets[0] if planets else None

        # Craft one crisp, contextual Wohnung-4 balcony / sky headline (zero overload!)
        balcony_note = ""
        if minutes_to_sunset is not None and 5 <= minutes_to_sunset <= 95:
            balcony_note = f"West balcony · Sunset over Rhine plain in {minutes_to_sunset} min ({sunset_str})"
        elif next_iss and next_iss["day_label"] in ("Tonight", "Tomorrow"):
            bal = "West balcony view · " if next_iss["west_balcony"] else ""
            balcony_note = (
                f"{bal}ISS flyover {next_iss['day_label']} {next_iss['time']} · "
                f"{next_iss['from_dir']}→{next_iss['to_dir']} ({next_iss['max_el']}°)"
            )
        elif top_planet:
            balcony_note = f"{top_planet['when']}: {top_planet['name']} ({top_planet['spot_hint']})"
        elif next_iss:
            bal = "West balcony · " if next_iss["west_balcony"] else ""
            balcony_note = f"{bal}Next ISS pass {next_iss['day_label']} {next_iss['time']} ({next_iss['max_el']}°)"
        else:
            balcony_note = f"West glass balcony · Sunset {sunset_str} · Dossenheim"

        return {
            "lat": LAT,
            "lon": LON,
            "balcony_orientation": "West (Rhine plain)",
            "sun_az": round(sun_az, 1),
            "sun_el": round(sun_el, 1),
            "sun_dir": compass_dir(sun_az),
            "day_progress": round(day_progress, 3),
            "phase": phase,
            "sunrise": sunrise_str,
            "sunset": sunset_str,
            "minutes_to_sunset": minutes_to_sunset,
            "next_iss": next_iss,
            "planets": planets[:3],
            "balcony_note": balcony_note,
        }


def _relative_day(target_local: dt.datetime) -> str:
    today = dt.datetime.now(BERLIN).date()
    diff = (target_local.date() - today).days
    if diff == 0:
        return "Tonight" if target_local.hour >= 16 else "This morning"
    if diff == 1:
        return "Tomorrow"
    return target_local.strftime("%a %d.%m")
