"""Unified localhost hardware bus adapter talking to wrist-hub.service over its UNIX socket.

Eliminates duplicate TV TLS handshakes and subprocess.run(tvctl) flakiness by routing
TCL 55T8A power/key/status queries and Watch status/metrics pulls through wrist-hub's
single persistent hardware owner (/run/user/<uid>/wrist-hub.sock).
"""
from __future__ import annotations

import json
import os
import socket
import time
from pathlib import Path
from typing import Any

WRIST_SOCK = Path(os.environ.get("HOMEOS_WRIST_SOCK", f"/run/user/{os.getuid()}/wrist-hub.sock"))

_last_status_cache: dict[str, Any] = {}
_last_status_at: float = 0.0


def wrist_rpc(payload: dict[str, Any], timeout: float = 8.0) -> dict[str, Any]:
    """Send one newline-delimited JSON RPC command to wrist-hub.service."""
    if not WRIST_SOCK.exists():
        return {"ok": False, "error": f"wrist-hub socket missing ({WRIST_SOCK})"}
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect(str(WRIST_SOCK))
        sock.sendall((json.dumps(payload) + "\n").encode("utf-8"))
        chunks: list[bytes] = []
        while True:
            data = sock.recv(8192)
            if not data:
                break
            chunks.append(data)
            if b"\n" in data:
                break
        raw = b"".join(chunks).decode("utf-8", errors="replace").strip()
        return json.loads(raw) if raw else {"ok": False, "error": "empty reply from wrist-hub"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    finally:
        sock.close()


def get_bus_status(max_age: float = 12.0) -> dict[str, Any]:
    """Cached lightweight status snapshot from wrist-hub (Watch BLE + TCL TV state)."""
    global _last_status_cache, _last_status_at
    now = time.monotonic()
    if _last_status_cache and (now - _last_status_at) < max_age:
        return _last_status_cache
    res = wrist_rpc({"cmd": "status"}, timeout=2.0)
    if res.get("ok"):
        tv = res.get("tv") or {}
        _last_status_cache = {
            "connected": True,
            "watch_ble": bool(res.get("ble_connected")),
            "watch_mode": res.get("mode", "tv"),
            "tv_connected": bool(tv.get("connected")),
            "tv_on": bool(tv.get("is_on")),
            "tv_app": tv.get("app") or "",
            "tv_volume": tv.get("volume"),
            "last_metrics": res.get("last_metrics"),
        }
        _last_status_at = now
        return _last_status_cache
    return {
        "connected": False,
        "watch_ble": False,
        "tv_connected": False,
        "tv_on": False,
        "tv_app": "",
        "error": res.get("error", "unavailable"),
    }


def tv_wake(timeout: float = 18.0) -> dict[str, Any]:
    """Wake the TCL 55T8A via wrist-hub's persistent TLS tv_bridge (<20ms when awake)."""
    return wrist_rpc({"cmd": "tv", "action": "on"}, timeout=timeout)


def tv_key(key: str, timeout: float = 5.0) -> dict[str, Any]:
    """Send an Android TV Remote keypress through wrist-hub's persistent TLS bridge."""
    return wrist_rpc({"cmd": "tv", "action": "key", "key": key}, timeout=timeout)


def pull_watch_metrics(hours: int = 24, out_path: str = "") -> dict[str, Any]:
    """Trigger a non-disruptive biometric sync inside wrist-hub (no daemon stop/restart!)."""
    payload: dict[str, Any] = {"cmd": "metrics", "hours": int(hours)}
    if out_path:
        payload["out"] = out_path
    return wrist_rpc(payload, timeout=45.0)


# ============================================================================
# LIVE BRAIN TELEMETRY (RAM / LOAD / UPTIME / GTX 1650 VRAM & TEMP)
# ============================================================================

_telemetry_cache: dict[str, Any] = {}
_telemetry_at: float = 0.0
_gpu_cache: dict[str, Any] = {}
_gpu_at: float = 0.0


def _fmt_uptime(seconds: float) -> str:
    mins = int(seconds // 60)
    days, rem_m = divmod(mins, 1440)
    hours, rem_m = divmod(rem_m, 60)
    if days > 0:
        return f"{days}d {hours}h"
    if hours > 0:
        return f"{hours}h {rem_m}m"
    return f"{rem_m}m"


def get_brain_telemetry(max_age: float = 15.0, gpu_max_age: float = 90.0) -> dict[str, Any]:
    """Read real local host metrics on habernthal.local (no fake placeholders)."""
    global _telemetry_cache, _telemetry_at, _gpu_cache, _gpu_at
    import subprocess

    now = time.monotonic()
    if _telemetry_cache and (now - _telemetry_at) < max_age:
        return _telemetry_cache

    info: dict[str, Any] = {
        "host": socket.gethostname(),
        "ram_used_mb": None,
        "ram_total_mb": None,
        "ram_pct": None,
        "load_1m": None,
        "uptime": "",
        "cpu_temp_c": None,
        "gpu_temp_c": _gpu_cache.get("gpu_temp_c"),
        "vram_used_mb": _gpu_cache.get("vram_used_mb"),
        "vram_total_mb": _gpu_cache.get("vram_total_mb"),
        "gpu_util": _gpu_cache.get("gpu_util"),
    }

    try:
        mem: dict[str, int] = {}
        with open("/proc/meminfo", "r", encoding="utf-8") as fh:
            for line in fh:
                parts = line.split()
                if len(parts) >= 2:
                    mem[parts[0].rstrip(":")] = int(parts[1])
        total_kb = mem.get("MemTotal", 0)
        avail_kb = mem.get("MemAvailable", mem.get("MemFree", 0))
        if total_kb > 0:
            used_kb = max(0, total_kb - avail_kb)
            info["ram_total_mb"] = int(round(total_kb / 1024))
            info["ram_used_mb"] = int(round(used_kb / 1024))
            info["ram_pct"] = int(round((used_kb / total_kb) * 100))
    except Exception:
        pass

    try:
        with open("/proc/loadavg", "r", encoding="utf-8") as fh:
            info["load_1m"] = round(float(fh.read().split()[0]), 2)
    except Exception:
        pass

    try:
        with open("/proc/uptime", "r", encoding="utf-8") as fh:
            info["uptime"] = _fmt_uptime(float(fh.read().split()[0]))
    except Exception:
        pass

    try:
        for zone in sorted(Path("/sys/class/thermal").glob("thermal_zone*/temp")):
            raw = zone.read_text(encoding="utf-8").strip()
            if raw.isdigit():
                val = int(raw)
                c = val // 1000 if val > 1000 else val
                if 20 <= c <= 110:
                    info["cpu_temp_c"] = c
                    break
    except Exception:
        pass

    if not _gpu_cache or (now - _gpu_at) >= gpu_max_age:
        try:
            out = subprocess.check_output(
                [
                    "nvidia-smi",
                    "--query-gpu=temperature.gpu,memory.used,memory.total,utilization.gpu",
                    "--format=csv,noheader,nounits",
                ],
                timeout=3.5,
                stderr=subprocess.DEVNULL,
                text=True,
            ).strip()
            if out:
                parts = [p.strip() for p in out.splitlines()[0].split(",")]
                if len(parts) >= 4:
                    _gpu_cache = {
                        "gpu_temp_c": int(float(parts[0])),
                        "vram_used_mb": int(float(parts[1])),
                        "vram_total_mb": int(float(parts[2])),
                        "gpu_util": int(float(parts[3])),
                    }
                    _gpu_at = now
                    info.update(_gpu_cache)
        except Exception:
            pass

    _telemetry_cache = info
    _telemetry_at = now
    return info


# ============================================================================
# HONEST ESP32-S3 CASSETTE RADIO BRIDGE STATE (MUSE M-152 RC)
# ============================================================================

_radio_state: dict[str, Any] = {
    "connected": False,
    "playing": False,
    "station": "",
    "stream_name": "",
    "rssi": None,
    "volume": None,
    "updated_mono": 0.0,
}


def update_radio_status(payload: dict[str, Any]) -> dict[str, Any]:
    """Update live cassette-radio state when the ESP32-S3 deck reports in."""
    _radio_state["connected"] = bool(payload.get("connected", True))
    _radio_state["playing"] = bool(payload.get("playing", False))
    _radio_state["station"] = str(payload.get("station") or "").strip()[:80]
    _radio_state["stream_name"] = str(payload.get("stream_name") or "").strip()[:120]
    _radio_state["rssi"] = payload.get("rssi")
    _radio_state["volume"] = payload.get("volume")
    _radio_state["updated_mono"] = time.monotonic()
    return get_radio_status()


def get_radio_status(stale_after: float = 180.0) -> dict[str, Any]:
    """Return honest ESP32-S3 radio deck state (never fakes active playback)."""
    age = time.monotonic() - float(_radio_state.get("updated_mono") or 0.0)
    is_fresh = bool(_radio_state.get("updated_mono")) and age < stale_after and bool(_radio_state.get("connected"))
    return {
        "connected": is_fresh,
        "playing": is_fresh and bool(_radio_state.get("playing")),
        "station": _radio_state["station"] if is_fresh else "",
        "stream_name": _radio_state["stream_name"] if is_fresh else "",
        "rssi": _radio_state["rssi"] if is_fresh else None,
        "volume": _radio_state["volume"] if is_fresh else None,
        "hardware": "Muse M-152 RC · ESP32-S3 + PCM5102A",
    }

