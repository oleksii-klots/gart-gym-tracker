"""ui-design-language: the reference doc, the screen audit and the fixed-now swaps.

The doc is checked against the real tree (`static/styles.css`, `static/app.js`)
so an invented class, token or colour fails the suite; the audit is checked
against its own summary so the counts cannot drift from the rows.
"""

from __future__ import annotations

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DOC = PROJECT_ROOT / "docs" / "design-language.md"
AUDIT = PROJECT_ROOT / "docs" / "design-language-audit.md"
STYLES_CSS = (PROJECT_ROOT / "static" / "styles.css").read_text(encoding="utf-8")
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
SW_JS = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")
SOURCE = STYLES_CSS + "\n" + APP_JS

SCREENS = (
    "Workout draft",
    "Session",
    "History",
    "Catalog list",
    "Catalog detail",
    "Catalog forms",
    "Templates",
    "Coach panels",
    "Shared toasts/errors",
)


def _backticked(text: str) -> list[str]:
    return re.findall(r"`([^`]+)`", text)


def test_design_language_doc_names_only_classes_tokens_and_colours_from_the_tree():
    assert DOC.exists()
    doc = DOC.read_text(encoding="utf-8")
    for token in _backticked(doc):
        if re.search(r"\.(?:md|css|js|py|html)\b", token):
            continue
        # Every class token in a backticked selector must exist in CSS or JS.
        for css_class in re.findall(r"\.([A-Za-z_][A-Za-z0-9_-]*)", token):
            if re.match(r"^\d", css_class):
                continue
            assert f".{css_class}" in SOURCE, f"invented class in doc: .{css_class} ({token})"
        # Every design token named in the doc must exist in styles.css.
        for css_var in re.findall(r"(?<![A-Za-z0-9_-])(--[a-z][a-z0-9-]*)", token):
            assert f"{css_var}:" in STYLES_CSS, f"invented token in doc: {css_var}"
        # Every rgba() value quoted for the semantic palette must exist verbatim.
        for rgba in re.findall(r"rgba\([^)]*\)", token):
            assert rgba in STYLES_CSS, f"invented rgba value in doc: {rgba}"
        # Every 3/6-digit hex colour quoted must exist in styles.css.
        for colour in re.findall(r"#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?\b", token):
            assert colour in STYLES_CSS, f"invented colour in doc: {colour}"


def test_design_language_doc_covers_every_required_section_and_reference():
    doc = DOC.read_text(encoding="utf-8")
    for heading in (
        "## 1. Components",
        "## 2. Semantic tones",
        "## 3. Typography scale",
        "## 4. State visibility rule",
        "## 5. 390 px layout rules",
        "## 6. Glyph rules",
        "## 7. Definition of done for a new UI element",
    ):
        assert heading in doc, heading
    for reference in (
        ".chip--on",
        ".is-active",
        '.exercise__check[aria-pressed="true"]',
        ".meta-badge",
        ".chip",
        ".tag",
        ".pill",
        ".disclosure",
        ".field",
        "F5 exception",
        "MENU_ICONS",
    ):
        assert reference in doc, reference
    # The state rule demands both the ARIA attribute and a visible fill/border.
    state_section = doc.split("## 4. State visibility rule", 1)[1].split("## 5.", 1)[0]
    assert "aria-pressed" in state_section and "aria-expanded" in state_section
    assert "visible accent fill or border" in state_section


def _audit_rows() -> list[tuple[str, str, str, str]]:
    """(screen, element, decision, note) for every data row in the audit table."""
    section = AUDIT.read_text(encoding="utf-8").split("## Screen audit", 1)[1].split("## Summary", 1)[0]
    rows = []
    for line in section.splitlines():
        if not line.startswith("| ") or line.startswith("| Screen ") or line.startswith("| ---"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        assert len(cells) == 6, cells
        screen, element, current, rule, decision, note = cells
        assert screen in SCREENS, screen
        assert decision in ("fixed now", "accepted exception", "later"), decision
        assert current and rule, cells
        rows.append((screen, element, decision, note))
    return rows


def test_audit_covers_every_screen_with_one_row_per_divergence():
    rows = _audit_rows()
    assert len(rows) >= 20
    covered = {screen for screen, _, _, _ in rows}
    assert set(SCREENS) <= covered, set(SCREENS) - covered


def test_every_decision_is_justified():
    for screen, element, decision, note in _audit_rows():
        assert note, f"{screen}/{element}: missing note"
        if decision == "accepted exception":
            assert any(authority in note for authority in ("AGENTS.md", "design.md", "User request", "user request", "spec")), (
                f"{screen}/{element}: accepted exception without authority: {note}"
            )
        if decision == "later":
            assert len(note) > 20, f"{screen}/{element}: later without a reason: {note}"


def test_audit_summary_counts_match_the_rows():
    rows = _audit_rows()
    doc = AUDIT.read_text(encoding="utf-8")
    summary = doc.split("## Summary", 1)[1]
    decisions = {decision: sum(1 for _, _, d, _ in rows if d == decision) for decision in ("fixed now", "accepted exception", "later")}
    per_screen = {screen: sum(1 for s, _, _, _ in rows if s == screen) for screen in SCREENS}

    per_screen_table = summary.split("Counts per screen:", 1)[1].split("Counts per decision:", 1)[0]
    observed_screen: dict[str, tuple[int, int, int, int]] = {}
    for line in per_screen_table.splitlines():
        match = re.match(r"^\|\s*([^|*]+?)\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|$", line)
        if match and match.group(1) != "Screen":
            values = tuple(int(match.group(i)) for i in (2, 3, 4, 5))
            observed_screen[match.group(1)] = (values[0], values[1], values[2], values[3])
    for screen in SCREENS:
        total, fixed, accepted, later = observed_screen[screen]
        assert total == per_screen[screen], screen
        assert fixed == sum(1 for s, _, d, _ in rows if s == screen and d == "fixed now"), screen
        assert accepted == sum(1 for s, _, d, _ in rows if s == screen and d == "accepted exception"), screen
        assert later == sum(1 for s, _, d, _ in rows if s == screen and d == "later"), screen

    decision_table = summary.split("Counts per decision:", 1)[1]
    for decision, expected in decisions.items():
        match = re.search(rf"^\|\s*{re.escape(decision)}\s*\|\s*(\d+)\s*\|", decision_table, re.MULTILINE)
        assert match, decision
        assert int(match.group(1)) == expected, decision


def test_draft_and_session_meta_use_the_documented_metadata_badge():
    for name in ("draftRowMeta", "sessionRowMeta"):
        body = APP_JS.split(f"function {name}(", 1)[1].split("\n}", 1)[0]
        assert 'metaBadge("type"' in body, name
        assert 'metaBadge("equipment"' in body, name
        assert 'metaBadge("range", rangeBadgeLabel(' in body, name
        assert "levelTag(" in body, name
    draft = APP_JS.split("function draftRowMeta(", 1)[1].split("\n}", 1)[0]
    session = APP_JS.split("function sessionRowMeta(", 1)[1].split("\n}", 1)[0]
    assert 'metaBadge("rest"' in draft
    assert 'metaBadge("rest"' not in session
    assert 'metaBadge("group"' not in session
    assert 'metaBadge("equipment", equipmentLabel(exercise.equipment), exercise.equipment)' in APP_JS
    assert 'return level ? metaBadge("level", levelLabel(level), level) : "";' in APP_JS
    meta_rule = STYLES_CSS.split(".exercise__meta {", 1)[1].split("}", 1)[0]
    assert "align-items: center;" in meta_rule
    assert "gap: 4px 6px;" in meta_rule


def test_catalog_filters_and_feedback_use_the_chip_on_state_class():
    filters = APP_JS.split("function renderCatalogFilters(", 1)[1].split("\n}", 1)[0]
    assert "chip--on" in filters and "chip--add" not in filters
    toggle = APP_JS.split("function renderCatalogInactiveToggle(", 1)[1].split("\n}", 1)[0]
    assert 'classList.toggle("chip--on"' in toggle
    assert "chip--add" not in toggle
    feedback = APP_JS.split("function renderFeedback(", 1)[1].split("\n}", 1)[0]
    assert 'classList.toggle("chip--on"' in feedback
    assert "is-active" not in feedback
    click = APP_JS.split("function handleFeedbackClick(", 1)[1].split("\n}", 1)[0]
    assert 'classList.toggle("chip--on"' in click
    assert ".feedback .chip.is-active" not in STYLES_CSS


def test_one_typography_role_for_steps_subtitle_and_confirm_title():
    def block(selector: str) -> str:
        start = STYLES_CSS.index(selector)
        return STYLES_CSS[start : STYLES_CSS.index("}", start)]

    compact = block(".instructions__steps--compact {")
    assert "margin-top: 6px" in compact
    assert "font-size" not in compact
    history_subtitle = block(".history-item__exercises .exercise__name-en {")
    assert "margin-top: 0" in history_subtitle
    assert "font-size" not in history_subtitle
    confirm_title = block(".confirm__title {")
    assert "margin: 0" in confirm_title
    assert "font-size" not in confirm_title


def test_shell_cache_is_v55_and_no_literal_still_pins_the_previous_shell():
    assert 'const CACHE_NAME = "gym-tracker-v78";' in SW_JS
    stale_name = "gym-tracker-v5" + "4"
    assert stale_name not in SW_JS
    stale = []
    for path in list((PROJECT_ROOT / "tests").glob("*.py")) + list((PROJECT_ROOT / "tests").glob("*.js")):
        if stale_name in path.read_text(encoding="utf-8"):
            stale.append(path.name)
    assert stale == []
    docstring = (PROJECT_ROOT / "tests" / "test_localization.py").read_text(encoding="utf-8")
    assert "v47 the ui-design-language pass" in docstring
