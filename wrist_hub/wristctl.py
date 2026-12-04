#!/usr/bin/env python3
"""
wristctl — CLI client for the always-on Sub-Etha Wrist Hub daemon.

Examples:
    wristctl status
    wristctl mode tv | laptop | toggle
    wristctl raise on | off | auto
    wristctl voice [--force-thread]
    wristctl notify "Title" "Body" [--pattern done|zulip|alert] [--silent]
    wristctl chime done | zulip | alert
    wristctl weather
    wristctl tv key MEDIA_PLAY_PAUSE | power | status
    wristctl reload
    wristctl idea "Disable chimes during Zoom calls"
"""

from __future__ import annotations

import json
import os
import socket
import sys
import time
from pathlib import Path

SOCK_PATH = Path(f"/run/user/{os.getuid()}/wrist-hub.sock")
CONFIG_PATH = Path.home() / ".config" / "wrist-hub" / "config.toml"
BACKLOG_PATH = Path(__file__).resolve().parent / "BACKLOG.md"


def rpc(payload: dict, timeout: float = 20.0) -> dict:
    if not SOCK_PATH.exists():
        raise RuntimeError(
            f"wrist-hub is not running ({SOCK_PATH} missing). "
            f"Check: systemctl --user status wrist-hub.service"
        )
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(str(SOCK_PATH))
        s.sendall((json.dumps(payload) + "\n").encode("utf-8"))
        chunks: list[bytes] = []
        while True:
            data = s.recv(4096)
            if not data:
                break
            chunks.append(data)
            if b"\n" in data:
                break
        raw = b"".join(chunks).decode("utf-8", errors="replace").strip()
        return json.loads(raw) if raw else {"ok": False, "error": "empty reply"}
    finally:
        s.close()


def _print_status(st: dict) -> None:
    ble = "connected" if st.get("ble_connected") else "reconnecting..."
    a2dp = st.get("a2dp_sink") or "disconnected"
    tv_state = "offline"
    tv = st.get("tv") or {}
    if tv.get("connected"):
        if tv.get("is_on"):
            app = f" ({tv['app']})" if tv.get("app") else ""
            vol = f" · vol {tv['volume']}" if tv.get("volume") is not None else ""
            tv_state = f"ON{app}{vol}"
        else:
            tv_state = "standby"
    rtw = st.get("raise_to_wake") or {}
    rtw_cur = "ON" if rtw.get("enabled") else ("OFF" if rtw.get("enabled") is False else "unknown")
    print(f"Mode:          {str(st.get('mode', '?')).upper()}")
    print(f"Armed item:    {st.get('armed_label', '-')}")
    print(f"Watch BLE:     {ble} ({st.get('mac')})")
    print(f"Watch A2DP:    {a2dp}")
    print(f"AVRCP Player:  {'registered' if st.get('avrcp_registered') else 'not registered'}")
    print(f"TCL 55T8A TV:  {tv_state}")
    print(f"Raise-to-Wake: {rtw_cur} (policy={rtw.get('override', 'auto')}, night={rtw.get('night_window', '-')})")
    print(f"Last event:    {st.get('last_event', '-')}")
    print(f"Config:        {CONFIG_PATH}")


def main() -> int:
    argv = sys.argv[1:]
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__.strip())
        return 0

    cmd = argv[0]

    if cmd == "idea":
        idea = " ".join(argv[1:]).strip()
        if not idea:
            print("Usage: wristctl idea \"your thought here\"", file=sys.stderr)
            return 2
        ts = time.strftime("%Y-%m-%d %H:%M")
        with BACKLOG_PATH.open("a", encoding="utf-8") as f:
            f.write(f"- [ ] ({ts}) {idea}\n")
        print(f"Logged idea to {BACKLOG_PATH}")
        return 0

    if cmd == "config":
        print(CONFIG_PATH)
        return 0

    try:
        if cmd == "status":
            res = rpc({"cmd": "status"})
            if "--json" in argv:
                print(json.dumps(res, indent=2))
            else:
                _print_status(res)
            return 0 if res.get("ok") else 1

        if cmd == "mode":
            target = argv[1] if len(argv) > 1 else "toggle"
            res = rpc({"cmd": "mode", "mode": target})
            print(json.dumps(res, indent=2))
            return 0 if res.get("ok") else 1

        if cmd == "raise":
            target = argv[1] if len(argv) > 1 else "toggle"
            res = rpc({"cmd": "raise", "state": target})
            print(json.dumps(res, indent=2))
            return 0 if res.get("ok") else 1

        if cmd == "voice":
            force_thread = "--force-thread" in argv
            text = ""
            if "--text" in argv:
                idx = argv.index("--text")
                text = argv[idx + 1] if idx + 1 < len(argv) else ""
            res = rpc({"cmd": "voice", "force_thread": force_thread, "text": text}, timeout=30.0)
            print(json.dumps(res, indent=2))
            return 0 if res.get("ok") else 1

        if cmd == "notify":
            if len(argv) < 3:
                print('Usage: wristctl notify "Title" "Body" [--pattern done|zulip|alert] [--silent]', file=sys.stderr)
                return 2
            title, body = argv[1], argv[2]
            pattern = "done"
            if "--pattern" in argv:
                i = argv.index("--pattern")
                if i + 1 < len(argv):
                    pattern = argv[i + 1]
            silent = "--silent" in argv
            res = rpc({"cmd": "notify", "title": title, "body": body, "pattern": pattern, "play_audio": not silent})
            print(json.dumps(res, indent=2))
            return 0 if res.get("ok") else 1

        if cmd == "chime":
            pattern = argv[1] if len(argv) > 1 else "done"
            res = rpc({"cmd": "chime", "pattern": pattern})
            print(json.dumps(res, indent=2))
            return 0 if res.get("ok") else 1

        if cmd == "weather":
            res = rpc({"cmd": "weather"})
            print(json.dumps(res, indent=2))
            return 0 if res.get("ok") else 1

        if cmd == "tv":
            sub = argv[1] if len(argv) > 1 else "status"
            if sub == "key" and len(argv) > 2:
                res = rpc({"cmd": "tv", "action": "key", "key": argv[2]})
            else:
                res = rpc({"cmd": "tv", "action": sub})
            print(json.dumps(res, indent=2))
            return 0 if res.get("ok") else 1

        if cmd == "metrics":
            hours = 24
            out_path = ""
            if "--hours" in argv:
                i = argv.index("--hours")
                if i + 1 < len(argv):
                    hours = int(argv[i + 1])
            if "--out" in argv:
                i = argv.index("--out")
                if i + 1 < len(argv):
                    out_path = argv[i + 1]
            res = rpc({"cmd": "metrics", "hours": hours, "out": out_path}, timeout=45.0)
            print(json.dumps(res, indent=2))
            return 0 if res.get("ok") else 1

        if cmd == "reload":
            res = rpc({"cmd": "reload"})
            print(json.dumps(res, indent=2))
            return 0 if res.get("ok") else 1

        print(f"Unknown command: {cmd}\n\n{__doc__.strip()}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
