#!/usr/bin/env python3
"""
Passive BLE event sniffer for FT_A2900_6603 (Actions ATS3085).
Captures live button taps (Music controls, Find Phone, Camera, Voice Assistant)
across 34F2, 33F2, e49a3003 (Actions Voice pipe), and FFD2.

Strictly read-only on vendor/OTA services (only subscribes to notifications via CCCD).
"""

from __future__ import annotations

import json
import os
import select
import struct
import sys
import time
from pathlib import Path

import hhgg_watch as hw

OUT_JSON = Path(__file__).parent / "watch_button_capture.json"

NOTIFY_CHANNELS = [
    ("34F2 (JX Main)", 0x003A, 0x003B),
    ("33F2 (UTE Legacy)", 0x0034, 0x0035),
    ("e49a3003 (Actions Voice Pipe)", 0x0028, 0x0029),
    ("FFD2 (Aux Notify)", 0x001F, 0x0020),
]

HANDLE_TO_NAME = {val_h: name for name, val_h, _ in NOTIFY_CHANNELS}


def decode_jx_event(pkt: bytes) -> str:
    if len(pkt) < 4 or pkt[0] != 0x01:
        return "non-JX"
    grp, hi, lo = pkt[1], pkt[2], pkt[3]
    rest = pkt[4:]
    if grp == 0xE2 and hi == 0xAC:
        music_map = {
            0x01: "Play/Pause or Music key",
            0x02: "Next?",
            0x03: "Prev?",
            0x04: "Vol+?",
            0x05: "Vol-?",
        }
        return f"MUSIC event (lo=0x{lo:02X}, data={rest.hex(' ')}) [{music_map.get(lo, '?')}]"
    if grp == 0xA5 and hi == 0xAC:
        a5_map = {0x01: "Camera Shutter", 0x02: "Find Phone"}
        return f"CONTROL event ({a5_map.get(lo, f'0x{lo:02X}')}, data={rest.hex(' ')})"
    if grp == 0xEF:
        return f"AI/VOICE event (hi=0x{hi:02X} lo=0x{lo:02X}, data={rest.hex(' ')})"
    if grp == 0xB0:
        return f"NOTIF ack (hi=0x{hi:02X} lo=0x{lo:02X}, data={rest.hex(' ')})"
    if grp == 0xB2:
        return f"NOTIF gate ack (data={rest.hex(' ')})"
    return f"JX grp=0x{grp:02X} cmd=0x{hi:02X}{lo:02X} data={rest.hex(' ')}"


def push_banner_on_open_link(ble: hw.DirectBLEWatch, title: str, body: str) -> None:
    app_b = "HHGG Remote".encode("utf-16-be")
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
        + tlv(0x09, b"\x01")
    )
    for f in hw.build_chunked(0xB0, 0xAB, 0xAB, payload, max_chunk=16):
        ble.write(f)
        time.sleep(0.025)


def main() -> int:
    duration = float(sys.argv[1]) if len(sys.argv) > 1 else 40.0
    events: list[dict] = []

    with hw.DirectBLEWatch(hw.DEFAULT_MAC, connect_timeout=8.0) as ble:
        # Subscribe to extra notify CCCDs (34F2 is already subscribed in __enter__)
        for name, val_h, cccd_h in NOTIFY_CHANNELS:
            if cccd_h == hw.HANDLE_34F2_CCCD:
                continue
            try:
                os.write(ble.fd, struct.pack("<BHH", 0x12, cccd_h, 0x0001))
                ble._read_att_reply(expected_op=0x13, timeout=1.5)
                print(f"Subscribed to {name} (val=0x{val_h:04X}, cccd=0x{cccd_h:04X})")
            except Exception as exc:
                print(f"Skip {name} CCCD 0x{cccd_h:04X}: {exc}")

        # Let the user know on their wrist that the live window is open!
        push_banner_on_open_link(
            ble,
            "Remote Test LIVE",
            f"Tap Music (Play/Vol/Next), Find Phone, or Voice now ({int(duration)}s)!",
        )
        print(f"\n>>> LISTENING FOR {duration:.0f}s — tap watch buttons now! <<<", flush=True)

        t0 = time.monotonic()
        deadline = t0 + duration
        while True:
            rem = deadline - time.monotonic()
            if rem <= 0:
                break
            rdy, _, _ = select.select([ble.fd], [], [], min(rem, 0.5))
            if not rdy:
                continue
            pdu = os.read(ble.fd, 512)
            if not pdu:
                print("BLE link closed by watch.")
                break
            op = pdu[0]
            if op == 0x02 and len(pdu) >= 3:
                peer_mtu = struct.unpack("<H", pdu[1:3])[0]
                ble.mtu = min(247, peer_mtu)
                os.write(ble.fd, struct.pack("<BH", 0x03, ble.mtu))
                continue
            if op == 0x1B and len(pdu) >= 3:
                h = struct.unpack("<H", pdu[1:3])[0]
                val = pdu[3:]
                dt = round(time.monotonic() - t0, 2)
                ch = HANDLE_TO_NAME.get(h, f"handle 0x{h:04X}")
                decoded = decode_jx_event(val) if h == 0x003A else f"raw {len(val)}B"
                ev = {
                    "t_sec": dt,
                    "handle": f"0x{h:04X}",
                    "channel": ch,
                    "hex": val.hex(" "),
                    "decoded": decoded,
                }
                events.append(ev)
                print(f"  [{dt:5.2f}s] {ch}: {val.hex(' ')}  --> {decoded}", flush=True)
            else:
                dt = round(time.monotonic() - t0, 2)
                print(f"  [{dt:5.2f}s] ATT op=0x{op:02X}: {pdu.hex(' ')}", flush=True)

        # Count non-ack events
        interesting = [e for e in events if not e["decoded"].startswith("NOTIF")]
        try:
            push_banner_on_open_link(
                ble,
                "Remote Test Done",
                f"Captured {len(interesting)} watch button/event packet(s)!",
            )
            ble._pump(0.4)
        except Exception:
            pass

    try:
        hw.disconnect_watch_a2dp()
    except Exception:
        pass

    OUT_JSON.write_text(json.dumps({"duration_sec": duration, "events": events}, indent=2))
    print(f"\nSaved {len(events)} total packets to {OUT_JSON}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
