#!/usr/bin/env python3
"""
Read-only BLE probe for FT_A2900_6603 (UTE / Actions ATS3085 smartwatch).

Run with:
    uv run --with bleak python3 watch_probe.py

Safety:
  - Strictly READ-ONLY queries.
  - NEVER touches Actions OTA/DFU characteristics (e49a...) or reset opcodes.
"""

import asyncio
import struct
import sys
from bleak import BleakClient, BleakScanner

DEFAULT_MAC = "78:02:B7:16:66:03"

UUID_33F1 = "000033f1-0000-1000-8000-00805f9b34fb"  # UTE classic cmd / feature bitmap
UUID_33F2 = "000033f2-0000-1000-8000-00805f9b34fb"  # UTE classic notify
UUID_34F1 = "000034f1-0000-1000-8000-00805f9b34fb"  # JX/nadalsdk cmd + bulk data
UUID_34F2 = "000034f2-0000-1000-8000-00805f9b34fb"  # JX/nadalsdk notify
UUID_MODEL = "00002a24-0000-1000-8000-00805f9b34fb"
UUID_MFR = "00002a29-0000-1000-8000-00805f9b34fb"
UUID_BATT = "00002a19-0000-1000-8000-00805f9b34fb"

# Read-only JX (nadalsdk / Actions ATS3085) queries on 34F1
JX_QUERIES = [
    ("JX Device Info", bytes.fromhex("01 A4 AA AA")),
    ("JX Battery", bytes.fromhex("01 A4 AA 16")),
    ("JX WatchFace Params (W/H/Shape/MaxSize)", bytes.fromhex("01 E3 AA AA")),
    ("JX Installed WatchFaces", bytes.fromhex("01 E3 AA 0B")),
    ("JX Photo WatchFace Config", bytes.fromhex("01 E3 AA 0C")),
    ("JX Screen Info Config", bytes.fromhex("01 A5 AA 0F")),
    ("JX AI Assistant Enable", bytes.fromhex("01 EF AA 02")),
]

# Read-only classic UTE / GloryFit queries on 33F1
UTE_QUERIES = [
    ("UTE Firmware Version", bytes.fromhex("A1")),
    ("UTE Battery", bytes.fromhex("A2")),
    ("UTE Online Dial Config", bytes.fromhex("26 01")),
    ("UTE UI Resource Version", bytes.fromhex("CD 01")),
]


def parse_tlv_2byte_tag(payload: bytes) -> dict[int, bytes]:
    """Parse JX TLV stream: 2-byte tag (BE), 1-byte len, value."""
    out = {}
    i = 0
    while i + 3 <= len(payload):
        tag = (payload[i] << 8) | payload[i + 1]
        length = payload[i + 2]
        val = payload[i + 3 : i + 3 + length]
        if len(val) < length:
            break
        out[tag] = val
        i += 3 + length
    return out


def decode_face_params(chunks: list[bytes]) -> None:
    """Best-effort decode of 01 E3 AA AA chunked response."""
    buf = bytearray()
    for pkt in chunks:
        # Chunk format: 01 E3 AA AA <seq> <data...>  or  01 E3 AA AA FD <xor>
        if len(pkt) >= 6 and pkt[:4] == bytes.fromhex("01 E3 AA AA"):
            if pkt[4] == 0xFD:
                continue
            buf.extend(pkt[5:])
    if not buf:
        return
    tlvs = parse_tlv_2byte_tag(bytes(buf))
    if not tlvs:
        print(f"    (raw reassembled: {buf.hex(' ')})")
        return
    print("    Parsed WatchFace Params:")
    names = {
        0xAA01: "Max Version",
        0xAA02: "Width (px)",
        0xAA03: "Height (px)",
        0xAA04: "File Types",
        0xAA05: "Sort Supported",
        0xAA06: "Min Version",
        0xAA07: "Screen Type / Corner",
        0xAA08: "Max File Size (bytes)",
        0xAA09: "Max Face Count",
        0xAA0D: "AOD Count",
    }
    for tag, val in sorted(tlvs.items()):
        label = names.get(tag, f"Tag 0x{tag:04X}")
        if tag in (0xAA02, 0xAA03) and len(val) == 2:
            print(f"      - {label}: {struct.unpack('>H', val)[0]}")
        elif tag == 0xAA08 and len(val) == 4:
            sz = struct.unpack(">I", val)[0]
            print(f"      - {label}: {sz} ({sz/1024:.1f} KiB)")
        elif len(val) == 1:
            print(f"      - {label}: {val[0]} (0x{val[0]:02x})")
        else:
            ascii_try = val.decode("ascii", errors="ignore")
            print(f"      - {label}: {val.hex(' ')}  (ascii={ascii_try!r})")


async def probe(mac: str) -> None:
    print(f"Scanning for {mac} (up to 15s)... Wake the watch screen & disconnect from phone if needed.")
    device = await BleakScanner.find_device_by_address(mac, timeout=15.0)
    if device is None:
        print(
            "\nCould not find watch advertising over BLE.\n"
            "Tips:\n"
            "  1. Disconnect the watch from your phone (or toggle phone Bluetooth off temporarily).\n"
            "  2. Wake the watch screen and hold it within ~1 m of your laptop.\n"
            "  3. On BlueZ 5.72, if dual-mode Classic BT interferes, set ControllerMode=le in /etc/bluetooth/main.conf temporarily."
        )
        sys.exit(1)

    print(f"Found {device.name} ({device.address}), connecting over BLE...")
    rx_33f2: list[bytes] = []
    rx_34f2: list[bytes] = []

    def on_33f2(_, data: bytearray):
        b = bytes(data)
        rx_33f2.append(b)
        print(f"  [33F2 <-] {b.hex(' ')}")

    def on_34f2(_, data: bytearray):
        b = bytes(data)
        rx_34f2.append(b)
        print(f"  [34F2 <-] {b.hex(' ')}")

    async with BleakClient(device, timeout=25.0) as client:
        print(f"Connected! MTU={getattr(client, 'mtu_size', '?')}")

        # Basic DIS / Battery reads
        for label, uuid in [("Model", UUID_MODEL), ("Manufacturer", UUID_MFR), ("Battery", UUID_BATT)]:
            try:
                val = await client.read_gatt_char(uuid)
                if uuid == UUID_BATT and val:
                    print(f"  {label}: {val[0]}%")
                else:
                    print(f"  {label}: {val.decode('utf-8', errors='replace')} ({val.hex(' ')})")
            except Exception as e:
                print(f"  {label}: <read failed: {e}>")

        # Feature bitmap reads
        for label, uuid in [("33F1 Feature Bitmap", UUID_33F1), ("34F1 MTU + Feature Bitmap", UUID_34F1)]:
            try:
                val = await client.read_gatt_char(uuid)
                print(f"  {label} ({len(val)}B): {val.hex(' ')}")
                if uuid == UUID_34F1 and len(val) >= 2:
                    max_pkt = struct.unpack(">H", val[:2])[0]
                    print(f"    -> Max Packet Size: {max_pkt} bytes")
            except Exception as e:
                print(f"  {label}: <read failed: {e}>")

        # Enable notifications
        for uuid, cb in [(UUID_33F2, on_33f2), (UUID_34F2, on_34f2)]:
            try:
                await client.start_notify(uuid, cb)
            except Exception as e:
                print(f"  Notify enable failed for {uuid}: {e}")

        # Send JX queries on 34F1
        print("\n=== Probing JX / Actions ATS3085 (nadalsdk) protocol on 34F1 ===")
        for label, cmd in JX_QUERIES:
            start_idx = len(rx_34f2)
            print(f"\n> {label}: {cmd.hex(' ')}")
            try:
                await client.write_gatt_char(UUID_34F1, cmd, response=False)
                await asyncio.sleep(1.2)
                replies = rx_34f2[start_idx:]
                if not replies:
                    print("  (no reply)")
                elif cmd == bytes.fromhex("01 E3 AA AA"):
                    decode_face_params(replies)
            except Exception as e:
                print(f"  write failed: {e}")

        # Send Classic UTE queries on 33F1
        print("\n=== Probing Classic UTE / GloryFit protocol on 33F1 ===")
        for label, cmd in UTE_QUERIES:
            start_idx = len(rx_33f2)
            print(f"\n> {label}: {cmd.hex(' ')}")
            try:
                await client.write_gatt_char(UUID_33F1, cmd, response=False)
                await asyncio.sleep(1.0)
                replies = rx_33f2[start_idx:]
                if not replies:
                    print("  (no reply)")
                elif cmd == bytes.fromhex("A1") and replies and replies[0][0] == 0xA1:
                    print(f"    Firmware ASCII: {replies[0][1:].decode('ascii', errors='replace')!r}")
            except Exception as e:
                print(f"  write failed: {e}")

    print("\nProbe complete (cleanly disconnected).")


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_MAC
    asyncio.run(probe(target))
