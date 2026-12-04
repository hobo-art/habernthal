"""100% Local AI engines for Habernthal HomeOS (zero cloud required).

- Local Voice Drop: faster-whisper (int8 on Ryzen 5 5500U, auto EN/DE)
- Local Vision & Smart Parsing (when Ollama + GTX 1650 are active):
    qwen2.5vl:3b reads handwritten calendars, German Kita flyers, and splits
    rambling voice notes into clean dated cards (~2-4s on GTX 1650, auto-unloads after 5m)
- Instant Fallback (zero GPU required): RapidOCR + smart bilingual EN/DE parser
"""
from __future__ import annotations

import base64
import datetime as dt
import heapq
import json
import os
import re
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

# Avoid HF Xet transfer stalls behind IPv6/DS-Lite routers
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

from PIL import Image, ImageOps

BERLIN = ZoneInfo("Europe/Berlin")
MEDIA_DIR = Path(os.environ.get("HOMEOS_MEDIA_DIR", "/srv/homeos/media"))
WHISPER_MODEL_NAME = os.environ.get("HOMEOS_WHISPER_MODEL", "small")
WHISPER_CACHE_DIR = Path(os.environ.get("HOMEOS_MODELS_DIR", "/srv/homeos/models"))
OLLAMA_URL = os.environ.get("HOMEOS_OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_VISION_MODEL = os.environ.get("HOMEOS_VISION_MODEL", "qwen2.5vl:3b")

_whisper_lock = threading.Lock()
_whisper_model: Any = None
_whisper_status: str = "cold"  # cold | loading | ready | error

_ocr_lock = threading.Lock()
_ocr_engine: Any = None


class _PriorityGate:
    """Strict 1-in-flight GPU gate for the GTX 1650 (4 GB VRAM).

    priority=0: interactive user voice / photo / share drops
    priority=1: background discovery translation / 03:00 nightly curation
    """

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._busy = False
        self._seq = 0
        self._waiters: list[tuple[int, int, threading.Event]] = []
        self._active_label = ""
        self._total_calls = 0

    def acquire(self, priority: int = 0, label: str = "interactive", timeout: float = 60.0) -> bool:
        with self._cond:
            if not self._busy and not self._waiters:
                self._busy = True
                self._active_label = label
                self._total_calls += 1
                return True
            self._seq += 1
            ev = threading.Event()
            entry = (priority, self._seq, ev)
            heapq.heappush(self._waiters, entry)

        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                with self._cond:
                    try:
                        self._waiters.remove(entry)
                        heapq.heapify(self._waiters)
                    except ValueError:
                        pass
                return False
            if ev.wait(timeout=min(remaining, 0.25)):
                with self._cond:
                    self._active_label = label
                    self._total_calls += 1
                return True

    def release(self) -> None:
        with self._cond:
            if self._waiters:
                _, _, nxt = heapq.heappop(self._waiters)
                nxt.set()
            else:
                self._busy = False
                self._active_label = ""

    def snapshot(self) -> dict[str, Any]:
        with self._cond:
            return {
                "busy": self._busy,
                "active": self._active_label or None,
                "queued": len(self._waiters),
                "total_calls": self._total_calls,
            }


gpu_gate = _PriorityGate()


def _ollama_models() -> list[str]:
    try:
        with urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=1.5) as r:
            data = json.loads(r.read())
        return [m.get("name", "") for m in data.get("models", [])]
    except Exception:
        return []


def _has_vision_llm() -> str | None:
    models = _ollama_models()
    if not models:
        return None
    for m in models:
        if m == OLLAMA_VISION_MODEL or m.startswith(OLLAMA_VISION_MODEL.split(":")[0]):
            return m
    return None


def ai_status() -> dict[str, Any]:
    vision = _has_vision_llm()
    return {
        "whisper_model": WHISPER_MODEL_NAME,
        "whisper_state": _whisper_status,
        "ocr_ready": _ocr_engine is not None,
        "ocr_mode": "lazy-fallback",
        "vision_llm": vision,
        "gpu_gate": gpu_gate.snapshot(),
    }


def _get_whisper() -> Any:
    global _whisper_model, _whisper_status
    if _whisper_model is not None:
        return _whisper_model
    with _whisper_lock:
        if _whisper_model is not None:
            return _whisper_model
        _whisper_status = "loading"
        try:
            WHISPER_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            from faster_whisper import WhisperModel

            _whisper_model = WhisperModel(
                WHISPER_MODEL_NAME,
                device="cpu",
                compute_type="int8",
                cpu_threads=6,
                download_root=str(WHISPER_CACHE_DIR),
            )
            _whisper_status = "ready"
        except Exception:
            _whisper_status = "error"
            raise
    return _whisper_model


def warmup_async() -> None:
    """Pre-load the single shared faster-whisper model (RapidOCR stays strictly lazy to protect 8 GB RAM)."""
    def _run() -> None:
        try:
            _get_whisper()
        except Exception:
            pass

    t = threading.Thread(target=_run, daemon=True, name="homeos-ai-warmup")
    t.start()


def _get_ocr() -> Any:
    global _ocr_engine
    if _ocr_engine is not None:
        return _ocr_engine
    with _ocr_lock:
        if _ocr_engine is not None:
            return _ocr_engine
        from rapidocr_onnxruntime import RapidOCR

        _ocr_engine = RapidOCR()
    return _ocr_engine


def _call_ollama_json(
    model: str,
    prompt: str,
    image_b64: str | None = None,
    timeout: float = 45.0,
    *,
    priority: int = 0,
    label: str = "interactive",
) -> dict[str, Any] | None:
    """Serialized GTX 1650 Ollama JSON call (priority 0 = interactive, 1 = background curation)."""
    if not gpu_gate.acquire(priority=priority, label=label, timeout=timeout):
        return None
    try:
        msg: dict[str, Any] = {"role": "user", "content": prompt}
        if image_b64:
            msg["images"] = [image_b64]
        payload = {
            "model": model,
            "messages": [msg],
            "stream": False,
            "format": "json",
            "keep_alive": "5m",
            "options": {"temperature": 0.15, "num_ctx": 2048},
        }
        req = urllib.request.Request(
            f"{OLLAMA_URL}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = json.loads(r.read())
        content = raw.get("message", {}).get("content", "").strip()
        if not content:
            return None
        return json.loads(content)
    except Exception:
        return None
    finally:
        gpu_gate.release()


_WEEKDAY_MAP = {
    "monday": 0, "montag": 0,
    "tuesday": 1, "dienstag": 1,
    "wednesday": 2, "mittwoch": 2,
    "thursday": 3, "donnerstag": 3,
    "friday": 4, "freitag": 4,
    "saturday": 5, "samstag": 5,
    "sunday": 6, "sonntag": 6,
}

_CLEAN_CMD_RE = re.compile(
    r"^(?:hey\s+habernthal[,.\s!]*|habernthal[,.\s!]*|"
    r"(?:please\s+)?(?:add|schedule|put|set|book|note|create)\s+(?:an?\s+)?|"
    r"(?:please\s+)?remind\s+(?:us|me)\s+(?:to\s+)?|"
    r"(?:don'?t\s+forget\s+(?:to\s+)?)|"
    r"(?:remember\s+(?:to\s+)?)|"
    r"(?:erinnere\s+(?:uns|mich)\s+(?:daran\s+)?)|"
    r"(?:bitte\s+(?:füge\s+hinzu|notiere|plane)\s+)|"
    r"(?:bitte\s+))\s*",
    re.I,
)


def resolve_relative_date(text: str, today: dt.date | None = None) -> dt.date | None:
    """Deterministically resolve English/German relative dates (checking 'day after tomorrow' BEFORE 'tomorrow')."""
    if not text:
        return None
    base = today or dt.datetime.now(BERLIN).date()
    low = text.lower()
    if re.search(r"\b(day\s+after\s+tomorrow|übermorgen|uebermorgen)\b", low):
        return base + dt.timedelta(days=2)
    if re.search(r"\b(tomorrow|morgen)\b", low):
        return base + dt.timedelta(days=1)
    if re.search(r"\b(today|heute|tonight|heute\s*abend)\b", low):
        return base
    m_date = re.search(r"\b(\d{1,2})\.(\d{1,2})\.(\d{2,4})?\b", low)
    if m_date:
        day, month = int(m_date.group(1)), int(m_date.group(2))
        yr_raw = m_date.group(3)
        year = base.year if not yr_raw else (2000 + int(yr_raw) if len(yr_raw) == 2 else int(yr_raw))
        try:
            cand = dt.date(year, month, day)
            if not yr_raw and cand < base - dt.timedelta(days=7):
                cand = dt.date(year + 1, month, day)
            return cand
        except ValueError:
            pass
    for name, wd in _WEEKDAY_MAP.items():
        if re.search(rf"\b{name}\b", low):
            delta = (wd - base.weekday()) % 7
            if delta == 0:
                delta = 7
            return base + dt.timedelta(days=delta)
    return None


def format_due_label(
    due_date: str | None,
    fallback: str = "",
    *,
    time_hint: str = "",
    today: dt.date | None = None,
) -> str:
    """Compute a live, self-updating human badge from an ISO due_date (so 'Tomorrow' becomes 'Today' automatically)."""
    base = today or dt.datetime.now(BERLIN).date()
    hint = (time_hint or "").strip()
    if due_date:
        try:
            target = dt.date.fromisoformat(due_date.strip())
            delta = (target - base).days
            if delta == 0:
                day_str = "Today"
            elif delta == 1:
                day_str = f"Tomorrow · {target.strftime('%a')}"
            elif 2 <= delta <= 6:
                day_str = target.strftime("%a, %-d %b")
            elif delta > 6:
                day_str = target.strftime("%-d %b")
            elif delta == -1:
                day_str = "Yesterday"
            else:
                day_str = target.strftime("Past · %-d %b")
            return f"{day_str} · {hint}" if hint else day_str
        except ValueError:
            pass
    return (fallback or "").strip()


def _clean_event_title(title: str) -> str:
    t = _CLEAN_CMD_RE.sub("", (title or "").strip()).strip()
    if t:
        t = t[0].upper() + t[1:]
    return t[:95]


def _extract_clause_near(title: str, transcript: str) -> str:
    """Return the sentence/clause of transcript that contains the item's key word(s)."""
    if not transcript:
        return ""
    clauses = [c.strip() for c in re.split(r"[.!?\n]+|,\s*(?:and|und)\s+|\b(?:and also|und auch)\b", transcript, flags=re.I) if c.strip()]
    if len(clauses) <= 1:
        return transcript
    words = [w.lower() for w in re.findall(r"[A-Za-zÄÖÜäöüß]{3,}", title)]
    for cl in clauses:
        low = cl.lower()
        if any(w in low for w in words):
            return cl
    return ""


def _normalize_llm_items(
    data: dict[str, Any] | None,
    *,
    today: dt.date | None = None,
    transcript: str = "",
) -> list[dict[str, str]]:
    if not isinstance(data, dict):
        return []
    raw_items = data.get("items")
    if not isinstance(raw_items, list):
        return []
    base = today or dt.datetime.now(BERLIN).date()
    out: list[dict[str, str]] = []
    for it in raw_items[:5]:
        if not isinstance(it, dict):
            continue
        title = _clean_event_title(str(it.get("title") or ""))
        if not title:
            continue
        body = str(it.get("body") or "").strip()[:200]
        cat = str(it.get("category") or "note").strip().lower()
        if cat not in ("kita", "shopping", "plan", "note"):
            cat = "note"

        due_date = str(it.get("due_date") or "").strip()
        if due_date:
            try:
                dt.date.fromisoformat(due_date)
            except ValueError:
                due_date = ""

        # Deterministic guard: check item text + matching clause in original transcript
        clause = _extract_clause_near(title, transcript)
        combined_item = f"{title} {body} {it.get('due_label') or ''} {clause}"
        det_date = resolve_relative_date(combined_item, base)
        if det_date is not None:
            if not due_date or re.search(r"\b(day\s+after\s+tomorrow|übermorgen|uebermorgen)\b", combined_item, re.I):
                due_date = det_date.isoformat()

        # Re-check category against household keywords if 3B model defaulted a dated plan to 'note'
        if cat == "note" and _PLAN_RE.search(f"{title} {body}"):
            cat = "plan"

        time_hint = str(it.get("time_hint") or "").strip()[:18]
        raw_due_label = str(it.get("due_label") or "").strip()[:28]
        due_label = format_due_label(due_date, raw_due_label, time_hint=time_hint, today=base)

        out.append(
            {
                "title": title,
                "body": body,
                "category": cat,
                "due_date": due_date,
                "due_label": due_label[:34],
            }
        )
    return out


def _decode_audio_to_f32(audio_path: Path, sample_rate: int = 16000):
    """Decode webm/ogg/m4a/wav via PyAV cleanly (av 19+ removed metadata_errors kwarg that faster-whisper 1.2.1 still passes)."""
    import av
    import numpy as np

    resampler = av.audio.resampler.AudioResampler(format="s16", layout="mono", rate=sample_rate)
    chunks: list[Any] = []
    with av.open(str(audio_path), mode="r") as container:
        audio_streams = [s for s in container.streams if s.type == "audio"]
        if not audio_streams:
            return np.zeros(0, dtype=np.float32)
        for frame in container.decode(audio_streams[0]):
            for resampled in resampler.resample(frame):
                chunks.append(resampled.to_ndarray().reshape(-1))
        for resampled in resampler.resample(None):
            chunks.append(resampled.to_ndarray().reshape(-1))
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks).astype(np.float32) / 32768.0


def transcribe_audio_file(audio_path: Path) -> dict[str, Any]:
    """Transcribe a phone voice clip (webm/ogg/m4a/wav) 100% locally via faster-whisper."""
    model = _get_whisper()
    audio_f32 = _decode_audio_to_f32(audio_path, sample_rate=16000)
    if len(audio_f32) == 0:
        return {"text": "", "language": "en", "duration": 0.0}
    segments, info = model.transcribe(
        audio_f32,
        beam_size=3,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 350},
    )
    parts = [seg.text.strip() for seg in segments if seg.text.strip()]
    text = " ".join(parts).strip()
    return {
        "text": text,
        "language": getattr(info, "language", "en"),
        "duration": round(float(getattr(info, "duration", 0.0) or 0.0), 1),
    }


def parse_voice_smart(transcript: str) -> list[dict[str, str]]:
    """Use local Ollama LLM to split/clean spoken notes if available; else instant bilingual parser."""
    today_date = dt.datetime.now(BERLIN).date()
    model = _has_vision_llm()
    if model and transcript.strip():
        d0 = today_date.strftime("%A, %Y-%m-%d")
        d1 = (today_date + dt.timedelta(days=1)).strftime("%A, %Y-%m-%d")
        d2 = (today_date + dt.timedelta(days=2)).strftime("%A, %Y-%m-%d")
        prompt = (
            f"Calendar reference: Today = {d0}. Tomorrow = {d1}. Day after tomorrow (übermorgen) = {d2}.\n"
            "You organize short family voice notes for a calm home wall display in Germany (English or German).\n"
            "Rules:\n"
            "1. Split distinct appointments/tasks into separate items.\n"
            "2. Strip command words like 'Please add', 'Add', 'Schedule', 'Remind me' — put ONLY the clean event/task name in `title` (e.g. 'Badminton', \"Eric's Birthday\").\n"
            "3. Put extra details or times in `body` (e.g. '11:00–13:00', '12:00–15:00').\n"
            f"4. ALWAYS fill `due_date` (YYYY-MM-DD) for every dated item (e.g. tomorrow -> {d1.split(', ')[1]}, day after tomorrow -> {d2.split(', ')[1]}).\n"
            "Return ONLY valid JSON with shape:\n"
            '{"items": [{"title": "Clean short title", "body": "time or detail", '
            '"category": "kita|shopping|plan|note", "due_date": "YYYY-MM-DD or empty", '
            '"time_hint": "e.g. 11:00-13:00 or empty"}]}\n\n'
            f"Voice transcript: {transcript}"
        )
        items = _normalize_llm_items(
            _call_ollama_json(model, prompt, timeout=25.0),
            today=today_date,
            transcript=transcript,
        )
        if items:
            return items
    return [parse_note_text(transcript)]


def extract_photo_notes(image_path: Path, thumb_name: str, caption: str = "") -> dict[str, Any]:
    """Save clean EXIF-corrected thumbnail, then read with local Vision LLM (handwriting+flyers) or RapidOCR."""
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    thumb_path = MEDIA_DIR / thumb_name

    with Image.open(image_path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        ocr_im = im.copy()
        ocr_im.thumbnail((1400, 1400), Image.Resampling.LANCZOS)
        ocr_im.save(thumb_path, format="JPEG", quality=84, optimize=True)

    image_url = f"/media/{thumb_name}"

    # 1. Prefer local GPU Vision LLM (reads handwritten wall calendars AND German Kita flyers!)
    model = _has_vision_llm()
    if model:
        today = dt.datetime.now(BERLIN).strftime("%A, %Y-%m-%d")
        b64 = base64.b64encode(thumb_path.read_bytes()).decode("ascii")
        extra = f"\nUser caption: {caption}" if caption.strip() else ""
        prompt = (
            f"Today is {today}. Look closely at this photo from a family in Dossenheim, Germany "
            "(it may be a handwritten wall calendar, a German Kita flyer, a school/doctor card, or a quick note). "
            "Extract the most important upcoming events, reminders, or items to bring (up to 4 items). "
            "Translate German flyers into clear English while keeping specific German terms like Kita or Matschhose.\n"
            "Return ONLY valid JSON:\n"
            '{"items": [{"title": "short clear title", "body": "key details/times/items to pack", '
            '"category": "kita|shopping|plan|note", "due_label": "Today|Tomorrow|Mon 8 Dec|DD.MM. or empty"}]}'
            f"{extra}"
        )
        items = _normalize_llm_items(_call_ollama_json(model, prompt, image_b64=b64, timeout=55.0))
        if items:
            return {"items": items, "image_url": image_url, "engine": model}

    # 2. Instant fallback: local RapidOCR for printed flyers
    engine = _get_ocr()
    result, _ = engine(str(thumb_path))
    lines: list[str] = []
    if result:
        for item in result:
            txt = str(item[1]).strip()
            score = float(item[2]) if len(item) > 2 else 1.0
            if txt and score >= 0.45:
                lines.append(txt)

    combined = "\n".join(x for x in [caption.strip(), "\n".join(lines).strip()] if x)
    parsed = parse_note_text(combined)
    if not combined:
        parsed["title"] = "Pinned Snapshot"
        parsed["body"] = "Photo saved to the board"
    return {"items": [parsed], "image_url": image_url, "engine": "rapidocr"}


# --- Smart Bilingual (EN + DE) Fallback Editorial Parser ---

_KITA_RE = re.compile(
    r"\b(kita|kindergarten|gummistiefel|rain\s*boots?|boots?|matschhose|ausflug|rucksack|backpack|"
    r"lunchbox|vesper|wechselkleidung|turnbeutel|laterne|nikolaus|erzieher|schule|vorschule)\b",
    re.I,
)
_SHOP_RE = re.compile(
    r"\b(buy|grab|get|pick\s*up|shopping|grocer|rewe|aldi|lidl|edeka|dm\b|apotheke|einkauf|kaufen|"
    r"milk|milch|bread|brot|eggs?|eier|banan|strawberr|erdbeer|apple|apfel|butter|cheese|käse|coffee|kaffee|fruit|obst)\b",
    re.I,
)
_PLAN_RE = re.compile(
    r"\b(zoo|museum|park|visit|trip|birthday|geburtstag|party|doctor|arzt|dentist|termin|playdate|"
    r"badminton|tennis|appointment|meeting|gym|swim|schwimm|soccer|fußball|train|tram|flight|oma|opa|dinner|lunch|weekend|wochenende|festival)\b",
    re.I,
)


def parse_note_text(raw_text: str, explicit_category: str | None = None) -> dict[str, str]:
    """Turn spoken or OCR'd text into a clean editorial title, body, category, due_date, and due_label."""
    cleaned = re.sub(r"[ \t]+", " ", (raw_text or "").strip())
    if not cleaned:
        return {
            "title": "Pinned Photo Note",
            "body": "",
            "category": explicit_category or "note",
            "due_date": "",
            "due_label": "",
        }

    if explicit_category and explicit_category in ("kita", "shopping", "plan", "note"):
        category = explicit_category
    elif _KITA_RE.search(cleaned):
        category = "kita"
    elif _SHOP_RE.search(cleaned):
        category = "shopping"
    elif _PLAN_RE.search(cleaned):
        category = "plan"
    else:
        category = "note"

    today = dt.datetime.now(BERLIN).date()
    resolved = resolve_relative_date(cleaned, today)
    due_date = resolved.isoformat() if resolved else ""
    fallback_due = "This Weekend" if re.search(r"\b(this\s+weekend|am\s+wochenende|wochenende)\b", cleaned, re.I) else ""
    due_label = format_due_label(due_date, fallback_due, today=today)

    lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
    first = _clean_event_title(lines[0])
    if len(lines) > 1:
        title = first[:90]
        body = " · ".join(lines[1:5])[:220]
    else:
        if len(first) <= 95:
            title = first
            body = ""
        else:
            title = first[:92].rsplit(" ", 1)[0] + "…"
            body = first

    return {
        "title": title,
        "body": body,
        "category": category,
        "due_date": due_date,
        "due_label": due_label,
    }


def _fetch_opengraph(url: str) -> dict[str, str]:
    """Best-effort OpenGraph title/description/image fetch for shared links (non-fatal)."""
    out = {"title": "", "description": "", "image": ""}
    if not url or not re.match(r"^https?://", url, re.I):
        return out
    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0",
                "Accept-Language": "en,de;q=0.9",
            },
        )
        with urllib.request.urlopen(req, timeout=5.0) as r:
            raw = r.read(120_000).decode("utf-8", errors="ignore")
        for key, prop in (
            ("title", r'(?:og:title|twitter:title)'),
            ("description", r'(?:og:description|twitter:description|description)'),
            ("image", r'(?:og:image|twitter:image)'),
        ):
            m = re.search(
                rf'<meta[^>]+(?:property|name)=["\']{prop}["\'][^>]+content=["\']([^"\']+)["\']',
                raw,
                re.I,
            )
            if not m:
                m = re.search(
                    rf'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']{prop}["\']',
                    raw,
                    re.I,
                )
            if m:
                out[key] = m.group(1).strip()
        if not out["title"]:
            mt = re.search(r"<title[^>]*>([^<]+)</title>", raw, re.I)
            if mt:
                out["title"] = mt.group(1).strip()
    except Exception:
        pass
    return out


def extract_shared_item(
    *,
    title: str = "",
    text: str = "",
    url: str = "",
    image_path: Path | None = None,
    thumb_name: str = "",
) -> dict[str, Any]:
    """Turn a 1-tap phone Share-Sheet drop (Instagram/Chrome/Maps link, caption, or screenshot)
    into a structured Habernthal item using local GTX 1650 LLM (priority=0) or instant fallback.
    """
    url = (url or "").strip()
    if not url:
        m_url = re.search(r"https?://\S+", f"{title} {text}")
        if m_url:
            url = m_url.group(0).rstrip(".,);]")

    og = _fetch_opengraph(url) if url else {"title": "", "description": "", "image": ""}
    saved_image_url = og.get("image", "")
    image_b64: str | None = None

    if image_path is not None and image_path.exists():
        MEDIA_DIR.mkdir(parents=True, exist_ok=True)
        out_name = thumb_name or f"share_{dt.datetime.now(BERLIN).strftime('%Y%m%d_%H%M%S')}.jpg"
        thumb_path = MEDIA_DIR / out_name
        with Image.open(image_path) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((1400, 1400), Image.Resampling.LANCZOS)
            im.save(thumb_path, format="JPEG", quality=84, optimize=True)
        saved_image_url = f"/media/{out_name}"
        image_b64 = base64.b64encode(thumb_path.read_bytes()).decode("ascii")

    combined = "\n".join(
        x for x in (title.strip(), text.strip(), og.get("title", ""), og.get("description", ""), url) if x
    ).strip()

    model = _has_vision_llm()
    if model and (combined or image_b64):
        today = dt.datetime.now(BERLIN).strftime("%A, %Y-%m-%d")
        prompt = (
            f"Today is {today}. A parent in Dossenheim (near Heidelberg, Germany; with a 6-year-old son) "
            "just shared a link, Instagram tip, movie/show, or screenshot to their living-room HomeOS.\n"
            "Extract ONE clean editorial entry in crisp English:\n"
            'Return ONLY valid JSON: {"title": "short catchy title (max 70 chars)", '
            '"blurb": "1 lively sentence explaining what & why it is cool (max 130 chars)", '
            '"kind": "outing|horizon|watch|kita|shopping|note", '
            '"location": "venue/city/platform or empty", '
            '"target_date": "YYYY-MM-DD if a concrete upcoming date is mentioned else empty", '
            '"due_label": "short badge like This Weekend, Fri 18:00, Dec 18, or empty", '
            '"tags": ["2-4 lowercase tags like family, cinema, outing, dune, hp, heidelberg"]}\n\n'
            f"Shared payload:\n{combined[:1200]}"
        )
        data = _call_ollama_json(
            model,
            prompt,
            image_b64=image_b64,
            timeout=45.0,
            priority=0,
            label="share-drop",
        )
        if isinstance(data, dict) and str(data.get("title") or "").strip():
            kind = str(data.get("kind") or "outing").strip().lower()
            if kind not in ("outing", "horizon", "watch", "kita", "shopping", "note"):
                kind = "outing"
            target_date = str(data.get("target_date") or "").strip()
            if target_date:
                try:
                    dt.date.fromisoformat(target_date)
                except ValueError:
                    target_date = ""
            raw_tags = data.get("tags")
            tags = [str(t).strip().lower()[:24] for t in raw_tags[:5]] if isinstance(raw_tags, list) else []
            return {
                "title": str(data["title"]).strip()[:85],
                "blurb": str(data.get("blurb") or "").strip()[:180],
                "kind": kind,
                "location": str(data.get("location") or "").strip()[:80],
                "target_date": target_date,
                "due_label": str(data.get("due_label") or "").strip()[:28],
                "tags": tags,
                "url": url,
                "image_url": saved_image_url,
                "engine": model,
            }

    # Instant heuristic fallback (zero GPU needed)
    parsed = parse_note_text(og.get("title") or title or text or url)
    fallback_kind = "outing" if url else (parsed["category"] if parsed["category"] in ("kita", "shopping", "note") else "outing")
    return {
        "title": (og.get("title") or title or parsed["title"] or "Shared Spark")[:85],
        "blurb": (og.get("description") or text or parsed["body"])[:180],
        "kind": fallback_kind,
        "location": "",
        "target_date": "",
        "due_label": parsed["due_label"] or "Shared",
        "tags": ["shared"],
        "url": url,
        "image_url": saved_image_url,
        "engine": "heuristic",
    }
