"""workout-continuity (issue #40): the opposite-day default, the last-session
hint, «Повторити» as a fresh draft, and pinned exercises surviving regeneration.

The rules live in ``static/draft.js`` (pure, no DOM); these tests run them under
node and pin the markup and wiring that make the three behaviours reachable —
including the ordering guarantees a click delegation and a boot sequence get
wrong silently.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import starter_selection

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CASE_SCRIPT = PROJECT_ROOT / "tests" / "workout_continuity.test.js"
DRAFT_JS = (PROJECT_ROOT / "static" / "draft.js").read_text(encoding="utf-8")
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
STYLES_CSS = (PROJECT_ROOT / "static" / "styles.css").read_text(encoding="utf-8")
INDEX_HTML = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
SW_JS = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")

CACHE_NAME_FILES = [
    "test_localization.py",
    "test_exercise_catalog.py",
    "test_exercise_media.py",
    "test_workout_ui_polish.py",
]

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def _run_case(case: str) -> dict:
    result = subprocess.run(
        ["node", str(CASE_SCRIPT), case],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "{}")


def _js_function(source: str, name: str) -> str:
    match = re.search(rf"(?:async )?function {name}\([^)]*\) \{{(.*?)\n\}}", source, re.DOTALL)
    assert match, f"missing function {name}()"
    return match.group(1)


def _css_block(selector: str) -> str:
    match = re.search(rf"(?<![\w-]){re.escape(selector)} \{{(.*?)\}}", STYLES_CSS, re.DOTALL)
    assert match, f"missing CSS rule {selector}"
    return match.group(1)


def _history_delegation() -> str:
    start = APP_JS.index('on("#history-output", "click"')
    end = APP_JS.index("});", start)
    return APP_JS[start:end]


# ------------------------------------------------- opposite day + the hint
@needs_node
def test_the_default_template_is_the_next_one_in_the_cycle():
    case = _run_case("nextTemplate")
    assert case["fromTwo"] == 2
    assert case["wraps"] == 0


@needs_node
def test_an_ad_hoc_session_rebuilds_its_selection_from_its_exercises():
    assert _run_case("adHocFromSession")["groups"] == ["chest", "quadriceps"]


@needs_node
def test_the_hint_names_the_last_session_in_ukrainian_relative_days():
    case = _run_case("relativeDay")
    assert case == {
        "today": "сьогодні",
        "yesterday": "вчора",
        "two": "2 дні тому",
        "five": "5 днів тому",
        "twentyOne": "21 день тому",
    }


def test_the_hint_ships_hidden_with_its_display_companion_rule():
    hint = re.search(r"<p id=\"last-session-hint\"[^>]*>", INDEX_HTML)
    assert hint, "missing #last-session-hint"
    assert "hidden" in hint.group(0)
    # Author `display` beats the UA [hidden] rule, so the companion rule is the
    # one that actually hides it.
    assert "display: block" in _css_block(".last-session-hint")
    assert _css_block(".last-session-hint[hidden]").strip() == "display: none;"


def test_the_next_template_is_applied_only_when_no_draft_is_active():
    body = _js_function(APP_JS, "loadLastSessionHint")
    assert "/api/sessions?limit=1" in body
    assert "catch (err)" in body
    assert "if (!state.workout)" in body
    assert "Draft.nextTemplateIndex(state.templates, lastTemplateId)" in body
    assert "applyAutoSelection(" in body


def test_a_missing_session_or_failed_request_keeps_the_first_template_and_hides_the_hint():
    body = _js_function(APP_JS, "loadLastSessionHint") + _js_function(APP_JS, "renderLastSessionHint")
    assert "hint.hidden = true" in body
    # An unknown / ad-hoc / missing `template_id` becomes null, which is exactly
    # what the pure helper maps to the first template — a failed request can
    # never invent a later tab.
    assert "const lastTemplateId = latest && latest.template_id != null ? latest.template_id : null;" in body
    # The auto-selection runs before the hint is written or hidden, so a failure
    # leaves the selection at the first template instead of a stale one.
    assert body.index("applyAutoSelection(") < body.index("hint.hidden = true")


def test_boot_loads_the_hint_without_blocking_startup():
    body = _js_function(APP_JS, "boot")
    assert "loadLastSessionHint();" in body
    assert "await loadLastSessionHint" not in APP_JS


def test_the_hint_is_refreshed_after_starting_and_deleting_a_session():
    assert "loadLastSessionHint()" in _js_function(APP_JS, "createSession")
    assert "loadLastSessionHint()" in _js_function(APP_JS, "deleteSession")


# ---------------------------------------------------- repeat as a draft
@needs_node
def test_repeating_a_session_maps_catalog_ids_and_keeps_the_saved_order():
    case = _run_case("fromSession")
    assert case == {"ids": [21, 22, 31], "total": 3}


def test_repeat_loads_a_draft_and_never_writes_a_session():
    body = _js_function(APP_JS, "repeatSession")
    assert "api(`/api/sessions/${sessionId}`)" in body
    assert "Draft.fromSession(session)" in body
    assert 'showView("workout")' in body
    for method in ("POST", "PATCH", "DELETE", "PUT"):
        assert f'method: "{method}"' not in body
    assert "state.pinned.clear()" in body
    assert "state.manualIds = new Set()" in body


def test_the_history_card_offers_repeat_and_handles_it_before_opening():
    assert 'data-repeat-session="${session.id}"' in APP_JS
    assert 'T("session.retry")' in APP_JS
    delegation = _history_delegation()
    assert "[data-repeat-session]" in delegation
    assert delegation.index("[data-repeat-session]") < delegation.index("[data-open-session]")
    assert delegation.index("[data-repeat-session]") < delegation.index("[data-delete-session]")


def test_the_session_screen_offers_repeat_as_a_draft():
    assert 'id="btn-repeat-session"' in INDEX_HTML
    assert "Повторити як чернетку" in INDEX_HTML
    assert "btn-repeat-session" in _js_function(APP_JS, "renderSession")
    wiring = APP_JS[APP_JS.index('on("#btn-repeat-session", "click"'):]
    assert "repeatSession(state.session.id)" in wiring[:400]


def test_the_session_payload_carries_every_field_a_repeated_draft_needs(client):
    workout = client.post(
        "/api/workouts/generate", json={**starter_selection(client, 1), "seed": 3}
    ).json()
    ids = [ex["id"] for group in workout["groups"] for ex in group["exercises"]][:3]
    created = client.post(
        "/api/sessions",
        json={"day": 1, "date": "2026-12-07", "exercises": [{"exercise_id": i} for i in ids]},
    )
    assert created.status_code == 201, created.text

    latest = client.get("/api/sessions", params={"limit": 1}).json()
    assert [session["id"] for session in latest] == [created.json()["id"]]

    session = client.get(f"/api/sessions/{created.json()['id']}").json()
    assert session["day"] == 1
    assert session["day_name"]
    assert [item["exercise_id"] for item in session["exercises"]] == ids
    for item in session["exercises"]:
        for key in (
            "exercise_id",
            "name",
            "name_en",
            "source_id",
            "muscle_group_id",
            "muscle_group_name",
            "type",
            "equipment",
            "rep_range",
            "rest_seconds",
            "shoulder_safe",
        ):
            assert key in item, key
        # Hand-seeded rows resolve to no steps at all (null), curated ones to a
        # list: both must be safe for the draft, which only counts a non-empty
        # array as "has steps".
        assert item["instructions"] is None or isinstance(item["instructions"], list)


# ------------------------------------------------------------- pins
@needs_node
def test_a_pinned_exercise_stays_first_and_only_the_rest_is_rerolled():
    assert _run_case("mergePinnedThreeSlots") == {"ids": [99, 1, 2], "total": 4}


@needs_node
def test_a_pinned_one_slot_group_keeps_exactly_that_exercise():
    assert _run_case("mergePinnedOneSlot") == {"ids": [10]}


@needs_node
def test_a_pinned_exercise_the_generator_also_picked_appears_once():
    assert _run_case("mergePinnedDuplicate") == {"ids": [2, 1, 3]}


@needs_node
def test_pinning_more_rows_than_the_proposal_grows_that_group():
    assert _run_case("mergePinnedGrowsGroup") == {"ids": [11, 12], "total": 5}


@needs_node
def test_a_pin_whose_group_was_skipped_is_dropped_not_resurrected():
    assert _run_case("mergePinnedMissingGroup") == {"dropped": 1, "ids": [1, 2, 3]}


@needs_node
def test_no_pins_returns_the_proposal_untouched():
    assert _run_case("mergePinnedNoPins") == {"sameObject": True, "ids": [1, 2, 3, 10]}


def test_every_draft_row_offers_a_pin_chip_with_state_and_ids():
    chip = _js_function(APP_JS, "draftPinChip")
    assert 'data-pin-id="${exercise.id}"' in chip
    assert 'data-pin-group="${esc(exercise.muscle_group_id)}"' in chip
    assert 'aria-pressed="${pinned ? "true" : "false"}"' in chip
    assert "chip--pinned" in chip
    # The pin stays a visible chip; pick only exists behind the ⋯ menu.
    row = _js_function(APP_JS, "exerciseRow")
    assert "leadingChips: draftPinChip" in row
    assert "data-pick-id" not in row


def test_pins_are_cleared_by_reset_start_and_repeat():
    for name in ("clearDraft", "createSession", "repeatSession"):
        assert "state.pinned.clear()" in _js_function(APP_JS, name), name
    # The start flow reaches that reset through the save it performs.
    assert "await createSession();" in _js_function(APP_JS, "startSession")


def test_removing_swapping_or_picking_over_a_pin_drops_it():
    assert "state.pinned.delete(exerciseId)" in _js_function(APP_JS, "removeExercise")
    assert "state.pinned.delete(exerciseId)" in _js_function(APP_JS, "swapExercise")
    assert "state.pinned.delete(pick.exerciseId)" in _js_function(APP_JS, "applyPick")


def test_generation_and_steering_merge_pins_before_rendering_and_explaining():
    for name in ("generateWorkout", "applySteering"):
        body = _js_function(APP_JS, name)
        assert "applyPinned(proposal)" in body, name
        merged_at = body.index("applyPinned(proposal)")
        assert merged_at < body.index("renderWorkout()"), name
        assert merged_at < body.index("explainWorkout()"), name

    merged = _js_function(APP_JS, "applyPinned")
    assert "Draft.mergePinned(Draft.clone(proposal)" in merged
    assert "state.manualIds.add(id)" in merged
    assert "merged.dropped" in merged


def test_the_pin_style_is_distinct_from_every_other_chip():
    block = _css_block(".chip--pinned")
    assert "border-color" in block
    assert "color: var(--good)" in block


# --------------------------------------------------------------- shell
def test_every_cache_assertion_names_the_new_shell():
    assert 'const CACHE_NAME = "gym-tracker-v78";' in SW_JS
    for name in CACHE_NAME_FILES:
        source = (PROJECT_ROOT / "tests" / name).read_text(encoding="utf-8")
        assert "gym-tracker-v78" in source, name
        assert "gym-tracker-v26" not in source, name
