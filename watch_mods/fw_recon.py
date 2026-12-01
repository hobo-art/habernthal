#!/usr/bin/env python3
"""
Strictly read-only BLE GATT & Firmware Internals Reconnaissance for FT_A2900_6603
(Actions ATS3085 / AT281SBV000152).

Safety guarantees:
  - Uses ONLY ATT read/discovery opcodes (0x10 Read By Group Type, 0x08 Read By Type,
    0x04 Find Information, 0x0A Read) plus verified read-only JX query opcodes (0xAA) on 34F1.
  - NEVER writes to Actions OTA/DFU characteristics (e49a...), mystery services (2222/5555/ffd0),
    or factory-reset opcodes.
"""

from __future__ import annotations

import json
import os
import struct
import sys
import time
from pathlib import Path

import hhgg_watch as hw

OUT_JSON = Path(__file__).parent / "fw_recon_report.json"

PROP_NAMES = [
    (0x01, "BROADCAST"),
    (0x02, "READ"),
    (0x04, "WRITE_NO_RSP"),
    (0x08, "WRITE"),
    (0x10, "NOTIFY"),
    (0x20, "INDICATE"),
    (0x40, "AUTH_WR"),
    (0x80, "EXT_PROPS"),
]

KNOWN_UUID16 = {
    0x1800: "Generic Access",
    0x1801: "Generic Attribute",
    0x180A: "Device Information",
    0x180F: "Battery Service",
    0x2222: "Vendor Service 0x2222",
    0x5555: "Vendor Service 0x5555",
    0x55FF: "UTE Classic Service (0x55FF)",
    0x56FF: "JX / Actions WatchLink Service (0x56FF)",
    0xFFD0: "Vendor Service 0xFFD0 (Legacy OTA/Aux?)",
    0x2A00: "Device Name",
    0x2A01: "Appearance",
    0x2A04: "Peripheral Preferred Connection Params",
    0x2A05: "Service Changed",
    0x2A19: "Battery Level",
    0x2A23: "System ID",
    0x2A24: "Model Number String",
    0x2A25: "Serial Number String",
    0x2A26: "Firmware Revision String",
    0x2A27: "Hardware Revision String",
    0x2A28: "Software Revision String",
    0x2A29: "Manufacturer Name String",
    0x2A50: "PnP ID",
    0x33F1: "UTE Classic Cmd/Bitmap",
    0x33F2: "UTE Classic Notify",
    0x34F1: "JX Cmd/Bulk Write + Capability Bitmap",
    0x34F2: "JX Notify",
}


def fmt_uuid(raw: bytes) -> tuple[str, str]:
    if len(raw) == 2:
        u16 = struct.unpack("<H", raw)[0]
        full = f"0000{u16:04x}-0000-1000-8000-00805f9b34fb"
        label = KNOWN_UUID16.get(u16, f"0x{u16:04X}")
        return full, label
    if len(raw) == 16:
        b = raw[::-1]
        full = (
            f"{b[0:4].hex()}-{b[4:6].hex()}-{b[6:8].hex()}-"
            f"{b[8:10].hex()}-{b[10:16].hex()}"
        )
        known128 = {
            "e49a25f8-f69a-11e8-8eb2-f2801f1b9fd1": "Actions BLE OTA (AOTA) Service",
            "e49a25e0-f69a-11e8-8eb2-f2801f1b9fd1": "Actions BLE OTA RX (Write)",
            "e49a28e1-f69a-11e8-8eb2-f2801f1b9fd1": "Actions BLE OTA TX (Notify)",
            "e49a3001-f69a-11e8-8eb2-f2801f1b9fd1": "Actions Auxiliary/Voice Vendor Service",
            "e49a3002-f69a-11e8-8eb2-f2801f1b9fd1": "Actions Aux/Voice RX",
            "e49a3003-f69a-11e8-8eb2-f2801f1b9fd1": "Actions Aux/Voice TX",
        }
        return full, known128.get(full, "Vendor 128-bit")
    return raw.hex(), "Unknown"


def fmt_props(p: int) -> list[str]:
    return [name for bit, name in PROP_NAMES if p & bit]


def att_req(ble: hw.DirectBLEWatch, pdu: bytes, expected_op: int) -> bytes | None:
    os.write(ble.fd, pdu)
    try:
        return ble._read_att_reply(expected_op=expected_op, timeout=3.0)
    except RuntimeError as e:
        # ATT Error Response (e.g., 0x0A Attribute Not Found = end of table)
        if "01 " in str(e):
            return None
        raise


def discover_primary_services(ble: hw.DirectBLEWatch) -> list[dict]:
    services = []
    start = 0x0001
    while start <= 0xFFFF:
        req = struct.pack("<BHHH", 0x10, start, 0xFFFF, 0x2800)
        resp = att_req(ble, req, 0x11)
        if not resp or len(resp) < 2:
            break
        item_len = resp[1]
        data = resp[2:]
        if item_len < 6 or len(data) < item_len:
            break
        last_end = start
        for off in range(0, len(data), item_len):
            chunk = data[off : off + item_len]
            if len(chunk) < item_len:
                break
            s_h, e_h = struct.unpack("<HH", chunk[:4])
            uuid_str, label = fmt_uuid(chunk[4:])
            services.append(
                {
                    "start_handle": f"0x{s_h:04X}",
                    "end_handle": f"0x{e_h:04X}",
                    "start_int": s_h,
                    "end_int": e_h,
                    "uuid": uuid_str,
                    "label": label,
                    "characteristics": [],
                }
            )
            last_end = e_h
        if last_end >= 0xFFFF:
            break
        start = last_end + 1
    return services


def discover_characteristics(ble: hw.DirectBLEWatch, s_h: int, e_h: int) -> list[dict]:
    chars = []
    start = s_h
    while start <= e_h:
        req = struct.pack("<BHHH", 0x08, start, e_h, 0x2803)
        resp = att_req(ble, req, 0x09)
        if not resp or len(resp) < 2:
            break
        item_len = resp[1]
        data = resp[2:]
        if item_len < 7 or len(data) < item_len:
            break
        last_decl = start
        for off in range(0, len(data), item_len):
            chunk = data[off : off + item_len]
            if len(chunk) < item_len:
                break
            decl_h = struct.unpack("<H", chunk[0:2])[0]
            props = chunk[2]
            val_h = struct.unpack("<H", chunk[3:5])[0]
            uuid_str, label = fmt_uuid(chunk[5:])
            chars.append(
                {
                    "decl_handle": f"0x{decl_h:04X}",
                    "value_handle": f"0x{val_h:04X}",
                    "value_int": val_h,
                    "properties_hex": f"0x{props:02X}",
                    "properties": fmt_props(props),
                    "uuid": uuid_str,
                    "label": label,
                }
            )
            last_decl = decl_h
        if last_decl >= e_h:
            break
        start = last_decl + 1
    return chars


def read_char_value(ble: hw.DirectBLEWatch, handle: int) -> dict | None:
    req = struct.pack("<BH", 0x0A, handle)
    resp = att_req(ble, req, 0x0B)
    if not resp:
        return None
    val = resp[1:]
    entry: dict = {
        "len": len(val),
        "hex": val.hex(" "),
    }
    if val and all(32 <= b < 127 or b in (0, 9, 10, 13) for b in val):
        entry["ascii"] = val.rstrip(b"\x00").decode("ascii", errors="replace")
    return entry


def parse_jx_tlvs(payload: bytes) -> dict[str, dict]:
    out = {}
    i = 0
    while i + 3 <= len(payload):
        tag = (payload[i] << 8) | payload[i + 1]
        ln = payload[i + 2]
        val = payload[i + 3 : i + 3 + ln]
        if len(val) < ln:
            break
        info: dict = {"hex": val.hex(" "), "len": ln}
        if val and all(32 <= b < 127 for b in val):
            info["ascii"] = val.decode("ascii")
        elif ln == 1:
            info["u8"] = val[0]
        elif ln == 2:
            info["u16_be"] = struct.unpack(">H", val)[0]
        elif ln == 4:
            info["u32_be"] = struct.unpack(">I", val)[0]
        out[f"0x{tag:04X}"] = info
        i += 3 + ln
    return out


def reassemble_jx(pkts: list[bytes], prefix: bytes) -> bytes:
    buf = bytearray()
    for p in pkts:
        if len(p) >= 6 and p[:4] == prefix:
            if p[4] == 0xFD:
                continue
            buf.extend(p[5:])
    return bytes(buf)


def main() -> int:
    report: dict = {
        "target_mac": hw.DEFAULT_MAC,
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S %Z"),
        "services": [],
        "jx_readonly_queries": {},
    }

    with hw.DirectBLEWatch(hw.DEFAULT_MAC) as ble:
        report["att_mtu"] = ble.mtu
        print("\n=== 1. Full Read-Only ATT GATT Service & Characteristic Discovery ===")
        services = discover_primary_services(ble)
        for svc in services:
            chars = discover_characteristics(ble, svc["start_int"], svc["end_int"])
            print(
                f"\nService {svc['start_handle']}..{svc['end_handle']}  "
                f"{svc['uuid']}  [{svc['label']}]"
            )
            for ch in chars:
                if "READ" in ch["properties"]:
                    ch["read_value"] = read_char_value(ble, ch["value_int"])
                val_note = ""
                if ch.get("read_value"):
                    rv = ch["read_value"]
                    val_note = f"  => {rv.get('ascii', rv['hex'])} ({rv['len']}B)"
                print(
                    f"  char decl={ch['decl_handle']} val={ch['value_handle']} "
                    f"{ch['uuid']} [{ch['label']}] props={','.join(ch['properties'])}{val_note}"
                )
            svc["characteristics"] = chars
        report["services"] = services

        print("\n=== 2. Strictly Read-Only JX Firmware/Device Info Queries (34F1) ===")
        queries = [
            ("device_info_all", "01 A4 AA AA"),
            ("battery", "01 A4 AA 16"),
            ("watchface_params", "01 E3 AA AA"),
            ("installed_watchfaces", "01 E3 AA 0B"),
            ("photo_watchface_cfg", "01 E3 AA 0C"),
            ("screen_info", "01 A5 AA 0F"),
            ("health_auto_cfg", "01 E1 AA AA"),
            ("ai_assistant", "01 EF AA 02"),
        ]
        for name, hex_cmd in queries:
            cmd = bytes.fromhex(hex_cmd)
            ble.rx_buf.clear()
            ble.write(cmd)
            pkts = ble.drain(1.1)
            entry: dict = {
                "cmd": hex_cmd,
                "raw_packets": [p.hex(" ") for p in pkts],
            }
            reasm = reassemble_jx(pkts, cmd[:4])
            if reasm:
                entry["reassembled_hex"] = reasm.hex(" ")
                tlvs = parse_jx_tlvs(reasm)
                if tlvs:
                    entry["tlvs"] = tlvs
            elif len(pkts) == 1 and len(pkts[0]) > 4:
                tail = pkts[0][4:]
                entry["tail_hex"] = tail.hex(" ")
            report["jx_readonly_queries"][name] = entry
            print(f"  {name} ({hex_cmd}): {len(pkts)} pkt(s)")
            if "tlvs" in entry:
                for k, v in entry["tlvs"].items():
                    disp = v.get("ascii") or v.get("u32_be") or v.get("u16_be") or v.get("u8") or v["hex"]
                    print(f"    {k}: {disp}")
            elif pkts:
                print(f"    raw: {pkts[0].hex(' ')}")

    # Cleanly ensure BlueZ isn't left holding an active LE connection
    try:
        hw.disconnect_watch_a2dp()
    except Exception:
        pass

    OUT_JSON.write_text(json.dumps(report, indent=2))
    print(f"\nSaved full read-only recon to {OUT_JSON}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
