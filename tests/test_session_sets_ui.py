"""Per-set tracking UI contract (`2026-12-22-session-set-tracking`, issue #120).

The markup and behaviour assertions run the real `static/app.js` renderers and
handlers under node (`tests/session_sets_ui.test.js`); these tests pin the
shipped shell, the CSS companion rules, the bilingual copy, the cache bump and
the source invariants that keep set logging away from the timers and away from
the shipped `.exercise__controls` chip row.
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
CASE_SCRIPT = PROJECT_ROOT / "tests" / "session_sets_ui.test.js"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

GLYPH_RE = re.compile("[\u2190-\u21ff\u2300-\u27bf\u2b00-\u2bff\ufe0f\U0001f000-\U0001faff]")

NEW_KEYS = (
    "sets.triggerEmpty",
    "sets.triggerCount",
    "sets.last",
    "sets.weight",
    "sets.weightBodyweight",
    "sets.bwPlaceholder",
    "sets.reps",
    "sets.seconds",
    "sets.weightAria",
    "sets.secondAria",
    "sets.tickAria",
    "sets.removeAria",
    "sets.add",
    "sets.copyLast",
    "sets.weightedEntry",
    "sets.bwEntry",
    "sets.addedEntry",
    "sets.secondsEntry",
    "sets.repsEntry",
    "toast.setsNotSaved",
)


def _run_case(case: str, lang: str = "uk") -> dict:
    result = subprocess.run(
        ["node", str(CASE_SCRIPT), case, lang],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "{}")


def _css_rule(selector: str) -> str:
    needle = selector + " {"
    start = STYLES_CSS.index(needle)
    return STYLES_CSS[start + len(needle) : STYLES_CSS.index("}", start)]


def _js_function(source: str, name: str) -> str:
    match = re.search(rf"(?:async )?function {name}\([^)]*\) \{{(.*?)\n\}}", source, re.DOTALL)
    assert match, f"missing function {name}()"
    return match.group(1)


def _glyph_count(label: str) -> int:
    return len(GLYPH_RE.findall(label))


# ----------------------------------------------------------- disclosure block
@needs_node
def test_collapsed_header_reads_log_sets_in_both_languages_without_a_glyph():
    expected = {"en": "Log sets", "uk": "Записати підходи"}
    for lang, label in expected.items():
        case = _run_case("collapsedLabel", lang)
        assert case["label"] == label, lang
        assert _glyph_count(case["label"]) == 0, case["label"]
        assert case["cls"] == "session-sets__toggle", lang
        assert case["expanded"] == "false", lang
        assert case["controls"] is True, lang
        assert case["panelHidden"] is True, lang
        assert case["inBorderedBlock"] is True, lang
        assert case["lastLine"] is False, lang


@needs_node
def test_header_label_counts_sets_without_a_preview_in_the_accent_tone():
    expected = {
        "en": "Sets (1/3)",
        "uk": "Підходи (1/3)",
    }
    for lang, label in expected.items():
        case = _run_case("labelCountsWithoutPreview", lang)
        assert case["label"] == label, lang
        assert "·" not in case["label"], lang
        assert "57" not in case["label"] and "10" not in case["label"], lang
        assert _glyph_count(case["label"]) == 0, case["label"]
        assert case["cls"] == "session-sets__toggle session-sets__toggle--has", lang
    assert "color: var(--accent)" in _css_rule(".session-sets__toggle--has")
    body = _js_function(APP_JS, "sessionSetsBlock")
    assert "preview:" not in body
    assert "formatSetEntry(" not in body


@needs_node
def test_timed_and_bodyweight_counts_render_without_a_unit_suffix():
    en = _run_case("timedAndBodyweightCounts", "en")
    uk = _run_case("timedAndBodyweightCounts", "uk")
    assert en["timed"] == "Sets (1/1)"
    assert en["bodyweight"] == "Sets (1/1)"
    assert uk["timed"] == "Підходи (1/1)"
    assert uk["bodyweight"] == "Підходи (1/1)"


@needs_node
def test_header_button_opens_and_closes_with_aria_expanded_and_a_hidden_panel():
    for lang in ("en", "uk"):
        case = _run_case("disclosureToggles", lang)
        assert case["openedExpanded"] == "true", lang
        assert case["panelOpen"] is True, lang
        assert case["closedExpanded"] == "false", lang
        assert case["panelClosed"] is True, lang


@needs_node
def test_expansion_survives_a_rerender_and_another_session_starts_collapsed():
    for lang in ("en", "uk"):
        case = _run_case("expansionSurvivesRenderAndResetsOnOtherSession", lang)
        assert case["collapsedBefore"] == "false", lang
        assert case["openAfter"] == "true", lang
        assert case["panelOpenAfter"] is True, lang
        assert case["otherCollapsed"] == "false", lang
        assert case["openSetCleared"] == 0, lang


# ------------------------------------------------------------------ set rows
@needs_node
def test_weighted_repetition_row_renders_the_five_column_grid():
    en = _run_case("rowGrid", "en")
    assert en["weightedHead"] == ["", "kg", "Reps", "", ""]
    assert en["weightedFields"] == ["weight", "reps"]
    assert en["hasSetNumber"] is True
    assert en["removeButton"] is True
    assert "kg" in en["weightedAria"][0]
    assert "Reps" in en["weightedAria"][1]
    uk = _run_case("rowGrid", "uk")
    assert uk["weightedHead"] == ["", "кг", "Повт.", "", ""]
    assert "кг" in uk["weightedAria"][0]
    assert "Повт." in uk["weightedAria"][1]
    assert "№" not in sessionSetRowsHtml_source()
    assert "#" not in sessionSetRowsHtml_source()


def sessionSetRowsHtml_source() -> str:
    return _js_function(APP_JS, "sessionSetRowsHtml")


@needs_node
def test_timed_row_binds_duration_seconds_and_never_reps():
    en = _run_case("rowGrid", "en")
    uk = _run_case("rowGrid", "uk")
    assert en["timedHead"][2] == "Sec"
    assert uk["timedHead"][2] == "Сек"
    assert en["timedFields"] == ["weight", "duration"]
    assert uk["timedFields"] == ["weight", "duration"]
    assert "Sec" in en["timedAria"][1]
    assert "Сек" in uk["timedAria"][1]


@needs_node
def test_bodyweight_row_labels_added_weight_with_the_bw_placeholder():
    en = _run_case("rowGrid", "en")
    uk = _run_case("rowGrid", "uk")
    assert en["bodyweightHead"][1] == "+kg"
    assert uk["bodyweightHead"][1] == "+кг"
    assert en["bodyweightPlaceholder"] == "BW"
    assert uk["bodyweightPlaceholder"] == "СВ"
    assert "+kg" in en["bodyweightAria"][0]
    assert "+кг" in uk["bodyweightAria"][0]


@needs_node
def test_per_set_check_expresses_its_state_twice():
    for lang in ("en", "uk"):
        case = _run_case("tickPressedState", lang)
        assert case["pressed"] == ["true", "false"], lang
        assert case["glyph"] == "✓", lang
        assert 'aria-pressed="' in case["tickButtons"][0], lang
    pressed = _css_rule('.session-sets__tick[aria-pressed="true"]')
    assert "background: var(--good)" in pressed
    assert "border-color: var(--good)" in pressed


# ------------------------------------------------------------ footer actions
@needs_node
def test_add_set_prefills_from_the_previous_set_and_saves_in_one_put():
    for lang in ("en", "uk"):
        case = _run_case("addPrefillsFromPreviousSet", lang)
        assert len(case["calls"]) == 1, lang
        sets = case["calls"][0]
        assert sets[0] == {"weight_kg": 57.5, "reps": 9, "duration_seconds": None, "completed": True}
        assert sets[1] == {"weight_kg": 57.5, "reps": 9, "duration_seconds": None, "completed": False}
        assert case["rows"] == 2, lang
    assert _run_case("addPrefillsFromPreviousSet", "en")["trigger"] == "Sets (1/2)"
    assert _run_case("addPrefillsFromPreviousSet", "uk")["trigger"] == "Підходи (1/2)"


@needs_node
def test_add_set_with_no_sets_prefills_from_the_first_last_time_entry():
    case = _run_case("addPrefillsFromFirstLastSet", "uk")
    assert case["calls"] == [[{"weight_kg": 60, "reps": 8, "duration_seconds": None, "completed": False}]]


@needs_node
def test_add_set_with_no_history_appends_a_blank_unticked_set():
    case = _run_case("addBlankWithNoHistory", "uk")
    assert case["calls"] == [[{"weight_kg": None, "reps": None, "duration_seconds": None, "completed": False}]]


@needs_node
def test_copy_last_copies_the_whole_history_unchecked_and_disappears_once_sets_exist():
    expected = [
        {"weight_kg": 55, "reps": 10, "duration_seconds": None, "completed": False},
        {"weight_kg": 57.5, "reps": 10, "duration_seconds": None, "completed": False},
        {"weight_kg": 57.5, "reps": 9, "duration_seconds": None, "completed": False},
    ]
    for lang in ("en", "uk"):
        case = _run_case("copyLastCopiesWholeHistoryUnchecked", lang)
        assert case["chipBefore"] is True, lang
        assert case["chipAfter"] is False, lang
        assert case["calls"] == [expected], lang
    assert _run_case("copyLastCopiesWholeHistoryUnchecked", "en")["chipText"] == "📋 Copy last"
    assert _run_case("copyLastCopiesWholeHistoryUnchecked", "uk")["chipText"] == "📋 Як минулого разу"


@needs_node
def test_footer_chips_carry_one_leading_glyph_and_no_aria_label_gains_one():
    expected = {
        "en": ("➕ Add set", "📋 Copy last"),
        "uk": ("➕ Підхід", "📋 Як минулого разу"),
    }
    for lang, (add, copy) in expected.items():
        case = _run_case("footerChipsAndAriaLabels", lang)
        assert case["add"] == add, lang
        assert case["copy"] == copy, lang
        assert _glyph_count(case["add"]) == 1, case["add"]
        assert _glyph_count(case["copy"]) == 1, case["copy"]
        assert case["aria"], "no aria labels rendered"
        for label in case["aria"]:
            assert _glyph_count(label) == 0, label


@needs_node
def test_last_time_line_formats_and_groups_repetitions_of_one_weight():
    en = _run_case("lastTimeLineFormats", "en")
    assert en["weighted"] == "55 kg × 10, 10, 9"
    assert en["grouped"] == "55 kg × 10, 10 · 57.5 kg × 9"
    assert en["timed"] == "45 s, 45 s, 40 s"
    assert en["bodyweight"] == "BW × 8, 8, 7"
    assert en["line"] == "Last: 55 kg × 10, 10, 9"
    # Once, directly under the header button and outside the panel.
    assert en["lineCount"] == 1
    assert en["lastOutsidePanel"] is True
    assert en["noHistoryLine"] is False
    uk = _run_case("lastTimeLineFormats", "uk")
    assert uk["weighted"] == "55 кг × 10, 10, 9"
    assert uk["grouped"] == "55 кг × 10, 10 · 57,5 кг × 9"
    assert uk["timed"] == "45 с, 45 с, 40 с"
    assert uk["bodyweight"] == "СВ × 8, 8, 7"
    assert uk["line"] == "Минулого разу: 55 кг × 10, 10, 9"


# --------------------------------------------------------------- save / timers
@needs_node
def test_tick_sends_the_full_list_through_put_and_never_rebuilds_the_list_or_timers():
    for lang in ("en", "uk"):
        case = _run_case("tickSendsPutAndNeverRebuildsTheList", lang)
        assert len(case["calls"]) == 1, lang
        call = case["calls"][0]
        assert call["url"] == "/api/sessions/58/exercises/5/sets", call["url"]
        assert call["body"] == [
            {"weight_kg": 55, "reps": 10, "duration_seconds": None, "completed": True}
        ]
        # The whole #session-output is never rebuilt and the timers keep running.
        assert case["outputUnchanged"] is True, lang
        assert '"endsAtMs":12345' in case["restUntouched"]
        assert case["timerUntouched"] == '{"startedAtMs":1000,"accumulatedMs":0,"paused":false}'
        assert case["rowDone"] is True
        assert case["completedCount"] == 1
        assert case["pressed"] == ["true"]


def test_set_logging_helpers_never_call_the_timer_or_session_render_paths():
    names = (
        "saveSessionSets",
        "tickSessionSet",
        "removeSessionSet",
        "addSessionSet",
        "copyLastSessionSets",
        "editSessionSetField",
        "toggleSessionSets",
        "repaintSessionSets",
    )
    banned = (
        "renderSession(",
        "startRestTimer",
        "stopRestTimer",
        "finishRestTimer",
        "repeatRestTimer",
        "renderWorkoutTimer",
        "restoreWorkoutTimer",
        "state.rest",
        "state.workoutTimer",
    )
    for name in names:
        body = _js_function(APP_JS, name)
        for needle in banned:
            assert needle not in body, f"{name} touches {needle}"
    # The optimistic repaint helper is the only DOM writer these helpers call.
    assert "repaintSessionSets(" in _js_function(APP_JS, "saveSessionSets")


@needs_node
def test_numeric_edits_commit_on_change_and_skip_an_unchanged_value():
    for lang in ("en", "uk"):
        case = _run_case("editCommitsAndSkipsUnchangedValue", lang)
        assert case["first"] == [[{"weight_kg": 60, "reps": 10, "duration_seconds": None, "completed": False}]]
        # The repeated "60" sent nothing; the comma-decimal "62,5" parsed as 62.5.
        assert case["second"] == [
            [{"weight_kg": 60, "reps": 10, "duration_seconds": None, "completed": False}],
            [{"weight_kg": 62.5, "reps": 10, "duration_seconds": None, "completed": False}],
        ]
        assert case["weight"] == 62.5


@needs_node
def test_timed_edit_writes_duration_seconds_only():
    case = _run_case("timedEditWritesDurationOnly", "uk")
    assert case["calls"] == [
        [{"weight_kg": None, "reps": None, "duration_seconds": 50, "completed": False}]
    ]


@needs_node
def test_failed_save_toasts_in_the_active_language_and_reverts():
    en = _run_case("failedSaveToastsAndReverts", "en")
    assert en["toast"] == "Could not save the sets: reps must be 1..999"
    assert en["toastHidden"] is False
    assert en["pressed"] == ["false"]
    assert en["trigger"] == "Sets (0/1)"
    assert en["draftSize"] == 0
    assert en["completed"] is False
    uk = _run_case("failedSaveToastsAndReverts", "uk")
    assert uk["toast"] == "Не вдалося зберегти підходи: reps must be 1..999"
    assert uk["pressed"] == ["false"]
    assert uk["draftSize"] == 0
    assert uk["serverSets"] == [
        {"id": 1, "set_number": 1, "weight_kg": 55, "reps": 10, "duration_seconds": None, "completed": False}
    ]


# -------------------------------------------------------------- history line
@needs_node
def test_history_detail_lists_logged_sets_read_only_with_zero_write_controls():
    en = _run_case("historyDetailReadOnlySets", "en")
    assert en["line"] == "55 kg × 10 · 57.5 kg × 10 · 57.5 kg × 9"
    assert en["timedEntry"] == "45 s"
    assert en["bwEntry"] == "BW × 8"
    uk = _run_case("historyDetailReadOnlySets", "uk")
    assert uk["line"] == "55 кг × 10 · 57,5 кг × 10 · 57,5 кг × 9"
    assert uk["timedEntry"] == "45 с"
    assert uk["bwEntry"] == "СВ × 8"
    for case in (en, uk):
        assert case["inputs"] == 0
        assert case["checkboxes"] == 0
        assert case["setAttrs"] == 0
        assert case["ariaPressed"] == 0
        assert case["plainHasLine"] is False


def test_history_sets_line_is_muted_tabular_and_wrapping():
    rule = _css_rule(".history-detail__sets")
    assert "color: var(--muted)" in rule
    assert "font-variant-numeric: tabular-nums" in rule
    assert "overflow-wrap: anywhere" in rule


# ----------------------------------------------------- layout / shell wiring
@needs_node
def test_draft_rows_render_without_the_set_block():
    for lang in ("en", "uk"):
        case = _run_case("draftRowRendersWithoutSetBlock", lang)
        assert case["hasSetBlock"] is False, lang
        assert case["hasSetAttrs"] is False, lang
        assert case["controlsAfterMeta"] is True, lang


def test_exercise_controls_keeps_its_shipped_chips_and_set_block_sits_between_menu_and_steps():
    card = _js_function(APP_JS, "exerciseCard")
    assert card.index("exercise__menu") < card.index("opts.sets")
    assert card.index("opts.sets") < card.index("opts.steps")
    assert card.index("opts.steps") < card.index("opts.coachPanel")
    assert card.index("opts.coachPanel") < card.index("opts.notes")
    # The chip row still holds exactly the shipped chips: leading, photo, coach, menu.
    chips = card[card.index("const chips = [") : card.index("].filter(Boolean)")]
    assert "opts.leadingChips" in chips
    assert "photoBlock(" in chips
    assert "opts.coachChip" in chips
    assert "data-menu-toggle" in chips
    assert "sets" not in chips
    assert "sessionSetsBlock" not in chips
    # Only the session row passes the slot.
    assert APP_JS.count("sets: sessionSetsBlock(item)") == 1
    row = _js_function(APP_JS, "sessionExerciseRow")
    assert "sets: sessionSetsBlock(item)" in row


def test_session_sets_panel_ships_its_hidden_companion_and_grid_columns():
    assert ".session-sets__panel[hidden] { display: none; }" in STYLES_CSS
    assert ".session-sets[hidden]" not in STYLES_CSS
    assert ".session-sets__foot .session-sets__last" not in STYLES_CSS
    block = _css_rule(".session-sets-block")
    assert "margin-top: 8px" in block
    panel = _css_rule(".session-sets")
    assert "background: var(--surface)" in panel
    assert "border: 1px solid var(--border)" in panel
    assert "border-radius: 10px" in panel
    toggle = _css_rule(".session-sets__toggle")
    assert "display: flex" in toggle
    assert "width: 100%" in toggle
    assert "align-items: center" in toggle
    assert "justify-content: space-between" in toggle
    assert "min-height: 32px" in toggle
    assert "font-size: 0.85rem" in toggle
    assert "font-weight: 650" in toggle
    assert "border: 0" in toggle
    assert "background: transparent" in toggle
    assert "color: var(--text)" in toggle
    assert 'content: "▾"' in _css_rule(".session-sets__toggle::after")
    assert 'content: "▴"' in _css_rule('.session-sets__toggle[aria-expanded="true"]::after')
    grid = _css_rule(".session-sets__row")
    assert "display: grid" in grid
    assert "grid-template-columns: 28px minmax(0, 1fr) minmax(0, 1fr) 32px 26px" in grid
    last = _css_rule(".session-sets__last")
    assert "font-size: 0.72rem" in last
    assert "color: var(--muted)" in last
    assert "font-variant-numeric: tabular-nums" in last
    actions = _css_rule(".session-sets__actions")
    assert "flex-wrap: nowrap" in actions


def test_set_logging_block_is_wired_on_the_session_output_only():
    click = APP_JS[APP_JS.index('on("#session-output", "click"') :]
    click = click[: click.index("\n  });")]
    for attr in ("data-sets-toggle", "data-set-tick", "data-set-remove", "data-sets-add", "data-sets-copy"):
        assert f'closest("[{attr}]")' in click, attr
    assert 'on("#session-output", "change", sessionSetEdit)' in APP_JS
    assert 'addEventListener("blur", sessionSetEdit, true)' in APP_JS
    # The History detail keeps zero handlers for sets: its click listener only
    # toggles the steps disclosure.
    detail = APP_JS[APP_JS.index('on("#history-detail", "click"') :]
    detail = detail[: detail.index("\n  });")]
    assert "data-set" not in detail
    assert "data-sets" not in detail
    assert "data-steps-toggle" in detail


# ------------------------------------------------------------ copy and cache
def test_new_set_copy_is_bilingual_in_both_dictionaries():
    for key in NEW_KEYS:
        assert I18N_JS.count(f'"{key}":') == 2, key
    # The two action chips keep one leading glyph in both languages; the
    # disclosure and the column headers carry none.
    assert '"sets.add": "➕ Add set"' in I18N_JS
    assert '"sets.add": "➕ Підхід"' in I18N_JS
    assert '"sets.copyLast": "📋 Copy last"' in I18N_JS
    assert '"sets.copyLast": "📋 Як минулого разу"' in I18N_JS
    assert '"sets.triggerEmpty": "Log sets"' in I18N_JS
    assert '"sets.triggerEmpty": "Записати підходи"' in I18N_JS
    assert '"sets.weight": "kg"' in I18N_JS
    assert '"sets.weight": "кг"' in I18N_JS
    assert '"sets.weightBodyweight": "+kg"' in I18N_JS
    assert '"sets.weightBodyweight": "+кг"' in I18N_JS
    assert '"sets.bwPlaceholder": "BW"' in I18N_JS
    assert '"sets.bwPlaceholder": "СВ"' in I18N_JS
    assert '"sets.reps": "Reps"' in I18N_JS
    assert '"sets.reps": "Повт."' in I18N_JS
    assert '"sets.seconds": "Sec"' in I18N_JS
    assert '"sets.seconds": "Сек"' in I18N_JS
    assert '"sets.weightedEntry": "{weight} kg × {reps}"' in I18N_JS
    assert '"sets.weightedEntry": "{weight} кг × {reps}"' in I18N_JS
    assert '"sets.bwEntry": "BW × {reps}"' in I18N_JS
    assert '"sets.bwEntry": "СВ × {reps}"' in I18N_JS
    assert '"sets.secondsEntry": "{seconds} s"' in I18N_JS
    assert '"sets.secondsEntry": "{seconds} с"' in I18N_JS
    assert '"sets.last": "Last: {summary}"' in I18N_JS
    assert '"sets.last": "Минулого разу: {summary}"' in I18N_JS
    assert '"sets.triggerCount": "Sets ({done}/{total})"' in I18N_JS
    assert '"sets.triggerCount": "Підходи ({done}/{total})"' in I18N_JS
    assert "{preview}" not in I18N_JS
    assert '"sets.colSet"' not in I18N_JS
    assert '"range.repsBadge": "{range} reps"' in I18N_JS
    assert '"range.repsBadge": "{range} повт."' in I18N_JS
    assert '"toast.setsNotSaved": "Could not save the sets: {error}"' in I18N_JS
    assert '"toast.setsNotSaved": "Не вдалося зберегти підходи: {error}"' in I18N_JS


def test_design_language_doc_documents_the_session_sets_component():
    assert "| Per-set logging block |" in DESIGN_DOC
    for token in (
        ".session-sets-block",
        ".session-sets",
        ".session-sets__toggle",
        ".session-sets__toggle--has",
        ".session-sets__panel",
        ".session-sets__row",
        ".session-sets__tick",
        ".session-sets__actions",
        ".session-sets__last",
        ".history-detail__sets",
    ):
        assert token in DESIGN_DOC, token
    assert ".session-sets__panel[hidden]" in DESIGN_DOC
    assert ".session-sets[hidden]" not in DESIGN_DOC
    assert '.session-sets__tick[aria-pressed="true"]' in DESIGN_DOC
    assert "28px minmax(0, 1fr) minmax(0, 1fr) 32px 26px" in DESIGN_DOC


def test_shell_cache_names_v62_and_no_previous_literal_survives():
    assert 'const CACHE_NAME = "gym-tracker-v78";' in SW_JS
    previous = "gym-tracker-v7" + "2"
    assert previous not in SW_JS
    for path in list((PROJECT_ROOT / "static").glob("*")):
        if path.suffix in {".js", ".html", ".css"}:
            assert previous not in path.read_text(encoding="utf-8"), path.name
    for path in list((PROJECT_ROOT / "tests").glob("*.py")) + list((PROJECT_ROOT / "tests").glob("*.js")):
        assert previous not in path.read_text(encoding="utf-8"), path.name
    sites = [
        path.name
        for path in list((PROJECT_ROOT / "tests").glob("*.py")) + list((PROJECT_ROOT / "tests").glob("*.js"))
        if "gym-tracker-v78" in path.read_text(encoding="utf-8")
    ]
    assert len(sites) >= 26, sorted(sites)
