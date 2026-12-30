"""exercise-touchups: the note closes the row, the detail actions are chips.

Every assertion here renders real markup: ``tests/exercise_touchups.test.js``
loads ``static/app.js`` in a bare node context and calls the template functions
the screens use, so a failure names the block a user would see — not a source
grep. The request shape of the note save and the pinned-core guard are pinned by
``tests/test_exercise_management_ui.py`` and stay untouched by this change.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CASE_SCRIPT = PROJECT_ROOT / "tests" / "exercise_touchups.test.js"
STYLES_CSS = (PROJECT_ROOT / "static" / "styles.css").read_text(encoding="utf-8")
SW_JS = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

# The note block closes the body: nothing but the closing wrappers may follow it.
BODY_TAIL = re.compile(r"\s*</div>\s*</div>\s*\Z")


def _case(name: str) -> dict:
    result = subprocess.run(
        ["node", str(CASE_SCRIPT), name],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "{}")


def _labels(chips: list[dict]) -> list[str]:
    return [chip["label"] for chip in chips]


# ------------------------------------------------------------- row order
@needs_node
def test_the_session_row_ends_with_the_note_below_the_set_block():
    case = _case("sessionRowEndsWithTheNote")
    order = [case[key] for key in ("name", "meta", "controls", "sets", "note")]
    assert all(position >= 0 for position in order), order
    assert order == sorted(order), order
    assert case["steps"] == -1  # the session row has no «Як виконувати» disclosure line
    assert BODY_TAIL.match(case["afterNote"]), case["afterNote"]


@needs_node
def test_the_draft_row_orders_the_note_exactly_like_the_session_row():
    case = _case("draftRowEndsWithTheNote")
    order = [case[key] for key in ("meta", "controls", "steps", "note")]
    assert all(position >= 0 for position in order), order
    assert order == sorted(order), order
    assert BODY_TAIL.match(case["afterNote"]), case["afterNote"]

@needs_node
def test_an_empty_note_keeps_the_add_line_in_the_same_last_slot():
    case = _case("emptySessionRowEndsWithTheAddLine")
    assert case["steps"] == -1
    assert case["addLine"] >= 0
    # No empty value is rendered — the borderless control takes the slot instead.
    assert case["noteText"] == -1
    assert BODY_TAIL.match(case["afterNote"]), case["afterNote"]


# --------------------------------------------------------- detail actions
@needs_node
def test_the_detail_actions_row_shows_five_chips_under_the_name():
    case = _case("detailActionsRow")
    assert _labels(case["chips"]) == ["🖼️ Фото", "💡 Поради", "📝 Нотатка", "⚙️ Налаштувати", "🚫 Приховати"]
    # The four panel/photo chips keep the two-state ARIA contract; the last one
    # is an action, not a disclosure, so it carries no `aria-controls`.
    for chip in case["chips"][:-1]:
        assert chip["ariaExpanded"] in ("true", "false"), chip
        assert chip["ariaControls"], chip
    assert case["chips"][-1]["ariaControls"] is None
    order = [
        case["name"],
        case["row"],
        case["meta"],
        case["noteSlot"],
        case["instructions"],
        case["configSlot"],
        case["add"],
        case["coach"],
    ]
    assert all(position >= 0 for position in order), order
    assert order == sorted(order), order


@needs_node
def test_the_optional_chips_disappear_with_their_data():
    case = _case("detailActionsDropOptionalChips")
    assert _labels(case["chips"]) == ["📝 Нотатка", "⚙️ Налаштувати", "🚫 Приховати"]
    assert case["photoPanels"] == 0
    assert case["coachSection"] is False


@needs_node
def test_the_detail_screen_has_no_second_settings_trigger():
    case = _case("detailActionsRow")
    assert case["configToggle"] is False
    assert case["configToggleLabel"] is False


@needs_node
def test_opening_one_detail_panel_closes_the_other_two():
    case = _case("panelsAreMutuallyExclusive")
    assert case["sequence"] == [
        [True, False, False],
        [False, True, False],
        [False, False, True],
        [False, False, False],
    ]


@needs_node
def test_the_coach_answer_survives_a_collapse_and_a_reopen():
    case = _case("coachAnswerSurvivesTheToggle")
    assert case["closedHidden"] is True
    assert case["openedHidden"] is False
    assert case["reclosedHidden"] is True
    assert case["openedFlags"] == [False, False, True]
    # The same answer is on screen before, during and after the toggle.
    assert case["answerInClosed"] is True
    assert case["answerInOpened"] is True
    assert case["answerInReclosed"] is True
    coach_chip = [chip for chip in case["openedChips"] if chip["label"] == "💡 Поради"][0]
    assert coach_chip["ariaExpanded"] == "true"
    assert coach_chip["selected"] is True


@needs_node
def test_the_open_chip_is_marked_selected_and_expanded():
    rows = _case("openChipIsMarkedSelected")["rows"]
    for panel in ("note", "config", "coach"):
        open_chips = [chip for chip in rows[panel] if chip["selected"]]
        assert len(open_chips) == 1, rows[panel]
        assert open_chips[0]["ariaExpanded"] == "true", panel
        assert open_chips[0]["ariaPressed"] == "true", panel
        closed = [
            chip for chip in rows[panel] if not chip["selected"] and chip["ariaControls"]
        ]
        assert all(chip["ariaExpanded"] == "false" for chip in closed), panel


@needs_node
def test_the_detail_photo_chip_keeps_one_label_while_the_rows_still_toggle():
    case = _case("photoChipLabel")
    # The detail row stays four short chips wide; «Сховати фото» would wrap it.
    assert case["detailPhotoChip"]["label"] == "🖼️ Фото"
    assert case["detailPhotoChip"]["fixedLabel"] is True
    assert case["detailPhotoChip"]["ariaControls"] == "photos-detail"
    # The workout and session rows keep the label swap they already shipped.
    assert case["rowPhotoChip"]["label"] == "🖼️ Фото"
    assert case["rowPhotoChip"]["fixedLabel"] is False


# ------------------------------------------------------------- note content
@needs_node
def test_the_stored_note_is_visible_without_the_editor_and_the_prompt_only_when_empty():
    case = _case("noteIsVisibleContent")
    stored, empty, editing = case["stored"], case["empty"], case["editing"]

    # The stored text renders with `noteEdit` unset and no textarea in sight.
    assert "Сидіння 4, блок 6" in stored
    assert "<textarea" not in stored
    assert "note-block__prompt" not in stored

    # Only the empty note gets the muted prompt, and it carries no editor.
    assert "Додати налаштування тренажера, вагу або підказку" in empty
    assert "note-block__prompt" in empty and "muted" in empty
    assert "<textarea" not in empty

    # The chip owns the editor: `noteEdit` swaps the prompt for the textarea.
    assert 'id="detail-note-input"' in editing
    assert "data-note-save" in editing and "data-note-cancel" in editing
    assert "note-block__prompt" not in editing


# --------------------------------------------------------------------- css
def test_the_selected_chip_and_the_collapsed_coach_bring_their_rules():
    assert ".chip--on" in STYLES_CSS
    assert ".coach--detail[hidden] { display: none; }" in STYLES_CSS


def test_the_shell_cache_names_this_change():
    assert 'const CACHE_NAME = "gym-tracker-v78";' in SW_JS
