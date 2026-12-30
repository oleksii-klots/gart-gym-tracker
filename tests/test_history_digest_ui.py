"""History period digest UI contract (issue #36).

The behavioural suite lives in `tests/history_digest.test.js`; this file pins
the static shell contract: the card placement and collapsed default, the
one-line 390 px control row, the `[hidden]` companions, documented class names /
tone palette, bilingual copy and the cache bump.
"""

from __future__ import annotations

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
INDEX_HTML = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
STYLES_CSS = (PROJECT_ROOT / "static" / "styles.css").read_text(encoding="utf-8")
I18N_JS = (PROJECT_ROOT / "static" / "i18n.js").read_text(encoding="utf-8")
SW_JS = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")
DRAFT_JS = (PROJECT_ROOT / "static" / "draft.js").read_text(encoding="utf-8")
DOC = (PROJECT_ROOT / "docs" / "design-language.md").read_text(encoding="utf-8")


def _digest_css() -> str:
    marker = "History period digest (#36)"
    assert marker in STYLES_CSS, "the digest style block is missing"
    return STYLES_CSS.split(marker, 1)[1]


def _i18n_block(lang_const: str, next_const: str) -> str:
    return I18N_JS.split(f"const {lang_const} = {{", 1)[1].split(f"const {next_const} = {{", 1)[0]


def test_history_digest_card_sits_between_history_header_and_output_and_starts_collapsed():
    header = INDEX_HTML.index('id="history-output"')
    card = INDEX_HTML.index('id="history-digest"')
    assert card < header, "the digest card sits before #history-output"
    between = INDEX_HTML[card:header]
    assert 'class="card history-digest"' in between
    assert '<p class="muted" data-i18n="history.hint"' in INDEX_HTML[:card]
    assert 'id="history-digest-body"' in between
    body_tag = re.search(r'<div id="history-digest-body"[^>]*>', between).group(0)
    assert "hidden" in body_tag, "the digest body starts collapsed"
    assert 'data-i18n="digest.title"' in between
    assert 'id="history-digest-window"' in between
    assert "pill pill--muted" in between


def test_digest_ships_hidden_companions_for_every_author_display_container():
    assert ".history-digest__body {" in STYLES_CSS
    assert ".history-digest__body[hidden] { display: none; }" in STYLES_CSS
    assert ".digest-details {" in STYLES_CSS
    assert ".digest-details[hidden] { display: none; }" in STYLES_CSS
    assert ".history-digest__range[hidden] { display: none; }" in STYLES_CSS


def test_digest_control_row_stays_one_line_at_390px():
    css = _digest_css()
    controls = css.split(".history-digest__controls {", 1)[1].split("}", 1)[0]
    assert "display: flex;" in controls
    assert "flex-wrap: nowrap;" in controls
    windows = css.split(".history-digest__windows {", 1)[1].split("}", 1)[0]
    assert "flex-wrap: nowrap;" in windows
    action = css.split(".history-digest__action {", 1)[1].split("}", 1)[0]
    assert "margin-left: auto;" in action
    assert ".history-digest__controls .chip { white-space: nowrap;" in css


def test_digest_class_names_used_in_the_renderer_all_exist_in_the_stylesheet():
    used: set[str] = set()
    for match in re.finditer(r'class="([^"]*digest[^"]*)"', APP_JS):
        for name in match.group(1).split():
            if name.startswith("digest-") or name.startswith("history-digest__") or name == "history-digest":
                if "${" in name:
                    continue
                used.add(name)
    assert used, "expected digest classes in app.js"
    missing = sorted(name for name in used if f".{name}" not in STYLES_CSS)
    assert missing == [], f"digest classes missing from styles.css: {missing}"


def test_digest_docs_name_every_new_class_and_the_violet_tone():
    css = _digest_css()
    names = set(re.findall(r"\.((?:digest-|history-digest__)[A-Za-z0-9_-]+)", css))
    names.add("history-digest")
    missing = sorted(name for name in names if f".{name}" not in DOC)
    assert missing == [], f"undocumented digest classes: {missing}"
    assert "#a78bfa" in css
    assert ".digest-surface--violet" in DOC
    assert "History period digest card" in DOC
    assert "Digest charts and details" in DOC


def test_digest_styles_use_only_the_documented_palette():
    css = _digest_css()
    hexes = set(re.findall(r"#[0-9a-fA-F]{3,6}\b", css))
    assert hexes == {"#a78bfa"}, f"unexpected digest colours: {sorted(hexes)}"
    # Every rgba() is one of the semantic tones already in the base sheet.
    for rgba in set(re.findall(r"rgba\([^)]*\)", css)):
        assert rgba in STYLES_CSS
    # Only existing design tokens (no new custom properties).
    tokens = set(re.findall(r"var\((--[a-z0-9-]+)\)", css))
    assert tokens <= {
        "--bg", "--surface", "--surface-2", "--border", "--text", "--muted",
        "--accent", "--accent-strong", "--good", "--warn", "--danger", "--radius",
    }


def test_digest_copy_is_bilingual_with_identical_key_sets():
    en = _i18n_block("EN", "UK")
    uk = set(re.findall(r'"(digest\.[a-zA-Z0-9.]+)"\s*:', _i18n_block("UK", "DICTS")))
    en_keys = set(re.findall(r'"(digest\.[a-zA-Z0-9.]+)"\s*:', en))
    assert len(en_keys) >= 55, len(en_keys)
    assert en_keys == uk, sorted(en_keys ^ uk)


def test_digest_action_and_ai_labels_carry_the_documented_single_glyph():
    en = _i18n_block("EN", "UK")
    uk = _i18n_block("UK", "DICTS")

    def value(block: str, key: str) -> str:
        return re.search(rf'"{re.escape(key)}"\s*:\s*"((?:[^"\\]|\\.)*)"', block).group(1)

    for key in ("digest.show", "digest.hide"):
        assert value(en, key).startswith("📊 ")
        assert value(uk, key).startswith("📊 ")
    assert value(en, "digest.show") == "📊 Stats"
    assert value(uk, "digest.show") == "📊 Статистика"
    assert value(en, "digest.hide") == "📊 Hide"
    assert value(uk, "digest.hide") == "📊 Згорнути"
    for key in ("digest.showAria", "digest.hideAria"):
        assert "📊" not in value(en, key)
        assert "📊" not in value(uk, key)
    assert value(en, "digest.ai.label") == "✨ AI overview"
    assert value(uk, "digest.ai.label") == "✨ AI-огляд"
    assert "✨" not in value(en, "digest.ai.aria")
    assert "✨" not in value(uk, "digest.ai.aria")
    for key in ("digest.days",):
        assert "📊" not in value(en, key)
        assert "📊" not in value(uk, key)


def test_digest_ui_is_built_without_an_external_chart_library():
    assert "<script" not in APP_JS
    assert "https://" not in APP_JS
    assert "http://" not in APP_JS
    assert APP_JS.count("<svg") >= 4
    assert "aria-hidden=\"true\"" in APP_JS
    assert "focusable=\"false\"" in APP_JS


def test_digest_invalidation_hooks_exist_in_all_four_places():
    assert 'on("#history-digest", "click", handleHistoryDigestClick);' in APP_JS
    assert 'on("#btn-refresh-history", "click", refreshHistory);' in APP_JS
    assert "invalidateHistoryDigest();" in APP_JS.split("async function deleteSession(", 1)[1].split("\n}", 1)[0]
    assert "invalidateHistoryDigest();" in APP_JS.split("async function confirmBackupImport(", 1)[1].split("\n}", 1)[0]
    apply_body = APP_JS.split("function applyLanguage(", 1)[1].split("async function loadSettings(", 1)[0]
    assert "state.historyDigest.data = null;" in apply_body
    assert "reloadDigest()" in apply_body


def test_digest_body_uses_hero_tiles_and_a_section_list():
    body = APP_JS.split("function digestBodyHtml()", 1)[1].split("function renderHistoryDigest", 1)[0]
    order = [
        "digestHeroHtml(data)",
        "digestVolumeHtml(data)",
        "digestWeightHtml(data)",
        "digestStripHtml(data)",
        "digestEffortHtml(data)",
        "digestBalanceHtml(data)",
        "digestBreakdownHtml(data)",
        "digestProgressHtml(data)",
        "digestSkippedHtml(data)",
        "digestDetailsHtml(data)",
        "digestAiHtml(data)",
    ]
    positions = [body.index(name) for name in order]
    assert positions == sorted(positions)
    assert "digestKpisHtml" not in body
    assert "digest-pair" not in APP_JS
    css = _digest_css()
    hero = css.split(".digest-hero {", 1)[1].split("}", 1)[0]
    assert "display: grid;" in hero
    assert "grid-template-columns: repeat(2, minmax(0, 1fr));" in hero
    assert "gap: 8px;" in hero
    section = css.split(".digest-section {", 1)[1].split("}", 1)[0]
    assert "border-top: 1px solid var(--border);" in section
    assert "margin-top: 12px;" in section
    title = css.split(".digest-section__title {", 1)[1].split("}", 1)[0]
    assert "text-transform: uppercase;" in title
    assert "font-size: 12px;" in title
    assert re.search(r"\.digest-card(?![a-z_-])", css) is None
    assert ".digest-kpis" not in css
    assert ".digest-pair" not in css
    empty = css.split(".digest-empty {", 1)[1].split("}", 1)[0]
    assert "border: 1px dashed var(--border);" in empty
    assert "padding: 14px;" in empty
    assert "text-align: center;" in empty
    assert "font-size: 13px;" in empty
    details = css.split(".digest-details[hidden] {", 1)[1].split("}", 1)[0]
    assert "display: none;" in details


def test_shell_cache_ships_v78_and_the_previous_literal_survives_nowhere():
    assert 'const CACHE_NAME = "gym-tracker-v78";' in SW_JS
    assert '"gym-tracker-v78"' in DRAFT_JS
    old = "gym-tracker-v7" + "7"
    assert old not in SW_JS
    assert old not in DRAFT_JS
    for path in list((PROJECT_ROOT / "static").glob("*")) + list((PROJECT_ROOT / "tests").glob("*.py")) + list((PROJECT_ROOT / "tests").glob("*.js")):
        if path.is_file() and path.suffix in {".py", ".js", ".css", ".html"}:
            assert old not in path.read_text(encoding="utf-8"), path.name
    assert 'previous = "gym-tracker-v7" + "7"' in (PROJECT_ROOT / "tests" / "test_localization.py").read_text(encoding="utf-8")
    assert "v78 the" in (PROJECT_ROOT / "tests" / "test_localization.py").read_text(encoding="utf-8")
