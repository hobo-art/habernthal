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
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from services.ai import ai_status, extract_photo_notes, parse_note_text, parse_voice_smart, transcribe_audio_file, warmup_async
from services.discovery import DiscoveryEngine
from services.feeds import BERLIN, FeedCache
from services.livecam import LiveCamProxy
from services.sky import SkyEngine

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
DB_PATH = Path(os.environ.get("HOMEOS_DB_PATH", "/srv/homeos/db/homeos.sqlite"))
MEDIA_DIR = Path(os.environ.get("HOMEOS_MEDIA_DIR", "/srv/homeos/media"))
TVCTL_BIN = Path.home() / ".local" / "bin" / "tvctl"
TV_ADB_PY = Path.home() / "habernthal" / "tv" / "tv_adb.py"
TV_FRAME_URL = os.environ.get("HOMEOS_TV_FRAME_URL", "http://192.168.0.56:8080/frame")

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
                due_label TEXT DEFAULT '',
                source TEXT DEFAULT 'text',
                author TEXT DEFAULT 'Home',
                image_url TEXT DEFAULT '',
                pinned INTEGER DEFAULT 0,
                done INTEGER DEFAULT 0,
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

        # Seed thoughtful defaults once so the Frame looks warm on very first open
        cur = conn.execute("SELECT COUNT(*) FROM countdowns")
        if cur.fetchone()[0] == 0:
            today = dt.datetime.now(BERLIN).date()
            # If before Dec 6, Nikolaus Morning is right around the corner!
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

        cur = conn.execute("SELECT COUNT(*) FROM horizon_radar")
        if cur.fetchone()[0] == 0:
            radar_seeds = [
                (
                    "Harry Potter Weihnachtsmarkt · Munich",
                    "World's first official HBO Max pop-up: Hogwarts Express, Sorting Hat & free LEGO mini-wand. Free entry, cashless.",
                    "Praterinsel, Munich · Arrive 12:00 via Ludwigsbrücke",
                    "2026-12-06",
                    "SPECIAL POP-UP",
                    "FINAL WEEKEND",
                ),
                (
                    "Dune: Part Three (Denis Villeneuve)",
                    "Opens in Germany Thu Dec 17 (a day ahead of US!) · Early fan previews Dec 15–16 · FSK 12, 151 min.",
                    "Heidelberg / Mannheim IMAX · Book seats early",
                    "2026-12-17",
                    "CINEMA RADAR",
                    "",
                ),
                (
                    "Harry Potter HBO Series Premiere",
                    "Season 1 (Philosopher's Stone) debuts Christmas Day on HBO Max — cozy winter family watch.",
                    "Living Room 55\" TCL · Dec 25",
                    "2026-12-25",
                    "ON THE HORIZON",
                    "",
                ),
            ]
            conn.executemany(
                """INSERT INTO horizon_radar (title, blurb, location, target_date, category_label, badge_override, active)
                   VALUES (?, ?, ?, ?, ?, ?, 1)""",
                radar_seeds,
            )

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
            ("explorer_offset", "0"),
            ("spark_offset", "0"),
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
    try:
        rows = conn.execute(
            """SELECT id, title, body, category, due_label, source, author, image_url, pinned, done, created_at
               FROM notes
               ORDER BY done ASC, pinned DESC, id DESC
               LIMIT 24"""
        ).fetchall()
        return [dict(r) for r in rows]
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
            """INSERT INTO notes (title, body, category, due_label, source, author, image_url, pinned, done, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)""",
            (title, body, category, due_label, source, author, image_url, pinned, now_iso),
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


async def build_state(force_feeds: bool = False) -> dict[str, Any]:
    trams, weather, _ = await asyncio.gather(
        feeds.get_trams(force=force_feeds),
        feeds.get_weather(force=force_feeds),
        discovery_engine.refresh_if_needed(force=force_feeds),
    )
    sky = await sky_engine.get_sky(weather)
    settings = read_settings()
    exp_offset = int(settings.get("explorer_offset", "0") or 0)
    spark_offset = int(settings.get("spark_offset", "0") or 0)
    theme_mode = settings.get("theme_mode", "auto")

    now = dt.datetime.now(BERLIN)
    resolved_theme = theme_mode
    if theme_mode == "auto":
        # Smoothly switch to Twilight Ink after actual Dossenheim sunset or before sunrise
        resolved_theme = "day" if weather.get("is_day", True) and 6 <= now.hour < 19 else "twilight"

    radar_rows = read_radar()
    discovery_deck = discovery_engine.build_deck(radar_rows)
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
            }
        ]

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
        "trams": trams,
        "weather": weather,
        "sky": sky,
        "countdown": read_countdown(),
        "explorer": feeds.pick_explorer(weather, exp_offset),
        "discovery": discovery_deck,
        "radar": radar_rows,
        "spark": feeds.pick_spark(spark_offset),
        "notes": read_notes(),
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


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    warmup_async()
    ticker = asyncio.create_task(_background_ticker())
    try:
        yield
    finally:
        ticker.cancel()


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


@app.get("/app", response_class=HTMLResponse)
async def companion_page():
    return FileResponse(STATIC_DIR / "app.html")


@app.get("/manifest.webmanifest")
async def manifest_file():
    return FileResponse(STATIC_DIR / "manifest.webmanifest", media_type="application/manifest+json")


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


class SettingsUpdate(BaseModel):
    theme_mode: str | None = None


@app.post("/api/settings")
async def api_update_settings(payload: SettingsUpdate):
    if payload.theme_mode in ("auto", "day", "twilight"):
        set_setting("theme_mode", payload.theme_mode)
    state = await broadcast_state(event="state")
    return {"ok": True, "theme_mode": state["theme_mode"], "resolved_theme": state["resolved_theme"]}


@app.post("/api/tv/frame")
async def api_open_on_tv():
    """Wake the 55" TCL Google TV (if asleep) and open the Habernthal Ambient Frame via ADB."""
    def _launch() -> dict[str, Any]:
        logs: list[str] = []
        if TVCTL_BIN.exists():
            # Wake TV cleanly if it's in networked standby
            p = subprocess.run([str(TVCTL_BIN), "on"], capture_output=True, text=True, timeout=12)
            logs.append((p.stdout or p.stderr).strip())
        if not TV_ADB_PY.exists():
            return {"ok": False, "detail": "tv_adb.py not found on habernthal", "logs": logs}
        py_bin = Path("/home/govind/.local/share/tcl-tv-control/.venv/bin/python")
        adb_cmd = [str(py_bin), str(TV_ADB_PY)] if py_bin.exists() else [str(TV_ADB_PY)]
        # Wake from Android TV Ambient screensaver if active, then force-reload TV Bro cleanly
        subprocess.run([*adb_cmd, "shell", "input", "keyevent", "KEYCODE_WAKEUP"], capture_output=True, text=True, timeout=10)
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
        return {"ok": ok, "url": fresh_url, "logs": logs}

    try:
        res = await asyncio.to_thread(_launch)
    except Exception as exc:
        return JSONResponse({"ok": False, "detail": str(exc)}, status_code=200)
    return res


@app.get("/api/livecam/heidelberg/poster.jpg")
async def api_livecam_poster():
    try:
        data = await livecam.get_poster()
        return Response(content=data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.get("/api/livecam/heidelberg/stream.m3u8")
async def api_livecam_m3u8():
    try:
        text = await livecam.get_media_playlist()
        return Response(
            content=text,
            media_type="application/vnd.apple.mpegurl",
            headers={"Cache-Control": "no-store"},
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.get("/api/livecam/heidelberg/seg/{seg_id}")
async def api_livecam_segment(seg_id: str):
    data = await livecam.get_segment(seg_id)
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
