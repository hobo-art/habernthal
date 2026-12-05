"""Habernthal HomeOS Core — FastAPI + SQLite (WAL) + WebSockets + Local Voice/OCR + TV Frame Launcher."""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import os
import sqlite3
import subprocess
import tempfile
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from services.ai import (
    ai_status,
    extract_photo_notes,
    extract_shared_item,
    format_due_label,
    parse_note_text,
    parse_voice_smart,
    transcribe_audio_file,
    warmup_async,
)
from services.cricket import get_cricket
from services.discovery import DiscoveryEngine
from services.feeds import BERLIN, FeedCache
from services.hardware import (
    get_brain_telemetry,
    get_bus_status,
    get_radio_status,
    pull_watch_metrics,
    tv_wake,
    update_radio_status,
)
from services.livecam import VALID_CHANNEL_SETTINGS, LiveCamProxy
from services.salience import direct_editorial
from services.sky import SkyEngine
from services.wonder import VALID_FRAME_MODES, build_wonder_payload

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
DB_PATH = Path(os.environ.get("HOMEOS_DB_PATH", "/srv/homeos/db/homeos.sqlite"))
MEDIA_DIR = Path(os.environ.get("HOMEOS_MEDIA_DIR", "/srv/homeos/media"))
TVCTL_BIN = Path.home() / ".local" / "bin" / "tvctl"
TV_ADB_PY = Path.home() / "habernthal" / "tv" / "tv_adb.py"
TV_FRAME_URL = os.environ.get("HOMEOS_TV_FRAME_URL", "http://192.168.0.56:8080/frame")
TV_NATIVE_PKG = os.environ.get("HOMEOS_TV_APK_PKG", "de.habernthal.frame")

feeds = FeedCache()
sky_engine = SkyEngine()
discovery_engine = DiscoveryEngine()
livecam = LiveCamProxy()


def get_db() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


def init_db() -> None:
    conn = get_db()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                body TEXT DEFAULT '',
                category TEXT DEFAULT 'note',
                due_date TEXT DEFAULT '',
                due_label TEXT DEFAULT '',
                source TEXT DEFAULT 'text',
                author TEXT DEFAULT 'Home',
                image_url TEXT DEFAULT '',
                pinned INTEGER DEFAULT 0,
                done INTEGER DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT DEFAULT 'outing',
                title TEXT NOT NULL,
                blurb TEXT DEFAULT '',
                location TEXT DEFAULT '',
                source TEXT DEFAULT 'share',
                author TEXT DEFAULT 'Family',
                target_date TEXT DEFAULT '',
                due_label TEXT DEFAULT '',
                image_url TEXT DEFAULT '',
                url TEXT DEFAULT '',
                tags_json TEXT DEFAULT '[]',
                active INTEGER DEFAULT 1,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS countdowns (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                target_date TEXT NOT NULL,
                subtitle TEXT DEFAULT '',
                active INTEGER DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS horizon_radar (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                blurb TEXT NOT NULL,
                location TEXT DEFAULT '',
                target_date TEXT NOT NULL,
                category_label TEXT DEFAULT 'ON THE HORIZON',
                badge_override TEXT DEFAULT '',
                active INTEGER DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )

        # Idempotent migration for existing databases created before due_date
        cols = {r[1] for r in conn.execute("PRAGMA table_info(notes)").fetchall()}
        if "due_date" not in cols:
            conn.execute("ALTER TABLE notes ADD COLUMN due_date TEXT DEFAULT ''")

        # Seed countdown once so the Frame looks warm on very first open
        cur = conn.execute("SELECT COUNT(*) FROM countdowns")
        if cur.fetchone()[0] == 0:
            today = dt.datetime.now(BERLIN).date()
            nikolaus = dt.date(today.year, 12, 6)
            if 0 <= (nikolaus - today).days <= 14:
                title, target, sub = "Nikolaus Morning", nikolaus.isoformat(), "Polish boots by the door"
            else:
                sat = today + dt.timedelta(days=(5 - today.weekday()) % 7 or 7)
                title, target, sub = "Weekend Adventure", sat.isoformat(), "Heidelberg & Odenwald"
            conn.execute(
                "INSERT INTO countdowns (title, target_date, subtitle, active) VALUES (?, ?, ?, 1)",
                (title, target, sub),
            )

        # Note: Horizon Radar seeds now live dynamically in homeos/interests.yaml + tv/watchlist.md!

        cur = conn.execute("SELECT COUNT(*) FROM notes")
        if cur.fetchone()[0] == 0:
            now_iso = dt.datetime.now(BERLIN).isoformat(timespec="seconds")
            conn.execute(
                """INSERT INTO notes (title, body, category, due_label, source, author, pinned, done, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, 1, 0, ?)""",
                (
                    "Welcome home — Habernthal is live",
                    "Tap the mic or camera on your phone to pin a Kita note, grocery item, or weekend idea here.",
                    "note",
                    "Today",
                    "system",
                    "Habernthal",
                    now_iso,
                ),
            )

        for k, v in (
            ("theme_mode", "auto"),
            ("live_channel", "remix"),
            ("frame_mode", "window"),
            ("explorer_offset", "0"),
            ("spark_offset", "0"),
            ("wonder_offset", "0"),
            ("family_name", "Habernthal"),
        ):
            conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v))

        conn.commit()
    finally:
        conn.close()


def read_settings() -> dict[str, str]:
    conn = get_db()
    try:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
        return {r["key"]: r["value"] for r in rows}
    finally:
        conn.close()


def set_setting(key: str, value: str) -> None:
    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        conn.commit()
    finally:
        conn.close()


def read_notes() -> list[dict[str, Any]]:
    conn = get_db()
    today = dt.datetime.now(BERLIN).date()
    try:
        rows = conn.execute(
            """SELECT id, title, body, category, due_date, due_label, source, author, image_url, pinned, done, created_at
               FROM notes
               ORDER BY done ASC, pinned DESC, id DESC
               LIMIT 24"""
        ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            if d.get("due_date"):
                # Preserve any trailing time range like "· 11:00-13:00" when refreshing the relative day label
                raw_lbl = d.get("due_label") or ""
                time_part = ""
                if "·" in raw_lbl:
                    tail = raw_lbl.rsplit("·", 1)[-1].strip()
                    if any(ch.isdigit() for ch in tail) and not any(m in tail.lower() for m in ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")):
                        time_part = tail
                d["due_label"] = format_due_label(d["due_date"], raw_lbl, time_hint=time_part, today=today)
            out.append(d)
        return out
    finally:
        conn.close()


def read_countdown() -> dict[str, Any]:
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT id, title, target_date, subtitle FROM countdowns WHERE active = 1 ORDER BY id DESC LIMIT 1"
        ).fetchone()
    finally:
        conn.close()

    today = dt.datetime.now(BERLIN).date()
    if not row:
        return {"title": "Weekend Adventure", "target_date": today.isoformat(), "subtitle": "", "sleeps": 0}
    try:
        target = dt.date.fromisoformat(row["target_date"])
        sleeps = max(0, (target - today).days)
    except ValueError:
        sleeps = 0
    return {
        "id": row["id"],
        "title": row["title"],
        "target_date": row["target_date"],
        "subtitle": row["subtitle"] or "",
        "sleeps": sleeps,
    }


def insert_note(
    *,
    title: str,
    body: str = "",
    category: str = "note",
    due_date: str = "",
    due_label: str = "",
    source: str = "text",
    author: str = "Home",
    image_url: str = "",
    pinned: int = 0,
) -> dict[str, Any]:
    now_iso = dt.datetime.now(BERLIN).isoformat(timespec="seconds")
    conn = get_db()
    try:
        cur = conn.execute(
            """INSERT INTO notes (title, body, category, due_date, due_label, source, author, image_url, pinned, done, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)""",
            (title, body, category, due_date, due_label, source, author, image_url, pinned, now_iso),
        )
        note_id = cur.lastrowid
        # Auto-dismiss the initial welcome placeholder once the family adds their first real drop
        if source != "system":
            conn.execute("DELETE FROM notes WHERE source = 'system'")
        conn.commit()
        row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
        return dict(row)
    finally:
        conn.close()


class ConnectionHub:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self.clients.discard(ws)

    async def broadcast(self, payload: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        raw = json.dumps(payload, ensure_ascii=False)
        for ws in list(self.clients):
            try:
                await ws.send_text(raw)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)


hub = ConnectionHub()


def read_radar() -> list[dict[str, Any]]:
    conn = get_db()
    try:
        rows = conn.execute(
            """SELECT id, title, blurb, location, target_date, category_label, badge_override
               FROM horizon_radar
               WHERE active = 1
               ORDER BY target_date ASC, id ASC"""
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def read_items() -> list[dict[str, Any]]:
    conn = get_db()
    try:
        rows = conn.execute(
            """SELECT id, kind, title, blurb, location, source, author, target_date, due_label,
                      image_url, url, tags_json, created_at
               FROM items
               WHERE active = 1
               ORDER BY id DESC
               LIMIT 24"""
        ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            try:
                d["tags"] = json.loads(d.pop("tags_json", "[]") or "[]")
            except Exception:
                d["tags"] = []
            out.append(d)
        return out
    finally:
        conn.close()


def insert_item(
    *,
    title: str,
    blurb: str = "",
    kind: str = "outing",
    location: str = "",
    source: str = "share",
    author: str = "Family",
    target_date: str = "",
    due_label: str = "",
    image_url: str = "",
    url: str = "",
    tags: list[str] | None = None,
) -> dict[str, Any]:
    now_iso = dt.datetime.now(BERLIN).isoformat(timespec="seconds")
    tags_json = json.dumps(tags or [], ensure_ascii=False)
    conn = get_db()
    try:
        cur = conn.execute(
            """INSERT INTO items (kind, title, blurb, location, source, author, target_date, due_label,
                                  image_url, url, tags_json, active, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)""",
            (kind, title, blurb, location, source, author, target_date, due_label, image_url, url, tags_json, now_iso),
        )
        item_id = cur.lastrowid
        conn.commit()
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        res = dict(row)
        res["tags"] = tags or []
        return res
    finally:
        conn.close()


async def build_state(force_feeds: bool = False) -> dict[str, Any]:
    trams, weather, kerala_weather, cricket, _ = await asyncio.gather(
        feeds.get_trams(force=force_feeds),
        feeds.get_weather(force=force_feeds),
        feeds.get_kerala_weather(force=force_feeds),
        get_cricket(force=force_feeds),
        discovery_engine.refresh_if_needed(force=force_feeds),
    )
    sky = await sky_engine.get_sky(weather)
    bus, telemetry = await asyncio.gather(
        asyncio.to_thread(get_bus_status),
        asyncio.to_thread(get_brain_telemetry),
    )
    radio = get_radio_status()
    settings = read_settings()
    exp_offset = int(settings.get("explorer_offset", "0") or 0)
    spark_offset = int(settings.get("spark_offset", "0") or 0)
    wonder_offset = int(settings.get("wonder_offset", "0") or 0)
    theme_mode = settings.get("theme_mode", "auto")
    live_channel = settings.get("live_channel", "remix")
    frame_mode = settings.get("frame_mode", "window")
    if frame_mode == "tape":
        frame_mode = "workbench"
    if frame_mode not in VALID_FRAME_MODES:
        frame_mode = "window"
    asyncio.create_task(livecam.refresh_youtube_ids_if_needed())

    now = dt.datetime.now(BERLIN)
    resolved_theme = theme_mode
    if theme_mode == "auto":
        # Smoothly switch to Twilight Ink after actual Dossenheim sunset or before sunrise
        resolved_theme = "day" if weather.get("is_day", True) and 6 <= now.hour < 19 else "twilight"

    radar_rows = read_radar()
    shared_items = read_items()
    local_cards = discovery_engine.get_local_cards()
    countdown = read_countdown()

    editorial = direct_editorial(
        now=now,
        local_cards=local_cards,
        radar_rows=radar_rows,
        shared_items=shared_items,
        trams=trams,
        weather=weather,
        sky=sky,
        bus=bus,
    )
    discovery_deck = editorial["deck"]
    if not discovery_deck:
        fb = feeds.pick_explorer(weather, exp_offset)
        discovery_deck = [
            {
                "id": fb["id"],
                "kind": "fallback",
                "eyebrow": "WEEKEND EXPLORER",
                "badge": fb["badge"].upper(),
                "tone": "upcoming",
                "title": fb["title"],
                "blurb": fb["blurb"],
                "footer": f"{fb['area']} · {fb['transit']}",
                "reason": editorial["phase_label"],
            }
        ]
        editorial["deck"] = discovery_deck
        editorial["hero"] = discovery_deck[0]

    wonder = build_wonder_payload(
        now=now,
        weather=weather,
        kerala_weather=kerala_weather,
        sky=sky,
        trams=trams,
        countdown=countdown,
        bus=bus,
        telemetry=telemetry,
        cricket=cricket,
        radio=radio,
        offset=wonder_offset,
    )

    return {
        "now": {
            "iso": now.isoformat(timespec="seconds"),
            "time": now.strftime("%H:%M"),
            "weekday": now.strftime("%A"),
            "date_label": now.strftime("%-d %B"),
            "greeting": (
                "Good morning" if 5 <= now.hour < 12
                else "Good afternoon" if 12 <= now.hour < 17
                else "Good evening"
            ),
        },
        "family_name": settings.get("family_name", "Habernthal"),
        "theme_mode": theme_mode,
        "resolved_theme": resolved_theme,
        "live_channel": live_channel,
        "frame_mode": frame_mode,
        "live_windows": livecam.build_live_payload(live_channel, is_day_local=bool(weather.get("is_day", True))),
        "trams": trams,
        "weather": weather,
        "kerala_weather": kerala_weather,
        "sky": sky,
        "cricket": cricket,
        "telemetry": telemetry,
        "radio": radio,
        "countdown": countdown,
        "explorer": feeds.pick_explorer(weather, exp_offset),
        "discovery": discovery_deck,
        "editorial": editorial,
        "wonder": wonder,
        "items": shared_items,
        "radar": radar_rows,
        "spark": feeds.pick_spark(spark_offset),
        "notes": read_notes(),
        "bus": bus,
        "ai": ai_status(),
    }


async def broadcast_state(event: str = "state", toast: str = "", highlight_id: int | None = None) -> dict[str, Any]:
    state = await build_state()
    await hub.broadcast(
        {
            "event": event,
            "toast": toast,
            "highlight_id": highlight_id,
            "state": state,
        }
    )
    return state


async def _background_ticker() -> None:
    """Keep all connected TV frames & phone apps ticking smoothly every 30 seconds."""
    while True:
        await asyncio.sleep(30)
        if hub.clients:
            try:
                await broadcast_state(event="tick")
            except Exception:
                pass


async def _nightly_curator() -> None:
    """03:00 Berlin nightly refresh (uses low-priority GPU gate slot so live drops are never blocked)."""
    last_run_day = ""
    while True:
        await asyncio.sleep(300)
        now = dt.datetime.now(BERLIN)
        day_key = now.date().isoformat()
        if now.hour == 3 and day_key != last_run_day:
            last_run_day = day_key
            try:
                await discovery_engine.refresh_if_needed(force=True)
            except Exception:
                pass


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    warmup_async()
    ticker = asyncio.create_task(_background_ticker())
    curator = asyncio.create_task(_nightly_curator())
    try:
        yield
    finally:
        ticker.cancel()
        curator.cancel()


app = FastAPI(title="Habernthal HomeOS", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
MEDIA_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/media", StaticFiles(directory=str(MEDIA_DIR)), name="media")


# --- Pages ---


@app.get("/", response_class=HTMLResponse)
async def root_page(request: Request):
    ua = (request.headers.get("user-agent") or "").lower()
    # Smartly open the ambient Frame on TV browsers; open standalone companion app on phones/laptops
    if any(k in ua for k in ("tv", "aftt", "smarttv", "googletv", "tizen", "webos", "tvwebbrowser")):
        return FileResponse(STATIC_DIR / "frame.html")
    return FileResponse(STATIC_DIR / "app.html")


@app.get("/frame", response_class=HTMLResponse)
async def frame_page():
    return FileResponse(STATIC_DIR / "frame.html")


@app.get("/door", response_class=HTMLResponse)
async def door_page():
    """Calm 15.6" front-door threshold lens (Line 5 + Doorway Gear + Shared Board + 1 Daily Spark)."""
    return FileResponse(STATIC_DIR / "frame.html")


@app.get("/app", response_class=HTMLResponse)
async def companion_page():
    return FileResponse(STATIC_DIR / "app.html")


@app.get("/manifest.webmanifest")
async def manifest_file():
    return FileResponse(
        STATIC_DIR / "manifest.webmanifest",
        media_type="application/manifest+json",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/sw.js")
async def service_worker_file():
    return FileResponse(
        STATIC_DIR / "sw.js",
        media_type="application/javascript",
        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"},
    )


# --- REST API ---


@app.get("/api/state")
async def api_state(refresh: bool = False):
    return await build_state(force_feeds=refresh)


class NoteCreate(BaseModel):
    text: str
    category: str | None = None
    author: str = "Home"
    due_label: str | None = None


@app.post("/api/notes")
async def api_create_note(payload: NoteCreate):
    raw = (payload.text or "").strip()
    if not raw:
        raise HTTPException(status_code=400, detail="Empty note")
    parsed = parse_note_text(raw, explicit_category=payload.category)
    note = insert_note(
        title=parsed["title"],
        body=parsed["body"],
        category=parsed["category"],
        due_date=parsed.get("due_date", ""),
        due_label=payload.due_label if payload.due_label is not None else parsed["due_label"],
        source="text",
        author=payload.author or "Home",
    )
    await broadcast_state(event="note_added", toast=note["title"], highlight_id=note["id"])
    return {"ok": True, "note": note}


@app.post("/api/notes/voice")
async def api_voice_note(
    audio: UploadFile = File(...),
    author: str = Form("Voice"),
):
    data = await audio.read()
    if not data or len(data) < 500:
        raise HTTPException(status_code=400, detail="Recording was too short — hold a second longer and try again.")

    suffix = Path(audio.filename or "voice.webm").suffix or ".webm"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(data)
        tmp_path = Path(tmp.name)

    try:
        result = await asyncio.to_thread(transcribe_audio_file, tmp_path)
    finally:
        tmp_path.unlink(missing_ok=True)

    transcript = (result.get("text") or "").strip()
    if not transcript:
        raise HTTPException(status_code=422, detail="Didn't catch any words — try speaking a little closer to the mic.")

    items = await asyncio.to_thread(parse_voice_smart, transcript)
    created: list[dict[str, Any]] = []
    for it in items:
        created.append(
            insert_note(
                title=it["title"],
                body=it["body"],
                category=it["category"],
                due_date=it.get("due_date", ""),
                due_label=it["due_label"],
                source="voice",
                author=author or "Voice",
            )
        )
    primary = created[0]
    toast_msg = f"🎙️ {primary['title']}" if len(created) == 1 else f"🎙️ Added {len(created)} cards: {primary['title']}"
    await broadcast_state(event="note_added", toast=toast_msg, highlight_id=primary["id"])
    return {
        "ok": True,
        "transcript": transcript,
        "language": result.get("language", "en"),
        "note": primary,
        "notes": created,
    }


@app.post("/api/notes/photo")
async def api_photo_note(
    photo: UploadFile = File(...),
    caption: str = Form(""),
    author: str = Form("Photo"),
):
    data = await photo.read()
    if not data:
        raise HTTPException(status_code=400, detail="Empty image")

    suffix = Path(photo.filename or "flyer.jpg").suffix or ".jpg"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(data)
        tmp_path = Path(tmp.name)

    thumb_name = f"drop_{dt.datetime.now(BERLIN).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}.jpg"
    try:
        res = await asyncio.to_thread(extract_photo_notes, tmp_path, thumb_name, caption)
    finally:
        tmp_path.unlink(missing_ok=True)

    created: list[dict[str, Any]] = []
    for idx, it in enumerate(res["items"]):
        created.append(
            insert_note(
                title=it["title"],
                body=it["body"],
                category=it["category"],
                due_date=it.get("due_date", ""),
                due_label=it["due_label"],
                source="photo",
                author=author or "Photo",
                image_url=res["image_url"] if idx == 0 else "",
            )
        )
    primary = created[0]
    toast_msg = f"📷 {primary['title']}" if len(created) == 1 else f"📷 Read {len(created)} items from photo"
    await broadcast_state(event="note_added", toast=toast_msg, highlight_id=primary["id"])
    return {"ok": True, "engine": res.get("engine"), "note": primary, "notes": created}


class NotePatch(BaseModel):
    done: bool | None = None
    pinned: bool | None = None


@app.patch("/api/notes/{note_id}")
async def api_patch_note(note_id: int, patch: NotePatch):
    conn = get_db()
    try:
        if patch.done is not None:
            conn.execute("UPDATE notes SET done = ? WHERE id = ?", (1 if patch.done else 0, note_id))
        if patch.pinned is not None:
            conn.execute("UPDATE notes SET pinned = ? WHERE id = ?", (1 if patch.pinned else 0, note_id))
        conn.commit()
    finally:
        conn.close()
    await broadcast_state(event="state")
    return {"ok": True}


@app.delete("/api/notes/{note_id}")
async def api_delete_note(note_id: int):
    conn = get_db()
    try:
        conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
        conn.commit()
    finally:
        conn.close()
    await broadcast_state(event="state")
    return {"ok": True}


class CountdownUpdate(BaseModel):
    title: str
    target_date: str
    subtitle: str = ""


@app.post("/api/countdown")
async def api_set_countdown(payload: CountdownUpdate):
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=400, detail="Title required")
    try:
        dt.date.fromisoformat(payload.target_date)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date (use YYYY-MM-DD)")

    conn = get_db()
    try:
        conn.execute("UPDATE countdowns SET active = 0")
        conn.execute(
            "INSERT INTO countdowns (title, target_date, subtitle, active) VALUES (?, ?, ?, 1)",
            (title, payload.target_date, payload.subtitle.strip()),
        )
        conn.commit()
    finally:
        conn.close()
    await broadcast_state(event="state", toast=f"🌙 {title}")
    return {"ok": True, "countdown": read_countdown()}


class RadarCreate(BaseModel):
    title: str
    blurb: str = ""
    location: str = ""
    target_date: str
    category_label: str = "ON THE HORIZON"
    badge_override: str = ""


@app.post("/api/radar")
async def api_add_radar(payload: RadarCreate):
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=400, detail="Title required")
    try:
        dt.date.fromisoformat(payload.target_date)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date (use YYYY-MM-DD)")

    conn = get_db()
    try:
        conn.execute(
            """INSERT INTO horizon_radar (title, blurb, location, target_date, category_label, badge_override, active)
               VALUES (?, ?, ?, ?, ?, ?, 1)""",
            (
                title,
                payload.blurb.strip(),
                payload.location.strip(),
                payload.target_date,
                (payload.category_label or "ON THE HORIZON").strip().upper(),
                payload.badge_override.strip().upper(),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    await broadcast_state(event="state", toast=f"✨ On the horizon: {title}")
    return {"ok": True, "radar": read_radar()}


@app.delete("/api/radar/{radar_id}")
async def api_delete_radar(radar_id: int):
    conn = get_db()
    try:
        conn.execute("DELETE FROM horizon_radar WHERE id = ?", (radar_id,))
        conn.commit()
    finally:
        conn.close()
    await broadcast_state(event="state")
    return {"ok": True}


@app.post("/api/explorer/next")
async def api_next_explorer():
    settings = read_settings()
    cur = int(settings.get("explorer_offset", "0") or 0)
    set_setting("explorer_offset", str(cur + 1))
    state = await broadcast_state(event="explorer_changed")
    return {"ok": True, "explorer": state["explorer"]}


@app.post("/api/spark/next")
async def api_next_spark():
    settings = read_settings()
    cur = int(settings.get("spark_offset", "0") or 0)
    set_setting("spark_offset", str(cur + 1))
    state = await broadcast_state(event="state")
    return {"ok": True, "spark": state["spark"]}


@app.post("/api/wonder/next")
async def api_next_wonder():
    settings = read_settings()
    cur = int(settings.get("wonder_offset", "0") or 0)
    set_setting("wonder_offset", str(cur + 1))
    state = await broadcast_state(event="wonder_changed", toast="Next line dealt")
    return {"ok": True, "wonder": state["wonder"]}


class SettingsUpdate(BaseModel):
    theme_mode: str | None = None
    live_channel: str | None = None
    frame_mode: str | None = None


_MODE_LABELS = {
    "window": "CH 01 · Window",
    "plate": "CH 02 · Poster Plate",
    "observatory": "CH 03 · Observatory",
    "workbench": "CH 04 · Signal Bench",
    "tape": "CH 04 · Signal Bench",
    "cricket": "CH 05 · Pavanai Board",
    "drift": "Slow Drift",
}


@app.post("/api/settings")
async def api_update_settings(payload: SettingsUpdate):
    toast = ""
    if payload.theme_mode in ("auto", "day", "twilight"):
        set_setting("theme_mode", payload.theme_mode)
    if payload.live_channel in VALID_CHANNEL_SETTINGS:
        set_setting("live_channel", payload.live_channel)
        toast = f"Live window: {payload.live_channel}"
    if payload.frame_mode in VALID_FRAME_MODES:
        normalized = "workbench" if payload.frame_mode == "tape" else payload.frame_mode
        set_setting("frame_mode", normalized)
        toast = _MODE_LABELS.get(normalized, normalized)
    state = await broadcast_state(event="state", toast=toast)
    return {
        "ok": True,
        "theme_mode": state["theme_mode"],
        "resolved_theme": state["resolved_theme"],
        "live_channel": state["live_channel"],
        "frame_mode": state["frame_mode"],
    }


class RadioStatusUpdate(BaseModel):
    connected: bool = True
    playing: bool = False
    station: str = ""
    stream_name: str = ""
    rssi: int | None = None
    volume: int | None = None


@app.post("/api/radio/status")
async def api_radio_status(payload: RadioStatusUpdate):
    """Receive live status heartbeats from the Muse M-152 RC ESP32-S3 cassette deck."""
    radio = update_radio_status(payload.model_dump())
    await broadcast_state(event="radio_changed")
    return {"ok": True, "radio": radio}


@app.post("/internal/transcribe")
async def internal_transcribe(request: Request, audio: UploadFile = File(...)):
    """Localhost-only shared Whisper endpoint for wrist-hub.service (prevents loading 2 Whisper models on 8 GB RAM)."""
    host = (request.client.host if request.client else "") or ""
    if host not in ("127.0.0.1", "::1", "localhost"):
        raise HTTPException(status_code=403, detail="Localhost only")
    data = await audio.read()
    if not data or len(data) < 300:
        raise HTTPException(status_code=400, detail="Audio too short")
    suffix = Path(audio.filename or "clip.wav").suffix or ".wav"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(data)
        tmp_path = Path(tmp.name)
    try:
        result = await asyncio.to_thread(transcribe_audio_file, tmp_path)
    finally:
        tmp_path.unlink(missing_ok=True)
    return {"ok": True, **result}


async def _ingest_share(
    *,
    title: str = "",
    text: str = "",
    url: str = "",
    author: str = "Family",
    photo: UploadFile | None = None,
) -> dict[str, Any]:
    tmp_path: Path | None = None
    thumb_name = ""
    try:
        if photo is not None:
            raw = await photo.read()
            if raw:
                suffix = Path(photo.filename or "share.jpg").suffix or ".jpg"
                with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                    tmp.write(raw)
                    tmp_path = Path(tmp.name)
                thumb_name = f"share_{dt.datetime.now(BERLIN).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}.jpg"

        parsed = await asyncio.to_thread(
            extract_shared_item,
            title=title,
            text=text,
            url=url,
            image_path=tmp_path,
            thumb_name=thumb_name,
        )
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)

    item = insert_item(
        title=parsed["title"],
        blurb=parsed["blurb"],
        kind=parsed["kind"],
        location=parsed["location"],
        source="share",
        author=author or "Family",
        target_date=parsed["target_date"],
        due_label=parsed["due_label"],
        image_url=parsed["image_url"],
        url=parsed["url"],
        tags=parsed["tags"],
    )

    # Mirror actionable household items (Kita / shopping / reminders) onto the Shared Board too
    if parsed["kind"] in ("kita", "shopping", "note"):
        insert_note(
            title=parsed["title"],
            body=parsed["blurb"],
            category=parsed["kind"],
            due_label=parsed["due_label"],
            source="share",
            author=author or "Family",
            image_url=parsed["image_url"],
        )

    await broadcast_state(event="item_shared", toast=f"✨ Shared: {item['title']}")
    return {"ok": True, "engine": parsed.get("engine"), "item": item}


@app.post("/share")
async def pwa_share_target(
    title: str = Form(""),
    text: str = Form(""),
    url: str = Form(""),
    author: str = Form("Family"),
    photo: UploadFile | None = File(None),
):
    """PWA Web Share Target receiver (Android/Chrome 'Share -> Habernthal')."""
    await _ingest_share(title=title, text=text, url=url, author=author, photo=photo)
    return RedirectResponse(url="/app?shared=1", status_code=303)


class SharePayload(BaseModel):
    title: str = ""
    text: str = ""
    url: str = ""
    author: str = "Family"


@app.post("/api/share")
async def api_share_item(payload: SharePayload):
    """JSON 1-tap Share endpoint for iOS Shortcuts, Telegram bridge, or /app quick-link drop."""
    if not (payload.title.strip() or payload.text.strip() or payload.url.strip()):
        raise HTTPException(status_code=400, detail="Provide title, text, or url")
    return await _ingest_share(
        title=payload.title,
        text=payload.text,
        url=payload.url,
        author=payload.author,
    )


@app.delete("/api/items/{item_id}")
async def api_delete_item(item_id: int):
    conn = get_db()
    try:
        conn.execute("UPDATE items SET active = 0 WHERE id = ?", (item_id,))
        conn.commit()
    finally:
        conn.close()
    await broadcast_state(event="state")
    return {"ok": True}


@app.get("/api/bus")
async def api_bus_status():
    """Live two-process hardware bus status (wrist-hub BLE + persistent TCL TV TLS + AI gate)."""
    bus = await asyncio.to_thread(get_bus_status, 2.0)
    return {"ok": True, "bus": bus, "ai": ai_status()}


class MetricsPullRequest(BaseModel):
    hours: int = 24
    out: str = ""


@app.post("/api/watch/metrics")
async def api_pull_watch_metrics(payload: MetricsPullRequest):
    """Trigger a non-disruptive Fastrack watch biometric pull inside wrist-hub (no daemon restart)."""
    res = await asyncio.to_thread(pull_watch_metrics, payload.hours, payload.out)
    return res


@app.post("/api/tv/frame")
async def api_open_on_tv():
    """Wake the 55" TCL Google TV via wrist-hub's persistent TLS bridge and open Habernthal Frame."""
    def _launch() -> dict[str, Any]:
        logs: list[str] = []
        # 1. Prefer wrist-hub's persistent <20ms TLS bridge over spawning tvctl
        wake_res = tv_wake(timeout=14.0)
        if wake_res.get("ok"):
            logs.append(f"wrist-hub TLS wake ok ({wake_res.get('app') or 'awake'})")
        elif TVCTL_BIN.exists():
            p = subprocess.run([str(TVCTL_BIN), "on"], capture_output=True, text=True, timeout=12)
            logs.append((p.stdout or p.stderr).strip())

        if not TV_ADB_PY.exists():
            return {"ok": False, "detail": "tv_adb.py not found on habernthal", "logs": logs}
        py_bin = Path("/home/govind/.local/share/tcl-tv-control/.venv/bin/python")
        adb_cmd = [str(py_bin), str(TV_ADB_PY)] if py_bin.exists() else [str(TV_ADB_PY)]

        # Wake from Android TV Ambient screensaver if active
        subprocess.run([*adb_cmd, "shell", "input", "keyevent", "KEYCODE_WAKEUP"], capture_output=True, text=True, timeout=10)

        # 2. Prefer our native DreamService/WebView appliance APK if installed; else TV Bro cleanly
        chk = subprocess.run([*adb_cmd, "shell", f"pm path {TV_NATIVE_PKG}"], capture_output=True, text=True, timeout=8)
        if chk.returncode == 0 and "package:" in (chk.stdout or ""):
            p_apk = subprocess.run(
                [*adb_cmd, "shell", f"am start -n {TV_NATIVE_PKG}/.FrameActivity"],
                capture_output=True,
                text=True,
                timeout=12,
            )
            logs.append((p_apk.stdout or p_apk.stderr).strip())
            return {"ok": p_apk.returncode == 0, "shell": TV_NATIVE_PKG, "url": TV_FRAME_URL, "logs": logs}

        subprocess.run([*adb_cmd, "shell", "am", "force-stop", "com.phlox.tvwebbrowser"], capture_output=True, text=True, timeout=10)
        fresh_url = f"{TV_FRAME_URL}?v={int(time.time())}"
        p2 = subprocess.run(
            [*adb_cmd, "url", fresh_url],
            capture_output=True,
            text=True,
            timeout=18,
        )
        out = (p2.stdout or p2.stderr).strip()
        logs.append(out)
        ok = p2.returncode == 0
        return {"ok": ok, "shell": "tvwebbrowser", "url": fresh_url, "logs": logs}

    try:
        res = await asyncio.to_thread(_launch)
    except Exception as exc:
        return JSONResponse({"ok": False, "detail": str(exc)}, status_code=200)
    return res


@app.get("/api/livecam/{cam_id}/poster.jpg")
async def api_livecam_poster(cam_id: str):
    try:
        data = await livecam.get_poster(cam_id)
        return Response(content=data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})
    except KeyError:
        raise HTTPException(status_code=404, detail="Unknown camera")
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.get("/api/livecam/{cam_id}/live.jpg")
async def api_livecam_live_frame(cam_id: str):
    try:
        data = await livecam.get_live_frame(cam_id)
        return Response(content=data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})
    except KeyError:
        raise HTTPException(status_code=404, detail="Unknown camera")
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.get("/api/livecam/{cam_id}/stream.m3u8")
async def api_livecam_m3u8(cam_id: str):
    try:
        text = await livecam.get_media_playlist(cam_id)
        return Response(
            content=text,
            media_type="application/vnd.apple.mpegurl",
            headers={"Cache-Control": "no-store"},
        )
    except KeyError:
        raise HTTPException(status_code=404, detail="Unknown camera")
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.get("/api/livecam/{cam_id}/seg/{seg_id}")
async def api_livecam_segment(cam_id: str, seg_id: str):
    data = await livecam.get_segment(seg_id, cam_id=cam_id)
    if not data:
        raise HTTPException(status_code=404, detail="Segment expired")
    return Response(content=data, media_type="video/mp2t", headers={"Cache-Control": "public, max-age=30"})


@app.get("/api/livecam/altebruecke.jpg")
async def api_livecam_alte():
    try:
        data = await livecam.get_alte_bruecke()
        return Response(content=data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await hub.connect(ws)
    try:
        initial = await build_state()
        await ws.send_text(json.dumps({"event": "init", "state": initial}, ensure_ascii=False))
        while True:
            # Keepalive / optional ping from client
            msg = await ws.receive_text()
            if msg == "ping":
                await ws.send_text(json.dumps({"event": "pong"}))
    except WebSocketDisconnect:
        hub.disconnect(ws)
    except Exception:
        hub.disconnect(ws)
