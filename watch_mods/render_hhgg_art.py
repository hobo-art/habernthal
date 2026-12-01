#!/usr/bin/env python3
"""
Generate razor-sharp 466x466 AMOLED artwork for HHGG Concept B ("Guide Cover Edition"):
  1. hhgg_b_photo_bg_466.png  — Clean background for built-in Photo Watchface (leaves center clear for watch's clock/date)
  2. hhgg_b_full_bg_466.png   — Background for full custom .bin watchface
  3. hhgg_b_preview_466.png   — Full visual preview showing exact 466x466 render with digits & stats
"""

import math
import random
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT_DIR = Path(__file__).resolve().parent
SIZE = 466
SCALE = 4  # 4x supersampling -> 1864x1864 -> LANCZOS down to 466x466
S = SIZE * SCALE
CX = S // 2
CY = S // 2

FONT_BOLD = "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"
FONT_MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"


def draw_curved_text(
    canvas: Image.Image,
    text: str,
    radius: float,
    center_angle_deg: float,
    font_path: str,
    font_size: int,
    fill: tuple[int, int, int, int],
    tracking_px: float = 0.0,
    top_arc: bool = True,
) -> None:
    """Render crisp anti-aliased text along a circular arc."""
    font = ImageFont.truetype(font_path, font_size)
    # Measure each character advance
    dummy = ImageDraw.Draw(canvas)
    advances = []
    for ch in text:
        bbox = dummy.textbbox((0, 0), ch, font=font)
        w = max(bbox[2] - bbox[0], font_size * 0.28)
        advances.append(w + tracking_px)
    total_w = sum(advances) - tracking_px
    total_angle = total_w / radius  # radians

    if top_arc:
        # Angles in standard math coords where -90 deg is 12 o'clock, increasing clockwise
        start_angle = math.radians(center_angle_deg) - total_angle / 2.0
    else:
        # Bottom arc: read left-to-right along bottom (+90 deg is 6 o'clock)
        start_angle = math.radians(center_angle_deg) + total_angle / 2.0

    cur = 0.0
    pad = int(font_size * 1.8)
    for ch, adv in zip(text, advances):
        char_mid = cur + (adv - tracking_px) / 2.0
        if top_arc:
            theta = start_angle + char_mid / radius
            rot_deg = -(math.degrees(theta) + 90.0)
        else:
            theta = start_angle - char_mid / radius
            rot_deg = -(math.degrees(theta) - 90.0)

        x = CX + radius * math.cos(theta)
        y = CY + radius * math.sin(theta)

        # Render glyph onto temp canvas, rotate, composite
        glyph = Image.new("RGBA", (pad, pad), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glyph)
        gd.text((pad // 2, pad // 2), ch, font=font, fill=fill, anchor="mm")
        rot = glyph.rotate(rot_deg, resample=Image.Resampling.BICUBIC, expand=True)
        canvas.alpha_composite(rot, (int(round(x - rot.width / 2)), int(round(y - rot.height / 2))))
        cur += adv


def build_base_background(for_photo_face: bool = False) -> Image.Image:
    """Build 4x supersampled deep-space HHGG Guide Cover artwork optimized for round 466x466 AMOLED."""
    img = Image.new("RGBA", (S, S), (0, 0, 0, 255))

    # 1. Ultra-deep AMOLED obsidian radial nebula with subtle dithering (zero RGB565 banding!)
    grad = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 255))
    gpx = grad.load()
    dither_rng = random.Random(4242)
    for y in range(SIZE):
        for x in range(SIZE):
            dx = (x - SIZE / 2) / (SIZE / 2)
            dy = (y - SIZE * 0.45) / (SIZE / 2)
            r = math.hypot(dx, dy)
            if r < 0.80:
                t = max(0.0, 1.0 - (r / 0.80) ** 1.55)
                # Subtle noise breaks up 5-bit/6-bit RGB565 steps cleanly on AMOLED
                n = (dither_rng.random() - 0.5) * 2.2
                red = max(0, min(255, int(round(3.5 * t + n * 0.4))))
                grn = max(0, min(255, int(round(9.5 * t + n * 0.6))))
                blu = max(0, min(255, int(round(24.0 * t + n * 1.1))))
                gpx[x, y] = (red, grn, blu, 255)
    grad_big = grad.resize((S, S), Image.Resampling.BILINEAR)
    img.alpha_composite(grad_big)

    draw = ImageDraw.Draw(img)

    # 2. Crisp starfield (seeded deterministic, kept clear of curved text arcs & center clock)
    rng = random.Random(42)
    placed = 0
    attempts = 0
    while placed < 88 and attempts < 800:
        attempts += 1
        ang = rng.uniform(0, 2 * math.pi)
        rad_norm = rng.uniform(0.16, 0.94)
        rad = rad_norm * (S / 2)
        sx = CX + rad * math.cos(ang)
        sy = CY + rad * math.sin(ang)

        # Keep stars off DON'T PANIC top arc and BRING YOUR TOWEL bottom arc
        deg = math.degrees(ang) % 360.0  # 270 = top, 90 = bottom
        if 0.67 < rad_norm < 0.88 and (215 < deg < 325):
            continue
        if 0.74 < rad_norm < 0.92 and (45 < deg < 135):
            continue
        # Keep stars off the 42 badge and center time band
        if abs(sx - CX) < S * 0.10 and abs(sy - S * 0.265) < S * 0.08:
            continue
        if abs(sx - CX) < S * 0.30 and (S * 0.37 < sy < S * 0.60):
            continue

        sr = rng.uniform(1.6, 4.4)
        palette = [
            (255, 255, 255, rng.randint(135, 245)),
            (186, 230, 253, rng.randint(120, 225)),
            (254, 240, 138, rng.randint(135, 230)),
        ]
        col = rng.choice(palette)
        draw.ellipse((sx - sr, sy - sr, sx + sr, sy + sr), fill=col)
        placed += 1

    # 3. Subtle cosmic planet guide ring + tilted cyan orbital ellipse
    pr = int(S * 0.275)
    draw.ellipse((CX - pr, CY - pr, CX + pr, CY + pr), outline=(30, 64, 155, 115), width=int(SCALE * 1.6))

    orbit_layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    od = ImageDraw.Draw(orbit_layer)
    rx, ry = int(S * 0.415), int(S * 0.095)
    oy = CY + int(S * 0.015)
    od.ellipse((CX - rx, oy - ry, CX + rx, oy + ry), outline=(56, 189, 248, 155), width=int(SCALE * 2.0))
    # Tiny glowing planet/satellite on orbit
    sat_x = CX + int(rx * 0.88)
    sat_y = oy - int(ry * 0.47)
    od.ellipse((sat_x - 11, sat_y - 11, sat_x + 11, sat_y + 11), fill=(125, 211, 252, 245))
    orbit_rot = orbit_layer.rotate(16, center=(CX, oy), resample=Image.Resampling.BICUBIC)
    img.alpha_composite(orbit_rot)

    # 4. Large, Friendly Golden-Yellow Letters: "DON'T PANIC" along top arc
    glow_layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    draw_curved_text(
        glow_layer,
        "DON'T PANIC",
        radius=S * 0.382,
        center_angle_deg=-90.0,
        font_path=FONT_BOLD,
        font_size=int(31 * SCALE),
        fill=(250, 204, 21, 130),
        tracking_px=9.0 * SCALE,
        top_arc=True,
    )
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(radius=3.8 * SCALE))
    img.alpha_composite(glow_layer)

    draw_curved_text(
        img,
        "DON'T PANIC",
        radius=S * 0.382,
        center_angle_deg=-90.0,
        font_path=FONT_BOLD,
        font_size=int(31 * SCALE),
        fill=(250, 204, 21, 255),
        tracking_px=9.0 * SCALE,
        top_arc=True,
    )

    # 5. Glowing Green "42" Emblem cleanly below DON'T PANIC, above time digits
    b42_y = int(S * (0.268 if not for_photo_face else 0.255))
    b42_r = int(23 * SCALE)

    badge_glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    bgd = ImageDraw.Draw(badge_glow)
    bgd.ellipse((CX - b42_r - 8, b42_y - b42_r - 8, CX + b42_r + 8, b42_y + b42_r + 8), fill=(34, 197, 94, 75))
    badge_glow = badge_glow.filter(ImageFilter.GaussianBlur(radius=4.5 * SCALE))
    img.alpha_composite(badge_glow)

    draw.ellipse(
        (CX - b42_r, b42_y - b42_r, CX + b42_r, b42_y + b42_r),
        fill=(10, 38, 24, 235),
        outline=(74, 222, 128, 255),
        width=int(2.4 * SCALE),
    )
    f42 = ImageFont.truetype(FONT_BOLD, int(22 * SCALE))
    draw.text((CX, b42_y + int(1 * SCALE)), "42", font=f42, fill=(134, 239, 172, 255), anchor="mm")

    # 6. Subtle bottom arc: "BRING YOUR TOWEL"
    draw_curved_text(
        img,
        "BRING YOUR TOWEL",
        radius=S * 0.415,
        center_angle_deg=90.0,
        font_path=FONT_MONO,
        font_size=int(15 * SCALE),
        fill=(148, 163, 184, 235),
        tracking_px=4.8 * SCALE,
        top_arc=False,
    )

    # 7. Subtle circular hairline outer border (pure AMOLED dark)
    rim = int(S * 0.490)
    draw.ellipse((CX - rim, CY - rim, CX + rim, CY + rim), outline=(30, 41, 59, 110), width=SCALE)

    # Circular mask to pure black outside 466px diameter
    mask = Image.new("L", (S, S), 0)
    md = ImageDraw.Draw(mask)
    md.ellipse((0, 0, S - 1, S - 1), fill=255)
    out = Image.new("RGB", (S, S), (0, 0, 0))
    out.paste(img.convert("RGB"), (0, 0), mask)
    return out.resize((SIZE, SIZE), Image.Resampling.LANCZOS)


def build_preview_with_overlay(bg: Image.Image) -> Image.Image:
    """Show exact 466x466 preview matching build_hhgg_bin.py block placement."""
    prev = bg.convert("RGBA")
    d = ImageDraw.Draw(prev)
    f_time = ImageFont.truetype(FONT_BOLD, 98)
    f_date = ImageFont.truetype(FONT_BOLD, 22)
    f_stat = ImageFont.truetype(FONT_MONO, 21)

    d.text((233, 230), "19:42", font=f_time, fill=(255, 255, 255, 255), anchor="mm")
    d.text((233, 304), "SUN  29  NOV", font=f_date, fill=(147, 197, 253, 255), anchor="mm")
    d.text((168, 350), "06842", font=f_stat, fill=(74, 222, 128, 255), anchor="mm")
    d.ellipse((230, 347, 236, 353), fill=(100, 116, 139, 255))
    d.text((300, 350), "84%", font=f_stat, fill=(250, 204, 21, 255), anchor="mm")
    return prev.convert("RGB")


def main() -> None:
    photo_bg = build_base_background(for_photo_face=True)
    photo_path = OUT_DIR / "hhgg_b_photo_bg_466.png"
    photo_bg.save(photo_path)

    full_bg = build_base_background(for_photo_face=False)
    full_path = OUT_DIR / "hhgg_b_full_bg_466.png"
    full_bg.save(full_path)

    preview = build_preview_with_overlay(full_bg)
    prev_path = OUT_DIR / "hhgg_b_preview_466.png"
    preview.save(prev_path)

    print(f"Saved:\n  {photo_path}\n  {full_path}\n  {prev_path}")


if __name__ == "__main__":
    main()
