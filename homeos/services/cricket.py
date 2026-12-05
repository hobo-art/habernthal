"""Live Cricket Scoreboard feed for Habernthal's Pavanai Mode (zero API key).

Primary source: ESPN public cricket scorepanel JSON (live Tests, India internationals,
and First-Class / Sheffield Shield / Ranji / County matches with exact innings, overs,
venue, session state, and lead/trail summaries).
Fallback source: Cricinfo public live scores RSS.
"""
from __future__ import annotations

import datetime as dt
import re
import time
import xml.etree.ElementTree as ET
from typing import Any
from zoneinfo import ZoneInfo

import httpx

BERLIN = ZoneInfo("Europe/Berlin")
ESPN_SCOREPANEL_URL = "https://site.web.api.espn.com/apis/site/v2/sports/cricket/scorepanel"
CRICINFO_RSS_URL = "https://static.cricinfo.com/rss/livescores.xml"

_cricket_cache: dict[str, Any] = {}
_cricket_cache_at: float = 0.0

_BIG_TEAMS = {
    "india", "australia", "england", "new zealand", "south africa",
    "pakistan", "sri lanka", "west indies", "bangladesh", "zimbabwe",
    "ireland", "afghanistan", "kerala",
}


def _overs_to_float(overs_val: Any) -> float:
    """Convert cricket overs (e.g. 16.4 = 16 overs, 4 balls) to decimal overs for run rate."""
    try:
        s = str(overs_val or "").strip()
        if not s:
            return 0.0
        if "." in s:
            whole, balls = s.split(".", 1)
            return int(whole) + min(int(balls[:1] or 0), 5) / 6.0
        return float(s)
    except Exception:
        return 0.0


def _score_rank(match: dict[str, Any]) -> int:
    """Rank matches so India Tests / International Tests / First-Class always win the board."""
    score = 0
    state = match.get("state", "")
    fmt = (match.get("format_class") or "").lower()
    league = (match.get("league") or "").lower()
    names = " ".join([
        match.get("team_a", {}).get("name", ""),
        match.get("team_b", {}).get("name", ""),
        league,
    ]).lower()

    if state == "in":
        score += 100
    elif state == "post":
        score += 30
    else:
        score += 10

    if "test" in fmt or "test" in league:
        score += 70
    elif "first-class" in fmt or "shield" in league or "ranji" in league or "county" in league or "4-day" in league:
        score += 45
    elif "odi" in fmt or "one-day" in fmt:
        score += 32
    elif "t20i" in fmt:
        score += 28
    elif "t20" in fmt:
        score += 16

    if "india" in names and "women" not in names and "u19" not in names and "india a" not in names:
        score += 65
    elif "india" in names or "kerala" in names:
        score += 35

    if any(t in names for t in _BIG_TEAMS):
        score += 18

    # Prefer matches that actually have live runs on the board
    if match.get("batting_score") and match.get("batting_score") != "—":
        score += 12

    return score


def _parse_espn(data: dict[str, Any]) -> list[dict[str, Any]]:
    matches: list[dict[str, Any]] = []
    for block in data.get("scores") or []:
        leagues = block.get("leagues") or [{}]
        league_name = (leagues[0].get("name") or "").strip()
        for ev in block.get("events") or []:
            comps = ev.get("competitions") or []
            if not comps:
                continue
            comp = comps[0]
            status = comp.get("status") or {}
            stype = status.get("type") or {}
            state = stype.get("state") or "pre"  # pre | in | post
            status_desc = (stype.get("description") or stype.get("detail") or "").strip()
            session = (status.get("session") or "").strip()
            summary = (status.get("summary") or "").strip()
            fmt_class = ((comp.get("class") or {}).get("generalClassCard") or "").strip()
            venue = ((comp.get("venue") or {}).get("fullName") or "").strip()
            city = (((comp.get("venue") or {}).get("address") or {}).get("city") or "").strip()
            venue_label = f"{venue}, {city}" if venue and city and city.lower() not in venue.lower() else (venue or city)

            competitors = comp.get("competitors") or []
            if len(competitors) < 2:
                continue

            parsed_teams: list[dict[str, Any]] = []
            batting_team: dict[str, Any] | None = None
            current_runs: int | None = None
            current_wickets: int | None = None
            current_overs: str = ""
            run_rate: str = ""

            for c in competitors[:2]:
                t = c.get("team") or {}
                name = (t.get("displayName") or t.get("shortDisplayName") or t.get("abbreviation") or "").strip()
                abbr = (t.get("abbreviation") or name[:4].upper()).strip()
                score_str = (c.get("score") or "").strip()
                linescores = c.get("linescores") or []

                innings_list: list[str] = []
                is_batting_now = False
                for ls in linescores:
                    if not ls.get("isBatting"):
                        continue
                    runs = ls.get("runs")
                    wkts = ls.get("wickets")
                    ov = ls.get("overs")
                    desc = (ls.get("description") or "").lower()
                    if runs is None:
                        continue
                    if wkts == 10 or "all out" in desc:
                        inn_txt = f"{runs}"
                    elif "declared" in desc:
                        inn_txt = f"{runs}/{wkts}d"
                    else:
                        inn_txt = f"{runs}/{wkts}"
                    innings_list.append(inn_txt)

                    if ls.get("isCurrent") == 1:
                        is_batting_now = True
                        current_runs = int(runs)
                        current_wickets = int(wkts) if wkts is not None else 0
                        current_overs = str(ov) if ov is not None else ""
                        ov_f = _overs_to_float(ov)
                        if ov_f > 0:
                            run_rate = f"{current_runs / ov_f:.2f}"

                team_obj = {
                    "name": name,
                    "abbr": abbr,
                    "score": score_str or (" & ".join(innings_list) if innings_list else "—"),
                    "innings": innings_list,
                    "is_batting": is_batting_now,
                }
                parsed_teams.append(team_obj)
                if is_batting_now:
                    batting_team = team_obj

            # Pick display batting team (or first team with a score)
            primary = batting_team or (parsed_teams[0] if parsed_teams[0]["score"] != "—" else parsed_teams[1])
            other = parsed_teams[1] if primary is parsed_teams[0] else parsed_teams[0]

            if current_runs is not None:
                batting_total = f"{current_runs}" if current_wickets == 10 else f"{current_runs}/{current_wickets}"
            else:
                batting_total = primary["score"].split("(")[0].strip() if primary["score"] else "—"

            # Clean overs from score string if linescores lacked current
            if not current_overs and primary["score"]:
                m_ov = re.search(r"\(([\d.]+(?:/\d+)?)\s*ov", primary["score"])
                if m_ov:
                    current_overs = m_ov.group(1)

            match = {
                "id": str(ev.get("id") or ""),
                "league": league_name,
                "match_desc": (comp.get("description") or "").strip(),
                "format_class": fmt_class,
                "venue": venue_label,
                "state": state,
                "is_live": state == "in",
                "status_desc": status_desc,
                "session": session,
                "summary": summary or status_desc,
                "team_a": parsed_teams[0],
                "team_b": parsed_teams[1],
                "batting_team": primary["name"],
                "batting_abbr": primary["abbr"],
                "bowling_team": other["name"],
                "bowling_abbr": other["abbr"],
                "batting_score": batting_total,
                "overs": current_overs or "—",
                "run_rate": run_rate or "—",
                "short_line": f"{parsed_teams[0]['abbr']} {parsed_teams[0]['score'].split('(')[0].strip()} v {parsed_teams[1]['abbr']} {parsed_teams[1]['score'].split('(')[0].strip()}".strip(),
            }
            match["rank"] = _score_rank(match)
            matches.append(match)

    matches.sort(key=lambda m: m["rank"], reverse=True)
    return matches


def _parse_rss_fallback(xml_text: str) -> list[dict[str, Any]]:
    matches: list[dict[str, Any]] = []
    try:
        root = ET.fromstring(xml_text)
    except Exception:
        return []
    for idx, it in enumerate(root.findall("./channel/item")):
        title = re.sub(r"\s+", " ", (it.findtext("title") or "")).strip()
        if " v " not in title:
            continue
        left, right = title.split(" v ", 1)
        is_live = "*" in title
        l_bat = "*" in left
        r_bat = "*" in right
        left_clean = left.replace("*", "").strip()
        right_clean = right.replace("*", "").strip()

        def split_team_score(s: str) -> tuple[str, str]:
            m = re.match(r"^([A-Za-z .'-]+?)\s+(\d+.*)$", s)
            if m:
                return m.group(1).strip(), m.group(2).strip()
            return s, "—"

        la, ls = split_team_score(left_clean)
        ra, rs = split_team_score(right_clean)
        primary_name, primary_score = (ra, rs) if r_bat else (la, ls)
        other_name = la if r_bat else ra

        match = {
            "id": f"rss-{idx}",
            "league": "Live Cricket",
            "match_desc": "",
            "format_class": "First-class" if "&" in title else "Match",
            "venue": "",
            "state": "in" if is_live else "post",
            "is_live": is_live,
            "status_desc": "Live" if is_live else "Result",
            "session": "",
            "summary": title.replace("*", "").strip(),
            "team_a": {"name": la, "abbr": la[:4].upper(), "score": ls, "innings": [], "is_batting": l_bat},
            "team_b": {"name": ra, "abbr": ra[:4].upper(), "score": rs, "innings": [], "is_batting": r_bat},
            "batting_team": primary_name,
            "batting_abbr": primary_name[:4].upper(),
            "bowling_team": other_name,
            "bowling_abbr": other_name[:4].upper(),
            "batting_score": primary_score,
            "overs": "—",
            "run_rate": "—",
            "short_line": title.replace("*", "").strip(),
        }
        match["rank"] = _score_rank(match)
        matches.append(match)
    matches.sort(key=lambda m: m["rank"], reverse=True)
    return matches


async def get_cricket(force: bool = False) -> dict[str, Any]:
    """Fetch live cricket state for Pavanai Scoreboard (cached 90 seconds)."""
    global _cricket_cache, _cricket_cache_at
    now_mono = time.monotonic()
    if not force and _cricket_cache and (now_mono - _cricket_cache_at) < 90:
        return _cricket_cache

    matches: list[dict[str, Any]] = []
    source = "espn"
    try:
        async with httpx.AsyncClient(timeout=6.5, headers={"User-Agent": "Mozilla/5.0 (Habernthal HomeOS)"}) as client:
            r = await client.get(ESPN_SCOREPANEL_URL)
            r.raise_for_status()
            matches = _parse_espn(r.json())
    except Exception:
        source = "cricinfo-rss"
        try:
            async with httpx.AsyncClient(timeout=6.5, headers={"User-Agent": "Mozilla/5.0"}) as client:
                r = await client.get(CRICINFO_RSS_URL)
                r.raise_for_status()
                matches = _parse_rss_fallback(r.text)
        except Exception:
            if _cricket_cache:
                return _cricket_cache
            return {
                "ok": False,
                "has_live": False,
                "featured": None,
                "others": [],
                "updated_at": dt.datetime.now(BERLIN).strftime("%H:%M"),
                "source": "offline",
            }

    live_matches = [m for m in matches if m.get("is_live")]
    featured = live_matches[0] if live_matches else (matches[0] if matches else None)
    others = [m for m in (live_matches[1:5] if live_matches else matches[1:4]) if m is not featured]

    _cricket_cache = {
        "ok": True,
        "has_live": len(live_matches) > 0,
        "live_count": len(live_matches),
        "featured": featured,
        "others": others,
        "updated_at": dt.datetime.now(BERLIN).strftime("%H:%M"),
        "source": source,
    }
    _cricket_cache_at = now_mono
    return _cricket_cache
