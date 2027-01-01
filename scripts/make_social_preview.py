#!/usr/bin/env python3
"""Generate the social preview banner (`site/assets/social-preview.png`).

Composes a 1280x640 Open Graph / GitHub social-preview card from the app logo:
a dark surface, the logo in a rounded plate, the GART wordmark with the brand
ECG pulse, a one-line pitch, capability chips and the live-site address.

Requires Pillow (already a runtime dependency). Run:

    python scripts/make_social_preview.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
LOGO_PATH = ROOT / "site" / "assets" / "logo.png"
OUT_PATH = ROOT / "site" / "assets" / "social-preview.png"

WIDTH, HEIGHT = 1280, 640
EDGE_MARGIN = 64

BACKGROUND = (11, 17, 32)        # #0b1120 — site --bg
GLOW = (34, 211, 238)            # #22d3ee — site --accent
INK = (234, 246, 255)            # #eaf6ff — headline
MUTED = (163, 182, 204)          # subtitle
CHIP_INK = (34, 211, 238)
CHIP_FILL = (17, 30, 48)
CHIP_BORDER = (37, 74, 99)
FOOTER = (138, 155, 176)

LOGO_SIZE = 384
LOGO_RADIUS = 84
LOGO_X = 96

WORDMARK = "GART"
WORDMARK_SIZE = 150
PITCH = "Adaptive strength workouts · offline PWA · self-hosted"
CHIPS = ("FastAPI", "SQLite", "Python 3.12", "Docker", "EN · UK")
FOOTER_TEXT = "gart.codecraft.pp.ua  ·  github.com/oleksii-klots/gart-gym-tracker"

# The brand ECG polyline from the landing header (viewBox 0 0 28 14).
ECG_POINTS = ((1, 8), (6, 8), (8, 3), (11, 12), (13, 6), (15, 8), (27, 8))
ECG_TOP, ECG_BOTTOM = 3, 12

FONT_CANDIDATES = {
    "bold": (
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
    ),
    "regular": (
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
    ),
}


def _font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    for candidate in FONT_CANDIDATES[weight]:
        path = Path(candidate)
        if path.is_file():
            return ImageFont.truetype(str(path), size)
    raise SystemExit("make_social_preview: no %s font found in %s" % (weight, FONT_CANDIDATES[weight]))


def _text_width(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> int:
    left, _, right, _ = draw.textbbox((0, 0), text, font=font)
    return int(right - left)


def _background() -> Image.Image:
    """Flat site background plus a soft cyan glow behind the logo and wordmark."""
    base = Image.new("RGB", (WIDTH, HEIGHT), BACKGROUND).convert("RGBA")
    glow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(glow)
    draw.ellipse((-220, -140, 720, 780), fill=GLOW + (46,))
    draw.ellipse((820, 420, 1560, 980), fill=GLOW + (22,))
    glow = glow.filter(ImageFilter.GaussianBlur(190))
    return Image.alpha_composite(base, glow).convert("RGB")


def _paste_logo(image: Image.Image, draw: ImageDraw.ImageDraw) -> tuple[int, int]:
    logo = Image.open(LOGO_PATH).convert("RGB").resize(
        (LOGO_SIZE, LOGO_SIZE), Image.Resampling.LANCZOS
    )
    mask = Image.new("L", (LOGO_SIZE, LOGO_SIZE), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, LOGO_SIZE - 1, LOGO_SIZE - 1), radius=LOGO_RADIUS, fill=255
    )
    top = (HEIGHT - LOGO_SIZE) // 2
    image.paste(logo, (LOGO_X, top), mask)
    draw.rounded_rectangle(
        (LOGO_X, top, LOGO_X + LOGO_SIZE - 1, top + LOGO_SIZE - 1),
        radius=LOGO_RADIUS,
        outline=CHIP_BORDER,
        width=3,
    )
    return LOGO_X, top


def _draw_chips(
    draw: ImageDraw.ImageDraw, x: int, y: int, max_right: int
) -> int:
    """Draw capability chips left-to-right, shrinking the label size to fit."""
    for size in (24, 22, 20, 18):
        font = _font("bold", size)
        gap, pad_x = 14, 18
        widths = [_text_width(draw, label, font) + 2 * pad_x for label in CHIPS]
        if sum(widths) + gap * (len(CHIPS) - 1) <= max_right - x:
            break
    cursor = x
    height = 0
    for label, width in zip(CHIPS, widths):
        box = (cursor, y, cursor + width, y + 46)
        draw.rounded_rectangle(box, radius=23, fill=CHIP_FILL, outline=CHIP_BORDER, width=2)
        left, top, _, _ = draw.textbbox((0, 0), label, font=font)
        text_y = y + (46 - int(draw.textbbox((0, 0), label, font=font)[3] - top)) // 2
        draw.text((cursor + pad_x - int(left), text_y - int(top)), label, font=font, fill=CHIP_INK)
        height = box[3]
        cursor = box[2] + gap
    return height


def render() -> Image.Image:
    image = _background()
    draw = ImageDraw.Draw(image)
    _paste_logo(image, draw)

    right_edge = WIDTH - EDGE_MARGIN
    text_x = LOGO_X + LOGO_SIZE + 72

    wordmark_font = _font("bold", WORDMARK_SIZE)
    wm_left, wm_top_box, wm_right, wm_bottom_box = draw.textbbox((0, 0), WORDMARK, font=wordmark_font)
    wordmark_width = int(wm_right - wm_left)
    wordmark_height = int(wm_bottom_box - wm_top_box)

    scale = wordmark_width / 28.0
    ecg_height = (ECG_BOTTOM - ECG_TOP) * scale
    stroke = max(8, int(round(scale * 0.8)))

    for pitch_size in (30, 28, 26, 24):
        pitch_font = _font("regular", pitch_size)
        if _text_width(draw, PITCH, pitch_font) <= right_edge - text_x:
            break
    _, p_top, _, p_bottom = draw.textbbox((0, 0), PITCH, font=pitch_font)
    pitch_height = int(p_bottom - p_top)

    gap_wordmark_ecg, gap_ecg_pitch, gap_pitch_chips = 26, 30, 34
    chip_height = 46
    stack_height = (
        wordmark_height
        + gap_wordmark_ecg
        + ecg_height
        + gap_ecg_pitch
        + pitch_height
        + gap_pitch_chips
        + chip_height
    )
    top = max(EDGE_MARGIN, (HEIGHT - int(stack_height)) // 2)

    draw.text((text_x - int(wm_left), top - int(wm_top_box)), WORDMARK, font=wordmark_font, fill=INK)

    ecg_top = top + wordmark_height + gap_wordmark_ecg
    origin_y = ecg_top - ECG_TOP * scale
    points = [(text_x + px * scale, origin_y + py * scale) for px, py in ECG_POINTS]
    draw.line(points, fill=GLOW, width=stroke, joint="curve")
    for point in (points[0], points[-1]):
        radius = stroke // 2 + 2
        draw.ellipse(
            (point[0] - radius, point[1] - radius, point[0] + radius, point[1] + radius),
            fill=GLOW,
        )

    pitch_top = int(ecg_top + ecg_height + gap_ecg_pitch)
    draw.text((text_x, pitch_top - int(p_top)), PITCH, font=pitch_font, fill=MUTED)

    chips_top = int(pitch_top + pitch_height + gap_pitch_chips)
    _draw_chips(draw, text_x, chips_top, right_edge)

    for footer_size in (22, 20):
        footer_font = _font("regular", footer_size)
        if _text_width(draw, FOOTER_TEXT, footer_font) <= right_edge - LOGO_X:
            break
    draw.text((LOGO_X, HEIGHT - 92), FOOTER_TEXT, font=footer_font, fill=FOOTER)
    return image


def main() -> int:
    image = render()
    image.save(OUT_PATH, "PNG", optimize=True)
    try:
        shown = OUT_PATH.relative_to(ROOT)
    except ValueError:
        shown = OUT_PATH
    print("wrote %s (%dx%d)" % (shown, WIDTH, HEIGHT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
