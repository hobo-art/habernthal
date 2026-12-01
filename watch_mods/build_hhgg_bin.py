#!/usr/bin/env python3
"""
Compile a full custom V4 .bin watchface (466x466 round AMOLED) for FT_A2900_6603
(Actions ATS3085 / GloryFitPro / GloryDial-Studio compatible).

Produces: hhgg_guide_cover_466.bin
"""

import struct
import zlib
from dataclasses import dataclass
from pathlib import Path

import lz4.block
import numpy as np
from PIL import Image, ImageDraw, ImageFont

OUT_DIR = Path(__file__).resolve().parent
FONT_BOLD = "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"
FONT_MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"

# Unique 4-byte face ID in the 0x00xxxxxx namespace used by FT_A2900_6603
FACE_ID_BYTES = struct.pack(">I", 0x00E94242)  # 15,286,850 ("4242")


def pack_rgb565_le(img: Image.Image) -> bytes:
    rgb = np.asarray(img.convert("RGB"), dtype=np.float64)
    r = np.round(rgb[:, :, 0] * 31.0 / 255.0).astype(np.uint16)
    g = np.round(rgb[:, :, 1] * 63.0 / 255.0).astype(np.uint16)
    b = np.round(rgb[:, :, 2] * 31.0 / 255.0).astype(np.uint16)
    return ((r << 11) | (g << 5) | b).astype("<u2").tobytes()


def pack_argb6666(img: Image.Image) -> bytes:
    rgba = np.asarray(img.convert("RGBA"), dtype=np.int64)
    a = ((rgba[:, :, 3] * 63 + 127) // 255).astype(np.uint32)
    r = ((rgba[:, :, 0] * 63 + 127) // 255).astype(np.uint32)
    g = ((rgba[:, :, 1] * 63 + 127) // 255).astype(np.uint32)
    b = ((rgba[:, :, 2] * 63 + 127) // 255).astype(np.uint32)
    packed = (a << 18) | (r << 12) | (g << 6) | b
    h, w = packed.shape
    out = np.empty((h, w, 3), dtype=np.uint8)
    out[:, :, 0] = (packed & 0xFF).astype(np.uint8)
    out[:, :, 1] = ((packed >> 8) & 0xFF).astype(np.uint8)
    out[:, :, 2] = ((packed >> 16) & 0xFF).astype(np.uint8)
    return out.tobytes()


def encode_lz4_frame(start_addr: int, img: Image.Image, version: int = 4) -> bytes:
    rgba = img.convert("RGBA")
    arr = np.asarray(rgba)
    has_alpha = bool((arr[:, :, 3] < 255).any())
    if has_alpha:
        raw = pack_argb6666(rgba)
        flag, method = 1, 3
    else:
        raw = pack_rgb565_le(rgba)
        flag, method = 0, 2

    compressed = bytes(lz4.block.compress(raw, mode="fast", store_size=False))
    meta = bytearray(20)
    struct.pack_into("<IHH", meta, 0, start_addr & 0xFFFFFFFF, rgba.width, rgba.height)
    meta[8] = flag
    meta[9] = method
    meta[10] = 0
    meta[11] = 0
    struct.pack_into("<I", meta, 12, len(compressed))
    meta[16] = 2
    meta[17] = 1
    tail = 0x00 if version == 4 else 0xCC
    meta[18] = tail
    meta[19] = tail
    return bytes(meta) + compressed


def render_glyphs(
    labels: list[str],
    w: int,
    h: int,
    font_path: str,
    font_size: int,
    fill: tuple[int, int, int, int],
) -> list[Image.Image]:
    assert w % 2 == 0, "V3/V4 requires even frame width"
    font = ImageFont.truetype(font_path, font_size)
    frames = []
    for txt in labels:
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.text((w // 2, h // 2), txt, font=font, fill=fill, anchor="mm")
        frames.append(im)
    return frames


@dataclass
class BinBlock:
    type_id: int
    x: int
    y: int
    frames: list[Image.Image]
    shared_key: str | None = None
    black_is_transparent: bool = True


def compile_hhgg_bin(version: int = 4) -> Path:
    bg = Image.open(OUT_DIR / "hhgg_b_full_bg_466.png").convert("RGB")
    preview = Image.open(OUT_DIR / "hhgg_b_preview_466.png").convert("RGB").resize((280, 280), Image.Resampling.LANCZOS)

    digits_0_9 = [str(i) for i in range(10)]
    big_time_digits = render_glyphs(digits_0_9, 64, 104, FONT_BOLD, 96, (255, 255, 255, 255))
    colon_glyph = render_glyphs([":"], 28, 104, FONT_BOLD, 90, (250, 204, 21, 255))

    dow_frames = render_glyphs(["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"], 66, 30, FONT_BOLD, 22, (147, 197, 253, 255))
    day_digits = render_glyphs(digits_0_9, 18, 30, FONT_BOLD, 22, (147, 197, 253, 255))
    month_frames = render_glyphs(
        ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"],
        66, 30, FONT_BOLD, 22, (147, 197, 253, 255),
    )

    step_digits = render_glyphs(digits_0_9, 18, 28, FONT_MONO, 21, (74, 222, 128, 255))
    batt_digits = render_glyphs(digits_0_9, 18, 28, FONT_MONO, 21, (250, 204, 21, 255))
    pct_glyph = render_glyphs(["%"], 20, 28, FONT_MONO, 21, (250, 204, 21, 255))

    # Layout centered cleanly on 466x466 round AMOLED:
    # Time "19:42" total width = 64+64+28+64+64 = 284 -> x0 = (466-284)//2 = 91, y = 178 (center 230)
    # Date "SUN  29  NOV" centered at y = 289 (center 304)
    # Bottom stats row at y = 336 (center 350): 5-digit green steps (left) + yellow battery % (right)
    blocks = [
        BinBlock(type_id=17, x=0, y=0, frames=[bg], black_is_transparent=False),
        BinBlock(type_id=10, x=0, y=0, frames=[preview], black_is_transparent=False),
        BinBlock(type_id=57, x=91, y=178, frames=big_time_digits, shared_key="time_digits"),
        BinBlock(type_id=58, x=155, y=178, frames=big_time_digits, shared_key="time_digits"),
        BinBlock(type_id=7, x=219, y=176, frames=colon_glyph),
        BinBlock(type_id=59, x=247, y=178, frames=big_time_digits, shared_key="time_digits"),
        BinBlock(type_id=60, x=311, y=178, frames=big_time_digits, shared_key="time_digits"),
        # Date row: "SUN  29  NOV"
        BinBlock(type_id=15, x=136, y=289, frames=dow_frames),
        BinBlock(type_id=65, x=214, y=289, frames=day_digits, shared_key="day_digits"),
        BinBlock(type_id=66, x=232, y=289, frames=day_digits, shared_key="day_digits"),
        BinBlock(type_id=12, x=260, y=289, frames=month_frames),
        # Steps individual digits (38..42, 0..9 unambiguous, shared glyph pool)
        BinBlock(type_id=38, x=122, y=336, frames=step_digits, shared_key="step_digits"),
        BinBlock(type_id=39, x=140, y=336, frames=step_digits, shared_key="step_digits"),
        BinBlock(type_id=40, x=158, y=336, frames=step_digits, shared_key="step_digits"),
        BinBlock(type_id=41, x=176, y=336, frames=step_digits, shared_key="step_digits"),
        BinBlock(type_id=42, x=194, y=336, frames=step_digits, shared_key="step_digits"),
        # Battery % (right side)
        BinBlock(type_id=33, x=264, y=336, frames=batt_digits),
        BinBlock(type_id=34, x=318, y=336, frames=pct_glyph),
    ]

    # Sort ascending by type_id (required by CreateBinFile / GloryDial-Studio)
    blocks.sort(key=lambda b: b.type_id)

    HEADER_SIZE = 24
    DESC_SIZE = 24
    TERM = b"\x00\x00"
    cursor = HEADER_SIZE + len(blocks) * DESC_SIZE + len(TERM)

    shared_addrs: dict[str, int] = {}
    descs: list[bytes] = []
    res = bytearray()

    for b in blocks:
        if b.shared_key and b.shared_key in shared_addrs:
            start_addr = shared_addrs[b.shared_key]
        else:
            start_addr = cursor
            if b.shared_key:
                shared_addrs[b.shared_key] = start_addr
            for fr in b.frames:
                enc = encode_lz4_frame(cursor, fr, version=version)
                res.extend(enc)
                cursor += len(enc)

        d = bytearray(DESC_SIZE)
        struct.pack_into("<HH", d, 0, b.type_id, b.frames[0].width)
        struct.pack_into("<I", d, 4, start_addr)
        struct.pack_into("<HHHH", d, 8, b.frames[0].height, b.x, b.y, 0)
        d[16] = len(b.frames) & 0xFF
        d[17] = 0 if b.black_is_transparent else 1
        descs.append(bytes(d))

    payload = b"".join(descs) + TERM + bytes(res)
    hdr = bytearray(HEADER_SIZE)
    hdr[0:4] = FACE_ID_BYTES
    struct.pack_into("<I", hdr, 4, len(payload))
    struct.pack_into("<I", hdr, 8, zlib.crc32(payload) & 0xFFFFFFFF)
    struct.pack_into("<HH", hdr, 12, 466, 466)
    hdr[16] = 0x00
    hdr[17] = 0x01
    hdr[18] = 0xFF
    hdr[19] = version & 0xFF
    hdr[20] = len(blocks) & 0xFF
    hdr[21:24] = b"\xff\xff\xff"

    out_bytes = bytes(hdr) + payload
    out_path = OUT_DIR / f"hhgg_guide_cover_466_v{version}.bin"
    out_path.write_bytes(out_bytes)
    print(f"Built {out_path.name}: {len(out_bytes):,} bytes ({len(out_bytes)/1024:.1f} KiB), {len(blocks)} blocks, v{version}")
    return out_path


if __name__ == "__main__":
    compile_hhgg_bin(version=4)
