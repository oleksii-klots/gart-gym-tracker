"""Session card sections (`2026-12-22-session-card-sections`, F19).

Contract-named tests for the session row's organised sections: the always-
visible bordered set block with a count-only header button and one last-time
line, the target range as the leading neutral meta badge, and «Як виконувати»
inside the «Поради» panel as a local chip. Markup and behaviour come from the
real `static/app.js` renderers under node (`tests/session_card_sections.test.js`);
the static shell/dictionary guards are read here.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
I18N_JS = (PROJECT_ROOT / "static" / "i18n.js").read_text(encoding="utf-8")
STYLES_CSS = (PROJECT_ROOT / "static" / "styles.css").read_text(encoding="utf-8")
SW_JS = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")
DESIGN_DOC = (PROJECT_ROOT / "docs" / "design-language.md").read_text(encoding="utf-8")
CASE_SCRIPT = PROJECT_ROOT / "tests" / "session_card_sections.test.js"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

GLYPH_RE = re.compile("[\u2190-\u21ff\u2300-\u27bf\u2b00-\u2bff\ufe0f\U0001f000-\U0001faff]")


def _run_case(case: str, lang: str = "uk") -> dict:
    result = subprocess.run(
        ["node", str(CASE_SCRIPT), case, lang],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "{}")


def _js_function(source: str, name: str) -> str:
    match = re.search(rf"(?:async )?function {name}\(.*?\) \{{(.*?)\n\}}", source, re.DOTALL)
    assert match, f"missing function {name}()"
    return match.group(1)


def _glyph_count(label: str) -> int:
    return len(GLYPH_RE.findall(label))


# ------------------------------------------------------------ set block header
@needs_node
def test_closed_set_block_label_has_no_glyph_and_hides_its_panel():
    expected = {"en": "Log sets", "uk": "Записати підходи"}
    for lang, label in expected.items():
        case = _run_case("setsBlockClosedLabel", lang)
        assert case["label"] == label, lang
        assert _glyph_count(case["label"]) == 0, lang
        assert 'class="session-sets__toggle"' in case["attrs"], lang
        assert 'data-sets-toggle="5"' in case["attrs"], lang
        assert 'aria-expanded="false"' in case["attrs"], lang
        assert case["controlsPanel"] is True, lang
        assert case["panelHidden"] is True, lang
        assert case["hasDisclosureClass"] is False, lang
        assert case["borderedBlock"] is True, lang


@needs_node
def test_set_block_header_counts_sets_without_a_preview_in_the_accent_tone():
    expected = {"en": "Sets (1/3)", "uk": "Підходи (1/3)"}
    for lang, label in expected.items():
        case = _run_case("setsCountOnlyLabel", lang)
        assert case["label"] == label, lang
        assert "·" not in case["label"], lang
        assert case["headerHasPreview"] is False, lang
        assert "session-sets__toggle--has" in case["attrs"], lang
    body = _js_function(APP_JS, "sessionSetsBlock")
    assert "formatSetEntry" not in body
    assert "preview" not in body


@needs_node
def test_set_grid_header_has_no_number_symbol_while_rows_show_1_and_2():
    en = _run_case("setsHeaderNoNumberRowsNumbered", "en")
    uk = _run_case("setsHeaderNoNumberRowsNumbered", "uk")
    assert en["headCells"] == ["", "kg", "Reps", "", ""]
    assert uk["headCells"] == ["", "кг", "Повт.", "", ""]
    assert en["hasNumSymbol"] is False and uk["hasNumSymbol"] is False
    assert en["rowNums"] == ["1", "2"]
    assert uk["rowNums"] == ["1", "2"]
    assert en["rowCount"] == 2
    assert "sets.colSet" not in I18N_JS
    assert "№" not in _js_function(APP_JS, "sessionSetRowsHtml")


@needs_node
def test_last_time_line_renders_once_under_the_header_and_not_in_the_footer():
    en = _run_case("singleLastLine", "en")
    uk = _run_case("singleLastLine", "uk")
    assert en["count"] == 1
    assert uk["count"] == 1
    assert en["beforePanel"] is True and uk["beforePanel"] is True
    assert en["inFoot"] is False and uk["inFoot"] is False
    assert en["lineText"] == "Last: 55 kg × 10, 9"
    assert uk["lineText"] == "Минулого разу: 55 кг × 10, 9"
    assert ".session-sets__panel[hidden] { display: none; }" in STYLES_CSS
    assert ".session-sets[hidden]" not in STYLES_CSS
    assert ".session-sets__foot .session-sets__last" not in STYLES_CSS


# ------------------------------------------------------------------ meta line
@needs_node
def test_session_meta_line_uses_the_shared_badge_order_with_the_range_badge_third():
    for lang, expected in {
        "en": (
            ["Compound", "Barbell", "8-12 reps", "Intermediate"],
            "8-12 reps",
            ["Compound", "Barbell", "30-45 s", "Beginner"],
            "30-45 s",
            ["Compound", "Barbell", "8-12 reps", "Intermediate", "Rest 90 s"],
        ),
        "uk": (
            ["Базова", "Штанга", "8-12 повт.", "Середній"],
            "8-12 повт.",
            ["Базова", "Штанга", "30-45 с", "Початківець"],
            "30-45 с",
            ["Базова", "Штанга", "8-12 повт.", "Середній", "Відпочинок 90 с"],
        ),
    }.items():
        case = _run_case("sessionMetaBadgeFirst", lang)
        assert case["badges"] == expected[0], lang
        assert case["rangeBadge"] == expected[1], lang
        assert case["rangeBadgeClass"] == "meta-badge meta-badge--range", lang
        assert case["rangeAfterEquipment"] is True, lang
        assert case["rangeBeforeLevel"] is True, lang
        assert case["hasGroupBadge"] is False, lang
        assert case["badgeClasses"][0].startswith("meta-badge meta-badge--type"), lang
        assert case["badgeClasses"][1].startswith("meta-badge meta-badge--equipment"), lang
        assert case["badgeClasses"][2] == "meta-badge meta-badge--range", lang
        assert case["badgeClasses"][3].startswith("meta-badge meta-badge--level"), lang
        assert case["timedBadges"] == expected[2], lang
        assert case["timedRangeBadge"] == expected[3], lang
        assert case["timedRangeAfterEquipment"] is True, lang
        assert case["timedRangeBeforeLevel"] is True, lang
        assert case["missingLevelOmitsBadge"] is True, lang
        # The draft uses the shared order and appends the rest badge.
        assert case["draftHasRangeBadge"] is True, lang
        assert case["draftBadges"] == expected[4], lang
    assert '"range.repsBadge": "{range} reps"' in I18N_JS
    assert '"range.repsBadge": "{range} повт."' in I18N_JS
    assert 'metaBadge("range", rangeBadgeLabel(item))' in _js_function(APP_JS, "sessionRowMeta")
    badge_helper = _js_function(APP_JS, "rangeBadgeLabel")
    assert 'T("range.repsBadge"' in badge_helper
    assert 'T("range.seconds"' in badge_helper


# ----------------------------------------------------------------- «Поради»
@needs_node
def test_session_tips_chip_renders_with_steps_even_when_ai_is_disabled():
    for lang in ("en", "uk"):
        case = _run_case("sessionChipWithStepsNoAi", lang)
        assert case["hasCoachToggle"] is True, lang
        assert case["hasCoachPanel"] is True, lang
        assert case["hasStepsChip"] is True, lang
        assert case["noStepsHasChip"] is False, lang
        assert case["noStepsHasPanel"] is False, lang
        coach_label = "💡 Coach" if lang == "en" else "💡 Поради"
        assert coach_label in case["chipLabels"], lang
        assert case["chipLabels"][-1] == "⋯", lang
    matrix = _run_case("chipGatingMatrix", "uk")
    assert matrix["off_steps"]["chip"] is True
    assert matrix["off_steps"]["panel"] is True
    assert matrix["off_noSteps"]["chip"] is False
    assert matrix["off_noSteps"]["panel"] is False
    assert matrix["on_noSteps"]["chip"] is True
    assert matrix["on_noSteps"]["panel"] is True


@needs_node
def test_steps_chip_is_first_in_the_session_coach_chip_row_with_ai_enabled():
    for lang, labels in {
        "en": ["📋 How to perform", "🎯 Technique tips", "🛡️ Safety", "🔀 Alternatives"],
        "uk": ["📋 Як виконувати", "🎯 Підказки з техніки", "🛡️ Безпека", "🔀 Альтернативи"],
    }.items():
        case = _run_case("stepsChipLeadsWithAi", lang)
        assert case["labels"] == labels, lang
        assert case["stepsChipFirst"] is True, lang
        assert case["stepsChipIsChip"] is True, lang
        assert case["stepsChipAttrs"].count('data-session-steps-toggle="7"') == 1, lang
        assert 'aria-controls="steps-session-7"' in case["stepsChipAttrs"], lang
        assert 'aria-expanded="false"' in case["stepsChipAttrs"], lang
        assert _glyph_count(case["stepsChipLabel"]) == 1, case["stepsChipLabel"]
        assert case["stepsListHidden"] is True, lang
        assert case["stepsListClass"] is True, lang
        assert case["stepsListAfterAnswer"] is True, lang
        assert case["askPresent"] is True and case["askAfterChips"] is True, lang


@needs_node
def test_ai_disabled_session_panel_renders_only_the_steps_chip_and_steps():
    for lang, (chip_label, steps) in {
        "en": ("📋 How to perform", ["Step one", "Step two"]),
        "uk": ("📋 Як виконувати", ["Крок один", "Крок два"]),
    }.items():
        case = _run_case("aiDisabledPanelOnlySteps", lang)
        assert case["panelPresent"] is True, lang
        assert case["chipLabels"] == [chip_label], lang
        assert case["buttonCount"] == 1, lang
        assert case["hasModes"] is False, lang
        assert case["hasAsk"] is False, lang
        assert case["hasAnswer"] is False, lang
        assert case["hasInput"] is False, lang
        assert case["stepsListHidden"] is True, lang
        assert case["steps"] == steps, lang
    coach_panel = _js_function(APP_JS, "coachPanel")
    assert "withAi" in coach_panel
    assert "data-coach-ask" in coach_panel
    matrix = _run_case("chipGatingMatrix", "en")
    assert matrix["draftOff_noSteps"]["chip"] is False
    assert matrix["draftOff_noSteps"]["panel"] is False
    assert matrix["draftOff_steps"]["panelHasStepsChip"] is True
    assert matrix["draftOn_steps"]["panelHasStepsChip"] is True
    assert matrix["draftOn_noSteps"]["panelHasStepsChip"] is False
    assert matrix["draftOn_steps"]["panelHasModes"] == 3


@needs_node
def test_steps_chip_toggles_the_list_locally_without_any_api_call():
    for lang in ("en", "uk"):
        case = _run_case("stepsToggleNoRequest", lang)
        assert case["open"] == {"expanded": "true", "hidden": False, "chipOn": True}, lang
        assert case["closed"] == {"expanded": "false", "hidden": True, "chipOn": False}, lang
        assert case["calls"] == 0, lang
    body = _js_function(APP_JS, "toggleSessionSteps")
    assert "api(" not in body and "fetch(" not in body
    click = APP_JS[APP_JS.index('on("#session-output", "click"') :]
    click = click[: click.index("\n  });")]
    assert 'closest("[data-session-steps-toggle]")' in click
    assert "toggleSessionSteps(sessionStepsButton)" in click
    assert 'closest("[data-steps-toggle]")' in click  # history/other surfaces keep theirs


@needs_node
def test_steps_list_follows_the_active_language_with_fallback():
    en = _run_case("stepsLanguageFallback", "en")
    uk = _run_case("stepsLanguageFallback", "uk")
    # English UI: Ukrainian-only steps fall back to Ukrainian; English stays.
    assert en["ukOnly"] == ["Крок один"]
    assert en["enOnly"] == ["Step one"]
    # Ukrainian UI: English-only steps fall back to English; Ukrainian stays.
    assert uk["ukOnly"] == ["Крок один"]
    assert uk["enOnly"] == ["Step one"]


@needs_node
def test_session_row_has_no_steps_disclosure_line_and_keeps_the_note_action():
    for lang, (chip_labels, note) in {
        "en": (["⏱ 90 s", "💡 Coach", "⋯"], ["📝 Add note"]),
        "uk": (["⏱ 90 с", "💡 Поради", "⋯"], ["📝 Додати нотатку"]),
    }.items():
        case = _run_case("sessionRowHasNoStepsDisclosure", lang)
        assert case["hasExerciseSteps"] is False, lang
        assert case["hasDataStepsToggle"] is False, lang
        assert case["hasSessionStepsToggle"] is True, lang
        assert case["hasPanel"] is True, lang
        assert case["controlsChips"] == chip_labels, lang
        assert case["noteAction"] == note, lang
        assert case["setsBeforeNote"] is True, lang
        assert case["setsAfterControls"] is True, lang
    assert "function sessionSteps(" not in APP_JS
    row = _js_function(APP_JS, "sessionExerciseRow")
    assert "steps:" not in row
    assert "sessionSteps(" not in row
    # Draft, catalog detail and History detail: draft steps live from its own
    # chip inside «Поради»; the other two keep the borderless disclosure.
    assert "data-steps-toggle" in APP_JS
    assert "data-draft-steps" in _js_function(APP_JS, "draftStepsChip")
    assert 'closest("[data-draft-steps]")' in APP_JS
    assert "data-steps-toggle" in _js_function(APP_JS, "historyExerciseHtml")
    assert "data-catalog-steps-toggle" in _js_function(APP_JS, "instructionsSection")


# -------------------------------------------------------------- docs and cache
def test_design_language_doc_documents_the_shaped_session_card():
    assert "| Per-set logging block |" in DESIGN_DOC
    assert ".session-sets__toggle" in DESIGN_DOC
    assert ".session-sets__panel" in DESIGN_DOC
    assert ".session-sets__panel[hidden]" in DESIGN_DOC
    assert ".session-sets__toggle--has" in DESIGN_DOC
    assert ".session-sets__last" in DESIGN_DOC
    row = [line for line in DESIGN_DOC.splitlines() if line.startswith("| Per-set logging block |")][0]
    assert "no first-set preview" in row
    assert "renders once" in row
    assert "no `№`" in row
    assert "0.85rem" in DESIGN_DOC and "650" in DESIGN_DOC
    assert "📋 Як виконувати" in DESIGN_DOC
    assert "same neutral `.meta-badge` order" in DESIGN_DOC
    assert ".group__tools" in DESIGN_DOC


def test_shell_cache_name_is_bumped_to_v63():
    assert 'const CACHE_NAME = "gym-tracker-v78";' in SW_JS
    previous = "gym-tracker-v7" + "2"
    for path in [PROJECT_ROOT / "static" / "sw.js", *sorted((PROJECT_ROOT / "tests").glob("*.py")),
                 *sorted((PROJECT_ROOT / "tests").glob("*.js"))]:
        assert previous not in path.read_text(encoding="utf-8"), path.name
