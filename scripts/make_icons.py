#!/usr/bin/env python3
"""Generate the PWA icons (no third-party imaging dependency).

Renders a dumbbell mark at 4x and box-downsamples it into 192/512 px PNGs.
Run: python scripts/make_icons.py
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent.parent / "static" / "icons"
SS = 4  # supersampling factor

BG = (15, 23, 42, 255)        # #0f172a
PLATE = (34, 211, 238, 255)   # #22d3ee
BAR = (232, 238, 251, 255)    # #e8eefb


def rounded_rect(x0, y0, x1, y1, radius, width, height, inside_target, color, px):
    for y in range(max(0, int(y0)), min(height, int(y1))):
        for x in range(max(0, int(x0)), min(width, int(x1))):
            # corner rounding
            cx = min(max(x + 0.5, x0 + radius), x1 - radius)
            cy = min(max(y + 0.5, y0 + radius), y1 - radius)
            dx = x + 0.5 - cx
            dy = y + 0.5 - cy
            if dx * dx + dy * dy <= radius * radius:
                if inside_target(x, y):
                    px[y][x] = color


def rect(x0, y0, x1, y1, color, px):
    for y in range(max(0, int(y0)), int(y1)):
        for x in range(max(0, int(x0)), int(x1)):
            px[y][x] = color


def build_icon(size: int, maskable: bool) -> bytes:
    w = h = size * SS
    px = [[(0, 0, 0, 0) for _ in range(w)] for _ in range(h)]

    pad = 0 if maskable else int(w * 0.04)
    radius = 0 if maskable else int(w * 0.22)
    rounded_rect(pad, pad, w - pad, h - pad, radius, w, h, lambda x, y: True, BG, px)

    # Dumbbell geometry, centred; maskable keeps everything inside the 80% safe zone.
    scale = 0.62 if maskable else 0.78
    bar_h = int(h * 0.075 * scale)
    bar_w = int(w * 0.56 * scale)
    cx, cy = w / 2, h / 2
    rect(cx - bar_w / 2, cy - bar_h / 2, cx + bar_w / 2, cy + bar_h / 2, BAR, px)

    plate_w = int(w * 0.055 * scale)
    plate_h = int(h * 0.34 * scale)
    gap = int(w * 0.012 * scale)
    for side in (-1, 1):
        x_edge = cx + side * bar_w / 2
        for index, (thickness, height_ratio) in enumerate(
            ((plate_w, plate_h), (plate_w * 1.15, plate_h * 0.72))
        ):
            height = height_ratio
            if side > 0:
                x0 = x_edge + gap + index * (plate_w * 1.35)
            else:
                x0 = x_edge - gap - index * (plate_w * 1.35) - thickness
            rect(x0, cy - height / 2, x0 + thickness, cy + height / 2, PLATE, px)

    # Box downsample.
    out = bytearray()
    for y in range(size):
        out.append(0)  # filter byte
        for x in range(size):
            r = g = b = a = 0
            for dy in range(SS):
                for dx in range(SS):
                    pr, pg, pb, pa = px[y * SS + dy][x * SS + dx]
                    r += pr * pa
                    g += pg * pa
                    b += pb * pa
                    a += pa
            total = SS * SS
            if a:
                out += bytes((r // a, g // a, b // a, a // total))
            else:
                out += bytes((0, 0, 0, 0))
    return bytes(out)


def write_png(path: Path, size: int, raw: bytes) -> None:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )
    path.write_bytes(png)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for size in (192, 512):
        write_png(OUT_DIR / f"icon-{size}.png", size, build_icon(size, maskable=False))
    write_png(
        OUT_DIR / "icon-maskable-512.png", 512, build_icon(512, maskable=True)
    )
    for icon in sorted(OUT_DIR.glob("*.png")):
        print(f"{icon.name}: {icon.stat().st_size} bytes")


if __name__ == "__main__":
    main()
