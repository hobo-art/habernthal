#!/usr/bin/env python3
"""
HHGG Watch Control & Customizer for FT_A2900_6603 (Actions ATS3085 / JX / nadalsdk).

Uses a direct Linux kernel BLE L2CAP ATT socket (CID=4, BDADDR_LE_PUBLIC) with
MTU=247 negotiation — completely immune to BlueZ 5.72's dual-mode Classic BT bug,
requires no root/sudo, and connects in ~1 second.

Usage:
    uv run --with pillow --with lz4 --with numpy python3 hhgg_watch.py <command> [args...]

Commands:
    status                                   Query device info, battery, faces, settings
    metrics [--hours 72] [--json out.json] [--enable-sensors]
                                             Pull raw sleep, stress, HR/SpO2/HRV minute frames & summary
    sync-time                                Sync local clock & timezone to watch
    find                                     Vibrate/ring watch
    notify <title> <body> [--app NAME]       Send custom notification to watch
    chime [title] [body] [--buzz] [--no-audio]
                                             Play Sub-Etha audio chime + push watch alert
    weather <city> <temp> <hi> <lo> [code]   Push weather (code: 1=sun 2=cloudy 3=overcast 4=rain 8=snow)
    settings [--raise 0|1] [--timeout 5..30] [--24h 0|1] [--metric 0|1]
    face-switch <id_hex_or_int>              Switch active watchface (e.g. 0x009f7451)
    face-delete <id_hex_or_int>              Delete a deletable watchface
    photo-upload <png> [--pos 2] [--style 4] [--time-rgb FFFFFF] [--date-rgb 93C5FD]
    bin-upload <file.bin>                    Upload full custom .bin watchface (01 E3 AB 03 01 01)

Safety:
  - Never touches Actions OTA/DFU UUIDs (e49a...) or factory-reset opcodes.
"""

import argparse
import ctypes
import datetime
import io
import json
import math
import os
import select
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import wave
import zlib
from pathlib import Path

DEFAULT_MAC = "78:02:B7:16:66:03"
PHOTO_FACE_ID = 0x009F7451  # 10450001 (confirmed on FT_A2900_6603)

# Verified GATT handles on FT_A2900_6603 (from live BlueZ GATT table):
HANDLE_34F1_VAL = 0x0038   # 000034f1 write/read (JX command + bulk channel)
HANDLE_34F2_VAL = 0x003A   # 000034f2 notify
HANDLE_34F2_CCCD = 0x003B  # 00002902 CCCD for 34f2

# Linux Bluetooth L2CAP constants
AF_BLUETOOTH = 31
SOCK_SEQPACKET = 5
BTPROTO_L2CAP = 0
BDADDR_LE_PUBLIC = 1
ATT_CID = 4


class _SockAddrL2(ctypes.Structure):
    _fields_ = [
        ("l2_family", ctypes.c_ushort),
        ("l2_psm", ctypes.c_ushort),
        ("l2_bdaddr", ctypes.c_ubyte * 6),
        ("l2_cid", ctypes.c_ushort),
        ("l2_bdaddr_type", ctypes.c_ubyte),
    ]


_libc = ctypes.CDLL("libc.so.6", use_errno=True)


def xor_bytes(frames: list[bytes]) -> int:
    x = 0
    for f in frames:
        for b in f:
            x ^= b
    return x & 0xFF


def build_chunked(group: int, cmd_hi: int, cmd_lo: int, payload: bytes, max_chunk: int = 200) -> list[bytes]:
    """Build JX chunked command frames: 01 <grp> <cmdHi> <cmdLo> <seq> <data> ... + FD <xor>."""
    frames = []
    hdr = bytes([0x01, group, cmd_hi, cmd_lo])
    seq = 0
    for off in range(0, max(1, len(payload)), max_chunk):
        chunk = payload[off : off + max_chunk]
        frames.append(hdr + bytes([seq]) + chunk)
        seq = (seq + 1) & 0xFF
    x = xor_bytes(frames)
    frames.append(hdr + bytes([0xFD, x]))
    return frames


def rgb565_le_from_image(img) -> bytes:
    """Pack PIL Image to little-endian RGB565 (method=2, verified for V3/V4 JX)."""
    import numpy as np

    rgb = np.asarray(img.convert("RGB"), dtype=np.float64)
    r = np.round(rgb[:, :, 0] * 31.0 / 255.0).astype(np.uint16)
    g = np.round(rgb[:, :, 1] * 63.0 / 255.0).astype(np.uint16)
    b = np.round(rgb[:, :, 2] * 31.0 / 255.0).astype(np.uint16)
    val = (r << 11) | (g << 5) | b
    return val.astype("<u2").tobytes()


def build_photo_watchface_blob(png_path: Path, idx: int = 0, name: str = "hhgg.bin") -> bytes:
    """
    Build 64-byte header + raw LZ4(RGB565 LE) photo watchface blob for Actions ATS3085 / JX.
    """
    import lz4.block
    from PIL import Image

    img = Image.open(png_path).convert("RGB")
    if img.size != (466, 466):
        img = img.resize((466, 466), Image.Resampling.LANCZOS)
    w, h = img.size
    raw_rgb565 = rgb565_le_from_image(img)
    compressed = bytes(lz4.block.compress(raw_rgb565, mode="fast", store_size=False))
    crc = zlib.crc32(compressed) & 0xFFFFFFFF

    name_bytes = name.encode("ascii")[:20]
    hdr = bytearray(64)
    hdr[0:4] = b"\xff\xff\xff\xff"
    struct.pack_into("<I", hdr, 4, crc)
    hdr[8] = 0xFF
    hdr[9] = idx & 0xFF
    hdr[10 : 10 + len(name_bytes)] = name_bytes
    hdr[30] = len(name_bytes)
    for i in range(31, 48):
        hdr[i] = 0xFF
    struct.pack_into("<HH", hdr, 48, w, h)
    hdr[52] = 0x00
    hdr[53] = 0x02
    hdr[54:56] = b"\x00\x00"
    struct.pack_into("<I", hdr, 56, len(compressed))
    hdr[60:64] = bytes([0x02, 0x01, 0x00, 0x00])

    print(
        f"Packed {png_path.name} ({w}x{h}): raw={len(raw_rgb565):,} B -> "
        f"LZ4={len(compressed):,} B (+64B hdr = {len(compressed)+64:,} B), CRC32=0x{crc:08x}"
    )
    return bytes(hdr) + compressed


class DirectBLEWatch:
    """Direct Linux BLE L2CAP ATT session with MTU=247 negotiation."""

    def __init__(self, mac: str = DEFAULT_MAC, connect_timeout: float = 5.0):
        self.mac = mac
        self.connect_timeout = connect_timeout
        self.fd: int = -1
        self.mtu: int = 23
        self.rx_buf: list[bytes] = []

    def __enter__(self) -> "DirectBLEWatch":
        fd = _libc.socket(AF_BLUETOOTH, SOCK_SEQPACKET, BTPROTO_L2CAP)
        if fd < 0:
            e = ctypes.get_errno()
            raise OSError(e, f"socket(AF_BLUETOOTH) failed: {os.strerror(e)}")

        src = _SockAddrL2(AF_BLUETOOTH, 0, (ctypes.c_ubyte * 6)(0, 0, 0, 0, 0, 0), ATT_CID, BDADDR_LE_PUBLIC)
        if _libc.bind(fd, ctypes.byref(src), ctypes.sizeof(src)) != 0:
            e = ctypes.get_errno()
            os.close(fd)
            raise OSError(e, f"bind(LE) failed: {os.strerror(e)}")

        mac_bytes = bytes(int(x, 16) for x in reversed(self.mac.split(":")))
        dst = _SockAddrL2(AF_BLUETOOTH, 0, (ctypes.c_ubyte * 6)(*mac_bytes), ATT_CID, BDADDR_LE_PUBLIC)
        print(f"Connecting directly over BLE L2CAP to {self.mac}...")
        os.set_blocking(fd, False)
        rc = _libc.connect(fd, ctypes.byref(dst), ctypes.sizeof(dst))
        if rc != 0:
            e = ctypes.get_errno()
            if e in (115, 11):  # EINPROGRESS / EAGAIN
                _, w_rdy, _ = select.select([], [fd], [], self.connect_timeout)
                if not w_rdy:
                    os.close(fd)
                    raise TimeoutError(
                        f"connect({self.mac}) timed out after {self.connect_timeout:.1f}s "
                        "(wake the watch screen & disconnect BLE from phone)"
                    )
                so_err = ctypes.c_int(0)
                opt_len = ctypes.c_uint(ctypes.sizeof(so_err))
                # SOL_SOCKET = 1, SO_ERROR = 4 on Linux
                _libc.getsockopt(fd, 1, 4, ctypes.byref(so_err), ctypes.byref(opt_len))
                if so_err.value != 0:
                    os.close(fd)
                    raise OSError(
                        so_err.value,
                        f"connect({self.mac}) failed: {os.strerror(so_err.value)} "
                        "(wake the watch screen & disconnect BLE from phone)",
                    )
            else:
                os.close(fd)
                raise OSError(
                    e,
                    f"connect({self.mac}) failed: {os.strerror(e)} "
                    "(wake the watch screen & disconnect BLE from phone)",
                )
        os.set_blocking(fd, True)
        self.fd = fd

        # 1. Exchange MTU = 247
        os.write(self.fd, struct.pack("<BH", 0x02, 247))
        resp = self._read_att_reply(expected_op=0x03, timeout=3.0)
        if resp and len(resp) >= 3:
            self.mtu = min(247, struct.unpack("<H", resp[1:3])[0])

        # 2. Enable notifications on 34F2 CCCD (0x003B)
        os.write(self.fd, struct.pack("<BHH", 0x12, HANDLE_34F2_CCCD, 0x0001))
        self._read_att_reply(expected_op=0x13, timeout=3.0)

        # 3. Drain any watch-initiated Exchange MTU Request (0x02) and answer it!
        self._pump(0.25)

        # 4. Read 34F1 to confirm negotiated max packet size
        os.write(self.fd, struct.pack("<BH", 0x0A, HANDLE_34F1_VAL))
        r34 = self._read_att_reply(expected_op=0x0B, timeout=3.0)
        max_pkt = struct.unpack(">H", r34[1:3])[0] if (r34 and len(r34) >= 3) else (self.mtu - 3)
        print(f"Connected! ATT MTU={self.mtu}, Watch 34F1 max_pkt={max_pkt} bytes")
        return self

    def __exit__(self, exc_type, exc, tb):
        if self.fd >= 0:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = -1

    def _handle_att_pdu(self, pdu: bytes) -> bytes | None:
        if not pdu:
            return None
        op = pdu[0]
        if op == 0x02 and len(pdu) >= 3:
            # Watch asked us for MTU -> respond with 247
            peer_mtu = struct.unpack("<H", pdu[1:3])[0]
            self.mtu = min(247, peer_mtu)
            os.write(self.fd, struct.pack("<BH", 0x03, self.mtu))
            return None
        if op == 0x1B and len(pdu) >= 3:
            # ATT Handle Value Notification
            handle = struct.unpack("<H", pdu[1:3])[0]
            val = pdu[3:]
            if handle == HANDLE_34F2_VAL:
                self.rx_buf.append(val)
            return None
        return pdu

    def _read_att_reply(self, expected_op: int, timeout: float = 3.0) -> bytes | None:
        deadline = time.monotonic() + timeout
        while True:
            rem = deadline - time.monotonic()
            if rem <= 0:
                return None
            rdy, _, _ = select.select([self.fd], [], [], rem)
            if not rdy:
                return None
            pdu = os.read(self.fd, 512)
            if not pdu:
                raise ConnectionError("BLE link closed by watch")
            other = self._handle_att_pdu(pdu)
            if other is not None:
                if other[0] == expected_op:
                    return other
                if other[0] == 0x01:  # ATT Error Response
                    raise RuntimeError(f"ATT Error Response: {other.hex(' ')}")

    def _pump(self, timeout: float = 0.2):
        deadline = time.monotonic() + timeout
        while True:
            rem = deadline - time.monotonic()
            if rem <= 0:
                break
            rdy, _, _ = select.select([self.fd], [], [], rem)
            if not rdy:
                break
            pdu = os.read(self.fd, 512)
            if not pdu:
                raise ConnectionError("BLE link closed by watch")
            self._handle_att_pdu(pdu)

    def write(self, data: bytes):
        # ATT Write Command (0x52 = write without response)
        os.write(self.fd, struct.pack("<BH", 0x52, HANDLE_34F1_VAL) + data)

    def drain(self, timeout: float = 0.7) -> list[bytes]:
        self._pump(timeout)
        out = self.rx_buf[:]
        self.rx_buf.clear()
        return out

    def wait_for(self, predicate, timeout: float = 6.0) -> bytes | None:
        deadline = time.monotonic() + timeout
        while True:
            for i, pkt in enumerate(self.rx_buf):
                if predicate(pkt):
                    return self.rx_buf.pop(i)
            rem = deadline - time.monotonic()
            if rem <= 0:
                return None
            rdy, _, _ = select.select([self.fd], [], [], min(rem, 0.25))
            if rdy:
                pdu = os.read(self.fd, 512)
                if not pdu:
                    raise ConnectionError("BLE link closed by watch")
                self._handle_att_pdu(pdu)


def _apply_face(w: DirectBLEWatch, face_id: int, operate: int = 1, ver: str = "1.0.0"):
    ver_b = ver.encode("ascii")[:5].ljust(5, b"\x00")
    frame = bytes([0x01, 0xE3, 0xAB, 0x05, 0x0A]) + struct.pack(">I", face_id) + ver_b + bytes([operate])
    print(f"applyWatchFace(id=0x{face_id:08x}, op={operate}): {frame.hex(' ')}")
    w.write(frame)
    for p in w.drain(1.0):
        print("  <-", p.hex(" "))


def _stream_e3_e4(w: DirectBLEWatch, blob: bytes, mode: int, chunk_size: int = 128) -> bool:
    status_names = {
        1: "DONE",
        2: "READY",
        3: "CANCELLED",
        4: "CRC_FAIL",
        5: "TOO_BIG",
        6: "RESEND",
        7: "CONTINUE",
        8: "FACE_LIMIT_REACHED",
    }

    start_cmd = bytes([0x01, 0xE3, 0xAB, 0x03, 0x01, mode])
    print(f"Sending transfer start ({start_cmd.hex(' ')})...")
    w.write(start_cmd)

    def is_ac02(pkt: bytes) -> bool:
        return len(pkt) >= 6 and pkt[:4] == bytes([0x01, 0xE3, 0xAC, 0x02])

    ready = w.wait_for(is_ac02, timeout=6.0)
    if not ready:
        print("ERROR: Timed out waiting for watch READY (01 E3 AC 02 xx 02).")
        return False
    st = ready[5]
    print(f"Watch status: {status_names.get(st, hex(st))} ({ready.hex(' ')})")
    if st != 2:
        return False

    chunks = [blob[i : i + chunk_size] for i in range(0, len(blob), chunk_size)]
    total_chunks = len(chunks)
    print(f"Uploading {len(blob):,} bytes in {total_chunks} chunks ({chunk_size} B/chunk)...")

    seq = 0
    bytes_in_window = 0
    t0 = time.monotonic()

    while seq < total_chunks:
        chunk = chunks[seq]
        pkt = bytes([0x01, 0xE4, 0xAB, mode]) + struct.pack(">H", seq) + chunk
        w.write(pkt)
        bytes_in_window += len(chunk)
        seq += 1

        need_wait = (bytes_in_window >= 4096) and (seq < total_chunks)
        if need_wait:
            ack = w.wait_for(is_ac02, timeout=8.0)
            if not ack:
                print(f"\nERROR: Timed out waiting for CONTINUE after seq={seq} ({seq*chunk_size:,} B)")
                return False
            st = ack[5]
            if st == 7:
                bytes_in_window = 0
                pct = (seq / total_chunks) * 100
                elapsed = time.monotonic() - t0
                rate = (seq * chunk_size) / max(elapsed, 0.01) / 1024
                print(f"\r  Progress: {pct:5.1f}% ({seq}/{total_chunks} pkts, {rate:.1f} KiB/s)", end="", flush=True)
            elif st == 6 and len(ack) >= 8:
                resend_seq = struct.unpack(">H", ack[6:8])[0]
                print(f"\n  Watch requested RESEND from seq={resend_seq} (was {seq})")
                seq = resend_seq
                bytes_in_window = 0
            else:
                print(f"\nERROR: Watch aborted with status {status_names.get(st, hex(st))} ({ack.hex(' ')})")
                return False
        else:
            time.sleep(0.008)
            w._pump(0.0)
            for i in range(len(w.rx_buf) - 1, -1, -1):
                pkt_in = w.rx_buf[i]
                if is_ac02(pkt_in):
                    w.rx_buf.pop(i)
                    st = pkt_in[5]
                    if st == 7:
                        bytes_in_window = 0
                    elif st == 6 and len(pkt_in) >= 8:
                        seq = struct.unpack(">H", pkt_in[6:8])[0]
                        bytes_in_window = 0
                        print(f"\n  Watch requested early RESEND from seq={seq}")
                    elif st not in (1, 2):
                        print(f"\nERROR: Early abort {status_names.get(st, hex(st))} ({pkt_in.hex(' ')})")
                        return False

    print(f"\n  Sent 100% ({total_chunks} chunks in {time.monotonic()-t0:.1f}s). Sending finish...")
    done_cmd = bytes([0x01, 0xE3, 0xAB, 0x04, 0x01, mode])
    w.write(done_cmd)

    fin = w.wait_for(is_ac02, timeout=12.0)
    if not fin:
        print("WARNING: No final COMPLETE ack within 12s (check watch screen).")
        return False
    st = fin[5]
    print(f"Final watch status: {status_names.get(st, hex(st))} ({fin.hex(' ')})")
    return st == 1


def cmd_status(args):
    with DirectBLEWatch(args.mac) as w:
        for label, hx in [
            ("Device Info", "01 a4 aa aa"),
            ("Battery", "01 a4 aa 16"),
            ("WatchFace Params", "01 e3 aa aa"),
            ("Installed Faces", "01 e3 aa 0b"),
            ("Photo Face Cfg", "01 e3 aa 0c"),
            ("Default Cfg", "01 a5 aa 01"),
        ]:
            w.write(bytes.fromhex(hx))
            pkts = w.drain(0.6)
            print(f"\n[{label}]")
            for p in pkts:
                print("  <-", p.hex(" "))


def cmd_sync_time(args):
    now = datetime.datetime.now().astimezone()
    epoch = int(now.timestamp())
    offset_sec = int(now.utcoffset().total_seconds())
    tz_h_abs = abs(offset_sec) // 3600
    tz_m = (abs(offset_sec) % 3600) // 60
    tz_byte = (tz_h_abs | 0x80) if offset_sec >= 0 else tz_h_abs
    min_byte = (tz_m * 100) // 60
    frame = bytes([0x01, 0xA3, 0x01, 0x04]) + struct.pack(">I", epoch) + bytes([0x10, 0x02, tz_byte, min_byte])
    with DirectBLEWatch(args.mac) as w:
        print(f"Syncing time: {now.isoformat()} -> {frame.hex(' ')}")
        w.write(frame)
        for p in w.drain(1.0):
            print("  <-", p.hex(" "))


def cmd_find(args):
    with DirectBLEWatch(args.mac) as w:
        w.write(bytes.fromhex("01 a5 ab 04 01 01"))
        print("Buzzing watch for 2.5s...")
        time.sleep(2.5)
        w.write(bytes.fromhex("01 a5 ab 04 01 00"))


MOTION_FIELD_SPEC: dict[int, tuple[str, int]] = {
    1: ("steps", 1),
    2: ("kcal", 1),
    3: ("distance_m", 2),
    4: ("rest_hr", 1),
    5: ("hr_max", 1),
    6: ("hr_min", 1),
    7: ("hr_dyn", 1),
    # 8: continuation bit
    9: ("spo2", 1),
    10: ("rest_hr_v2", 1),
    11: ("height", 2),
    12: ("hr_avg", 1),
    13: ("rest_hr_v3", 1),
    14: ("f14", 2),
    15: ("f15", 2),
    # 16: continuation bit
    17: ("bp", 2),  # sys, dia
    18: ("mood", 2),
    19: ("pai_19", 2),
    20: ("pai_20", 2),
    21: ("pai_21", 2),
    22: ("pai_22", 2),
    23: ("pai_23", 2),
    # 24: continuation bit
    25: ("pai_25", 2),
    26: ("hrv", 2),
    27: ("sugar_x10", 2),
}

SLEEP_STAGE_NAMES: dict[int, str] = {
    1: "deep",
    2: "light",
    3: "awake",
    4: "rem",
    5: "nap",
    6: "snore",
    7: "sleep_start",
    8: "sleep_end",
}


def _iso(ts: int) -> str:
    return datetime.datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")


def _read_chunked_reply(
    w: DirectBLEWatch, cmd: bytes, prefix: bytes, timeout: float = 3.0, double_fd: bool = False
) -> bytes:
    """Write cmd and reassemble a chunked JX reply ending with FD <xor> or FD FD <xor>."""
    w.write(cmd)
    chunks: list[bytes] = []
    plen = len(prefix)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        pkts = w.drain(0.30)
        for p in pkts:
            if p[:plen] != prefix:
                continue
            if double_fd:
                if len(p) >= plen + 2 and p[plen : plen + 2] == b"\xfd\xfd":
                    return b"".join(chunks)
                chunks.append(p[plen + 2 :])
            else:
                if len(p) >= plen + 1 and p[plen] == 0xFD:
                    return b"".join(chunks)
                chunks.append(p[plen + 1 :])
    return b"".join(chunks)


def _parse_today_summary(raw: bytes) -> dict:
    """Decode 01 C3 AA AA chunked TLV payload."""
    out: dict = {"raw_hex": raw.hex(" ")}
    pos = 0
    while pos + 3 <= len(raw):
        if raw[pos] != 0xAA:
            pos += 1
            continue
        tag = raw[pos + 1]
        ln = raw[pos + 2]
        val = raw[pos + 3 : pos + 3 + ln]
        pos += 3 + ln
        if tag == 0x02 and len(val) >= 1:
            out["last_hr_bpm"] = val[0]
        elif tag == 0x03 and len(val) == 4:
            ts = struct.unpack(">I", val)[0]
            out["last_hr_ts"] = ts
            out["last_hr_iso"] = _iso(ts)
        elif tag == 0x0C:
            # Sub-TLVs: 01=kcal, 02=distance_m, 05=steps
            sp = 0
            while sp + 2 <= len(val):
                st, sl = val[sp], val[sp + 1]
                sv = val[sp + 2 : sp + 2 + sl]
                sp += 2 + sl
                v_int = int.from_bytes(sv, "big") if sv else 0
                if st == 0x01:
                    out["kcal"] = v_int
                elif st == 0x02:
                    out["distance_m"] = v_int
                elif st == 0x05:
                    out["steps"] = v_int
    return out


def _parse_motion_frame(raw: bytes) -> list[dict]:
    if len(raw) < 6:
        return []
    _idx, start_ts = struct.unpack_from(">HI", raw, 0)
    pos = 6
    recs: list[dict] = []
    while pos + 3 <= len(raw):
        off_min = struct.unpack_from(">H", raw, pos)[0]
        pos += 2
        bm_bytes: list[int] = []
        for _ in range(4):
            if pos >= len(raw):
                break
            b = raw[pos]
            pos += 1
            bm_bytes.append(b)
            if not (b & 0x80):
                break
        ts = start_ts + off_min * 60
        rec: dict = {"ts": ts, "iso": _iso(ts), "bitmap": bytes(bm_bytes).hex()}
        ok = True
        for bi, b in enumerate(bm_bytes):
            for bit_in_byte in range(7):
                if b & (1 << bit_in_byte):
                    bit_num = bi * 8 + bit_in_byte + 1
                    name, sz = MOTION_FIELD_SPEC.get(bit_num, (f"bit{bit_num}", 2))
                    if pos + sz > len(raw):
                        ok = False
                        break
                    vb = raw[pos : pos + sz]
                    pos += sz
                    if name == "bp":
                        rec["bp_sys"], rec["bp_dia"] = vb[0], vb[1]
                    elif name == "sugar_x10":
                        rec["sugar"] = struct.unpack(">H", vb)[0] / 10.0
                    elif sz == 1:
                        rec[name] = vb[0]
                    else:
                        rec[name] = struct.unpack(">H", vb)[0]
            if not ok:
                break
        recs.append(rec)
    return recs


def _parse_status_frame(raw: bytes) -> list[dict]:
    if len(raw) < 2:
        return []
    recs: list[dict] = []
    pos = 2
    while pos + 7 <= len(raw):
        status, start_ts, dur_min = struct.unpack_from(">BIH", raw, pos)
        pos += 7
        recs.append(
            {
                "status": status,
                "start_ts": start_ts,
                "start_iso": _iso(start_ts),
                "duration_min": dur_min,
            }
        )
    return recs


def _parse_sleep_history(raw: bytes) -> list[dict]:
    if len(raw) < 9:
        return []
    recs: list[dict] = []
    pos = 2  # 2-byte header
    while pos + 7 <= len(raw):
        start_ts, dur_min, stage = struct.unpack_from(">IHB", raw, pos)
        pos += 7
        recs.append(
            {
                "start_ts": start_ts,
                "start_iso": _iso(start_ts),
                "duration_min": dur_min,
                "stage_id": stage,
                "stage": SLEEP_STAGE_NAMES.get(stage, f"unknown_{stage}"),
            }
        )
    return recs


def _parse_stress_history(raw: bytes) -> dict:
    """Decode 01 E1 AA 02: [total_slots u16] + repeating [base_ts u32, interval_min u16, bytes...]."""
    days: list[dict] = []
    samples: list[dict] = []
    if len(raw) < 8:
        return {"days": days, "samples": samples}
    total_slots = struct.unpack_from(">H", raw, 0)[0]
    pos = 2
    while pos + 6 <= len(raw):
        base_ts, interval_min = struct.unpack_from(">IH", raw, pos)
        pos += 6
        if interval_min == 0 or interval_min > 1440:
            break
        n_slots = 1440 // interval_min
        arr = raw[pos : pos + n_slots]
        pos += len(arr)
        day_nonzero = []
        for i, val in enumerate(arr):
            if val > 0:
                ts = base_ts + i * interval_min * 60
                pt = {"ts": ts, "iso": _iso(ts), "stress": val}
                samples.append(pt)
                day_nonzero.append(pt)
        days.append(
            {
                "base_ts": base_ts,
                "base_iso": _iso(base_ts),
                "interval_min": interval_min,
                "slot_count": len(arr),
                "nonzero_count": len(day_nonzero),
                "raw_values": list(arr),
            }
        )
    return {"total_slots": total_slots, "days": days, "samples": samples}


def enable_continuous_sensors(w: DirectBLEWatch) -> None:
    """Enable continuous HR, SpO2, and Stress tracking for dense raw data collection."""
    cmds = [
        ("Continuous HR", bytes.fromhex("01 e1 ab 01 01 01")),
        ("Continuous SpO2", bytes.fromhex("01 c4 ab 03 01 01")),
        ("Continuous Stress", bytes.fromhex("01 e1 ab 0e 01 01")),
    ]
    for label, cmd in cmds:
        w.write(cmd)
        pkts = w.drain(0.4)
        print(f"  Enabled {label}: {[p.hex(' ') for p in pkts]}")


def fetch_metrics(mac: str = DEFAULT_MAC, hours: int = 72, enable_sensors: bool = False) -> dict:
    """Connect over BLE and dump all raw & decoded health, sleep, stress, and minute-level frames."""
    now = int(time.time())
    start = now - max(1, hours) * 3600
    result: dict = {
        "fetched_at": _iso(now),
        "window_hours": hours,
        "window_start": _iso(start),
        "window_end": _iso(now),
        "watch_clock": {},
        "battery": {},
        "today_summary": {},
        "motion_frames": [],
        "status_frames": [],
        "sleep_history": [],
        "stress_history": {"days": [], "samples": []},
    }

    with DirectBLEWatch(mac) as w:
        if enable_sensors:
            enable_continuous_sensors(w)

        # 0. Read watch clock (01 A3 AA) — Fastrack/nadalsdk often stores CST (UTC+8) shifted epoch
        clock_offset_s = 0
        w.write(bytes.fromhex("01 a3 aa"))
        for p in w.drain(0.8):
            if len(p) >= 9 and p[0] == 0x01 and p[1] == 0xA3:
                watch_ts = struct.unpack(">I", p[5:9])[0]
                raw_diff = now - watch_ts
                # Round large timezone-like offsets (e.g. +25200s for CET vs UTC+8) to nearest 15 min
                clock_offset_s = round(raw_diff / 900) * 900 if abs(raw_diff) >= 600 else 0
                result["watch_clock"] = {
                    "watch_ts": watch_ts,
                    "host_ts": now,
                    "raw_diff_s": raw_diff,
                    "applied_offset_s": clock_offset_s,
                    "raw_hex": p.hex(" "),
                }
                break

        q_end = now - clock_offset_s + 300
        q_start = start - clock_offset_s

        # 1. Battery
        w.write(bytes.fromhex("01 a4 aa 16"))
        for p in w.drain(0.6):
            if p[:4] == bytes.fromhex("01 a4 aa 16") and len(p) >= 11:
                result["battery"] = {"percent": p[7], "charging": bool(p[10])}

        # 2. Today Summary
        raw_sum = _read_chunked_reply(w, bytes.fromhex("01 c3 aa aa"), bytes.fromhex("01 c3 aa aa"), timeout=2.0)
        if raw_sum:
            summ = _parse_today_summary(raw_sum)
            if clock_offset_s and "last_hr_ts" in summ:
                summ["last_hr_watch_ts"] = summ["last_hr_ts"]
                summ["last_hr_ts"] = summ["last_hr_ts"] + clock_offset_s
                summ["last_hr_iso"] = _iso(summ["last_hr_ts"])
            result["today_summary"] = summ

        # 3. Minute-by-minute Motion/Biometric Frames (HR, SpO2, HRV, steps, kcal, distance, ...)
        w.write(bytes.fromhex("01 c5 aa 01 08") + struct.pack(">II", q_start, q_end))
        p_idx = w.wait_for(lambda x: x[:4] == bytes.fromhex("01 c5 aa 01"), timeout=2.0)
        m_count = p_idx[5] if p_idx and len(p_idx) >= 6 else 0
        for idx in range(m_count):
            raw_mf = _read_chunked_reply(
                w,
                bytes.fromhex("01 c6 aa 01 0a") + struct.pack(">IIH", q_start, q_end, idx),
                bytes.fromhex("01 c6 aa 01"),
                timeout=3.0,
            )
            for rec in _parse_motion_frame(raw_mf):
                if clock_offset_s:
                    rec["watch_ts"] = rec["ts"]
                    rec["ts"] = rec["ts"] + clock_offset_s
                    rec["iso"] = _iso(rec["ts"])
                result["motion_frames"].append(rec)

        # 4. Raw Status Frames (activity/rest/sleep transitions)
        w.write(bytes.fromhex("01 c5 aa 02 08") + struct.pack(">II", q_start, q_end))
        p_st = w.wait_for(lambda x: x[:4] == bytes.fromhex("01 c5 aa 02"), timeout=2.0)
        s_count = p_st[5] if p_st and len(p_st) >= 6 else 0
        for idx in range(s_count):
            raw_sf = _read_chunked_reply(
                w,
                bytes.fromhex("01 c6 aa 02 0a") + struct.pack(">IIH", q_start, q_end, idx),
                bytes.fromhex("01 c6 aa 02"),
                timeout=2.5,
            )
            for rec in _parse_status_frame(raw_sf):
                if clock_offset_s:
                    rec["watch_start_ts"] = rec["start_ts"]
                    rec["start_ts"] = rec["start_ts"] + clock_offset_s
                    rec["start_iso"] = _iso(rec["start_ts"])
                result["status_frames"].append(rec)

        # 5. Sleep Stage History
        raw_slp = _read_chunked_reply(
            w,
            bytes.fromhex("01 c6 aa 04 08") + struct.pack(">II", q_start, q_end),
            bytes.fromhex("01 c6 aa 04"),
            timeout=2.5,
            double_fd=True,
        )
        for rec in _parse_sleep_history(raw_slp):
            if clock_offset_s:
                rec["watch_start_ts"] = rec["start_ts"]
                rec["start_ts"] = rec["start_ts"] + clock_offset_s
                rec["start_iso"] = _iso(rec["start_ts"])
            result["sleep_history"].append(rec)

        # 6. Stress History (full 1-minute daily arrays + non-zero samples)
        raw_str = _read_chunked_reply(
            w,
            bytes.fromhex("01 e1 aa 02 08") + struct.pack(">II", q_start, q_end),
            bytes.fromhex("01 e1 aa 02"),
            timeout=4.0,
        )
        stress = _parse_stress_history(raw_str)
        if clock_offset_s:
            for d in stress.get("days", []):
                d["watch_base_ts"] = d["base_ts"]
                d["base_ts"] = d["base_ts"] + clock_offset_s
                d["base_iso"] = _iso(d["base_ts"])
            for s in stress.get("samples", []):
                s["watch_ts"] = s["ts"]
                s["ts"] = s["ts"] + clock_offset_s
                s["iso"] = _iso(s["ts"])
        result["stress_history"] = stress

    return result


def cmd_metrics(args):
    data = fetch_metrics(mac=args.mac, hours=args.hours, enable_sensors=args.enable_sensors)

    batt = data["battery"]
    summ = data["today_summary"]
    mf = data["motion_frames"]
    sf = data["status_frames"]
    slp = data["sleep_history"]
    stress = data["stress_history"]

    print(f"\n=== FT_A2900_6603 Metrics (last {args.hours}h) ===")
    if batt:
        chg = "charging" if batt.get("charging") else "on battery"
        print(f"Battery: {batt.get('percent')}% ({chg})")
    if summ:
        print(
            f"Today:   steps={summ.get('steps', '?')}  kcal={summ.get('kcal', '?')}  "
            f"dist={summ.get('distance_m', '?')}m  last_hr={summ.get('last_hr_bpm', '?')} bpm "
            f"({summ.get('last_hr_iso', '?')})"
        )

    hr_vals = [r["hr_avg"] for r in mf if "hr_avg" in r]
    spo2_vals = [r["spo2"] for r in mf if "spo2" in r]
    hrv_vals = [r["hrv"] for r in mf if "hrv" in r]
    print(f"\nMinute Biometric Records: {len(mf)}")
    if hr_vals:
        print(f"  HR (bpm):   n={len(hr_vals)}  min={min(hr_vals)}  avg={sum(hr_vals)/len(hr_vals):.1f}  max={max(hr_vals)}")
    if spo2_vals:
        print(f"  SpO2 (%):   n={len(spo2_vals)}  min={min(spo2_vals)}  avg={sum(spo2_vals)/len(spo2_vals):.1f}  max={max(spo2_vals)}")
    if hrv_vals:
        print(f"  HRV (ms):   n={len(hrv_vals)}  min={min(hrv_vals)}  avg={sum(hrv_vals)/len(hrv_vals):.1f}  max={max(hrv_vals)}")
    for r in mf[-5:]:
        print("   ", r)

    print(f"\nStatus Frames (activity/rest transitions): {len(sf)}")
    for r in sf[-6:]:
        print(f"    {r['start_iso']}  status={r['status']}  dur={r['duration_min']} min")

    print(f"\nSleep Stage Records: {len(slp)}")
    if slp:
        for r in slp[-10:]:
            print(f"    {r['start_iso']}  {r['stage']:<11s}  {r['duration_min']} min")
    else:
        print("    (none recorded in this window — wear overnight or widen --hours)")

    str_samples = stress.get("samples", [])
    print(f"\nStress History: {len(stress.get('days', []))} day block(s), {len(str_samples)} non-zero samples")
    if str_samples:
        vals = [s["stress"] for s in str_samples]
        print(f"  Stress:     min={min(vals)}  avg={sum(vals)/len(vals):.1f}  max={max(vals)}")
        for s in str_samples[-8:]:
            print(f"    {s['iso']}  stress={s['stress']}")

    if args.json:
        if args.json == "-":
            print(json.dumps(data, indent=2))
        else:
            out_p = Path(args.json)
            out_p.write_text(json.dumps(data, indent=2), encoding="utf-8")
            print(f"\nSaved full raw + decoded JSON to: {out_p.resolve()}")


def send_notification(
    title: str,
    body: str,
    mac: str = DEFAULT_MAC,
    app_name: str = "HHGG Guide",
    vibrate: bool = True,
    extra_buzz_sec: float = 0.0,
    msg_type: int = 1,
    msg_id: int | None = None,
) -> list[bytes]:
    """Enable notifications gate (01 B2 AB AB) and push a UTF-16BE BLE notification (01 B0 AB AB)."""
    app_b = app_name[:30].encode("utf-16-be")
    title_b = title[:60].encode("utf-16-be")
    body_b = body[:115].encode("utf-16-be")
    mid = (int(time.time()) % 250 + 1) if msg_id is None else (msg_id % 255)

    def tlv(tag_lo: int, val: bytes) -> bytes:
        return bytes([0xAB, tag_lo, len(val)]) + val

    # 1. Notification enable gate (01 B2 AB AB): AB01 incoming=1, AB02 notifEnable=1
    gate_payload = bytes([0xAB, 0x01, 0x01, 0x01, 0xAB, 0x02, 0x01, 0x01])
    gate_frames = build_chunked(0xB2, 0xAB, 0xAB, gate_payload, max_chunk=16)

    # 2. Exact nadalsdk TLV order: AB01 app, AB03 body, AB04 id, AB07 title, AB08 type (1!), AB09 vibrate
    payload = (
        tlv(0x01, app_b)
        + tlv(0x03, body_b)
        + tlv(0x04, bytes([mid]))
        + tlv(0x07, title_b)
        + tlv(0x08, bytes([msg_type & 0xFF]))
        + tlv(0x09, b"\x01" if vibrate else b"\x00")
    )
    frames = build_chunked(0xB0, 0xAB, 0xAB, payload, max_chunk=16)
    with DirectBLEWatch(mac) as w:
        for f in gate_frames:
            w.write(f)
            time.sleep(0.03)
        w.drain(0.25)

        for f in frames:
            w.write(f)
            time.sleep(0.03)
        replies = w.drain(0.8)
        if extra_buzz_sec > 0:
            w.write(bytes.fromhex("01 a5 ab 04 01 01"))
            time.sleep(extra_buzz_sec)
            w.write(bytes.fromhex("01 a5 ab 04 01 00"))
        return replies


A2DP_SINK_UUID = "0000110b-0000-1000-8000-00805f9b34fb"


def _bluez_dev_path(mac: str = DEFAULT_MAC) -> str:
    return f"/org/bluez/hci0/dev_{mac.upper().replace(':', '_')}"


def find_watch_audio_sink(mac: str = DEFAULT_MAC) -> str | None:
    """Return PipeWire node.name for the watch's A2DP sink if currently connected."""
    if not shutil.which("pw-dump"):
        return None
    mac_u = mac.upper().replace(":", "_")
    try:
        out = subprocess.check_output(["pw-dump"], text=True, timeout=3)
        for obj in json.loads(out):
            props = obj.get("info", {}).get("props", {})
            name = props.get("node.name", "")
            if props.get("media.class") == "Audio/Sink" and f"bluez_output.{mac_u}" in name:
                return name
    except Exception:
        pass
    return None


def connect_watch_a2dp(mac: str = DEFAULT_MAC, timeout: float = 7.0) -> str | None:
    """Connect the watch's Classic Bluetooth A2DP sink and return its PipeWire node name."""
    sink = find_watch_audio_sink(mac)
    if sink:
        return sink
    if not shutil.which("gdbus"):
        return None
    if _LAST_A2DP_DISCONNECT > 0.0:
        wait = 0.8 - (time.monotonic() - _LAST_A2DP_DISCONNECT)
        if wait > 0:
            time.sleep(wait)
    for attempt in (1, 2):
        try:
            res = subprocess.run(
                [
                    "gdbus",
                    "call",
                    "--system",
                    "--dest",
                    "org.bluez",
                    "--object-path",
                    _bluez_dev_path(mac),
                    "--method",
                    "org.bluez.Device1.ConnectProfile",
                    A2DP_SINK_UUID,
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=12,
            )
        except Exception:
            res = None
        if res is not None and res.returncode == 0:
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                sink = find_watch_audio_sink(mac)
                if sink:
                    return sink
                time.sleep(0.15)
        if attempt == 1:
            time.sleep(0.8)
    return None


_LAST_A2DP_DISCONNECT = 0.0


def disconnect_watch_a2dp(mac: str = DEFAULT_MAC) -> None:
    """Disconnect BlueZ link to the watch so BLE/BR-EDR return cleanly to idle."""
    global _LAST_A2DP_DISCONNECT
    if not shutil.which("gdbus"):
        return
    try:
        subprocess.run(
            [
                "gdbus",
                "call",
                "--system",
                "--dest",
                "org.bluez",
                "--object-path",
                _bluez_dev_path(mac),
                "--method",
                "org.bluez.Device1.Disconnect",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=6,
        )
    except Exception:
        pass
    _LAST_A2DP_DISCONNECT = time.monotonic()


def ensure_ble_ready(mac: str = DEFAULT_MAC, cooldown: float = 2.0) -> None:
    """Ensure Classic BT A2DP is disconnected before raw BLE L2CAP push."""
    if find_watch_audio_sink(mac):
        disconnect_watch_a2dp(mac)
    if _LAST_A2DP_DISCONNECT > 0.0:
        remaining = cooldown - (time.monotonic() - _LAST_A2DP_DISCONNECT)
        if remaining > 0:
            time.sleep(remaining)


def _synthesize_chime_pcm(
    pattern: str = "done",
    sr: int = 48000,
    channels: int = 2,
    lead_silence: float = 0.0,
    tail_silence: float = 0.08,
) -> bytes:
    """Synthesize distinct, wrist-speaker-optimized chimes for T3 done, Zulip, and alerts."""
    if pattern == "zulip":
        # Crisp, playful chat double-pop + bright answer (E6 -> C6 ... G6+C7)
        notes = [
            (1318.51, lead_silence + 0.00, 0.11, 0.42, 7.0, 0.18),
            (1046.50, lead_silence + 0.09, 0.11, 0.38, 7.0, 0.15),
            (1567.98, lead_silence + 0.26, 0.24, 0.45, 5.5, 0.20),
            (2093.00, lead_silence + 0.26, 0.18, 0.18, 6.5, 0.10),
        ]
    elif pattern == "alert":
        # Clear two-pulse attention chime (A5+D6 twice)
        notes = [
            (880.00, lead_silence + 0.00, 0.15, 0.40, 5.5, 0.25),
            (1174.66, lead_silence + 0.00, 0.15, 0.26, 5.5, 0.20),
            (880.00, lead_silence + 0.22, 0.18, 0.42, 5.0, 0.25),
            (1174.66, lead_silence + 0.22, 0.18, 0.28, 5.0, 0.20),
        ]
    else:
        # "done" — warm rising 3-note HHGG Sub-Etha completion arpeggio (G5 -> B5 -> D6 + G6 shimmer)
        notes = [
            (783.99, lead_silence + 0.00, 0.24, 0.36, 4.2, 0.24),
            (987.77, lead_silence + 0.15, 0.26, 0.38, 4.2, 0.24),
            (1174.66, lead_silence + 0.30, 0.48, 0.42, 3.8, 0.22),
            (1567.98, lead_silence + 0.30, 0.48, 0.22, 4.5, 0.14),
        ]

    total_sec = max(st + dur for _, st, dur, *_ in notes) + tail_silence
    n_samples = int(sr * total_sec)
    buf = [0.0] * n_samples
    for freq, st, dur, amp, decay, h2 in notes:
        i0 = int(st * sr)
        length = int(dur * sr)
        for k in range(length):
            idx = i0 + k
            if idx >= n_samples:
                break
            t = k / sr
            env = math.sin(math.pi * min(1.0, t / 0.010)) if t < 0.010 else math.exp(-decay * (t - 0.010) / dur)
            s = math.sin(2 * math.pi * freq * t) + h2 * math.sin(4 * math.pi * freq * t)
            buf[idx] += amp * env * s

    pcm = bytearray()
    for v in buf:
        iv = int(max(-0.95, min(0.95, v)) * 32767)
        if channels == 2:
            pcm.extend(struct.pack("<hh", iv, iv))
        else:
            pcm.extend(struct.pack("<h", iv))
    return bytes(pcm)


def play_sub_etha_chime(
    pattern: str = "done",
    target: str | None = None,
    volume: float = 1.0,
    lead_silence: float = 0.0,
) -> bool:
    """Synthesize and play a distinct Sub-Etha chime via pw-play (optionally to a specific PipeWire sink)."""
    pw_play = shutil.which("pw-play")
    player = pw_play or shutil.which("paplay") or shutil.which("aplay")
    if not player:
        return False

    sr = 48000
    channels = 2 if target else 1
    pcm = _synthesize_chime_pcm(
        pattern=pattern,
        sr=sr,
        channels=channels,
        lead_silence=lead_silence,
        tail_silence=0.20 if target else 0.06,
    )

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
        wav_path = tf.name
    try:
        with wave.open(wav_path, "wb") as wf:
            wf.setnchannels(channels)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(pcm)
        if target and pw_play:
            cmd = [pw_play, f"--target={target}", f"--volume={volume:.2f}", wav_path]
        elif pw_play:
            cmd = [pw_play, f"--volume={volume:.2f}", wav_path]
        else:
            cmd = [player, wav_path]
        res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8)
        return res.returncode == 0
    finally:
        try:
            os.unlink(wav_path)
        except OSError:
            pass


def play_watch_chime(
    pattern: str = "done",
    mac: str = DEFAULT_MAC,
    keep_connected: bool = False,
    volume: float = 1.0,
) -> bool:
    """Play a distinct synthesized chime directly on the watch's built-in speaker via A2DP."""
    already_connected = find_watch_audio_sink(mac) is not None
    sink = connect_watch_a2dp(mac, timeout=5.0)
    if not sink:
        return False
    try:
        # Brief lead-in silence ensures the A2DP SBC stream wakes before the first note
        ok = play_sub_etha_chime(pattern=pattern, target=sink, volume=volume, lead_silence=0.30)
        if ok:
            time.sleep(0.15)
        return ok
    finally:
        if not keep_connected and not already_connected:
            disconnect_watch_a2dp(mac)


def cmd_notify(args):
    replies = send_notification(
        title=args.title,
        body=args.body,
        mac=args.mac,
        app_name=args.app,
        vibrate=True,
    )
    for p in replies:
        print("  <-", p.hex(" "))
    print("Notification sent!")


def cmd_chime(args):
    if not args.no_watch:
        ensure_ble_ready(args.mac)
        try:
            replies = send_notification(
                title=args.title,
                body=args.body,
                mac=args.mac,
                app_name="Zulip" if args.pattern == "zulip" else "T3 · Sub-Etha",
                vibrate=True,
                extra_buzz_sec=0.6 if args.buzz else 0.0,
            )
            for p in replies:
                print("  <-", p.hex(" "))
        except Exception as exc:
            print(f"  BLE notification skipped ({exc})")
    if not args.no_audio:
        if args.desktop_audio:
            play_sub_etha_chime(args.pattern)
        else:
            ok = play_watch_chime(args.pattern, mac=args.mac, keep_connected=args.keep_a2dp)
            print(f"Watch speaker chime ({args.pattern}): {'OK' if ok else 'failed (watch A2DP unreachable)'}")
    print(f"Sub-Etha chime sent: [{args.pattern}] {args.title} — {args.body}")


def cmd_weather(args):
    city_b = args.city.encode("utf-16-be")
    now_ts = int(time.time())

    def tlv(tag_lo: int, val: bytes) -> bytes:
        return bytes([0xAB, tag_lo, len(val)]) + val

    payload = (
        tlv(0x05, city_b)
        + tlv(0x06, struct.pack(">h", args.temp))
        + tlv(0x07, struct.pack(">h", args.hi))
        + tlv(0x08, struct.pack(">h", args.lo))
        + tlv(0x09, bytes([args.code & 0xFF]))
        + tlv(0x0B, struct.pack(">I", now_ts))
    )
    frames = build_chunked(0xE0, 0xAB, 0xAB, payload, max_chunk=180)
    with DirectBLEWatch(args.mac) as w:
        for f in frames:
            w.write(f)
            time.sleep(0.04)
        for p in w.drain(1.0):
            print("  <-", p.hex(" "))
        print(f"Weather pushed for {args.city}: {args.temp}C ({args.lo}..{args.hi}C)")


def cmd_settings(args):
    cmds = []
    if args.raise_to_wake is not None:
        cmds.append(("Raise-to-wake", bytes([0x01, 0xA5, 0xAB, 0x01, 0x01, args.raise_to_wake])))
    if args.timeout is not None:
        cmds.append(("Screen timeout", bytes([0x01, 0xA5, 0xAB, 0x08, 0x01, args.timeout])))
    if args.h24 is not None:
        fmt = 2 if args.h24 else 1
        cmds.append(("12/24h format", bytes([0x01, 0xA3, 0x04, 0x01, 0x03, 0x08, 0x01, fmt])))
    if args.metric is not None:
        u = 0 if args.metric else 1
        cmds.append(("Length units", bytes([0x01, 0xA5, 0xAB, 0x07, 0x01, u])))
    if args.water_remind is not None:
        en = 1 if args.water_remind else 0
        cmds.append(("Drink-water reminder (JX)", bytes([0x01, 0xF2, 0xAB, 0x01, 0x07, en, 8, 0, 22, 0, 0, 60])))
    if not cmds:
        print("No settings flags provided. Use --raise, --timeout, --24h, --metric, --water-remind.")
        return
    with DirectBLEWatch(args.mac) as w:
        for name, frame in cmds:
            print(f"Setting {name}: {frame.hex(' ')}")
            w.write(frame)
            for p in w.drain(0.6):
                print("  <-", p.hex(" "))
        if args.water_remind is not None:
            en = 1 if args.water_remind else 0
            ute = bytes([0xD4, en, 60, 0x02, 0x03, 0x01, 0x00, 8, 0, 22, 0, 0x01])
            print(f"Setting Drink-water reminder (UTE 33F1): {ute.hex(' ')}")
            os.write(w.fd, struct.pack("<BH", 0x52, 0x0032) + ute)
            for p in w.drain(0.6):
                print("  <-", p.hex(" "))


def cmd_face_switch(args):
    fid = int(args.face_id, 0)
    with DirectBLEWatch(args.mac) as w:
        _apply_face(w, fid, operate=1)


def cmd_face_delete(args):
    fid = int(args.face_id, 0)
    with DirectBLEWatch(args.mac) as w:
        _apply_face(w, fid, operate=2)


def cmd_photo_upload(args):
    png_path = Path(args.png)
    name = "hhgg.bin"
    blob = build_photo_watchface_blob(png_path, idx=0, name=name)

    time_rgb = bytes.fromhex(args.time_rgb.lstrip("#"))
    date_rgb = bytes.fromhex(args.date_rgb.lstrip("#"))
    name_b = name.encode("ascii")
    list_entry = bytes([0x00, len(name_b)]) + name_b

    cfg_tlvs = (
        bytes([0x01, 0x01, 0x01])
        + bytes([0x04, 0x01, args.pos & 0xFF])
        + bytes([0x05, 0x01, args.style & 0xFF])
        + bytes([0x07, 0x01, 0x01])
        + bytes([0x06, len(list_entry)]) + list_entry
        + bytes([0x08, 0x03]) + time_rgb
        + bytes([0x09, 0x03]) + date_rgb
    )
    cfg_payload = bytes([len(cfg_tlvs)]) + cfg_tlvs
    cfg_frames = build_chunked(0xE3, 0xAB, 0x06, cfg_payload, max_chunk=180)

    with DirectBLEWatch(args.mac) as w:
        print("Sending photo watchface config (01 E3 AB 06)...")
        for f in cfg_frames:
            w.write(f)
            time.sleep(0.05)
        for p in w.drain(0.8):
            print("  <-", p.hex(" "))

        ok = _stream_e3_e4(w, blob, mode=2, chunk_size=128)
        if ok:
            print("Photo uploaded! Switching active watchface to Photo Face (0x009f7451)...")
            time.sleep(0.5)
            _apply_face(w, PHOTO_FACE_ID, operate=1)
        else:
            print("Photo upload did not complete cleanly.")


def cmd_bin_upload(args):
    bin_path = Path(args.binfile)
    blob = bin_path.read_bytes()
    if len(blob) > 679936:
        raise RuntimeError(f"File too large: {len(blob)} > 679,936 bytes max on FT_A2900.")
    with DirectBLEWatch(args.mac) as w:
        ok = _stream_e3_e4(w, blob, mode=1, chunk_size=128)
        if ok:
            print("Custom .bin watchface installed successfully!")
            time.sleep(0.8)
            w.write(bytes.fromhex("01 e3 aa 0b"))
            for p in w.drain(1.0):
                print("  faces <-", p.hex(" "))


def main():
    p = argparse.ArgumentParser(description="HHGG Watch Control & Customizer (FT_A2900_6603)")
    p.add_argument("--mac", default=DEFAULT_MAC)
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status")
    pm = sub.add_parser("metrics", help="Pull raw sleep, stress, HR/SpO2/HRV minute frames & today summary")
    pm.add_argument("--hours", type=int, default=72, help="Lookback window in hours (default: 72)")
    pm.add_argument("--json", metavar="PATH", help="Export complete raw + decoded JSON to file (or '-' for stdout)")
    pm.add_argument(
        "--enable-sensors",
        action="store_true",
        help="Enable continuous HR, SpO2, and Stress tracking on watch before reading",
    )

    sub.add_parser("sync-time")
    sub.add_parser("find")

    pn = sub.add_parser("notify")
    pn.add_argument("title")
    pn.add_argument("body")
    pn.add_argument("--app", default="HHGG Guide", help="Sender app label shown on watch")

    pc = sub.add_parser("chime", help="Play HHGG Sub-Etha chime on watch speaker + push watch alert")
    pc.add_argument("title", nargs="?", default="DON'T PANIC")
    pc.add_argument("body", nargs="?", default="T3 Agent task completed!")
    pc.add_argument("--pattern", choices=["done", "alert", "zulip"], default="done")
    pc.add_argument("--buzz", action="store_true", help="Add an extra 0.6s watch haptic pulse")
    pc.add_argument("--no-audio", action="store_true", help="Skip watch/desktop speaker audio chime")
    pc.add_argument("--desktop-audio", action="store_true", help="Play audio chime on desktop speaker instead of watch")
    pc.add_argument("--keep-a2dp", action="store_true", help="Keep watch Classic BT A2DP connected after chime")
    pc.add_argument("--no-watch", action="store_true", help="Skip BLE watch notification")

    pw = sub.add_parser("weather")
    pw.add_argument("city")
    pw.add_argument("temp", type=int)
    pw.add_argument("hi", type=int)
    pw.add_argument("lo", type=int)
    pw.add_argument("code", type=int, nargs="?", default=1)

    ps = sub.add_parser("settings")
    ps.add_argument("--raise", dest="raise_to_wake", type=int, choices=[0, 1])
    ps.add_argument("--timeout", type=int, choices=[5, 10, 15, 20, 30])
    ps.add_argument("--24h", dest="h24", type=int, choices=[0, 1])
    ps.add_argument("--metric", type=int, choices=[0, 1])
    ps.add_argument("--water-remind", dest="water_remind", type=int, choices=[0, 1])

    pf = sub.add_parser("face-switch")
    pf.add_argument("face_id")

    pd = sub.add_parser("face-delete")
    pd.add_argument("face_id")

    pp = sub.add_parser("photo-upload")
    pp.add_argument("png")
    pp.add_argument("--pos", type=int, default=2)
    pp.add_argument("--style", type=int, default=4)
    pp.add_argument("--time-rgb", default="FFFFFF")
    pp.add_argument("--date-rgb", default="93C5FD")

    pb = sub.add_parser("bin-upload")
    pb.add_argument("binfile")

    args = p.parse_args()
    handlers = {
        "status": cmd_status,
        "metrics": cmd_metrics,
        "sync-time": cmd_sync_time,
        "find": cmd_find,
        "notify": cmd_notify,
        "chime": cmd_chime,
        "weather": cmd_weather,
        "settings": cmd_settings,
        "face-switch": cmd_face_switch,
        "face-delete": cmd_face_delete,
        "photo-upload": cmd_photo_upload,
        "bin-upload": cmd_bin_upload,
    }
    handlers[args.cmd](args)


if __name__ == "__main__":
    main()
