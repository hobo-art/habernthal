#!/usr/bin/env python3
"""
Persistent Android TV Remote bridge for TCL 55T8A.

Runs inside ~/.local/share/tcl-tv-control/.venv/bin/python as a long-lived child
process of wrist-hub, speaking newline-delimited JSON on stdin/stdout.
Holds an always-on TLS AndroidTVRemote connection with automatic reconnect so
every keypress lands in <20ms instead of paying a 1.5s TLS handshake per tap.
"""

from __future__ import annotations

import asyncio
import json
import socket
import subprocess
import sys
import time
from pathlib import Path

from androidtvremote2 import AndroidTVRemote, CannotConnect, ConnectionClosed

DATA_DIR = Path.home() / ".local" / "share" / "tcl-tv-control"
CONFIG_FILE = DATA_DIR / "config.json"
CERT_FILE = DATA_DIR / "cert.pem"
KEY_FILE = DATA_DIR / "key.pem"
CLIENT_NAME = "Wrist Hub"


def emit(obj: dict) -> None:
    print(json.dumps(obj, separators=(",", ":")), flush=True)


def load_config() -> dict:
    return json.loads(CONFIG_FILE.read_text())


def save_config(cfg: dict) -> None:
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2) + "\n")


def send_wol(mac: str, broadcast: str = "192.168.0.255") -> None:
    mac_bytes = bytes.fromhex(mac.replace(":", "").replace("-", ""))
    packet = b"\xff" * 6 + mac_bytes * 16
    for target in (broadcast, "255.255.255.255"):
        for port in (9, 7):
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                s.sendto(packet, (target, port))
            except OSError:
                pass
            finally:
                s.close()


def find_ip_by_mac(mac: str) -> str | None:
    target = mac.lower()
    try:
        out = subprocess.check_output(["ip", "neigh", "show"], text=True, timeout=2)
        for line in out.splitlines():
            parts = line.split()
            if "lladdr" in parts:
                idx = parts.index("lladdr")
                if idx + 1 < len(parts) and parts[idx + 1].lower() == target and "." in parts[0]:
                    return parts[0]
    except Exception:
        pass
    return None


def _pretty_app(pkg: str | None) -> str:
    if not pkg:
        return ""
    mapping = {
        "com.google.android.youtube.tv": "YouTube",
        "com.netflix.ninja": "Netflix",
        "com.amazon.amazonvideo.livingroom": "Prime Video",
        "com.disney.disneyplus": "Disney+",
        "com.google.android.tvlauncher": "Home",
        "com.google.android.apps.tv.launcherx": "Google TV",
        "org.videolan.vlc": "VLC",
        "com.spotify.tv.android": "Spotify",
        "com.plexapp.android": "Plex",
        "tv.twitch.android.app": "Twitch",
        "com.stremio.one": "Stremio",
    }
    if pkg in mapping:
        return mapping[pkg]
    tail = pkg.rsplit(".", 1)[-1]
    return tail[:16]


class PersistentTVBridge:
    def __init__(self) -> None:
        self.cfg = load_config()
        self.remote: AndroidTVRemote | None = None
        self.connected = False
        self._connect_lock = asyncio.Lock()
        self._stop = False

    def _state_payload(self) -> dict:
        vol_level = None
        vol_max = None
        vol_muted = None
        if self.remote and self.remote.volume_info:
            vi = self.remote.volume_info
            if isinstance(vi, dict):
                vol_level = vi.get("level")
                vol_max = vi.get("max")
                vol_muted = vi.get("muted")
            else:
                vol_level = getattr(vi, "level", None)
                vol_max = getattr(vi, "max", None)
                vol_muted = getattr(vi, "muted", None)
        return {
            "event": "state",
            "connected": self.connected,
            "is_on": bool(self.remote.is_on) if (self.remote and self.connected) else False,
            "app": _pretty_app(self.remote.current_app) if (self.remote and self.connected) else "",
            "raw_app": (self.remote.current_app or "") if (self.remote and self.connected) else "",
            "volume": vol_level,
            "volume_max": vol_max,
            "muted": vol_muted,
            "host": self.cfg.get("host", ""),
        }

    def _emit_state(self, *_args) -> None:
        emit(self._state_payload())

    def _on_avail(self, available: bool) -> None:
        self.connected = bool(available)
        self._emit_state()

    async def ensure_connected(self, wake: bool = False, timeout: float = 15.0) -> bool:
        if self.remote and self.connected:
            return True
        async with self._connect_lock:
            if self.remote and self.connected:
                return True
            self.cfg = load_config()
            host = self.cfg["host"]
            mac = self.cfg["mac"]
            broadcast = self.cfg.get("broadcast", "192.168.0.255")

            async def _try_once(target_host: str, t_out: float) -> bool:
                if self.remote:
                    try:
                        self.remote.disconnect()
                    except Exception:
                        pass
                r = AndroidTVRemote(
                    client_name=CLIENT_NAME,
                    certfile=str(CERT_FILE),
                    keyfile=str(KEY_FILE),
                    host=target_host,
                )
                r.add_is_on_updated_callback(self._emit_state)
                r.add_current_app_updated_callback(self._emit_state)
                r.add_volume_info_updated_callback(self._emit_state)
                r.add_is_available_updated_callback(self._on_avail)
                try:
                    await asyncio.wait_for(r.async_connect(), timeout=t_out)
                    r.keep_reconnecting()
                    self.remote = r
                    self.connected = True
                    self._emit_state()
                    return True
                except (CannotConnect, ConnectionClosed, asyncio.TimeoutError, OSError):
                    try:
                        r.disconnect()
                    except Exception:
                        pass
                    return False

            if await _try_once(host, 2.5):
                return True

            discovered = find_ip_by_mac(mac)
            if discovered and discovered != host:
                host = discovered
                self.cfg["host"] = host
                save_config(self.cfg)
                if await _try_once(host, 2.5):
                    return True

            if not wake:
                self.connected = False
                self._emit_state()
                return False

            deadline = time.monotonic() + timeout
            last_wol = 0.0
            while time.monotonic() < deadline and not self._stop:
                now = time.monotonic()
                if now - last_wol >= 2.0:
                    send_wol(mac, broadcast)
                    last_wol = now
                discovered = find_ip_by_mac(mac)
                if discovered and discovered != host:
                    host = discovered
                    self.cfg["host"] = host
                    save_config(self.cfg)
                if await _try_once(host, 2.5):
                    return True
                await asyncio.sleep(0.5)
            return False

    async def handle_cmd(self, msg: dict) -> dict:
        cmd = msg.get("cmd", "")
        if cmd == "status":
            if not self.connected:
                await self.ensure_connected(wake=False)
            return {"ok": True, **self._state_payload()}

        if cmd == "key":
            key = str(msg.get("key", "")).strip().upper()
            if not key:
                return {"ok": False, "error": "missing key"}
            if not await self.ensure_connected(wake=False):
                return {"ok": False, "error": "tv offline"}
            assert self.remote is not None
            try:
                self.remote.send_key_command(key)
                return {"ok": True, "key": key}
            except Exception as exc:
                self.connected = False
                if await self.ensure_connected(wake=False) and self.remote:
                    self.remote.send_key_command(key)
                    return {"ok": True, "key": key, "reconnected": True}
                return {"ok": False, "error": str(exc)}

        if cmd == "power_on":
            ok = await self.ensure_connected(wake=True, timeout=20.0)
            if not ok or not self.remote:
                return {"ok": False, "error": "tv did not wake"}
            if not self.remote.is_on:
                self.remote.send_key_command("POWER")
            return {"ok": True, "action": "power_on"}

        if cmd == "power_off":
            if not await self.ensure_connected(wake=False) or not self.remote:
                return {"ok": True, "action": "power_off", "already_offline": True}
            if self.remote.is_on:
                self.remote.send_key_command("POWER")
            return {"ok": True, "action": "power_off"}

        if cmd == "power_toggle":
            if await self.ensure_connected(wake=False) and self.remote:
                self.remote.send_key_command("POWER")
                return {"ok": True, "action": "power_toggle", "was_on": bool(self.remote.is_on)}
            ok = await self.ensure_connected(wake=True, timeout=20.0)
            if ok and self.remote and not self.remote.is_on:
                self.remote.send_key_command("POWER")
            return {"ok": ok, "action": "power_toggle", "woke": ok}

        if cmd == "launch":
            app_link = str(msg.get("app", "")).strip()
            if not app_link:
                return {"ok": False, "error": "missing app"}
            if not await self.ensure_connected(wake=True, timeout=15.0) or not self.remote:
                return {"ok": False, "error": "tv offline"}
            self.remote.send_launch_app_command(app_link)
            return {"ok": True, "app": app_link}

        return {"ok": False, "error": f"unknown cmd: {cmd}"}

    async def background_maintainer(self) -> None:
        """Quietly keep the TV TLS connection warm whenever TV is reachable on LAN."""
        while not self._stop:
            if not self.connected:
                await self.ensure_connected(wake=False)
            await asyncio.sleep(15.0)

    async def run(self) -> None:
        emit({"event": "ready"})
        maint = asyncio.create_task(self.background_maintainer())
        loop = asyncio.get_running_loop()
        try:
            while not self._stop:
                line = await loop.run_in_executor(None, sys.stdin.readline)
                if not line:
                    break
                line = line.strip()
                if not line:
                    continue
                req_id = None
                try:
                    msg = json.loads(line)
                    req_id = msg.get("id")
                    res = await self.handle_cmd(msg)
                except Exception as exc:
                    res = {"ok": False, "error": str(exc)}
                if req_id is not None:
                    res["id"] = req_id
                emit(res)
        finally:
            self._stop = True
            maint.cancel()
            if self.remote:
                try:
                    self.remote.disconnect()
                except Exception:
                    pass


if __name__ == "__main__":
    asyncio.run(PersistentTVBridge().run())
