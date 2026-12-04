#!/usr/bin/env python3
"""
Local Voice-to-T3 Think Pad bridge.

Records speech via PipeWire (`pw-record`, preferring the watch's HFP Bluetooth
microphone `bluez_input.<MAC>.*` when active and falling back gracefully to the
laptop's default microphone), transcribes locally with `faster-whisper` (`tiny.en`
on CPU int8), and either:
  1. Executes a direct room intent if explicitly spoken ("pause the tv", "tv off",
     "bedtime shutdown", "turn off laptop screen", "raise to wake off/on"), OR
  2. Starts a brand-new T3 Code thread in your Think Pad project (`t3 thread start`).

Runs inside ~/.local/share/wrist-hub/.venv/bin/python as a CLI helper or one-shot
subprocess invoked by wrist_hub.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

DEFAULT_MAC = "78:02:B7:16:66:03"
DEFAULT_PROJECT_ID = "e3e1c1c5-e085-4b0d-88f5-bb849c3e8a0e"  # "No project" Think Pad
T3_BIN = str(Path.home() / ".local" / "bin" / "t3")


def find_watch_mic_source(mac: str = DEFAULT_MAC) -> str | None:
    """Return PipeWire node.name for the watch's HFP microphone if currently active."""
    if not shutil.which("pw-dump"):
        return None
    mac_u = mac.upper().replace(":", "_")
    try:
        out = subprocess.check_output(["pw-dump"], text=True, timeout=3)
        for obj in json.loads(out):
            props = obj.get("info", {}).get("props", {})
            name = props.get("node.name", "")
            if props.get("media.class") == "Audio/Source" and f"bluez_input.{mac_u}" in name:
                return name
    except Exception:
        pass
    return None


def record_wav(
    wav_path: Path,
    max_sec: float = 9.0,
    silence_stop_sec: float = 1.8,
    min_speech_sec: float = 0.7,
    target_source: str | None = None,
) -> tuple[bool, str]:
    """
    Record 16kHz mono 16-bit PCM WAV via pw-record with automatic trailing-silence stop.
    Returns (has_speech, source_used).
    """
    pw_record = shutil.which("pw-record")
    if not pw_record:
        raise RuntimeError("pw-record not found")

    cmd = [
        pw_record,
        "--rate=16000",
        "--channels=1",
        "--format=s16",
        "--raw",
        "-",
    ]
    source_label = "laptop-mic"
    if target_source:
        cmd.insert(1, f"--target={target_source}")
        source_label = "watch-mic"

    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    assert proc.stdout is not None

    chunk_bytes = 3200  # 100ms at 16kHz 16-bit mono
    frames: list[bytes] = []
    speech_chunks = 0
    silent_tail = 0
    max_chunks = int(max_sec * 10)
    stop_silent_chunks = int(silence_stop_sec * 10)
    min_speech_chunks = int(min_speech_sec * 10)

    try:
        for _ in range(max_chunks):
            data = proc.stdout.read(chunk_bytes)
            if not data:
                break
            frames.append(data)
            n = len(data) // 2
            if n == 0:
                continue
            samples = struct.unpack(f"<{n}h", data[: n * 2])
            rms = math.sqrt(sum(s * s for s in samples) / n)
            if rms > 320:
                speech_chunks += 1
                silent_tail = 0
            else:
                if speech_chunks >= min_speech_chunks:
                    silent_tail += 1
                    if silent_tail >= stop_silent_chunks:
                        break
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=1.5)
        except subprocess.TimeoutExpired:
            proc.kill()

    raw = b"".join(frames)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(raw)

    return (speech_chunks >= 2 and len(raw) > 6400), source_label


def _transcribe_via_homeos(wav_path: Path) -> str | None:
    """Use homeos.service's single resident faster-whisper model over localhost (saves ~500 MB RAM)."""
    import urllib.request

    url = os.environ.get("HOMEOS_TRANSCRIBE_URL", "http://127.0.0.1:8080/internal/transcribe")
    boundary = "----HabernthalVoiceBoundary7f9a"
    raw_wav = wav_path.read_bytes()
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="audio"; filename="{wav_path.name}"\r\n'
        f"Content-Type: audio/wav\r\n\r\n"
    ).encode("utf-8") + raw_wav + f"\r\n--{boundary}--\r\n".encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=25.0) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        if data.get("ok"):
            return re.sub(r"\s+", " ", str(data.get("text") or "").strip())
    except Exception:
        return None
    return None


def transcribe(wav_path: Path, model_name: str = "tiny.en") -> str:
    shared = _transcribe_via_homeos(wav_path)
    if shared is not None:
        return shared

    # Fallback only if homeos.service is stopped/unreachable
    from faster_whisper import WhisperModel

    model = WhisperModel(model_name, device="cpu", compute_type="int8")
    segments, _info = model.transcribe(
        str(wav_path),
        beam_size=1,
        vad_filter=True,
        language="en",
    )
    text = " ".join(seg.text.strip() for seg in segments).strip()
    return re.sub(r"\s+", " ", text)


def classify_quick_intent(text: str) -> dict | None:
    """
    Detect crisp, unmistakable living-room/watch intents so short voice commands
    can act immediately without spawning a thread; everything else goes to T3!
    """
    low = re.sub(r"[^a-z0-9\s]", "", text.lower()).strip()
    if not low or len(low.split()) > 7:
        return None
    if low in ("pause tv", "pause the tv", "play tv", "resume tv", "unpause tv"):
        return {"intent": "tv_key", "key": "MEDIA_PLAY_PAUSE"}
    if low in ("tv off", "turn off tv", "turn off the tv", "sleep tv"):
        return {"intent": "tv_off"}
    if low in ("tv on", "turn on tv", "turn on the tv", "wake tv"):
        return {"intent": "tv_on"}
    if low in ("mute tv", "mute the tv", "unmute tv", "unmute the tv"):
        return {"intent": "tv_key", "key": "MUTE"}
    if low in ("bedtime", "bedtime shutdown", "goodnight", "good night"):
        return {"intent": "bedtime"}
    if low in ("laptop screen off", "screen off", "turn off laptop screen", "display off"):
        return {"intent": "laptop_screen_off"}
    if low in ("raise to wake off", "disable raise to wake", "sleep watch", "night mode"):
        return {"intent": "raise_off"}
    if low in ("raise to wake on", "enable raise to wake", "day mode"):
        return {"intent": "raise_on"}
    return None


def start_t3_thread(
    text: str,
    project_id: str = DEFAULT_PROJECT_ID,
    title_prefix: str = "Voice · ",
) -> dict:
    """Launch a real T3 Code thread in the configured project via `t3 thread start`."""
    short = text[:52].rstrip() + ("…" if len(text) > 52 else "")
    title = f"{title_prefix}{short}"
    prompt = (
        f"[Captured via Wrist Voice Note]\n\n"
        f"{text}\n\n"
        f"(Context: captured from Govind's Fastrack wrist-hub voice assistant. "
        f"If this is a wrist-hub / smartwatch tweak, the repo is at "
        f"/home/govind/.t3/projects/habernthal/wrist_hub "
        f"and user config is ~/.config/wrist-hub/config.toml.)"
    )
    res = subprocess.run(
        [T3_BIN, "thread", "start", "--json", "--title", title, project_id, prompt],
        capture_output=True,
        text=True,
        timeout=25,
    )
    if res.returncode != 0:
        raise RuntimeError((res.stderr or res.stdout or f"exit {res.returncode}").strip())
    out = res.stdout.strip()
    try:
        parsed = json.loads(out)
        tid = parsed.get("threadId") or parsed.get("id") or out
    except Exception:
        tid = out.splitlines()[-1].strip() if out else ""
    return {"thread_id": tid, "title": title, "transcript": text}


def main() -> int:
    p = argparse.ArgumentParser(description="Record voice and dispatch to quick room action or new T3 thread")
    p.add_argument("--mac", default=DEFAULT_MAC)
    p.add_argument("--project", default=DEFAULT_PROJECT_ID)
    p.add_argument("--model", default="tiny.en")
    p.add_argument("--max-sec", type=float, default=9.0)
    p.add_argument("--force-thread", action="store_true", help="Always create a T3 thread (skip quick room intents)")
    p.add_argument("--dry-run", action="store_true", help="Transcribe only; do not start a T3 thread")
    p.add_argument("--text", default="", help="Skip recording and test dispatch with literal text")
    args = p.parse_args()

    t0 = time.monotonic()
    source_used = "text"
    if args.text:
        transcript = args.text.strip()
    else:
        watch_mic = find_watch_mic_source(args.mac)
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
            wav_path = Path(tf.name)
        try:
            has_speech, source_used = record_wav(
                wav_path,
                max_sec=args.max_sec,
                target_source=watch_mic,
            )
            if not has_speech:
                print(json.dumps({"ok": False, "empty": True, "source": source_used, "error": "no speech detected"}))
                return 0
            transcript = transcribe(wav_path, model_name=args.model)
        finally:
            try:
                os.unlink(wav_path)
            except OSError:
                pass

    if not transcript:
        print(json.dumps({"ok": False, "empty": True, "source": source_used, "error": "empty transcript"}))
        return 0

    if not args.force_thread:
        quick = classify_quick_intent(transcript)
        if quick:
            print(
                json.dumps(
                    {
                        "ok": True,
                        "kind": "intent",
                        "source": source_used,
                        "transcript": transcript,
                        "elapsed_sec": round(time.monotonic() - t0, 2),
                        **quick,
                    }
                )
            )
            return 0

    if args.dry_run:
        print(
            json.dumps(
                {
                    "ok": True,
                    "kind": "dry_run",
                    "source": source_used,
                    "transcript": transcript,
                    "elapsed_sec": round(time.monotonic() - t0, 2),
                }
            )
        )
        return 0

    created = start_t3_thread(transcript, project_id=args.project)
    print(
        json.dumps(
            {
                "ok": True,
                "kind": "t3_thread",
                "source": source_used,
                "elapsed_sec": round(time.monotonic() - t0, 2),
                **created,
            }
        )
    )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        sys.exit(1)
