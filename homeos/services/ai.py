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
import json
import os
import re
import threading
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
        "vision_llm": vision,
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
                cpu_threads=8,
                download_root=str(WHISPER_CACHE_DIR),
            )
            _whisper_status = "ready"
        except Exception:
            _whisper_status = "error"
            raise
    return _whisper_model


def warmup_async() -> None:
    """Pre-load Whisper & RapidOCR in background so first voice/photo drop is instant."""
    def _run() -> None:
        try:
            _get_whisper()
        except Exception:
            pass
        try:
            _get_ocr()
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


def _call_ollama_json(model: str, prompt: str, image_b64: str | None = None, timeout: float = 45.0) -> dict[str, Any] | None:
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
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = json.loads(r.read())
        content = raw.get("message", {}).get("content", "").strip()
        if not content:
            return None
        return json.loads(content)
    except Exception:
        return None


def _normalize_llm_items(data: dict[str, Any] | None) -> list[dict[str, str]]:
    if not isinstance(data, dict):
        return []
    raw_items = data.get("items")
    if not isinstance(raw_items, list):
        return []
    out: list[dict[str, str]] = []
    for it in raw_items[:5]:
        if not isinstance(it, dict):
            continue
        title = str(it.get("title") or "").strip()
        if not title:
            continue
        cat = str(it.get("category") or "note").strip().lower()
        if cat not in ("kita", "shopping", "plan", "note"):
            cat = "note"
        out.append(
            {
                "title": title[:95],
                "body": str(it.get("body") or "").strip()[:200],
                "category": cat,
                "due_label": str(it.get("due_label") or "").strip()[:28],
            }
        )
    return out


def transcribe_audio_file(audio_path: Path) -> dict[str, Any]:
    """Transcribe a phone voice clip (webm/ogg/m4a/wav) 100% locally via faster-whisper."""
    model = _get_whisper()
    segments, info = model.transcribe(
        str(audio_path),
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
    model = _has_vision_llm()
    if model and transcript.strip():
        today = dt.datetime.now(BERLIN).strftime("%A, %Y-%m-%d")
        prompt = (
            f"Today is {today}. You organize short family voice notes for a home wall board in Germany "
            "(English or German). Split distinct tasks/items into separate entries if the speaker mentions multiple things.\n"
            "Return ONLY valid JSON with shape:\n"
            '{"items": [{"title": "concise warm title", "body": "optional extra detail", '
            '"category": "kita|shopping|plan|note", "due_label": "Today|Tomorrow|Saturday|DD.MM. or empty"}]}\n\n'
            f"Voice transcript: {transcript}"
        )
        items = _normalize_llm_items(_call_ollama_json(model, prompt, timeout=25.0))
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
    r"swim|schwimm|soccer|fußball|train|tram|flight|oma|opa|dinner|lunch|weekend|wochenende|festival)\b",
    re.I,
)

_DUE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(today|heute|tonight|heute\s*abend)\b", re.I), "Today"),
    (re.compile(r"\b(tomorrow|morgen)\b", re.I), "Tomorrow"),
    (re.compile(r"\b(this\s+weekend|am\s+wochenende|wochenende)\b", re.I), "This Weekend"),
    (re.compile(r"\b(monday|montag)\b", re.I), "Monday"),
    (re.compile(r"\b(tuesday|dienstag)\b", re.I), "Tuesday"),
    (re.compile(r"\b(wednesday|mittwoch)\b", re.I), "Wednesday"),
    (re.compile(r"\b(thursday|donnerstag)\b", re.I), "Thursday"),
    (re.compile(r"\b(friday|freitag)\b", re.I), "Friday"),
    (re.compile(r"\b(saturday|samstag)\b", re.I), "Saturday"),
    (re.compile(r"\b(sunday|sonntag)\b", re.I), "Sunday"),
    (re.compile(r"\b(\d{1,2}\.\d{1,2}\.(?:\d{2,4})?)\b"), "__DATE__"),
]

_LEAD_IN_RE = re.compile(
    r"^(?:hey\s+habernthal[,.\s!]*|habernthal[,.\s!]*|"
    r"(?:please\s+)?remind\s+(?:us|me)\s+(?:to\s+)?|"
    r"(?:don'?t\s+forget\s+(?:to\s+)?)|"
    r"(?:remember\s+(?:to\s+)?)|"
    r"(?:erinnere\s+(?:uns|mich)\s+(?:daran\s+)?)|"
    r"(?:bitte\s+))\s*",
    re.I,
)


def parse_note_text(raw_text: str, explicit_category: str | None = None) -> dict[str, str]:
    """Turn spoken or OCR'd text into a clean editorial title, body, category, and due badge."""
    cleaned = re.sub(r"[ \t]+", " ", (raw_text or "").strip())
    if not cleaned:
        return {
            "title": "Pinned Photo Note",
            "body": "",
            "category": explicit_category or "note",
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

    due_label = ""
    for pat, label in _DUE_PATTERNS:
        m = pat.search(cleaned)
        if m:
            due_label = m.group(1) if label == "__DATE__" else label
            break

    lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
    first = _LEAD_IN_RE.sub("", lines[0]).strip()
    if first:
        first = first[0].upper() + first[1:]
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
        "due_label": due_label,
    }
