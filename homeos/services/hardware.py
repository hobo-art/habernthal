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
