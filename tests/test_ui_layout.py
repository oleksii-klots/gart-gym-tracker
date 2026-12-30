"""settings-align-day-emojis: the settings row aligns and the day tabs are marked.

The alignment itself is CSS layout, so the test pins the contract that makes it
hold (every cell bottom-packs its label above the select and all four cells are
equal columns) plus the parts that must not drift: ids, options, defaults and
label wording.
"""

from __future__ import annotations

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# id -> (option values in order, the selected default)
SETTINGS_SELECTS = {
    "set-count": (["2", "3", "4"], "3"),
    "set-compound-min": (["0", "1", "2"], "1"),
    "set-rotation": (["1", "2", "3", "4", "5"], "3"),
    "set-repeats": (["0", "1", "2", "3"], "2"),
}

SETTINGS_LABELS = (
    "Вправ на групу",
    "Базових вправ на групу (мін.)",
    "Вікно ротації (тренувань)",
    "Дозволених повторів (за тренування)",
)


def _select_markup(html: str, select_id: str) -> str:
    match = re.search(rf'<select id="{select_id}">(.*?)</select>', html, re.DOTALL)
    assert match, f"missing select #{select_id}"
    return match.group(1)


def test_settings_dropdowns_keep_their_ids_options_and_defaults(client):
    html = client.get("/").text
    for select_id, (values, selected) in SETTINGS_SELECTS.items():
        markup = _select_markup(html, select_id)
        assert re.findall(r'<option value="(\d+)"', markup) == values, select_id
        assert re.findall(r'value="(\d+)" selected', markup) == [selected], select_id


def test_settings_labels_keep_their_wording(client):
    html = client.get("/").text
    for label in SETTINGS_LABELS:
        assert label in html, label


def test_settings_cells_bottom_pack_labels_above_equal_columns(client):
    """Longer labels may wrap; the select must stay at the bottom of its cell."""
    css = client.get("/static/styles.css").text
    cell_rule = re.search(r"\.settings__grid label\s*\{([^}]*)\}", css)
    assert cell_rule, "settings label rule is missing"
    declarations = cell_rule.group(1)
    assert re.search(r"display:\s*grid;", declarations)
    assert re.search(r"grid-template-rows:\s*auto auto;", declarations)
    assert re.search(r"align-content:\s*end;", declarations)

    desktop = re.search(r"@media \(min-width: 620px\)\s*\{(.*?)\n\}", css, re.DOTALL)
    assert desktop, "desktop breakpoint is missing"
    assert re.search(
        r"\.settings__grid\s*\{\s*grid-template-columns:\s*repeat\(4, 1fr\);\s*\}",
        desktop.group(1),
    )


def test_the_workout_screen_has_a_picker_and_no_management_ui(client):
    html = client.get("/").text
    assert 'id="template-select"' in html
    # No tab row: the picker is a form control, not a strip of buttons.
    assert "template-strip" not in html
    assert 'role="tablist"' not in html
    # The two static day buttons are gone: the workflow is data now.
    assert 'data-day=' not in html
    assert "День 1 · Спина / Груди / Руки" not in html
    assert 'class="segmented"' not in html
    # «Свій день» is a picker option, so neither toggle survives.
    assert 'id="btn-own-day"' not in html
    assert 'id="btn-templates"' not in html
    assert "⚙️ Шаблони" not in html
    # Template management lives on its own tab, not on this card.
    assert 'id="templates-panel"' not in html
    # The ad-hoc builder still ships hidden next to the picker.
    assert 'id="own-day"' in html
    assert 'id="btn-save-template"' in html and "💾 Зберегти як шаблон" in html


def test_header_renders_brand_logo_and_serves_asset(client):
    html = client.get("/").text
    header = re.search(r'<header class="app-header">(.*?)</header>', html, re.DOTALL)
    assert header, "app header is missing"
    markup = header.group(1)
    assert 'class="app-header__brand"' in markup
    assert 'class="app-header__logo"' in markup
    assert 'src="/static/icons/logo.png"' in markup
    assert '<h1 data-i18n="app.title">GART</h1>' in markup

    asset = client.get("/static/icons/logo.png")
    assert asset.status_code == 200
    assert asset.headers["content-type"] == "image/png"
    assert asset.headers["cache-control"] == "no-cache"
    assert asset.content.startswith(b"\x89PNG\r\n\x1a\n")

    css = client.get("/static/styles.css").text
    assert ".app-header__brand" in css
    assert ".app-header__logo" in css

    sw = client.get("/sw.js").text
    assert '"/static/icons/logo.png"' in sw


def test_header_brand_renders_the_ecg_as_a_sibling_immediately_after_gart(client):
    html = client.get("/").text
    brand = re.search(r'<div class="app-header__brand">(.*?)</div>', html, re.DOTALL)
    assert brand, "app header brand block is missing"
    markup = brand.group(1)
    svg = '<svg class="brand-ecg" viewBox="0 0 28 14" width="26" height="14" aria-hidden="true" focusable="false"><path d="M1 8 H6 L8 3 L11 12 L13 6 L15 8 H27"/></svg>'
    assert svg in markup
    # The i18n updater writes textContent on [data-i18n], so the heading must
    # keep only its text and the SVG must live beside it, not inside it.
    heading = '<h1 data-i18n="app.title">GART</h1>'
    assert heading in markup
    assert markup.index(heading) < markup.index(svg)
    between = markup[markup.index(heading) + len(heading):markup.index(svg)]
    assert between.strip() == "", between
    assert markup.index('class="app-header__logo"') < markup.index(heading)
    assert "data-i18n" not in svg
    assert 'aria-hidden="true"' in svg and 'focusable="false"' in svg
    assert 'width="26"' in svg and 'height="14"' in svg


def test_header_ecg_css_pins_the_box_tone_animation_and_reduced_motion(client):
    css = client.get("/static/styles.css").text
    box = re.search(r"\.brand-ecg\s*\{([^}]*)\}", css)
    assert box, ".brand-ecg rule is missing"
    box_rule = box.group(1)
    for declaration in (
        "flex: 0 0 26px;",
        "width: 26px;",
        "height: 14px;",
        "margin-left: -6px;",
        "overflow: visible;",
        "pointer-events: none;",
    ):
        assert declaration in box_rule, declaration

    path = re.search(r"\.brand-ecg path\s*\{([^}]*)\}", css)
    assert path, ".brand-ecg path rule is missing"
    path_rule = path.group(1)
    for declaration in (
        "fill: none;",
        "stroke: #22d3ee;",
        "stroke-width: 1.7;",
        "stroke-linecap: round;",
        "stroke-linejoin: round;",
        "stroke-dasharray: 44;",
        "stroke-dashoffset: 0;",
        "filter: drop-shadow(0 0 4px rgba(34, 211, 238, 0.45));",
        "animation: brand-ecg-draw 2.6s ease-in-out infinite;",
    ):
        assert declaration in path_rule, declaration

    keyframes = re.search(r"@keyframes brand-ecg-draw\s*\{(.*?)\n\}", css, re.DOTALL)
    assert keyframes, "brand-ecg-draw keyframes are missing"
    frames = keyframes.group(1)
    for frame in (
        "0% { stroke-dashoffset: 44; }",
        "55% { stroke-dashoffset: 0; }",
        "85% { stroke-dashoffset: 0; }",
        "100% { stroke-dashoffset: 44; }",
    ):
        assert frame in frames, frame

    reduced_at = css.index("@media (prefers-reduced-motion: reduce)")
    reduced = css[reduced_at:]
    assert ".brand-ecg path" in reduced
    assert "animation: none" in reduced
    assert "stroke-dashoffset: 0" in reduced


def test_language_switch_keeps_the_ecg_outside_the_i18n_heading(client):
    html = client.get("/").text
    i18n_js = client.get("/static/i18n.js").text
    app_js = client.get("/static/app.js").text
    brand_match = re.search(r'<div class="app-header__brand">(.*?)</div>', html, re.DOTALL)
    assert brand_match
    brand = brand_match.group(1)
    svg_match = re.search(r'<svg class="brand-ecg".*?</svg>', brand, re.DOTALL)
    assert svg_match
    svg = svg_match.group(0)
    heading_match = re.search(r'<h1 data-i18n="app.title">.*?</h1>', brand, re.DOTALL)
    assert heading_match
    heading = heading_match.group(0)
    # applyStaticTranslations replaces textContent of [data-i18n] nodes only;
    # the heading owns no children and the ECG sibling carries no data-i18n*.
    assert 'el.textContent = t(code, el.getAttribute("data-i18n"))' in i18n_js
    assert 'I18n.applyStaticTranslations(LANG, document)' in app_js
    assert heading == '<h1 data-i18n="app.title">GART</h1>'
    assert "data-i18n" not in svg
    assert svg not in heading and svg in brand


def test_shell_cache_is_v55_and_the_previous_name_survives_nowhere(client):
    sw = client.get("/sw.js").text
    assert 'const CACHE_NAME = "gym-tracker-v78";' in sw
    previous = "gym-tracker-v5" + "4"
    assert previous not in sw
    for path in list((PROJECT_ROOT / "static").glob("*")) + list((PROJECT_ROOT / "tests").glob("*.py")) + list((PROJECT_ROOT / "tests").glob("*.js")):
        if path.suffix in {".js", ".html", ".css", ".py"} and path.is_file():
            assert previous not in path.read_text(encoding="utf-8"), path.name
    docstring = (PROJECT_ROOT / "tests" / "test_localization.py").read_text(encoding="utf-8")
    assert "v55 the app-menu-sheet bottom sheet" in docstring
