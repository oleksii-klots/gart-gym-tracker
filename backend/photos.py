"""Canonical custom-exercise-photo conversion: base64 in, WebP frame out.

One module owns the upload format so every endpoint stores the same shape the
curated library uses: RGB, at most 560 px wide, lossy WebP at quality 70. The
module has no FastAPI or database dependency: `PhotoError` names a
`backend.i18n.MESSAGES` key (`message_key` + `params`), and the route handler
localizes it in `settings.language`, exactly like `db.BackupError`.

Runtime compatibility: Docker runs Pillow 13, the Pyodide local runtime ships
Pillow 10.2 (its wheel contains `PIL/_webp`). Only APIs present in both are
used: `Image.open`, `ImageOps.exif_transpose`, `.convert`, `.resize`,
`Image.Resampling.LANCZOS`, `.save(format="WEBP", quality=...)`.
"""

from __future__ import annotations

import base64
import binascii
import io

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_UPLOAD_MB = 10
MAX_PIXELS = 40_000_000
TARGET_WIDTH = 560
WEBP_QUALITY = 70
ALLOWED_FORMATS = {"JPEG", "PNG", "GIF", "WEBP"}

# Message keys raised by `PhotoError` -> `backend.i18n.MESSAGES`.
PHOTO_ERROR_KEYS = (
    "photos_pair_required",
    "photos_none_provided",
    "photos_invalid_image",
    "photos_too_large",
    "photos_too_many_pixels",
    "photos_curated_locked",
    "photo_not_found",
)


class PhotoError(ValueError):
    """A photo upload failed validation or conversion; the caller localizes it.

    `message_key` names a `backend.i18n.MESSAGES` template and `params` carries
    its `{placeholders}`, so neither `photos` nor `main` hardcodes user copy.
    """

    def __init__(self, message_key: str, **params: object) -> None:
        if message_key not in PHOTO_ERROR_KEYS:
            raise ValueError(f"unknown photo message key: {message_key!r}")
        super().__init__(message_key)
        self.message_key = message_key
        self.params = params


def decode_base64(value: str) -> bytes:
    """Decode a bare (or data-URL prefixed) base64 frame into raw bytes.

    A data URL is tolerated (`data:image/png;base64,...` takes the part after
    the last comma) because the browser pre-decode may hand one over; anything
    that is not base64 or exceeds the decoded size cap is refused here, before
    Pillow sees a byte.
    """
    payload = (value or "").strip()
    if payload.startswith("data:") and "," in payload:
        payload = payload.rsplit(",", 1)[1]
    try:
        raw = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise PhotoError("photos_invalid_image") from exc
    if len(raw) > MAX_UPLOAD_BYTES:
        raise PhotoError("photos_too_large", max_mb=MAX_UPLOAD_MB)
    return raw


def convert_to_webp(raw: bytes) -> bytes:
    """Normalize one uploaded image into the canonical lossy WebP frame.

    Order matters: the pixel cap is checked from the header before any pixel
    decode (a decompression bomb never allocates), EXIF orientation is applied
    before measuring width, alpha is flattened onto white before RGB, and the
    image is only ever downscaled — a narrow original keeps its dimensions.
    """
    try:
        img = Image.open(io.BytesIO(raw))
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
        raise PhotoError("photos_invalid_image") from exc

    if img.format not in ALLOWED_FORMATS:
        raise PhotoError("photos_invalid_image")

    # Animated GIF: the start/end frame is the first one.
    if getattr(img, "is_animated", False):
        try:
            img.seek(0)
        except EOFError as exc:
            raise PhotoError("photos_invalid_image") from exc

    width, height = img.size
    if width <= 0 or height <= 0:
        raise PhotoError("photos_invalid_image")
    if width * height > MAX_PIXELS:
        raise PhotoError("photos_too_many_pixels")

    try:
        oriented = ImageOps.exif_transpose(img)
        if oriented.mode in ("RGBA", "LA") or "transparency" in oriented.info:
            rgba = oriented.convert("RGBA")
            flattened = Image.new("RGB", rgba.size, (255, 255, 255))
            # `paste` with the alpha band as mask composites the transparent
            # area onto white instead of the black/grey noise plain
            # `convert("RGB")` would leave.
            flattened.paste(rgba, mask=rgba.getchannel("A"))
            rgb = flattened
        else:
            rgb = oriented.convert("RGB")

        if rgb.width > TARGET_WIDTH:
            new_h = max(2, round(rgb.height * TARGET_WIDTH / rgb.width))
            if new_h % 2 == 1:
                new_h += 1
            rgb = rgb.resize((TARGET_WIDTH, new_h), Image.Resampling.LANCZOS)

        out = io.BytesIO()
        rgb.save(out, format="WEBP", quality=WEBP_QUALITY)
    except PhotoError:
        raise
    except (OSError, ValueError) as exc:
        raise PhotoError("photos_invalid_image") from exc

    data = out.getvalue()
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise PhotoError("photos_invalid_image")
    return data
