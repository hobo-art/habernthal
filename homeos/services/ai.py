"""100% Local AI engines for Habernthal HomeOS (zero cloud required).

- Local Voice Drop: faster-whisper (int8 on Ryzen 5 5500U CPU, auto EN/DE)
- Local Flyer/Note OCR: RapidOCR (ONNX Runtime, printed EN/DE) + Pillow thumbnails
- Smart bilingual EN/DE note parser (category, due_label, clean editorial title)
"""
from __future__ import annotations

import os
import re
import threading
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

MEDIA_DIR = Path(os.environ.get("HOMEOS_MEDIA_DIR", "/srv/homeos/media"))
WHISPER_MODEL_NAME = os.environ.get("HOMEOS_WHISPER_MODEL", "small")
WHISPER_CACHE_DIR = Path(os.environ.get("HOMEOS_MODELS_DIR", "/srv/homeos/models"))

_whisper_lock = threading.Lock()
_whisper_model: Any = None
_whisper_status: str = "cold"  # cold | loading | ready | error

_ocr_lock = threading.Lock()
_ocr_engine: Any = None


def ai_status() -> dict[str, Any]:
    return {
        "whisper_model": WHISPER_MODEL_NAME,
        "whisper_state": _whisper_status,
        "ocr_ready": _ocr_engine is not None,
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


def extract_photo_note(image_path: Path, thumb_name: str) -> dict[str, Any]:
    """Normalize EXIF orientation, save a clean thumbnail, and run local RapidOCR."""
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    thumb_path = MEDIA_DIR / thumb_name

    with Image.open(image_path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        # Save medium-res copy for OCR and display
        ocr_im = im.copy()
        ocr_im.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
        ocr_im.save(thumb_path, format="JPEG", quality=84, optimize=True)

    engine = _get_ocr()
    result, _ = engine(str(thumb_path))
    lines: list[str] = []
    if result:
        for item in result:
            # item = [box, text, score]
            txt = str(item[1]).strip()
            score = float(item[2]) if len(item) > 2 else 1.0
            if txt and score >= 0.45:
                lines.append(txt)

    full_text = "\n".join(lines).strip()
    return {
        "text": full_text,
        "lines": lines,
        "image_url": f"/media/{thumb_name}",
    }


# --- Smart Bilingual (EN + DE) Editorial Note Parser ---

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

    # Category detection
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

    # Due badge detection
    due_label = ""
    for pat, label in _DUE_PATTERNS:
        m = pat.search(cleaned)
        if m:
            due_label = m.group(1) if label == "__DATE__" else label
            break

    # Build a crisp title + optional subtitle/body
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
