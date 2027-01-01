"""Social preview banner contract (public-docs spec).

`site/assets/social-preview.png` is the 1280x640 Open Graph / GitHub card
generated from the logo by `scripts/make_social_preview.py`, and the landing
page points its Open Graph and Twitter image tags at it.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from scripts import make_social_preview

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ASSET = PROJECT_ROOT / "site" / "assets" / "social-preview.png"
LANDING = PROJECT_ROOT / "site" / "index.html"


def test_social_preview_asset_is_a_1280x640_png():
    assert ASSET.is_file()
    with Image.open(ASSET) as image:
        assert image.format == "PNG"
        assert image.size == (1280, 640)


def test_generator_constants_match_the_committed_card():
    assert make_social_preview.WIDTH == 1280
    assert make_social_preview.HEIGHT == 640
    assert make_social_preview.LOGO_PATH.is_file()
    assert make_social_preview.OUT_PATH == ASSET


def test_landing_page_declares_the_social_preview_image():
    html = LANDING.read_text(encoding="utf-8")
    assert (
        '<meta property="og:image" content="{{PUBLIC_SITE_URL}}/assets/social-preview.png">' in html
    )
    assert '<meta name="twitter:card" content="summary_large_image">' in html
    assert '<meta name="twitter:image" content="{{PUBLIC_SITE_URL}}/assets/social-preview.png">' in html
    assert '<meta property="og:image:width" content="1280">' in html
    assert '<meta property="og:image:height" content="640">' in html


def _has_fonts() -> bool:
    return all(
        any(Path(candidate).is_file() for candidate in make_social_preview.FONT_CANDIDATES[weight])
        for weight in ("bold", "regular")
    )


@pytest.mark.skipif(not _has_fonts(), reason="no system font available for the banner")
def test_generator_renders_the_card_into_the_given_path(tmp_path, monkeypatch):
    target = tmp_path / "card.png"
    monkeypatch.setattr(make_social_preview, "OUT_PATH", target)
    assert make_social_preview.main() == 0
    with Image.open(target) as image:
        assert image.size == (1280, 640)
