#!/usr/bin/env python3
"""
Sub-Etha Wrist Hub — Unified always-on daemon for Fastrack FT_A2900_6603.

Single owner of the watch's BLE + Classic BT A2DP/AVRCP links:
  - Direct BlueZ Media1.RegisterPlayer AVRCP target (zero root, zero uinput leak in TV mode)
  - MediaTransport1.Volume delta + auto-recenter for smooth Vol+ / Vol- stepping
  - Dual-mode TV Command Deck (TCL 55T8A via persistent tv_bridge.py) <-> Laptop Remote
  - Hot-reloadable ~/.config/wrist-hub/config.toml (no hardcoded brittle macros)
  - Night Raise-to-Wake auto-suppression (01 A5 AB 01 01 00/01) + quiet night chimes
  - Instant (<0.2s) T3 Code + Zulip alerts over the already-open BLE + A2DP link
  - On-demand live Weather push when swiping to the watch's Weather screen
  - Local Voice-to-T3 Think Pad bridge (faster-whisper + t3 thread start)
  - UNIX control socket (/run/user/<uid>/wrist-hub.sock) for wristctl
"""

from __future__ import annotations

import base64
import configparser
import datetime
import fcntl
import json
import os
import queue
import re
import shutil
import signal
import socket
import sqlite3
import struct
import subprocess
import sys
import threading
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

# Wire up parent workspace for hhgg_watch.py helpers
HERE = Path(__file__).resolve().parent
PARENT = HERE.parent
if str(PARENT) not in sys.path:
    sys.path.insert(0, str(PARENT))

import dbus
import dbus.mainloop.glib
import dbus.service
from gi.repository import GLib

import hhgg_watch as hw

# GATT handles verified on FT_A2900_6603 (AT281SBV000152)
HANDLE_33F1_VAL = 0x0032
HANDLE_33F2_VAL = 0x0034
HANDLE_33F2_CCCD = 0x0035
HANDLE_VOICE_VAL = 0x0028
HANDLE_VOICE_CCCD = 0x0029

CONFIG_DIR = Path.home() / ".config" / "wrist-hub"
CONFIG_PATH = CONFIG_DIR / "config.toml"
DEFAULT_CONFIG_PATH = HERE / "config.default.toml"
SOCK_PATH = Path(f"/run/user/{os.getuid()}/wrist-hub.sock")
DEFAULT_T3_DB = Path.home() / ".t3" / "userdata" / "statev2.sqlite"
DEFAULT_ZULIPRC = Path.home() / ".zuliprc"
TCL_VENV_PY = Path.home() / ".local" / "share" / "tcl-tv-control" / ".venv" / "bin" / "python"
VOICE_VENV_PY = Path.home() / ".local" / "share" / "wrist-hub" / ".venv" / "bin" / "python"

AVRCP_PLAYER_PATH = "/org/wristhub/player"
MPRIS_BUS_NAME = "org.mpris.MediaPlayer2.wristhub"
MPRIS_OBJ_PATH = "/org/mpris/MediaPlayer2"
MPRIS_ROOT_IFACE = "org.mpris.MediaPlayer2"
MPRIS_PLAYER_IFACE = "org.mpris.MediaPlayer2.Player"
DBUS_PROPS_IFACE = "org.freedesktop.DBus.Properties"
BLUEZ_SERVICE = "org.bluez"
BLUEZ_ADAPTER_PATH = "/org/bluez/hci0"
MEDIA_TRANSPORT_IFACE = "org.bluez.MediaTransport1"


def _log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _clean_text(text: str, max_len: int = 110) -> str:
    s = re.sub(r"```[\s\S]*?```", "[code]", text)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = re.sub(r"@\*\*([^*|]+)(?:\|[^*]+)?\*\*", r"@\1", s)
    s = re.sub(r"[*_~]+", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) > max_len:
        s = s[: max_len - 1].rstrip() + "…"
    return s or "(empty)"


def _parse_hhmm(val: str, default: tuple[int, int]) -> tuple[int, int]:
    try:
        h_s, m_s = val.strip().split(":", 1)
        h, m = int(h_s), int(m_s)
        if 0 <= h <= 23 and 0 <= m <= 59:
            return (h, m)
    except Exception:
        pass
    return default


def _in_time_window(start_hm: tuple[int, int], end_hm: tuple[int, int], now: datetime.datetime | None = None) -> bool:
    now = now or datetime.datetime.now()
    cur = now.hour * 60 + now.minute
    st = start_hm[0] * 60 + start_hm[1]
    en = end_hm[0] * 60 + end_hm[1]
    if st == en:
        return False
    if st < en:
        return st <= cur < en
    return cur >= st or cur < en


def ensure_user_config() -> Path:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if not CONFIG_PATH.exists() and DEFAULT_CONFIG_PATH.exists():
        CONFIG_PATH.write_text(DEFAULT_CONFIG_PATH.read_text(encoding="utf-8"), encoding="utf-8")
        _log(f"Created default config at {CONFIG_PATH}")
    return CONFIG_PATH


def load_config() -> dict[str, Any]:
    ensure_user_config()
    with CONFIG_PATH.open("rb") as f:
        return tomllib.load(f)


class AVRCPPlayer(dbus.service.Object):
    """Direct BlueZ Media1 AVRCP Target player (sole player on hci0, zero root)."""

    def __init__(self, bus: dbus.SystemBus, hub: "WristHub") -> None:
        super().__init__(bus, AVRCP_PLAYER_PATH)
        self.hub = hub
        self._status = "Playing"
        self._metadata = dbus.Dictionary(
            {
                "xesam:title": dbus.String("Play / Pause TV"),
                "xesam:artist": dbus.Array([dbus.String("TCL 55T8A")], signature="s"),
                "xesam:album": dbus.String("TV Mode"),
                "mpris:length": dbus.Int64(600_000_000),
            },
            signature="sv",
        )

    def _all_props(self) -> dbus.Dictionary:
        return dbus.Dictionary(
            {
                "Identity": dbus.String("WristHub"),
                "PlaybackStatus": dbus.String(self._status),
                "Shuffle": dbus.Boolean(False),
                "LoopStatus": dbus.String("None"),
                "Rate": dbus.Double(1.0),
                "Position": dbus.Int64(0),
                "CanControl": dbus.Boolean(True),
                "CanPlay": dbus.Boolean(True),
                "CanPause": dbus.Boolean(True),
                "CanGoNext": dbus.Boolean(True),
                "CanGoPrevious": dbus.Boolean(True),
                "CanSeek": dbus.Boolean(False),
                "Metadata": self._metadata,
            },
            signature="sv",
        )

    def register_properties(self) -> dbus.Dictionary:
        return dbus.Dictionary(
            {
                "Identity": dbus.String("WristHub"),
                "PlaybackStatus": dbus.String(self._status),
                "CanControl": dbus.Boolean(True),
                "CanPlay": dbus.Boolean(True),
                "CanPause": dbus.Boolean(True),
                "CanGoNext": dbus.Boolean(True),
                "CanGoPrevious": dbus.Boolean(True),
                "Metadata": self._metadata,
            },
            signature="sv",
        )

    def update_display(self, title: str, artist: str, album: str, playing: bool) -> None:
        self._status = "Playing" if playing else "Paused"
        self._metadata = dbus.Dictionary(
            {
                "xesam:title": dbus.String(title[:48]),
                "xesam:artist": dbus.Array([dbus.String(artist[:40])], signature="s"),
                "xesam:album": dbus.String(album[:32]),
                "mpris:length": dbus.Int64(600_000_000),
            },
            signature="sv",
        )
        try:
            self.PropertiesChanged(
                MPRIS_PLAYER_IFACE,
                dbus.Dictionary(
                    {
                        "PlaybackStatus": dbus.String(self._status),
                        "Metadata": self._metadata,
                    },
                    signature="sv",
                ),
                dbus.Array([], signature="s"),
            )
        except Exception as exc:
            _log(f"AVRCP PropertiesChanged error: {exc}")

    @dbus.service.method(MPRIS_PLAYER_IFACE, in_signature="", out_signature="")
    def Play(self) -> None:
        self.hub.on_media_action("play_pause", source="avrcp:Play")

    @dbus.service.method(MPRIS_PLAYER_IFACE, in_signature="", out_signature="")
    def Pause(self) -> None:
        self.hub.on_media_action("play_pause", source="avrcp:Pause")

    @dbus.service.method(MPRIS_PLAYER_IFACE, in_signature="", out_signature="")
    def PlayPause(self) -> None:
        self.hub.on_media_action("play_pause", source="avrcp:PlayPause")

    @dbus.service.method(MPRIS_PLAYER_IFACE, in_signature="", out_signature="")
    def Stop(self) -> None:
        self.hub.on_media_action("play_pause", source="avrcp:Stop")

    @dbus.service.method(MPRIS_PLAYER_IFACE, in_signature="", out_signature="")
    def Next(self) -> None:
        self.hub.on_media_action("next", source="avrcp:Next")

    @dbus.service.method(MPRIS_PLAYER_IFACE, in_signature="", out_signature="")
    def Previous(self) -> None:
        self.hub.on_media_action("prev", source="avrcp:Previous")

    @dbus.service.method(DBUS_PROPS_IFACE, in_signature="ss", out_signature="v")
    def Get(self, interface_name: str, property_name: str):
        props = self._all_props()
        if property_name in props:
            return props[property_name]
        raise dbus.exceptions.DBusException(f"Unknown property {interface_name}.{property_name}")

    @dbus.service.method(DBUS_PROPS_IFACE, in_signature="s", out_signature="a{sv}")
    def GetAll(self, interface_name: str):
        return self._all_props()

    @dbus.service.method(DBUS_PROPS_IFACE, in_signature="ssv", out_signature="")
    def Set(self, interface_name: str, property_name: str, value) -> None:
        pass

    @dbus.service.signal(DBUS_PROPS_IFACE, signature="sa{sv}as")
    def PropertiesChanged(self, interface_name: str, changed: dict, invalidated: list) -> None:
        pass


class SessionMPRISPlayer(dbus.service.Object):
    """Session-bus MPRIS2 target so GNOME gsd-media-keys forwards FT_A2900_6603 (AVRCP) keys with zero root."""

    def __init__(self, bus: dbus.SessionBus, hub: "WristHub") -> None:
        self._bus_name = dbus.service.BusName(MPRIS_BUS_NAME, bus=bus)
        super().__init__(self._bus_name, MPRIS_OBJ_PATH)
        self.hub = hub
        self._status = "Playing"
        self._metadata = dbus.Dictionary(
            {
                "mpris:trackid": dbus.ObjectPath("/org/wristhub/track/1"),
                "xesam:title": dbus.String("Play / Pause TV"),
                "xesam:artist": dbus.Array([dbus.String("TCL 55T8A")], signature="s"),
                "xesam:album": dbus.String("TV Mode"),
                "mpris:length": dbus.Int64(600_000_000),
            },
            signature="sv",
        )

    def _root_props(self) -> dbus.Dictionary:
        return dbus.Dictionary(
            {
                "CanQuit": dbus.Boolean(False),
                "CanRaise": dbus.Boolean(False),
                "HasTrackList": dbus.Boolean(False),
                "Identity": dbus.String("WristHub"),
                "DesktopEntry": dbus.String("wristhub"),
                "SupportedUriSchemes": dbus.Array([], signature="s"),
                "SupportedMimeTypes": dbus.Array([], signature="s"),
            },
            signature="sv",
        )

    def _player_props(self) -> dbus.Dictionary:
        return dbus.Dictionary(
            {
                "PlaybackStatus": dbus.String(self._status),
                "LoopStatus": dbus.String("None"),
                "Rate": dbus.Double(1.0),
                "Shuffle": dbus.Boolean(False),
                "Metadata": self._metadata,
                "Volume": dbus.Double(0.5),
                "Position": dbus.Int64(0),
                "MinimumRate": dbus.Double(1.0),
                "MaximumRate": dbus.Double(1.0),
                "CanGoNext": dbus.Boolean(True),
                "CanGoPrevious": dbus.Boolean(True),
                "CanPlay": dbus.Boolean(True),
                "CanPause": dbus.Boolean(True),
                "CanSeek": dbus.Boolean(False),
                "CanControl": dbus.Boolean(True),
            },
            signature="sv",
        )

    def update_display(self, title: str, artist: str, album: str, playing: bool) -> None:
        self._status = "Playing" if playing else "Paused"
        self._metadata = dbus.Dictionary(
            {
                "mpris:trackid": dbus.ObjectPath("/org/wristhub/track/1"),
                "xesam:title": dbus.String(title[:48]),
                "xesam:artist": dbus.Array([dbus.String(artist[:40])], signature="s"),
                "xesam:album": dbus.String(album[:32]),
                "mpris:length": dbus.Int64(600_000_000),
            },
            signature="sv",
        )
        try:
            self.PropertiesChanged(
                MPRIS_PLAYER_IFACE,
                dbus.Dictionary(
                    {
                        "PlaybackStatus": dbus.String(self._status),
                        "Metadata": self._metadata,
                    },
                    signature="sv",
                ),
                dbus.Array([], signature="s"),
            )
        except Exception as exc:
            _log(f"Session MPRIS PropertiesChanged error: {exc}")

    @dbus.service.method(MPRIS_ROOT_IFACE, in_signature="", out_signature="")
    def Raise(self) -> None:
        pass

    @dbus.service.method(MPRIS_ROOT_IFACE, in_signature="", out_signature="")
    def Quit(self) -> None:
        pass

    @dbus.service.method(MPRIS_PLAYER_IFACE, in_signature="", out_signature="")
    def Play(self) -> None:
        self.hub.on_media_action("play_pause", source="mpris:Play")

    @dbus.service.method(MPRIS_PLAYER_IFACE, in_signature="", out_signature="")
    def Pause(self) -> None:
        self.hub.on_media_action("play_pause", source="mpris:Pause")

    @dbus.service.method(MPRIS_PLAYER_IFACE, in_signature="", out_signature="")
    def PlayPause(self) -> None:
        self.hub.on_media_action("play_pause", source="mpris:PlayPause")

    @dbus.service.method(MPRIS_PLAYER_IFACE, in_signature="", out_signature="")
    def Stop(self) -> None:
        self.hub.on_media_action("play_pause", source="mpris:Stop")

    @dbus.service.method(MPRIS_PLAYER_IFACE, in_signature="", out_signature="")
    def Next(self) -> None:
        self.hub.on_media_action("next", source="mpris:Next")

    @dbus.service.method(MPRIS_PLAYER_IFACE, in_signature="", out_signature="")
    def Previous(self) -> None:
        self.hub.on_media_action("prev", source="mpris:Previous")

    @dbus.service.method(MPRIS_PLAYER_IFACE, in_signature="x", out_signature="")
    def Seek(self, _offset) -> None:
        pass

    @dbus.service.method(MPRIS_PLAYER_IFACE, in_signature="ox", out_signature="")
    def SetPosition(self, _track_id, _position) -> None:
        pass

    @dbus.service.method(MPRIS_PLAYER_IFACE, in_signature="s", out_signature="")
    def OpenUri(self, _uri) -> None:
        pass

    @dbus.service.method(DBUS_PROPS_IFACE, in_signature="ss", out_signature="v")
    def Get(self, interface_name: str, property_name: str):
        props = self._root_props() if interface_name == MPRIS_ROOT_IFACE else self._player_props()
        if property_name in props:
            return props[property_name]
        raise dbus.exceptions.DBusException(f"Unknown property {interface_name}.{property_name}")

    @dbus.service.method(DBUS_PROPS_IFACE, in_signature="s", out_signature="a{sv}")
    def GetAll(self, interface_name: str):
        if interface_name == MPRIS_ROOT_IFACE:
            return self._root_props()
        return self._player_props()

    @dbus.service.method(DBUS_PROPS_IFACE, in_signature="ssv", out_signature="")
    def Set(self, interface_name: str, property_name: str, value) -> None:
        pass

    @dbus.service.signal(DBUS_PROPS_IFACE, signature="sa{sv}as")
    def PropertiesChanged(self, interface_name: str, changed: dict, invalidated: list) -> None:
        pass


class TVBridgeClient:
    """Manages persistent tv_bridge.py subprocess for <20ms TCL 55T8A control."""

    def __init__(self, on_state_cb) -> None:
        self._on_state_cb = on_state_cb
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._req_id = 0
        self._pending: dict[int, queue.Queue] = {}
        self.state: dict[str, Any] = {"connected": False, "is_on": False, "app": "", "volume": None}

    def start(self) -> None:
        threading.Thread(target=self._supervisor, daemon=True, name="tv-bridge").start()

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            if self._proc:
                try:
                    self._proc.terminate()
                except Exception:
                    pass

    def _supervisor(self) -> None:
        bridge_script = HERE / "tv_bridge.py"
        py = str(TCL_VENV_PY) if TCL_VENV_PY.exists() else sys.executable
        while not self._stop.is_set():
            try:
                proc = subprocess.Popen(
                    [py, "-u", str(bridge_script)],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    bufsize=1,
                )
                with self._lock:
                    self._proc = proc
                assert proc.stdout is not None
                for raw in proc.stdout:
                    line = raw.strip()
                    if not line:
                        continue
                    try:
                        msg = json.loads(line)
                    except Exception:
                        continue
                    if msg.get("event") == "state":
                        self.state = msg
                        GLib.idle_add(self._on_state_cb, msg)
                    elif "id" in msg:
                        q = self._pending.pop(msg["id"], None)
                        if q is not None:
                            q.put(msg)
                proc.wait()
            except Exception as exc:
                _log(f"TV bridge error: {exc}")
            with self._lock:
                self._proc = None
            if not self._stop.is_set():
                time.sleep(3.0)

    def send(self, payload: dict, timeout: float = 4.0) -> dict:
        with self._lock:
            proc = self._proc
            if not proc or not proc.stdin:
                return {"ok": False, "error": "tv_bridge not running"}
            self._req_id += 1
            rid = self._req_id
            q: queue.Queue = queue.Queue(maxsize=1)
            self._pending[rid] = q
            try:
                proc.stdin.write(json.dumps({"id": rid, **payload}) + "\n")
                proc.stdin.flush()
            except Exception as exc:
                self._pending.pop(rid, None)
                return {"ok": False, "error": str(exc)}
        try:
            return q.get(timeout=timeout)
        except queue.Empty:
            self._pending.pop(rid, None)
            return {"ok": False, "error": "tv_bridge timeout"}

    def send_async(self, payload: dict, label: str = "") -> None:
        def _w():
            res = self.send(payload, timeout=22.0 if "power" in payload.get("cmd", "") else 4.0)
            if not res.get("ok"):
                _log(f"  [TV {label or payload.get('cmd')}] {res.get('error')}")
        threading.Thread(target=_w, daemon=True).start()


class WristHub:
    def __init__(self) -> None:
        self.cfg = load_config()
        self._cfg_mtime = CONFIG_PATH.stat().st_mtime if CONFIG_PATH.exists() else 0.0
        self.mac: str = self.cfg.get("watch", {}).get("mac", hw.DEFAULT_MAC)
        self.mode: str = self.cfg.get("watch", {}).get("initial_mode", "tv")
        self.deck_idx: int = 0
        self.playing: bool = True
        self.last_event: str = "started"

        self.stop_event = threading.Event()
        self.loop = GLib.MainLoop()
        self.sys_bus = dbus.SystemBus()
        self.sess_bus = dbus.SessionBus()

        # Watch BLE + A2DP state
        self._ble: hw.DirectBLEWatch | None = None
        self._ble_watch_id: int | None = None
        self._ble_lock = threading.RLock()
        self._connecting = False
        self._reconnect_backoff = 2.0
        self._stuck_state5_hits = 0
        self._last_hci_reset_ts = 0.0
        self._a2dp_sink: str | None = None

        # Volume delta tracking on MediaTransport1
        self._transport_path: str | None = None
        self._vol_anchor: int = 64
        self._ignore_vol_until: float = 0.0
        self._chime_lock = threading.Lock()

        # Debounce guards
        self._last_media_ts = 0.0
        self._last_toggle_ts = 0.0
        self._last_camera_ts = 0.0
        self._last_weather_req_ts = 0.0
        self._weather_cache: tuple[float, dict] | None = None
        self._geo_cache: tuple[str, float, float] | None = None

        # Night Raise-to-Wake state
        self._raise_override: str = "auto"  # "auto" | "on" | "off"
        self._raise_pushed: bool | None = None

        # Voice & biometrics state
        self._voice_busy = False
        self._hfp_seen = False
        self._metrics_busy = False
        self._last_metrics: dict[str, Any] | None = None

        # Alerts queue
        self._alert_q: queue.Queue = queue.Queue()

        # Subsystems
        self.player = AVRCPPlayer(self.sys_bus, self)
        self.session_player: SessionMPRISPlayer | None = None
        try:
            self.session_player = SessionMPRISPlayer(self.sess_bus, self)
            _log(f"Registered Session MPRIS2 player at {MPRIS_BUS_NAME} (catches AVRCP keys via gsd-media-keys)")
        except Exception as exc:
            _log(f"Session MPRIS2 registration failed: {exc}")
        self.avrcp_registered = False
        self.tv = TVBridgeClient(self._on_tv_state)

        # Optional evdev grab fallback (only active if device node is readable)
        self._evdev_fds: list[int] = []

    # ------------------------------------------------------------------
    # Startup & BlueZ AVRCP / Transport Hooks
    # ------------------------------------------------------------------
    def start(self) -> None:
        self._register_avrcp_player()
        self._subscribe_bluez_signals()
        self.tv.start()
        self._start_control_socket()
        threading.Thread(target=self._alert_worker, daemon=True, name="alerts").start()

        alerts_cfg = self.cfg.get("alerts", {})
        if alerts_cfg.get("t3_enabled", True):
            threading.Thread(target=self._t3_watcher, daemon=True, name="t3-watcher").start()
        if alerts_cfg.get("zulip_enabled", True):
            threading.Thread(target=self._zulip_watcher, daemon=True, name="zulip-watcher").start()

        self._ensure_bluez_trusted()
        GLib.timeout_add(2500, self._check_config_reload)
        GLib.timeout_add(30_000, self._night_policy_tick)
        GLib.timeout_add(25_000, self._ble_keepalive_tick)
        GLib.timeout_add(500, self._kick_connect_once)

        _log(f"Sub-Etha Wrist Hub running (mac={self.mac}, mode={self.mode.upper()}, config={CONFIG_PATH})")
        self.loop.run()

    def shutdown(self) -> None:
        _log("Shutting down Sub-Etha Wrist Hub...")
        self.stop_event.set()
        self.tv.stop()
        self._close_ble()
        try:
            if SOCK_PATH.exists():
                SOCK_PATH.unlink()
        except OSError:
            pass
        if self.loop.is_running():
            self.loop.quit()

    def _register_avrcp_player(self) -> None:
        try:
            media = dbus.Interface(
                self.sys_bus.get_object(BLUEZ_SERVICE, BLUEZ_ADAPTER_PATH),
                "org.bluez.Media1",
            )
            media.RegisterPlayer(
                dbus.ObjectPath(AVRCP_PLAYER_PATH),
                self.player.register_properties(),
            )
            self.avrcp_registered = True
            _log(f"Registered sole BlueZ AVRCP player at {AVRCP_PLAYER_PATH}")
        except Exception as exc:
            self.avrcp_registered = False
            _log(f"BlueZ Media1.RegisterPlayer failed: {exc}")

    def _dev_prefix(self) -> str:
        return f"/org/bluez/hci0/dev_{self.mac.upper().replace(':', '_')}"

    def _subscribe_bluez_signals(self) -> None:
        self.sys_bus.add_signal_receiver(
            self._on_bluez_props_changed,
            dbus_interface=DBUS_PROPS_IFACE,
            signal_name="PropertiesChanged",
            bus_name=BLUEZ_SERVICE,
            path_keyword="path",
        )
        self.sys_bus.add_signal_receiver(
            self._on_bluez_ifaces_added,
            dbus_interface="org.freedesktop.DBus.ObjectManager",
            signal_name="InterfacesAdded",
            bus_name=BLUEZ_SERVICE,
        )

    def _on_bluez_ifaces_added(self, path, interfaces) -> None:
        path_s = str(path)
        if not path_s.startswith(self._dev_prefix()):
            return
        if MEDIA_TRANSPORT_IFACE in interfaces:
            props = interfaces[MEDIA_TRANSPORT_IFACE]
            uuid = str(props.get("UUID", "")).lower()
            if uuid.startswith("0000110b") or "fd" in path_s:
                self._transport_path = path_s
                self._ignore_vol_until = time.monotonic() + 3.5
                if "Volume" in props:
                    self._vol_anchor = int(props["Volume"])
                _log(f"Watch MediaTransport1 active: {path_s}")
                GLib.timeout_add(1200, self._anchor_transport_volume)
        # Detect HFP audio activation if watch Voice Assistant opens mic
        if self.cfg.get("voice", {}).get("auto_watch_hfp_mic", True):
            if "hfp" in path_s.lower() or any("111e" in str(v.get("UUID", "")).lower() for v in interfaces.values() if isinstance(v, dict)):
                GLib.timeout_add(400, self._check_hfp_voice_trigger)

    def _on_bluez_props_changed(self, interface_name, changed, _invalidated, path=None) -> None:
        path_s = str(path or "")
        if not path_s.startswith(self._dev_prefix()):
            return
        if str(interface_name) == MEDIA_TRANSPORT_IFACE:
            self._transport_path = path_s
            if "Volume" in changed:
                vol = int(changed["Volume"])
                now = time.monotonic()
                if now < self._ignore_vol_until:
                    self._vol_anchor = vol
                    return
                if vol != self._vol_anchor:
                    delta = vol - self._vol_anchor
                    self._vol_anchor = vol
                    if delta > 0:
                        self.on_media_action("vol_up", source=f"avrcp:vol({vol})")
                    else:
                        self.on_media_action("vol_down", source=f"avrcp:vol({vol})")
                    if vol <= 14 or vol >= 113:
                        GLib.timeout_add(150, self._anchor_transport_volume)
            if "State" in changed and str(changed["State"]) == "active":
                if self.cfg.get("voice", {}).get("auto_watch_hfp_mic", True):
                    GLib.timeout_add(300, self._check_hfp_voice_trigger)

    def _find_transport_path(self) -> str | None:
        if self._transport_path:
            return self._transport_path
        try:
            om = dbus.Interface(self.sys_bus.get_object(BLUEZ_SERVICE, "/"), "org.freedesktop.DBus.ObjectManager")
            objs = om.GetManagedObjects()
            pref = self._dev_prefix()
            for p, ifaces in objs.items():
                if str(p).startswith(pref) and MEDIA_TRANSPORT_IFACE in ifaces:
                    self._transport_path = str(p)
                    return self._transport_path
        except Exception:
            pass
        return None

    def _set_transport_volume(self, vol: int) -> bool:
        tpath = self._find_transport_path()
        if not tpath:
            return False
        try:
            props = dbus.Interface(self.sys_bus.get_object(BLUEZ_SERVICE, tpath), DBUS_PROPS_IFACE)
            self._ignore_vol_until = time.monotonic() + 0.45
            self._vol_anchor = vol
            props.Set(MEDIA_TRANSPORT_IFACE, "Volume", dbus.UInt16(max(0, min(127, vol))))
            return True
        except Exception:
            return False

    def _anchor_transport_volume(self) -> bool:
        self._set_transport_volume(64)
        return False

    # ------------------------------------------------------------------
    # Dual-Link Connection Manager (BLE FIRST -> Classic A2DP+AVRCP)
    # ------------------------------------------------------------------
    def _ensure_bluez_trusted(self) -> None:
        try:
            props = dbus.Interface(self.sys_bus.get_object(BLUEZ_SERVICE, self._dev_prefix()), DBUS_PROPS_IFACE)
            if not bool(props.Get("org.bluez.Device1", "Trusted")):
                props.Set("org.bluez.Device1", "Trusted", dbus.Boolean(True))
                _log("Marked watch as Trusted=True in BlueZ")
        except Exception as exc:
            _log(f"BlueZ trust check skipped: {exc}")

    def _bluez_is_connected(self) -> bool:
        try:
            res = subprocess.run(
                [
                    "gdbus", "call", "--system", "--dest", "org.bluez",
                    "--object-path", self._dev_prefix(),
                    "--method", "org.freedesktop.DBus.Properties.Get",
                    "org.bluez.Device1", "Connected",
                ],
                capture_output=True, text=True, timeout=3,
            )
            return "true" in res.stdout.lower()
        except Exception:
            return False

    def _bluez_mediacontrol_connected(self) -> bool:
        try:
            res = subprocess.run(
                [
                    "gdbus", "call", "--system", "--dest", "org.bluez",
                    "--object-path", self._dev_prefix(),
                    "--method", "org.freedesktop.DBus.Properties.Get",
                    "org.bluez.MediaControl1", "Connected",
                ],
                capture_output=True, text=True, timeout=3,
            )
            return "true" in res.stdout.lower()
        except Exception:
            return False

    def _hci_le_state5_stuck(self) -> bool:
        """Return True if Linux kernel HCI has a pending LE BT_CONNECT (state 5) for the watch."""
        if not shutil.which("hcitool"):
            return False
        try:
            res = subprocess.run(["hcitool", "con"], capture_output=True, text=True, timeout=2)
            pat = rf"\bLE\s+{re.escape(self.mac.upper())}\b.*\bstate\s+5\b"
            return bool(re.search(pat, res.stdout, re.IGNORECASE))
        except Exception:
            return False

    def _other_bluez_devices_connected(self) -> list[str]:
        """Return MACs of any currently connected BlueZ devices other than the watch."""
        try:
            res = subprocess.run(
                ["bluetoothctl", "devices", "Connected"],
                capture_output=True, text=True, timeout=3,
            )
            others = []
            for line in res.stdout.splitlines():
                m = re.search(r"\bDevice\s+([0-9A-Fa-f:]{17})\b", line)
                if m and m.group(1).upper() != self.mac.upper():
                    others.append(m.group(1).upper())
            return others
        except Exception:
            return []

    def _reset_hci_adapter(self) -> bool:
        """Safely power-cycle hci0 to clear wedged kernel LE state 5 when no other BT device is active."""
        now = time.monotonic()
        if now - self._last_hci_reset_ts < 300.0:
            _log("Skipping hci0 reset (rate-limited; last reset < 5 min ago)")
            return False
        others = self._other_bluez_devices_connected()
        if others:
            _log(f"Skipping hci0 reset because other BT devices are connected: {', '.join(others)}")
            return False
        _log("Detected wedged kernel LE state 5 (BT_CONNECT) — power-cycling Bluetooth adapter...")
        self._last_hci_reset_ts = now
        try:
            subprocess.run(["bluetoothctl", "power", "off"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
            time.sleep(2.0)
            subprocess.run(["bluetoothctl", "power", "on"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
            time.sleep(2.0)
            _log("Bluetooth adapter power-cycled cleanly; retrying watch BLE connect.")
            return True
        except Exception as exc:
            _log(f"Bluetooth adapter reset failed: {exc}")
            return False

    def _ble_keepalive_tick(self) -> bool:
        if self._ble is not None:
            # Battery ping keeps BLE link warm and refreshes battery readout
            self._ble_write(bytes.fromhex("01 a4 aa 16"))
        return True

    def _kick_connect_once(self) -> bool:
        self._ensure_connected_async()
        return False

    def _ensure_connected_async(self) -> None:
        if self._ble is not None or self._connecting or self._metrics_busy or self.stop_event.is_set():
            return
        self._connecting = True
        threading.Thread(target=self._connect_worker, daemon=True, name="ble-connect").start()

    def _connect_worker(self) -> None:
        try:
            # Guard against wedged Linux kernel HCI LE state 5 (BT_CONNECT, handle 3840):
            # never pile a new L2CAP connect() onto an unresolved kernel LE connect attempt.
            if self._hci_le_state5_stuck():
                self._stuck_state5_hits += 1
                if self._stuck_state5_hits >= 2:
                    if self._reset_hci_adapter():
                        self._stuck_state5_hits = 0
                    else:
                        raise TimeoutError("kernel LE state 5 still wedged; waiting before next retry")
                else:
                    raise TimeoutError("kernel LE state 5 still draining (20s HCI timeout); waiting")
            else:
                self._stuck_state5_hits = 0

            # ATS3085S requires BLE to connect BEFORE Classic BT A2DP, AND BlueZ must not
            # hold a stale BLE/Classic session (which causes EBUSY / Errno 16).
            if self._bluez_is_connected() or hw.find_watch_audio_sink(self.mac):
                _log("Clearing existing BlueZ link so BLE connects cleanly first...")
                hw.disconnect_watch_a2dp(self.mac)
                time.sleep(2.0)

            ble = hw.DirectBLEWatch(self.mac, connect_timeout=6.0)
            try:
                ble.__enter__()
            except OSError as exc:
                if exc.errno == 16:  # EBUSY: BlueZ grabbed link mid-race
                    _log("BLE EBUSY — forcing BlueZ disconnect and retrying...")
                    hw.disconnect_watch_a2dp(self.mac)
                    time.sleep(2.2)
                    ble = hw.DirectBLEWatch(self.mac, connect_timeout=6.0)
                    ble.__enter__()
                else:
                    raise

            # Enable notifications on 34F2 (already done by __enter__), plus 33F2 & VOICE
            for cccd in (HANDLE_33F2_CCCD, HANDLE_VOICE_CCCD):
                try:
                    os.write(ble.fd, struct.pack("<BHH", 0x12, cccd, 0x0001))
                    ble._read_att_reply(expected_op=0x13, timeout=1.5)
                except Exception:
                    pass

            # Enable notification gate (01 B2 AB AB) + Camera remote permission (01 A5 AB 0B 01 01)
            gate = bytes([0xAB, 0x01, 0x01, 0x01, 0xAB, 0x02, 0x01, 0x01])
            for f in hw.build_chunked(0xB2, 0xAB, 0xAB, gate, max_chunk=16):
                ble.write(f)
                time.sleep(0.02)
            ble.write(bytes.fromhex("01 a5 ab 0b 01 01"))
            time.sleep(0.03)

            if self.cfg.get("watch", {}).get("sync_time_on_connect", True):
                self._write_sync_time(ble)

            GLib.idle_add(self._on_ble_connected, ble)
        except Exception as exc:
            # Linux kernel HCI_LE_CONN_TIMEOUT is 20s from connect() start. After a 6s
            # TimeoutError, wait >=18s (6s + 18s = 24s > 20s) so hci0 clears cleanly.
            wait_sec = max(self._reconnect_backoff, 18.0) if isinstance(exc, TimeoutError) else self._reconnect_backoff
            _log(f"Watch BLE connect retry in {int(wait_sec)}s ({exc})")
            self._connecting = False
            delay = int(wait_sec * 1000)
            self._reconnect_backoff = min(25.0, max(self._reconnect_backoff * 1.5, 18.0 if isinstance(exc, TimeoutError) else 0.0))
            GLib.timeout_add(delay, self._kick_connect_once)

    def _on_ble_connected(self, ble: hw.DirectBLEWatch) -> bool:
        self._ble = ble
        self._connecting = False
        self._reconnect_backoff = 2.0
        self._stuck_state5_hits = 0
        self._raise_pushed = None
        self._ble_watch_id = GLib.io_add_watch(
            ble.fd,
            GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR,
            self._on_ble_io,
        )
        _log("Watch BLE connected! Syncing screen & night policy...")
        self.last_event = "watch BLE connected"
        self._apply_night_raise_policy(force=True)
        if self.cfg.get("watch", {}).get("disable_water_reminder", True):
            self._disable_water_reminder()
        self._sync_watch_screen()

        if self.cfg.get("watch", {}).get("connect_a2dp", True):
            threading.Thread(target=self._attach_a2dp_worker, daemon=True, name="a2dp-attach").start()
        return False

    def _disable_water_reminder(self) -> None:
        """Turn off built-in watch drink-water ("take a sip") reminder on both JX (34F1) & UTE (33F1)."""
        # JX setDrinkWaterRemind: 01 F2 AB 01 07 <en=0> <fromH> <fromM> <toH> <toM> <interval_u16_be>
        self._ble_write(bytes.fromhex("01 f2 ab 01 07 00 08 00 16 00 00 3c"))
        # UTE Classic drink-water off: D4 <en=0> <dur=60> 02 03 01 00 <fromH> <fromM> <toH> <toM> <lunch>
        self._ble_write_33f1(bytes.fromhex("d4 00 3c 02 03 01 00 08 00 16 00 01"))
        _log("Drink-water reminder set -> OFF (JX 01F2 + UTE D4)")

    def _attach_a2dp_worker(self) -> None:
        time.sleep(0.5)
        sink = hw.connect_watch_a2dp(self.mac, timeout=7.0)
        if sink:
            self._a2dp_sink = sink
            # Ensure AVRCP remote channel (MediaControl1) is also up
            time.sleep(0.4)
            mc_ok = self._bluez_mediacontrol_connected()
            if not mc_ok:
                try:
                    subprocess.run(
                        [
                            "gdbus", "call", "--system", "--dest", "org.bluez",
                            "--object-path", self._dev_prefix(),
                            "--method", "org.bluez.Device1.ConnectProfile",
                            "0000110e-0000-1000-8000-00805f9b34fb",
                        ],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=6,
                    )
                    time.sleep(0.4)
                    mc_ok = self._bluez_mediacontrol_connected()
                except Exception:
                    pass
            _log(f"Watch Classic A2DP+AVRCP attached ({sink}, MediaControl={mc_ok}) — BLE + Classic live!")
            GLib.idle_add(self._anchor_transport_volume)
            GLib.idle_add(self._sync_watch_screen)
            GLib.idle_add(self._try_attach_readable_evdev)
        else:
            _log("Watch A2DP sink not attached (BLE link still active)")

    def _close_ble(self) -> None:
        with self._ble_lock:
            if self._ble_watch_id is not None:
                try:
                    GLib.source_remove(self._ble_watch_id)
                except Exception:
                    pass
                self._ble_watch_id = None
            if self._ble is not None:
                try:
                    self._ble.__exit__(None, None, None)
                except Exception:
                    pass
                self._ble = None
        self._a2dp_sink = None
        self._transport_path = None

    def _ble_write(self, frame: bytes) -> bool:
        with self._ble_lock:
            if not self._ble:
                return False
            try:
                self._ble.write(frame)
                return True
            except Exception as exc:
                _log(f"BLE write failed ({exc}); scheduling reconnect")
                self._close_ble()
                GLib.timeout_add(2000, self._kick_connect_once)
                return False

    def _ble_write_33f1(self, data: bytes) -> bool:
        with self._ble_lock:
            if not self._ble or self._ble.fd is None:
                return False
            try:
                os.write(self._ble.fd, struct.pack("<BH", 0x52, HANDLE_33F1_VAL) + data)
                return True
            except Exception:
                return False

    def _write_sync_time(self, ble: hw.DirectBLEWatch) -> None:
        now = datetime.datetime.now().astimezone()
        epoch = int(now.timestamp())
        offset_sec = int(now.utcoffset().total_seconds())
        tz_h_abs = abs(offset_sec) // 3600
        tz_m = (abs(offset_sec) % 3600) // 60
        tz_byte = (tz_h_abs | 0x80) if offset_sec >= 0 else tz_h_abs
        min_byte = (tz_m * 100) // 60
        frame = bytes([0x01, 0xA3, 0x01, 0x04]) + struct.pack(">I", epoch) + bytes([0x10, 0x02, tz_byte, min_byte])
        ble.write(frame)
        time.sleep(0.03)

    # ------------------------------------------------------------------
    # BLE Incoming Notifications & ATT Server Handler (34F2, 33F2, VOICE)
    # ------------------------------------------------------------------
    def _on_ble_io(self, fd: int, condition) -> bool:
        if condition & (GLib.IO_HUP | GLib.IO_ERR):
            _log("Watch BLE disconnected — will reconnect automatically.")
            self.last_event = "watch disconnected"
            self._close_ble()
            GLib.timeout_add(2500, self._kick_connect_once)
            return False

        try:
            pkt = os.read(fd, 512)
        except OSError:
            self._close_ble()
            GLib.timeout_add(2500, self._kick_connect_once)
            return False

        if not pkt:
            self._close_ble()
            GLib.timeout_add(2500, self._kick_connect_once)
            return False

        op = pkt[0]
        if op == 0x02 and len(pkt) >= 3:
            # Watch-initiated ATT Exchange MTU Request -> MUST reply 0x03 or BLE drops after 30s!
            peer_mtu = struct.unpack_from("<H", pkt, 1)[0]
            mtu = min(247, max(23, peer_mtu))
            if self._ble:
                self._ble.mtu = mtu
            try:
                os.write(fd, struct.pack("<BH", 0x03, mtu))
                _log(f"BLE ATT: answered watch Exchange MTU Request (peer={peer_mtu} -> {mtu})")
            except OSError:
                pass
            return True

        if op == 0x1D:  # ATT Handle Value Indication -> send Confirmation
            try:
                os.write(fd, b"\x1E")
            except OSError:
                pass
        elif op in (0x04, 0x06, 0x08, 0x0A, 0x0C, 0x0E, 0x10, 0x12, 0x16, 0x18):
            # Any other watch-initiated ATT Request (e.g., GATT discovery for ANCS/CTS) ->
            # MUST send an ATT Error Response (0x06 Request Not Supported) so the watch's
            # ATT state machine never hangs for 30s and drops BLE!
            req_handle = struct.unpack_from("<H", pkt, 1)[0] if len(pkt) >= 3 else 0x0000
            _log(f"BLE ATT: answered watch req op=0x{op:02x} ({pkt.hex(' ')}) with RequestNotSupported")
            try:
                os.write(fd, struct.pack("<BBHB", 0x01, op, req_handle, 0x06))
            except OSError:
                pass
            return True

        if op == 0x23 and len(pkt) >= 5:
            # ATT Multiple Handle Value Notification (BT 5.2): repeated (handle:u16, len:u16, val)
            off = 1
            while off + 4 <= len(pkt):
                h, ln = struct.unpack_from("<HH", pkt, off)
                off += 4
                if off + ln > len(pkt):
                    break
                self._handle_ble_packet(h, pkt[off : off + ln])
                off += ln
            return True

        if op not in (0x1B, 0x1D) or len(pkt) < 4:
            if op not in (0x01, 0x03, 0x0B, 0x13):
                _log(f"BLE ATT unhandled op=0x{op:02x}: {pkt.hex(' ')}")
            return True

        handle = struct.unpack_from("<H", pkt, 1)[0]
        val = pkt[3:]
        self._handle_ble_packet(handle, val)
        return True

    def _handle_ble_packet(self, handle: int, val: bytes) -> None:
        hx = val.hex(" ")

        # 1) Find Phone -> Toggle TV MODE <-> LAPTOP MODE
        if (handle == HANDLE_33F2_VAL and len(val) >= 2 and val[0] == 0xD1 and val[1] == 0x0A) or (
            handle == hw.HANDLE_34F2_VAL and len(val) >= 4 and val[:4] == b"\x01\xa5\xac\x02"
        ):
            self._toggle_mode()
            return

        # 2) Camera Shutter -> configured camera_action (default: Voice -> T3 Pad)
        if (handle == hw.HANDLE_34F2_VAL and len(val) >= 4 and val[:4] == b"\x01\xa5\xac\x01") or (
            handle == HANDLE_33F2_VAL and len(val) >= 2 and val[:2] == b"\xc4\x02"
        ):
            now = time.monotonic()
            if now - self._last_camera_ts > 1.5:
                self._last_camera_ts = now
                action = self.cfg.get("watch", {}).get("camera_action", "voice_t3")
                _log(f"Watch Camera shutter -> {action}")
                self._execute_action({"label": "Camera", "type": action})
            return

        # 3) Weather Screen Swipe -> Push fresh local weather
        if handle == hw.HANDLE_34F2_VAL and len(val) >= 4 and val[:4] == b"\x01\xe0\xac\x02":
            if self.cfg.get("weather", {}).get("enabled", True):
                now = time.monotonic()
                if now - self._last_weather_req_ts > 4.0:
                    self._last_weather_req_ts = now
                    threading.Thread(target=self._push_weather_worker, daemon=True).start()
            return

        # 4) Music App opened on watch -> immediately refresh Now Playing metadata
        if handle == hw.HANDLE_34F2_VAL and len(val) >= 4 and val[:4] == b"\x01\xe2\xac\x03":
            self._sync_watch_screen()
            return

        # 5) BLE Music Controls (when Classic BT isn't intercepting)
        if handle == hw.HANDLE_34F2_VAL and len(val) >= 6 and val[:4] == b"\x01\xe2\xac\x01":
            code = val[5]
            ble_map = {
                0x00: "play_pause",
                0x01: "play_pause",
                0x02: "play_pause",
                0x03: "prev",
                0x04: "next",
                0x05: "vol_up",
                0x06: "vol_down",
                0x64: "play_pause",
            }
            act = ble_map.get(code)
            if act:
                self.on_media_action(act, source=f"ble34f2:0x{code:02x}")
            else:
                _log(f"BLE 34F2 music code 0x{code:02x}: {hx}")
            self._ble_write(bytes.fromhex("01 e2 ab 07 01 01"))
            return

        if handle == HANDLE_33F2_VAL and len(val) >= 2 and val[0] == 0xD1:
            ute_map = {
                0x07: "play_pause",
                0x08: "next",
                0x09: "prev",
                0x0D: "vol_up",
                0x0E: "vol_down",
            }
            act = ute_map.get(val[1])
            if act:
                self.on_media_action(act, source=f"ble33f2:0x{val[1]:02x}")
            return

        # Ignore routine battery/music/ack replies; log anything else so button quirks are visible
        if not (
            handle == hw.HANDLE_34F2_VAL
            and len(val) >= 3
            and val[0] == 0x01
            and (val[1] == 0xA4 or val[2] == 0xAD or (val[1] == 0xE2 and val[2] == 0xAB))
        ):
            _log(f"BLE rx h=0x{handle:04x}: {hx}")

    # ------------------------------------------------------------------
    # Optional readable evdev fallback (only if user adds plugdev udev rule)
    # ------------------------------------------------------------------
    def _try_attach_readable_evdev(self) -> bool:
        for ev_path in sorted(Path("/dev/input").glob("event*")):
            name_file = Path("/sys/class/input") / ev_path.name / "device" / "name"
            try:
                name = name_file.read_text().strip()
            except OSError:
                continue
            if "FT_A2900" not in name:
                continue
            try:
                fd = os.open(str(ev_path), os.O_RDONLY | os.O_NONBLOCK)
            except OSError:
                continue
            if fd in self._evdev_fds:
                os.close(fd)
                continue
            try:
                # EVIOCGRAB = 0x40044590 -> exclusively intercept watch keys
                fcntl.ioctl(fd, 0x40044590, 1)
            except OSError:
                pass
            self._evdev_fds.append(fd)
            GLib.io_add_watch(fd, GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self._on_evdev_io)
            _log(f"Attached exclusive evdev listener on {ev_path} ({name})")
        return False

    def _on_evdev_io(self, fd: int, condition) -> bool:
        if condition & (GLib.IO_HUP | GLib.IO_ERR):
            try:
                os.close(fd)
            except OSError:
                pass
            if fd in self._evdev_fds:
                self._evdev_fds.remove(fd)
            return False
        fmt = "llHHI"
        sz = struct.calcsize(fmt)
        try:
            data = os.read(fd, sz * 16)
        except OSError:
            return True
        for off in range(0, len(data) - sz + 1, sz):
            _s, _u, ev_type, code, value = struct.unpack_from(fmt, data, off)
            if ev_type == 1 and value == 1:  # EV_KEY press
                keymap = {
                    115: "vol_up",
                    114: "vol_down",
                    113: "mute",
                    164: "play_pause",
                    200: "play_pause",
                    201: "play_pause",
                    163: "next",
                    165: "prev",
                }
                act = keymap.get(code)
                if act:
                    self.on_media_action(act, source=f"evdev:{code}")
        return True

    # ------------------------------------------------------------------
    # Command Deck, Mode Router & Screen Sync
    # ------------------------------------------------------------------
    def _deck(self) -> list[dict[str, Any]]:
        items = self.cfg.get("deck") or []
        if not items:
            return [{"label": "Play / Pause TV", "type": "tv_key", "key": "MEDIA_PLAY_PAUSE"}]
        return items

    def _armed_item(self) -> dict[str, Any]:
        items = self._deck()
        return items[self.deck_idx % len(items)]

    def _on_tv_state(self, _state: dict) -> bool:
        if self.mode == "tv":
            self._sync_watch_screen()
        return False

    def _tv_status_tag(self) -> str:
        st = self.tv.state
        if not st.get("connected") or not st.get("is_on"):
            return "TV Off"
        if st.get("app"):
            return str(st["app"])
        return "TV On"

    def _sync_watch_screen(self) -> None:
        if self.mode == "tv":
            items = self._deck()
            idx = self.deck_idx % len(items)
            item = items[idx]
            label = str(item.get("label", "Command"))
            if item.get("type") == "tv_power":
                label = "Sleep TCL TV" if self.tv.state.get("is_on") else "Wake TCL TV"
            tag = self._tv_status_tag()
            # Watch Music UI shows 2 crisp lines: title on top, artist underneath.
            title = label[:28]
            artist = f"{idx + 1}/{len(items)} {tag}"[:28]
            album = "TV Mode"
            vol = int(self.tv.state.get("volume") or 50)
        else:
            title = "Laptop Remote"
            artist = "Linux Desktop"
            album = "Laptop Mode"
            vol = 50

        self.player.update_display(title=title, artist=artist, album=album, playing=self.playing)
        if self.session_player is not None:
            self.session_player.update_display(title=title, artist=artist, album=album, playing=self.playing)
        self._push_ble_music_screen(title=title, artist=artist, playing=self.playing, vol=vol)

    def _push_ble_music_screen(self, title: str, artist: str, playing: bool, vol: int) -> None:
        if not self._ble:
            return

        def tlv(tag_lo: int, val: bytes) -> bytes:
            return bytes([0xAB, tag_lo, len(val)]) + val

        payload = (
            tlv(0x01, artist[:30].encode("utf-16-be"))
            + tlv(0x02, title[:40].encode("utf-16-be"))
            + tlv(0x03, bytes([3 if playing else 2]))
            + tlv(0x04, bytes([100]))
            + tlv(0x05, bytes([max(0, min(100, vol))]))
        )
        self._ble_write(bytes.fromhex("01 e2 ab 06 01 01"))
        time.sleep(0.02)
        for f in hw.build_chunked(0xE2, 0xAB, 0xAB, payload, max_chunk=16):
            self._ble_write(f)
            time.sleep(0.02)

    def _toggle_mode(self, target: str | None = None) -> str:
        now = time.monotonic()
        if target is None and now - self._last_toggle_ts < 1.4:
            return self.mode
        self._last_toggle_ts = now

        # Silence watch Find Phone ringing immediately
        self._ble_write_33f1(bytes.fromhex("D1 0A 00"))
        self._ble_write(bytes.fromhex("01 a5 ab 12 01 00"))

        if target in ("tv", "laptop"):
            self.mode = target
        else:
            self.mode = "laptop" if self.mode == "tv" else "tv"

        self.last_event = f"mode -> {self.mode.upper()}"
        _log(f"==> MODE: {self.mode.upper()}")
        self._sync_watch_screen()

        if self.mode == "tv":
            self.enqueue_alert(
                "TV Command Deck",
                f"Armed: {self._armed_item().get('label')} (Prev/Next scrolls, Play runs)",
                app_name="Wrist Hub",
                pattern="done",
                play_audio=False,
            )
        else:
            self.enqueue_alert(
                "Laptop Remote",
                "Music buttons now steer Laptop playback & volume",
                app_name="Wrist Hub",
                pattern="done",
                play_audio=False,
            )
        return self.mode

    def on_media_action(self, action: str, source: str = "") -> None:
        now = time.monotonic()
        if action in ("play_pause", "next", "prev") and now - self._last_media_ts < 0.22:
            return
        if action in ("play_pause", "next", "prev"):
            self._last_media_ts = now

        self.last_event = f"{self.mode}:{action} ({source})"
        _log(f"EVENT [{self.mode.upper()}] {action} via {source}")

        if self.mode == "tv":
            items = self._deck()
            if action == "next":
                self.deck_idx = (self.deck_idx + 1) % len(items)
                self._sync_watch_screen()
                return
            if action == "prev":
                self.deck_idx = (self.deck_idx - 1) % len(items)
                self._sync_watch_screen()
                return
            if action == "play_pause":
                self.playing = not self.playing
                self._sync_watch_screen()
                self._execute_action(self._armed_item())
                return
            if action == "vol_up":
                self.tv.send_async({"cmd": "key", "key": "VOLUME_UP"}, label="VOL+")
                return
            if action == "vol_down":
                self.tv.send_async({"cmd": "key", "key": "VOLUME_DOWN"}, label="VOL-")
                return
            if action == "mute":
                self.tv.send_async({"cmd": "key", "key": "MUTE"}, label="MUTE")
                return
        else:
            if action == "play_pause":
                self.playing = not self.playing
                self._sync_watch_screen()
                self._laptop_mpris("PlayPause")
                return
            if action == "next":
                self._laptop_mpris("Next")
                return
            if action == "prev":
                self._laptop_mpris("Previous")
                return
            if action == "vol_up":
                self._run_bg(["wpctl", "set-volume", "-l", "1.2", "@DEFAULT_AUDIO_SINK@", "5%+"], "laptop-vol+")
                return
            if action == "vol_down":
                self._run_bg(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "5%-"], "laptop-vol-")
                return
            if action == "mute":
                self._run_bg(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"], "laptop-mute")
                return

    def _execute_action(self, item: dict[str, Any]) -> None:
        atype = item.get("type", "")
        label = item.get("label", atype)
        _log(f"EXEC [{label}] type={atype}")

        if atype == "tv_key":
            key = str(item.get("key", "MEDIA_PLAY_PAUSE"))
            self.tv.send_async({"cmd": "key", "key": key}, label=key)
        elif atype == "tv_power":
            self.tv.send_async({"cmd": "power_toggle"}, label="POWER")
        elif atype == "tv_mute":
            self.tv.send_async({"cmd": "key", "key": "MUTE"}, label="MUTE")
        elif atype == "laptop_screen_off":
            self._blank_laptop_screen()
        elif atype == "bedtime":
            self.tv.send_async({"cmd": "power_off"}, label="BEDTIME_TV_OFF")
            self._blank_laptop_screen()
            self.set_raise_to_wake("off")
            self.enqueue_alert("Bedtime", "TV off, laptop dark, Raise-to-Wake OFF. Don't panic.", app_name="Wrist Hub", play_audio=False)
        elif atype == "voice_t3":
            self.trigger_voice_capture()
        elif atype == "raise_toggle":
            self.set_raise_to_wake("toggle")
        elif atype == "mode_toggle":
            self._toggle_mode()
        elif atype == "t3_nudge":
            threading.Thread(target=self._t3_status_push, daemon=True).start()
        elif atype == "shell":
            cmd = str(item.get("cmd", "")).strip()
            if cmd:
                self._run_bg(["bash", "-lc", cmd], label=f"shell:{label}")

    def _run_bg(self, cmd: list[str], label: str) -> None:
        def _w():
            try:
                subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
            except Exception as exc:
                _log(f"  [{label}] error: {exc}")
        threading.Thread(target=_w, daemon=True).start()

    def _blank_laptop_screen(self) -> None:
        def _w():
            # GNOME Wayland Mutter DisplayConfig PowerSaveMode=3 (off)
            res = subprocess.run(
                [
                    "gdbus", "call", "--session",
                    "--dest", "org.gnome.Mutter.DisplayConfig",
                    "--object-path", "/org/gnome/Mutter/DisplayConfig",
                    "--method", "org.freedesktop.DBus.Properties.Set",
                    "org.gnome.Mutter.DisplayConfig",
                    "PowerSaveMode",
                    "<int32 3>",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=4,
            )
            if res.returncode != 0 and shutil.which("xset"):
                subprocess.run(["xset", "dpms", "force", "off"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)
        threading.Thread(target=_w, daemon=True).start()

    def _laptop_mpris(self, method: str) -> None:
        def _w():
            try:
                bus_obj = self.sess_bus.get_object("org.freedesktop.DBus", "/org/freedesktop/DBus")
                names = dbus.Interface(bus_obj, "org.freedesktop.DBus").ListNames()
                players = [
                    str(n)
                    for n in names
                    if str(n).startswith("org.mpris.MediaPlayer2.") and str(n) != MPRIS_BUS_NAME
                ]
                if not players:
                    _log(f"  [Laptop MPRIS] no active desktop player for {method}")
                    return
                for p in players:
                    try:
                        obj = self.sess_bus.get_object(p, "/org/mpris/MediaPlayer2")
                        getattr(dbus.Interface(obj, MPRIS_PLAYER_IFACE), method)()
                    except Exception:
                        pass
                _log(f"  [Laptop MPRIS] {method} -> {', '.join(players)}")
            except Exception as exc:
                _log(f"  [Laptop MPRIS] error: {exc}")
        threading.Thread(target=_w, daemon=True).start()

    # ------------------------------------------------------------------
    # Night Raise-to-Wake Suppression (Sleep Movement Fix!)
    # ------------------------------------------------------------------
    def _is_night_now(self) -> bool:
        ncfg = self.cfg.get("night", {})
        st = _parse_hhmm(str(ncfg.get("start", "22:30")), (22, 30))
        en = _parse_hhmm(str(ncfg.get("end", "07:30")), (7, 30))
        return _in_time_window(st, en)

    def _desired_raise_state(self) -> bool:
        if self._raise_override == "on":
            return True
        if self._raise_override == "off":
            return False
        ncfg = self.cfg.get("night", {})
        if not ncfg.get("raise_to_wake_schedule", True):
            return True
        return not self._is_night_now()

    def _apply_night_raise_policy(self, force: bool = False) -> bool:
        desired = self._desired_raise_state()
        if not force and self._raise_pushed is desired:
            return desired
        if not self._ble:
            return desired
        val = 1 if desired else 0
        ok = self._ble_write(bytes([0x01, 0xA5, 0xAB, 0x01, 0x01, val]))
        if ok:
            self._raise_pushed = desired
            _log(f"Raise-to-Wake set -> {'ON' if desired else 'OFF'} (policy={self._raise_override}, night={self._is_night_now()})")
        return desired

    def _night_policy_tick(self) -> bool:
        self._apply_night_raise_policy(force=False)
        return True

    def set_raise_to_wake(self, state: str) -> dict:
        if state == "toggle":
            cur = self._raise_pushed if self._raise_pushed is not None else self._desired_raise_state()
            self._raise_override = "off" if cur else "on"
        elif state in ("on", "off", "auto"):
            self._raise_override = state
        desired = self._apply_night_raise_policy(force=True)
        self.enqueue_alert(
            f"Raise-to-Wake {'ON' if desired else 'OFF'}",
            f"Mode: {self._raise_override}",
            app_name="Wrist Hub",
            play_audio=False,
        )
        return {"ok": True, "enabled": desired, "override": self._raise_override}

    # ------------------------------------------------------------------
    # Voice-to-T3 Think Pad Capture
    # ------------------------------------------------------------------
    def _check_hfp_voice_trigger(self) -> bool:
        if self._voice_busy:
            return False
        # Verify whether PipeWire actually has bluez_input.<MAC>
        mac_u = self.mac.upper().replace(":", "_")
        try:
            out = subprocess.check_output(["pw-dump"], text=True, timeout=2)
            has_hfp = f"bluez_input.{mac_u}" in out
        except Exception:
            has_hfp = False
        if has_hfp and not self._hfp_seen:
            self._hfp_seen = True
            _log("Watch HFP microphone activated -> launching Voice-to-T3!")
            self.trigger_voice_capture()
        elif not has_hfp:
            self._hfp_seen = False
        return False

    def trigger_voice_capture(
        self,
        force_thread: bool = False,
        text_override: str = "",
        result_cb=None,
    ) -> bool:
        if self._voice_busy:
            if result_cb:
                result_cb({"ok": False, "error": "voice capture already in progress"})
            return False
        self._voice_busy = True

        def _worker():
            try:
                vcfg = self.cfg.get("voice", {})
                project_id = vcfg.get("project_id", "e3e1c1c5-e085-4b0d-88f5-bb849c3e8a0e")
                model = vcfg.get("model", "tiny.en")
                max_sec = str(vcfg.get("max_sec", 9.0))
                py = str(VOICE_VENV_PY) if VOICE_VENV_PY.exists() else sys.executable

                if not text_override:
                    GLib.idle_add(
                        self.enqueue_alert,
                        "Listening...",
                        "Speak now for TV action or new T3 Think Pad thread",
                        "Voice -> T3",
                        "alert",
                        True,
                    )
                    time.sleep(0.5)

                cmd = [
                    py,
                    str(HERE / "voice_bridge.py"),
                    "--mac", self.mac,
                    "--project", project_id,
                    "--model", model,
                    "--max-sec", max_sec,
                ]
                if force_thread:
                    cmd.append("--force-thread")
                if text_override:
                    cmd.extend(["--text", text_override])

                res = subprocess.run(cmd, capture_output=True, text=True, timeout=35)
                raw = (res.stdout or "").strip()
                parsed = json.loads(raw) if raw else {"ok": False, "error": res.stderr.strip() or "no output"}
                _log(f"Voice result: {parsed}")

                if parsed.get("ok"):
                    kind = parsed.get("kind")
                    transcript = parsed.get("transcript", "")
                    if kind == "intent":
                        intent = parsed.get("intent")
                        if intent == "tv_key":
                            self.tv.send_async({"cmd": "key", "key": parsed.get("key", "MEDIA_PLAY_PAUSE")}, label="VOICE_TV")
                        elif intent == "tv_off":
                            self.tv.send_async({"cmd": "power_off"}, label="VOICE_TV_OFF")
                        elif intent == "tv_on":
                            self.tv.send_async({"cmd": "power_on"}, label="VOICE_TV_ON")
                        elif intent == "bedtime":
                            GLib.idle_add(self._execute_action, {"type": "bedtime", "label": "Voice Bedtime"})
                        elif intent == "laptop_screen_off":
                            GLib.idle_add(self._blank_laptop_screen)
                        elif intent == "raise_off":
                            GLib.idle_add(self.set_raise_to_wake, "off")
                        elif intent == "raise_on":
                            GLib.idle_add(self.set_raise_to_wake, "on")
                        GLib.idle_add(
                            self.enqueue_alert,
                            "Voice Action Done",
                            transcript,
                            "Voice -> Room",
                            "done",
                            True,
                        )
                    elif kind == "t3_thread":
                        GLib.idle_add(
                            self.enqueue_alert,
                            "T3 Thread Started",
                            _clean_text(transcript, 100),
                            "Voice -> T3",
                            "done",
                            True,
                        )
                elif parsed.get("empty"):
                    GLib.idle_add(
                        self.enqueue_alert,
                        "Voice Timeout",
                        "No speech heard — try again anytime.",
                        "Voice -> T3",
                        "alert",
                        False,
                    )
                else:
                    GLib.idle_add(
                        self.enqueue_alert,
                        "Voice Error",
                        str(parsed.get("error", "failed"))[:90],
                        "Voice -> T3",
                        "alert",
                        False,
                    )

                if result_cb:
                    result_cb(parsed)
            except Exception as exc:
                err = {"ok": False, "error": str(exc)}
                _log(f"Voice capture error: {exc}")
                if result_cb:
                    result_cb(err)
            finally:
                self._voice_busy = False

        threading.Thread(target=_worker, daemon=True, name="voice-capture").start()
        return True

    # ------------------------------------------------------------------
    # Live Weather Push (01 E0 AC 02 -> Open-Meteo -> 01 E0 AB AB)
    # ------------------------------------------------------------------
    def _fetch_weather(self) -> dict:
        wcfg = self.cfg.get("weather", {})
        cache_sec = int(wcfg.get("cache_minutes", 15)) * 60
        if self._weather_cache and (time.monotonic() - self._weather_cache[0]) < cache_sec:
            return self._weather_cache[1]

        city = str(wcfg.get("city", "")).strip()
        lat = float(wcfg.get("lat", 0.0) or 0.0)
        lon = float(wcfg.get("lon", 0.0) or 0.0)

        if not city or (lat == 0.0 and lon == 0.0):
            if self._geo_cache:
                city, lat, lon = self._geo_cache
            else:
                req = urllib.request.Request(
                    "http://ip-api.com/json/?fields=city,lat,lon",
                    headers={"User-Agent": "wrist-hub/1.0"},
                )
                with urllib.request.urlopen(req, timeout=6) as resp:
                    geo = json.loads(resp.read().decode("utf-8"))
                city = geo.get("city") or "Local"
                lat = float(geo.get("lat", 49.49))
                lon = float(geo.get("lon", 8.46))
                self._geo_cache = (city, lat, lon)

        url = (
            f"https://api.open-meteo.com/v1/forecast?latitude={lat:.4f}&longitude={lon:.4f}"
            "&current=temperature_2m,weather_code&daily=temperature_2m_max,temperature_2m_min"
            "&timezone=auto&forecast_days=1"
        )
        req = urllib.request.Request(url, headers={"User-Agent": "wrist-hub/1.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        cur = data.get("current", {})
        daily = data.get("daily", {})
        temp = round(float(cur.get("temperature_2m", 15)))
        hi = round(float((daily.get("temperature_2m_max") or [temp + 2])[0]))
        lo = round(float((daily.get("temperature_2m_min") or [temp - 2])[0]))
        wmo = int(cur.get("weather_code", 0))
        if wmo == 0:
            code = 1  # sun
        elif wmo in (1, 2):
            code = 2  # partly cloudy
        elif wmo in (3, 45, 48):
            code = 3  # overcast/fog
        elif wmo in (71, 73, 75, 77, 85, 86):
            code = 8  # snow
        else:
            code = 4  # rain/drizzle/storm

        result = {"city": city, "temp": temp, "hi": hi, "lo": lo, "code": code}
        self._weather_cache = (time.monotonic(), result)
        return result

    def _push_weather_worker(self) -> dict:
        try:
            w = self._fetch_weather()
            city_b = w["city"].encode("utf-16-be")
            now_ts = int(time.time())

            def tlv(tag_lo: int, val: bytes) -> bytes:
                return bytes([0xAB, tag_lo, len(val)]) + val

            payload = (
                tlv(0x05, city_b)
                + tlv(0x06, struct.pack(">h", w["temp"]))
                + tlv(0x07, struct.pack(">h", w["hi"]))
                + tlv(0x08, struct.pack(">h", w["lo"]))
                + tlv(0x09, bytes([w["code"] & 0xFF]))
                + tlv(0x0B, struct.pack(">I", now_ts))
            )
            frames = hw.build_chunked(0xE0, 0xAB, 0xAB, payload, max_chunk=180)
            for f in frames:
                self._ble_write(f)
                time.sleep(0.03)
            _log(f"Weather pushed: {w['city']} {w['temp']}°C ({w['lo']}..{w['hi']}°C)")
            return {"ok": True, **w}
        except Exception as exc:
            _log(f"Weather push failed: {exc}")
            return {"ok": False, "error": str(exc)}

    # ------------------------------------------------------------------
    # Instant BLE Notifications + Already-Connected A2DP Chimes (<0.2s!)
    # ------------------------------------------------------------------
    def enqueue_alert(
        self,
        title: str,
        body: str,
        app_name: str = "HHGG Guide",
        pattern: str = "done",
        play_audio: bool = True,
    ) -> bool:
        self._alert_q.put((title, body, app_name, pattern, play_audio))
        return False

    def _push_ble_notification(self, title: str, body: str, app_name: str, vibrate: bool = True) -> bool:
        if not self._ble:
            return False
        app_b = app_name[:30].encode("utf-16-be")
        title_b = title[:60].encode("utf-16-be")
        body_b = body[:115].encode("utf-16-be")
        mid = int(time.time()) % 250 + 1

        def tlv(tag_lo: int, val: bytes) -> bytes:
            return bytes([0xAB, tag_lo, len(val)]) + val

        payload = (
            tlv(0x01, app_b)
            + tlv(0x03, body_b)
            + tlv(0x04, bytes([mid]))
            + tlv(0x07, title_b)
            + tlv(0x08, b"\x01")
            + tlv(0x09, b"\x01" if vibrate else b"\x00")
        )
        ok = True
        for f in hw.build_chunked(0xB0, 0xAB, 0xAB, payload, max_chunk=16):
            if not self._ble_write(f):
                ok = False
                break
            time.sleep(0.015)
        if ok and self.cfg.get("alerts", {}).get("extra_buzz", False):
            self._ble_write(bytes.fromhex("01 a5 ab 04 01 01"))
            time.sleep(0.45)
            self._ble_write(bytes.fromhex("01 a5 ab 04 01 00"))
        return ok

    def play_chime_now(self, pattern: str = "done") -> bool:
        if not self.cfg.get("alerts", {}).get("watch_chime", True):
            return False
        sink = self._a2dp_sink or hw.find_watch_audio_sink(self.mac)
        if not sink:
            return False
        with self._chime_lock:
            saved_anchor = self._vol_anchor
            self._ignore_vol_until = time.monotonic() + 5.0
            self._set_transport_volume(112)
            self._ignore_vol_until = time.monotonic() + 5.0
            time.sleep(0.05)
            try:
                ok = hw.play_sub_etha_chime(pattern=pattern, target=sink, volume=1.0, lead_silence=0.18)
                if ok:
                    time.sleep(0.08)
                return ok
            finally:
                self._set_transport_volume(saved_anchor if 20 <= saved_anchor <= 105 else 64)
                self._ignore_vol_until = time.monotonic() + 3.5

    def _alert_worker(self) -> None:
        while not self.stop_event.is_set():
            try:
                title, body, app_name, pattern, want_audio = self._alert_q.get(timeout=0.5)
            except queue.Empty:
                continue
            _log(f"ALERT [{app_name}] ({pattern}) {title} — {body}")
            quiet_night = self._is_night_now() and self.cfg.get("night", {}).get("quiet_chimes", True)
            self._push_ble_notification(title=title, body=body, app_name=app_name, vibrate=not quiet_night)
            if want_audio and not quiet_night:
                self.play_chime_now(pattern=pattern)

    # ------------------------------------------------------------------
    # T3 Code & Zulip Background Watchers
    # ------------------------------------------------------------------
    def _t3_status_push(self) -> None:
        if not DEFAULT_T3_DB.exists():
            return
        try:
            con = sqlite3.connect(f"file:{DEFAULT_T3_DB}?mode=ro", uri=True, timeout=2.0)
            try:
                running = con.execute(
                    "SELECT COUNT(*) FROM orchestration_v2_projection_runs WHERE status = 'running'"
                ).fetchone()[0]
                pending = con.execute(
                    """
                    SELECT COALESCE(t.title, q.thread_id), q.kind
                    FROM orchestration_v2_projection_runtime_requests q
                    LEFT JOIN orchestration_v2_projection_threads t ON q.thread_id = t.thread_id
                    WHERE q.status = 'pending' LIMIT 3
                    """
                ).fetchall()
            finally:
                con.close()
            if pending:
                names = ", ".join(_clean_text(t, 28) for t, _ in pending)
                self.enqueue_alert(f"T3 Waiting ({len(pending)})", names, app_name="T3 Code", pattern="alert", play_audio=False)
            else:
                self.enqueue_alert("T3 Status", f"{running} agent(s) running · 0 waiting", app_name="T3 Code", pattern="done", play_audio=False)
        except Exception as exc:
            _log(f"T3 status check error: {exc}")

    def _t3_watcher(self) -> None:
        db_path = DEFAULT_T3_DB
        while not db_path.exists() and not self.stop_event.is_set():
            time.sleep(2.0)
        uri = f"file:{db_path}?mode=ro"
        known_runs: dict[str, str] = {}
        known_reqs: set[str] = set()
        seeded = False
        poll_sec = float(self.cfg.get("alerts", {}).get("t3_poll_sec", 1.5))

        while not self.stop_event.is_set():
            try:
                con = sqlite3.connect(uri, uri=True, timeout=2.0)
                try:
                    rows = con.execute(
                        """
                        SELECT r.run_id, r.status, r.ordinal, r.provider, COALESCE(t.title, r.thread_id)
                        FROM orchestration_v2_projection_runs r
                        LEFT JOIN orchestration_v2_projection_threads t ON r.thread_id = t.thread_id
                        ORDER BY r.requested_at DESC LIMIT 120
                        """
                    ).fetchall()
                    req_rows = con.execute(
                        """
                        SELECT q.runtime_request_id, q.kind, q.status, COALESCE(t.title, q.thread_id)
                        FROM orchestration_v2_projection_runtime_requests q
                        LEFT JOIN orchestration_v2_projection_threads t ON q.thread_id = t.thread_id
                        WHERE q.status = 'pending'
                        """
                    ).fetchall()
                finally:
                    con.close()

                if not seeded:
                    for run_id, status, *_ in rows:
                        known_runs[run_id] = status
                    for req_id, *_ in req_rows:
                        known_reqs.add(req_id)
                    seeded = True
                    _log(f"T3 watcher seeded ({len(known_runs)} runs)")
                else:
                    for run_id, status, ordinal, provider, title in rows:
                        prev = known_runs.get(run_id)
                        known_runs[run_id] = status
                        if prev == status:
                            continue
                        if status == "completed" and prev in ("running", None):
                            self.enqueue_alert(
                                f"T3 Done · {_clean_text(title or 'T3 Thread', 44)}",
                                f"Agent finished (run #{ordinal}, {provider or 'agent'})",
                                app_name="T3 Code",
                                pattern="done",
                            )
                        elif status == "failed" and prev in ("running", None):
                            self.enqueue_alert(
                                f"T3 Failed · {_clean_text(title or 'T3 Thread', 44)}",
                                f"Run #{ordinal} ended with error",
                                app_name="T3 Code",
                                pattern="alert",
                            )
                    cur_pending = set()
                    for req_id, kind, _st, title in req_rows:
                        cur_pending.add(req_id)
                        if req_id not in known_reqs:
                            known_reqs.add(req_id)
                            self.enqueue_alert(
                                f"T3 Input · {_clean_text(title or 'T3 Thread', 44)}",
                                f"Agent waiting for {kind or 'input'}",
                                app_name="T3 Code",
                                pattern="alert",
                            )
                    known_reqs &= cur_pending
            except sqlite3.OperationalError:
                pass
            except Exception as exc:
                _log(f"T3 watcher error: {exc}")
            self.stop_event.wait(poll_sec)

    def _zulip_watcher(self) -> None:
        site = os.environ.get("ZULIP_SITE", "").strip().rstrip("/")
        email = os.environ.get("ZULIP_EMAIL", "").strip()
        key = os.environ.get("ZULIP_API_KEY", "").strip()
        if not (site and email and key) and DEFAULT_ZULIPRC.exists():
            cp = configparser.ConfigParser()
            cp.read(DEFAULT_ZULIPRC)
            if "api" in cp:
                site = cp["api"].get("site", "").strip().rstrip("/")
                email = cp["api"].get("email", "").strip()
                key = cp["api"].get("key", "").strip()
        if not (site and email and key):
            _log("Zulip watcher skipped (no ~/.zuliprc)")
            return

        my_email = email.lower()
        acfg = self.cfg.get("alerts", {})
        forward_all = bool(acfg.get("zulip_all", False))
        allowed_streams = {str(s).lower() for s in (acfg.get("zulip_streams") or [])}

        def zreq(method: str, path: str, params: dict | None = None, timeout: int = 95) -> dict:
            token = base64.b64encode(f"{email}:{key}".encode("utf-8")).decode("ascii")
            headers = {"Authorization": f"Basic {token}", "User-Agent": "wrist-hub/1.0"}
            url = f"{site}{path}"
            data = None
            if params:
                enc = urllib.parse.urlencode(params)
                if method == "GET":
                    url = f"{url}?{enc}"
                else:
                    data = enc.encode("utf-8")
                    headers["Content-Type"] = "application/x-www-form-urlencoded"
            req = urllib.request.Request(url, data=data, headers=headers, method=method)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))

        _log(f"Zulip bridge connected to {site}")
        while not self.stop_event.is_set():
            try:
                reg = zreq(
                    "POST",
                    "/api/v1/register",
                    {"event_types": json.dumps(["message"]), "apply_markdown": "false", "client_gravatar": "false"},
                    timeout=30,
                )
                qid, last_id = reg["queue_id"], reg["last_event_id"]
                while not self.stop_event.is_set():
                    res = zreq("GET", "/api/v1/events", {"queue_id": qid, "last_event_id": str(last_id)}, timeout=95)
                    if res.get("result") != "success":
                        break
                    for ev in res.get("events", []):
                        last_id = max(last_id, ev.get("id", last_id))
                        if ev.get("type") != "message":
                            continue
                        msg = ev.get("message", {})
                        if msg.get("sender_email", "").lower() == my_email:
                            continue
                        flags = set(ev.get("flags", []))
                        stream = msg.get("display_recipient") if isinstance(msg.get("display_recipient"), str) else ""
                        is_dm = msg.get("type") == "private"
                        is_mention = bool(flags & {"mentioned", "wildcard_mentioned"})
                        if not (forward_all or is_dm or is_mention or (stream.lower() in allowed_streams)):
                            continue
                        sender = msg.get("sender_full_name") or msg.get("sender_email") or "Zulip"
                        content = _clean_text(msg.get("content", ""), 100)
                        if is_dm:
                            title, body = f"Zulip DM · {sender}", content
                        else:
                            topic = msg.get("subject", "")
                            title = f"Zulip · #{stream}"
                            body = f"{sender} [{topic}]: {content}" if topic else f"{sender}: {content}"
                        self.enqueue_alert(title, body, app_name="Zulip", pattern="zulip")
            except Exception as exc:
                if not self.stop_event.is_set():
                    _log(f"Zulip error: {exc} (retrying in 10s)")
                    self.stop_event.wait(10.0)

    # ------------------------------------------------------------------
    # Hot Config Reload & UNIX Control Socket (for wristctl)
    # ------------------------------------------------------------------
    def _check_config_reload(self) -> bool:
        try:
            if CONFIG_PATH.exists():
                mt = CONFIG_PATH.stat().st_mtime
                if mt != self._cfg_mtime:
                    self._cfg_mtime = mt
                    self.reload_config()
        except Exception as exc:
            _log(f"Config reload check error: {exc}")
        return True

    def reload_config(self) -> dict:
        self.cfg = load_config()
        self._cfg_mtime = CONFIG_PATH.stat().st_mtime
        self.deck_idx = self.deck_idx % len(self._deck())
        self._apply_night_raise_policy(force=True)
        self._sync_watch_screen()
        _log(f"Reloaded config ({len(self._deck())} deck items)")
        return {"ok": True, "deck_items": [d.get("label") for d in self._deck()]}

    def status_dict(self) -> dict:
        ncfg = self.cfg.get("night", {})
        return {
            "ok": True,
            "mac": self.mac,
            "mode": self.mode,
            "armed_label": self._armed_item().get("label", ""),
            "ble_connected": self._ble is not None,
            "a2dp_sink": self._a2dp_sink or hw.find_watch_audio_sink(self.mac),
            "avrcp_registered": self.avrcp_registered,
            "tv": self.tv.state,
            "raise_to_wake": {
                "enabled": self._raise_pushed if self._raise_pushed is not None else self._desired_raise_state(),
                "override": self._raise_override,
                "night_window": f"{ncfg.get('start', '22:30')}–{ncfg.get('end', '07:30')}",
                "is_night_now": self._is_night_now(),
            },
            "last_metrics": self._last_metrics,
            "last_event": self.last_event,
        }

    def pull_metrics(
        self,
        *,
        hours: int = 24,
        out_path: str = "",
        result_cb=None,
    ) -> None:
        """Non-disruptive biometric pull: pauses live BLE link cleanly, runs hhgg_watch.fetch_metrics, then reconnects."""
        if self._metrics_busy:
            if result_cb:
                result_cb({"ok": False, "error": "metrics pull already in progress"})
            return
        self._metrics_busy = True

        def _worker() -> None:
            try:
                self._close_ble()
                time.sleep(0.6)
                data = hw.fetch_metrics(mac=self.mac, hours=max(1, min(72, int(hours))))
                saved_to = ""
                if out_path:
                    p = Path(out_path).expanduser()
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(json.dumps(data, indent=2), encoding="utf-8")
                    saved_to = str(p.resolve())
                summary = {
                    "ok": True,
                    "pulled_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                    "hours": int(hours),
                    "battery": data.get("battery"),
                    "today_summary": data.get("today_summary"),
                    "motion_frames": len(data.get("motion_frames") or []),
                    "status_frames": len(data.get("status_frames") or []),
                    "sleep_history": len(data.get("sleep_history") or []),
                    "stress_samples": len((data.get("stress_history") or {}).get("samples") or []),
                    "out": saved_to,
                }
                self._last_metrics = summary
                self.last_event = f"metrics pull ({summary['motion_frames']} frames)"
                if result_cb:
                    result_cb(summary)
            except Exception as exc:
                _log(f"Non-disruptive metrics pull failed: {exc}")
                if result_cb:
                    result_cb({"ok": False, "error": str(exc)})
            finally:
                self._metrics_busy = False
                GLib.timeout_add(700, self._kick_connect_once)

        threading.Thread(target=_worker, daemon=True, name="metrics-pull").start()

    def _start_control_socket(self) -> None:
        try:
            if SOCK_PATH.exists():
                SOCK_PATH.unlink()
        except OSError:
            pass
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(str(SOCK_PATH))
        os.chmod(SOCK_PATH, 0o600)
        srv.listen(8)

        def _serve():
            while not self.stop_event.is_set():
                try:
                    srv.settimeout(1.0)
                    conn, _ = srv.accept()
                except socket.timeout:
                    continue
                except OSError:
                    break
                threading.Thread(target=self._handle_rpc_client, args=(conn,), daemon=True).start()
            srv.close()

        threading.Thread(target=_serve, daemon=True, name="control-sock").start()

    def _handle_rpc_client(self, conn: socket.socket) -> None:
        try:
            conn.settimeout(5.0)
            data = conn.recv(8192).decode("utf-8", errors="replace").strip()
            req = json.loads(data) if data else {}
            cmd = req.get("cmd", "")

            done = threading.Event()
            holder: dict[str, Any] = {}

            def _reply(obj: dict) -> None:
                holder["res"] = obj
                done.set()

            wait_timeout = 32.0
            if cmd == "status":
                GLib.idle_add(lambda: (_reply(self.status_dict()), False)[1])
            elif cmd == "mode":
                target = req.get("mode", "toggle")
                GLib.idle_add(lambda: (_reply({"ok": True, "mode": self._toggle_mode(None if target == "toggle" else target)}), False)[1])
            elif cmd == "raise":
                st = req.get("state", "toggle")
                GLib.idle_add(lambda: (_reply(self.set_raise_to_wake(st)), False)[1])
            elif cmd == "reload":
                GLib.idle_add(lambda: (_reply(self.reload_config()), False)[1])
            elif cmd == "notify":
                GLib.idle_add(
                    lambda: (
                        self.enqueue_alert(
                            req.get("title", "Wrist Hub"),
                            req.get("body", ""),
                            app_name="Wrist Hub",
                            pattern=req.get("pattern", "done"),
                            play_audio=bool(req.get("play_audio", True)),
                        ),
                        _reply({"ok": True}),
                        False,
                    )[2]
                )
            elif cmd == "chime":
                ok = self.play_chime_now(req.get("pattern", "done"))
                _reply({"ok": ok})
            elif cmd == "weather":
                _reply(self._push_weather_worker())
            elif cmd == "tv":
                act = req.get("action", "status")
                if act == "key":
                    _reply(self.tv.send({"cmd": "key", "key": req.get("key", "MEDIA_PLAY_PAUSE")}))
                elif act in ("power", "power_toggle"):
                    _reply(self.tv.send({"cmd": "power_toggle"}, timeout=22.0))
                elif act == "on":
                    _reply(self.tv.send({"cmd": "power_on"}, timeout=22.0))
                elif act == "off":
                    _reply(self.tv.send({"cmd": "power_off"}, timeout=8.0))
                else:
                    _reply(self.tv.send({"cmd": "status"}, timeout=6.0))
            elif cmd == "metrics":
                wait_timeout = 45.0
                self.pull_metrics(
                    hours=int(req.get("hours", 24)),
                    out_path=str(req.get("out", "")),
                    result_cb=_reply,
                )
            elif cmd == "voice":
                self.trigger_voice_capture(
                    force_thread=bool(req.get("force_thread", False)),
                    text_override=str(req.get("text", "")),
                    result_cb=_reply,
                )
            else:
                _reply({"ok": False, "error": f"unknown cmd: {cmd}"})

            done.wait(timeout=wait_timeout)
            out = holder.get("res", {"ok": False, "error": "timeout"})
            conn.sendall((json.dumps(out) + "\n").encode("utf-8"))
        except Exception as exc:
            try:
                conn.sendall((json.dumps({"ok": False, "error": str(exc)}) + "\n").encode("utf-8"))
            except OSError:
                pass
        finally:
            conn.close()


def main() -> None:
    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    hub = WristHub()

    def _sig(_signum, _frame):
        GLib.idle_add(hub.shutdown)

    signal.signal(signal.SIGINT, _sig)
    signal.signal(signal.SIGTERM, _sig)
    hub.start()


if __name__ == "__main__":
    main()
