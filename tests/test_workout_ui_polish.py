"""Workout UI polish (#28, #29, #30): row numbers, a real reset, wrapping presets.

Each test names a contract the maintainer can see: session rows number 1..N per
group from the render index, «Скинути зміни» clears the draft through the same
helper as the day switch, and the coach presets wrap while the shared catalog
filter keeps its horizontal scroll.
"""

from __future__ import annotations

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
STYLES_CSS = (PROJECT_ROOT / "static" / "styles.css").read_text(encoding="utf-8")
SW_JS = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")


def _function(source: str, name: str) -> str:
    match = re.search(rf"(?:async )?function {name}\(([^)]*)\) \{{(.*?)\n\}}", source, re.DOTALL)
    assert match, f"missing function {name}()"
    return match.group(1) + "\n" + match.group(2)


def _css_block(selector: str) -> str:
    match = re.search(rf"(?<![\w-]){re.escape(selector)} \{{(.*?)\}}", STYLES_CSS, re.DOTALL)
    assert match, f"missing CSS rule {selector}"
    return match.group(1)


# ----------------------------------------------------- #28 session numbering
def test_render_session_passes_the_per_group_index_into_each_row():
    render = _function(APP_JS, "renderSession")
    assert "sessionExerciseRow(item, index, group.items.length)" in render


def test_the_card_renders_the_number_in_a_lead_column_under_the_checkbox():
    card = _function(APP_JS, "exerciseCard")
    assert '<div class="exercise__lead">' in card
    # The lead column holds the checkbox first and the badge directly beneath it.
    lead = card[card.index('<div class="exercise__lead">'):]
    lead = lead[: lead.index("</div>")]
    assert '<span class="tag tag--index exercise__num">${index + 1}</span>' in lead
    assert lead.index("${check}") < lead.index("exercise__num")
    # Only the session passes a completion toggle, so only it gets the checkbox.
    assert "opts.completeAttrs" in card
    row = _function(APP_JS, "sessionExerciseRow")
    assert 'completeAttrs: `data-toggle-exercise="${item.id}"`' in row
    assert "completeAttrs" not in _function(APP_JS, "exerciseRow")


def test_the_card_name_paragraph_carries_no_inline_number():
    card = _function(APP_JS, "exerciseCard")
    assert '<p class="exercise__name">${marker}${esc(title)}</p>' in card
    name_line = card[card.index('<p class="exercise__name">'):]
    name_line = name_line[: name_line.index("</p>")]
    assert "exercise__num" not in name_line


def test_session_number_badge_sits_in_the_checkbox_column_not_on_the_name_line():
    lead = _css_block(".exercise__lead")
    assert "flex: 0 0 26px" in lead
    assert "flex-direction: column" in lead
    assert "align-items: center" in lead
    # Both column members are 26 px wide, so the body start position is unchanged.
    assert "width: 26px" in _css_block(".exercise__check")
    assert "flex: 0 0 26px" in _css_block(".exercise__check")
    badge = _css_block(".exercise__num")
    assert "min-width: 26px" in badge
    assert "text-align: center" in badge
    assert "display: inline-block" not in badge
    assert "margin-right" not in badge
    # The row alignment stays as it was: the taller column does not move the body.
    assert "align-items: flex-start" in _css_block(".exercise")


# --------------------------------------------------------- #29 draft reset
def test_the_proposal_snapshot_is_gone_from_client_state():
    assert "state.proposal" not in APP_JS
    assert "proposal: null" not in APP_JS
    assert "state.proposal = " not in APP_JS


def test_clear_draft_returns_the_full_pre_generation_state():
    helper = _function(APP_JS, "clearDraft")
    assert "state.workout = null" in helper
    assert "state.editContext = null" in helper
    assert "state.manualIds = new Set()" in helper
    assert "resetSteering()" in helper
    assert '$("#steer-request")' in helper
    assert "input.value = \"\"" in helper
    assert "renderWorkout()" in helper


def test_reset_and_every_selection_switch_share_the_clear_helper():
    reset = _function(APP_JS, "resetDraft")
    assert "clearDraft()" in reset
    assert "toast(" in reset
    for name in ("selectTemplate", "chooseOwnDay", "applyAutoSelection"):
        body = _function(APP_JS, name)
        assert "clearDraft()" in body, name
        assert "state.workout = null" not in body, name
        assert "state.proposal" not in body, name


def test_reset_control_follows_the_draft_and_a_late_rationale_cannot_repaint_a_clear():
    assert "resetButton.disabled = !state.workout;" in APP_JS
    assert "resetButton.disabled = !state.proposal;" not in APP_JS
    assert "if (state.workout !== workout || state.steering.rationaleToken !== token) return;" in _function(APP_JS, "explainWorkout")


# ------------------------------------------------------- #30 coach presets
def test_coach_presets_wrap_without_a_horizontal_scroller():
    block = _css_block(".coach__chips")
    assert "flex-wrap: wrap" in block
    assert "overflow-x: visible" in block


def test_the_shared_catalog_filter_keeps_its_horizontal_scroll():
    assert "overflow-x: auto" in _css_block(".chips")
    assert "flex: 0 0 auto" in _css_block(".chips .chip")


# ------------------------------------------------------------ cache hygiene
def test_cache_name_is_bumped_for_the_polished_shell():
    assert 'const CACHE_NAME = "gym-tracker-v78";' in SW_JS
