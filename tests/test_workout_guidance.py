"""workout-guidance-controls (#23): draft-row steps and coach, plus the
«Як виконувати» collapse bug on «Заняття».

The contracts named here are the ones Oleksii taps: the session step list really
starts hidden (the stylesheet's own `display: flex` used to beat `[hidden]`), a
«Тренування» draft row shows «Як виконувати» and «Поради» without the generate
payload growing any instruction text, the steps arrive lazily from the detail
endpoint once and are then cached, and an AI-disabled deployment keeps exactly
today's draft row.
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
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
I18N_JS = (PROJECT_ROOT / "static" / "i18n.js").read_text(encoding="utf-8")
STYLES_CSS = (PROJECT_ROOT / "static" / "styles.css").read_text(encoding="utf-8")
CASE_SCRIPT = PROJECT_ROOT / "tests" / "workout_guidance.test.js"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def _run_case(case: str) -> dict:
    result = subprocess.run(
        ["node", str(CASE_SCRIPT), case],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "{}")


def _function(source: str, name: str) -> str:
    match = re.search(rf"(?:async )?function {name}\([^)]*\) \{{(.*?)\n\}}", source, re.DOTALL)
    assert match, f"missing function {name}()"
    return match.group(1)


def _walk_keys(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from _walk_keys(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk_keys(item)


# ------------------------------------------------------ the collapse bug (CSS)
def test_steps_control_has_the_hidden_companion_rule_that_makes_it_collapse():
    assert "display: flex;" in STYLES_CSS.split(".instructions__steps {", 1)[1].split("}", 1)[0]
    assert ".instructions__steps[hidden] { display: none; }" in STYLES_CSS


def test_catalog_detail_steps_section_starts_collapsed_and_toggles_with_the_original_toggle():
    section = _function(APP_JS, "instructionsSection")
    assert '<ol id="instructions-steps"' in section
    # Closed by default: the list carries `hidden` until the disclosure is tapped.
    assert '${open ? "" : " hidden"}' in section
    assert 'data-catalog-steps-toggle' in section
    assert 'aria-controls="instructions-steps"' in section
    assert 'aria-expanded="${open ? "true" : "false"}"' in section
    assert 'T("instructions.title")' in section
    assert "instructionsLangSwitch(exercise)" in section
    assert "data-instructions-toggle" not in section
    assert 'instructions.langOriginal' in APP_JS
    assert 'instructions.langUkrainian' in APP_JS
    assert '"instructions.langOriginal": "Original"' in I18N_JS
    assert '"instructions.langOriginal": "Оригінал"' in I18N_JS
    assert '"instructions.langUkrainian": "Українською"' in I18N_JS
    assert "btn.showUkrainian" not in I18N_JS


# ------------------------------------------------------- draft row rendering
def test_draft_row_renders_the_steps_and_coach_controls_beside_the_editor_buttons():
    row = _function(APP_JS, "exerciseRow")
    for call in ("coachChip: draftCoachToggle", "coachPanel: draftCoachPanel(exercise)"):
        assert call in row, call
    # The draft row no longer renders a separate steps disclosure line: the
    # steps chip lives inside the Tips panel.
    assert "steps: draftSteps" not in row
    assert "steps:" not in row
    # The panel ids keep their draft namespace, and the ⋯ menu carries the
    # pick/swap/remove handlers the draft has always owned.
    assert "key: `draft-${exercise.id}`" in row
    tools = _function(APP_JS, "draftRowTools")
    for control in ("data-pick-id", "data-swap-id", "data-remove-id", "data-draft-move"):
        assert control in tools, control


def test_draft_steps_are_rendered_only_while_the_exercise_may_have_steps():
    gate = _function(APP_JS, "draftHasSteps")
    assert 'exercise.has_steps === true && !exercise.stepsMissing' in gate
    chip = _function(APP_JS, "draftStepsChip")
    assert 'if (!draftHasSteps(exercise)) return "";' in chip
    assert 'T("btn.steps")' in chip
    assert 'data-draft-steps="${exercise.id}"' in chip
    assert 'aria-controls="steps-draft-${exercise.id}"' in chip
    assert 'aria-expanded="${open ? "true" : "false"}"' in chip
    lst = _function(APP_JS, "draftStepsList")
    assert "steps-draft-${exercise.id}" in lst
    assert "instructions__steps--compact" in lst
    assert "I18n.exerciseSteps(LANG, exercise)" in _function(APP_JS, "draftStepsItems")


def test_draft_has_steps_mirrors_the_availability_and_empty_answer_gate():
    assert _run_case("hasStepsGate") == {
        "missing": False,
        "unflagged": False,
        "flagged": True,
        "falseFlag": False,
        "missingSteps": False,
    }


# ------------------------------------------------- the lazy step fetch, in node
@needs_node
def test_draft_steps_start_collapsed_in_the_tips_panel():
    _run_case("stepsStartCollapsed")


@needs_node
def test_draft_steps_render_the_cached_ukrainian_steps():
    assert _run_case("cachedStepsRenderExpanded")["steps"] == 2


@needs_node
def test_draft_row_without_stored_steps_renders_no_steps_control():
    assert _run_case("noControlWithoutStoredSteps")["control"] is None


@needs_node
def test_draft_row_with_has_steps_false_renders_no_control_and_makes_no_detail_request():
    case = _run_case("noControlWhenPayloadSaysNoSteps")
    assert case["control"] is None
    assert case["requests"] == 0


@needs_node
def test_draft_steps_load_from_the_detail_endpoint_on_first_expansion():
    case = _run_case("firstExpansionFetchesDetail")
    assert case["requests"] == 1
    assert case["open"] is True


@needs_node
def test_second_tap_collapses_the_steps_control_without_refetching():
    case = _run_case("secondTapCollapses")
    assert case["requests"] == 0
    assert case["collapsed"] is True


@needs_node
def test_stale_detail_answer_cannot_paint_a_swapped_row():
    assert _run_case("staleDetailResultIsDropped")["dropped"] is True


@needs_node
def test_failed_detail_fetch_toasts_and_leaves_the_editor_controls_intact():
    assert _run_case("failedDetailFetchKeepsEditor")["toasted"] is True


def test_draft_step_fetch_is_guarded_by_the_exercise_id_and_cached():
    loader = _function(APP_JS, "loadDraftSteps")
    assert "await api(`/api/exercises/${exerciseId}`)" in loader
    assert "if (current !== exercise) return;" in loader
    assert "exercise.instructions = steps;" in loader
    assert "exercise.instructionsLoaded = true;" in loader
    assert 'T("toast.stepsLoadFailed", { error: err.message })' in loader
    # The resolving fetch repaints in place; only the empty-answer branch
    # re-renders the screen to drop the control.
    assert "repaintDraftSteps(exercise);" in loader
    assert loader.count("renderWorkout()") == 1
    assert "if (!steps.length)" in loader
    # Never refetch: a loaded exercise goes straight through the local toggle.
    assert "if (opening && !exercise.instructionsLoaded)" in _function(APP_JS, "toggleDraftSteps")


# ------------------------------------------------------ the draft coach control
@needs_node
def test_draft_coach_is_ai_gated_and_keyed_to_its_own_workout_scope():
    assert _run_case("coachIsAiGatedWithOwnScope")["scope"] == "workout-7"


def test_draft_coach_reuses_the_shared_endpoint_and_the_shared_wiring():
    panel = _function(APP_JS, "draftCoachPanel")
    assert 'if (!(withAi || draftHasSteps(exercise))) return "";' in panel
    assert 'coachPanel(exercise.id, "workout-" + exercise.id, {' in panel
    assert "stepsChip: draftStepsChip(exercise)" in panel
    assert "stepsList: draftStepsList(exercise)" in panel
    assert "withAi," in panel
    toggle = _function(APP_JS, "draftCoachToggle")
    assert 'if (!(state.ai.enabled || draftHasSteps(exercise))) return "";' in toggle
    handler = _function(APP_JS, "wireEvents")
    workout_handler = handler.split('on("#workout-output", "click"', 1)[1].split('on("#picker-search"', 1)[0]
    assert '"[data-draft-steps]"' in workout_handler
    assert "toggleDraftSteps(stepsButton);" in workout_handler
    assert '"[data-coach-toggle]"' in workout_handler
    assert "handleCoachClick(event)" in workout_handler
    # No second AI surface: the draft reuses the one coach route verbatim.
    assert APP_JS.count('api("/api/ai/exercise-coach"') == 1


# ------------------------------------------------------- payload stays light
def test_generate_payload_still_carries_no_instruction_text(client):
    generated = client.post(
        "/api/workouts/generate", json=starter_selection(client, 1)
    )
    assert generated.status_code == 200
    assert "instructions" not in set(_walk_keys(generated.json()))


def test_detail_endpoint_remains_the_only_carrier_of_the_stored_steps(client, exercises):
    with_steps = exercises[("back", "Тяга верхнього блока")]
    from backend import db

    conn = db.connect()
    try:
        conn.execute(
            "UPDATE exercises SET instructions = ? WHERE id = ?",
            (json.dumps(["Крок перший."], ensure_ascii=False), with_steps["id"]),
        )
        conn.commit()
    finally:
        conn.close()
    detail = client.get(f"/api/exercises/{with_steps['id']}")
    assert detail.status_code == 200
    assert detail.json()["instructions"] == ["Крок перший."]
    assert "instructions" not in set(_walk_keys(client.post("/api/workouts/generate", json=starter_selection(client, 1)).json()))


# ------------------------------------------------ has_steps availability flag
def test_every_generate_payload_exercise_carries_has_steps_as_a_boolean(client):
    workout = client.post(
        "/api/workouts/generate", json=starter_selection(client, 1)
    ).json()
    generated = [exercise for group in workout["groups"] for exercise in group["exercises"]]
    assert generated
    for exercise in generated:
        assert isinstance(exercise["has_steps"], bool), exercise["name"]


def test_has_steps_is_false_for_null_and_empty_steps_and_true_for_a_stored_array(client, exercises):
    back = [exercise for (group, _), exercise in exercises.items() if group == "back"]
    assert len(back) >= 3
    no_steps, empty_steps, with_steps = back[0], back[1], back[2]
    from backend import db

    conn = db.connect()
    try:
        conn.execute("UPDATE exercises SET instructions = NULL WHERE id = ?", (no_steps["id"],))
        conn.execute("UPDATE exercises SET instructions = ? WHERE id = ?", ("[]", empty_steps["id"]))
        conn.execute(
            "UPDATE exercises SET instructions = ? WHERE id = ?",
            (json.dumps(["Крок перший."], ensure_ascii=False), with_steps["id"]),
        )
        conn.commit()
    finally:
        conn.close()

    listed = {
        exercise["id"]: exercise
        for exercise in client.get("/api/exercises", params={"group": "back"}).json()
    }
    assert listed[no_steps["id"]]["has_steps"] is False
    assert listed[empty_steps["id"]]["has_steps"] is False
    assert listed[with_steps["id"]]["has_steps"] is True

    detail = client.get(f"/api/exercises/{with_steps['id']}").json()
    assert detail["has_steps"] is True
    assert detail["instructions"] == ["Крок перший."]
    detail_empty = client.get(f"/api/exercises/{empty_steps['id']}").json()
    assert detail_empty["has_steps"] is False
    assert detail_empty["instructions"] == []
    # The text still never travels with the draft payload.
    assert "instructions" not in set(_walk_keys(client.post("/api/workouts/generate", json=starter_selection(client, 1)).json()))


def test_detail_has_steps_agrees_with_the_steps_it_returns(client, exercises):
    for exercise in list(exercises.values())[:12]:
        detail = client.get(f"/api/exercises/{exercise['id']}").json()
        assert detail["has_steps"] is bool(detail["instructions"]), exercise["name"]


def test_swap_payload_carries_has_steps(client):
    workout = client.post(
        "/api/workouts/generate", json={**starter_selection(client, 1), "seed": 5}
    ).json()
    back_group = next(group for group in workout["groups"] if group["muscle_group_id"] == "back")
    target = back_group["exercise_ids"][0]
    response = client.post(
        "/api/workouts/swap",
        json={
            "muscle_group_id": "back",
            "replace_exercise_id": target,
            "keep_exercise_ids": back_group["exercise_ids"][1:],
            "seed": 9,
        },
    )
    assert response.status_code == 200, response.text
    assert isinstance(response.json()["exercise"]["has_steps"], bool)
