"""pre-save-workout-editor: editable drafts, scoped picker, soft warnings.

The generated workout is a proposal. The editor's draft semantics live in
``static/draft.js`` (pure, no DOM); these tests exercise that logic under node
and pair it with the API contracts it depends on: the per-group pool that backs
the picker, the rotation context behind the warnings, and the save path that
persists exactly the edited draft.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import exercises_in, starter_selection, uk_name

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DRAFT_CASE_SCRIPT = PROJECT_ROOT / "tests" / "draft_logic.test.js"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def _run_draft_case(case: str) -> dict:
    result = subprocess.run(
        ["node", str(DRAFT_CASE_SCRIPT), case],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "{}")


def _js_function(source: str, name: str) -> str:
    match = re.search(rf"function {name}\([^)]*\) \{{(.*?)\n\}}", source, re.DOTALL)
    assert match, f"missing function {name}()"
    return match.group(1)


def _ids(client, group: str, count: int = 3) -> list[int]:
    return [ex["id"] for ex in exercises_in(client, group)[:count]]


# --------------------------------------------------------------------- picker
def test_picker_endpoint_returns_only_the_same_groups_active_exercises(client):
    pool = exercises_in(client, "shoulders")
    assert len(pool) >= 6
    assert {ex["muscle_group_id"] for ex in pool} == {"shoulders"}
    assert all(ex["active"] is True for ex in pool)


def test_picker_pool_includes_shoulder_risky_exercises_with_their_flag(client):
    pool = {ex["name"]: ex for ex in exercises_in(client, "shoulders")}
    risky = [ex for ex in pool.values() if ex["shoulder_safe"] is False]
    assert {ex["name"] for ex in risky} == {
        uk_name("Upright row"),
        uk_name("Behind-the-neck press"),
    }
    # The flag travels with the row so the picker can mark it with ⚠.
    assert all(isinstance(ex["shoulder_safe"], bool) for ex in pool.values())
    assert all("name_en" in ex for ex in pool.values())


def test_auto_generation_still_excludes_shoulder_risky_exercises(client):
    for seed in range(20):
        workout = client.post(
            "/api/workouts/generate",
            json={**starter_selection(client, 2), "seed": seed, "per_group_count": 4},
        ).json()
        for group in workout["groups"]:
            assert all(ex["shoulder_safe"] for ex in group["exercises"]), group["muscle_group_id"]


def test_picker_markup_is_a_searchable_sheet_backed_by_one_group_filter(client):
    html = client.get("/").text
    assert 'id="picker"' in html
    assert 'id="picker-search"' in html
    assert 'id="picker-list"' in html
    # #63: the legend describes the four-zone model and the header names the
    # scope of the list instead of a shoulder-only sentence.
    assert "⚠ — ризик для зони." in html
    assert "ризик для плечей" not in html
    assert 'id="picker-scope"' in html
    # draft.js must load before app.js and must be precached by the worker.
    assert html.index("/static/draft.js") < html.index("/static/app.js")
    assert "/api/exercises?group=" in client.get("/static/app.js").text
    assert "/static/draft.js" in client.get("/sw.js").text


# ------------------------------------------------------------- editor context
def test_editor_context_reports_rotation_window_and_previous_session(client):
    ids = _ids(client, "back")
    created = client.post(
        "/api/sessions",
        json={"day": 1, "date": "2026-12-05", "exercises": [{"exercise_id": i} for i in ids]},
    ).json()

    context = client.get(
        "/api/workouts/editor-context", params=starter_selection(client, 1)
    ).json()
    assert context["rotation_window"] == 3
    assert context["allowed_repeats"] == 2
    back = context["groups"]["back"]
    assert back["previous_session"] == {"id": created["id"], "date": "2026-12-05"}
    assert set(back["previous_exercise_ids"]) == set(ids)
    assert set(back["window_exercise_ids"]) == set(ids)
    # The top-level maps repeat the per-group values for the draft.
    assert set(context["previous_exercise_ids"]["back"]) == set(ids)
    assert set(context["window_exercise_ids"]["back"]) == set(ids)


def test_editor_context_is_empty_without_session_history(client):
    context = client.get(
        "/api/workouts/editor-context", params=starter_selection(client, 2)
    ).json()
    assert context["window_exercise_ids"] == {}
    assert context["previous_exercise_ids"] == {}
    for group in context["groups"].values():
        assert group["previous_session"] is None
        assert group["previous_exercise_ids"] == []
        assert group["window_exercise_ids"] == []


def test_editor_context_accepts_an_ad_hoc_group_list_without_a_day(client):
    ids = _ids(client, "quads")
    client.post(
        "/api/sessions",
        json={"day": 2, "date": "2026-12-05", "exercises": [{"exercise_id": i} for i in ids]},
    )
    context = client.get(
        "/api/workouts/editor-context", params={"groups": "back,quads"}
    ).json()
    assert list(context["groups"]) == ["back", "quads"]
    assert set(context["groups"]["quads"]["window_exercise_ids"]) == set(ids)
    assert "back" not in context["window_exercise_ids"]
    # An unknown group or an empty list is a Ukrainian refusal, not an empty UI.
    assert client.get(
        "/api/workouts/editor-context", params={"groups": "bogus"}
    ).status_code == 400
    assert client.get(
        "/api/workouts/editor-context", params={"groups": ""}
    ).status_code == 400
    assert client.get(
        "/api/workouts/editor-context", params={"template_id": 999_999}
    ).status_code == 404
    assert "day" not in client.get(
        "/openapi.json"
    ).json()["paths"]["/api/workouts/editor-context"]["get"]["parameters"][0]["name"]


# ---------------------------------------------------------------- save my draft
def test_saved_session_matches_the_edited_draft_exactly(client):
    workout = client.post(
        "/api/workouts/generate", json={**starter_selection(client, 1), "seed": 5}
    ).json()
    target = next(group for group in workout["groups"] if len(group["exercises"]) >= 2)
    removed = target["exercises"][0]
    draft_ids = [
        exercise["id"]
        for group in workout["groups"]
        for exercise in group["exercises"]
        if exercise["id"] != removed["id"]
    ]

    response = client.post(
        "/api/sessions",
        json={"day": 1, "date": "2026-12-06", "exercises": [{"exercise_id": i} for i in draft_ids]},
    )
    assert response.status_code == 201, response.text
    saved = response.json()
    assert [item["exercise_id"] for item in saved["exercises"]] == draft_ids
    assert saved["exercise_count"] == len(draft_ids) == workout["total_exercises"] - 1
    assert removed["id"] not in [item["exercise_id"] for item in saved["exercises"]]


def test_generation_is_only_a_proposal_and_persists_no_session(client):
    client.post(
        "/api/workouts/generate", json={**starter_selection(client, 1), "seed": 2}
    )
    client.get("/api/workouts/editor-context", params=starter_selection(client, 1))
    assert client.get("/api/sessions").json() == []


def test_a_rotation_violating_pick_warns_but_saving_is_allowed(client):
    picked = _ids(client, "back", 1)[0]
    client.post(
        "/api/sessions",
        json={"day": 1, "date": "2026-12-05", "exercises": [{"exercise_id": picked}]},
    )
    context = client.get(
        "/api/workouts/editor-context", params=starter_selection(client, 1)
    ).json()
    assert picked in context["window_exercise_ids"]["back"]

    # The warning is advisory: the same choice still saves.
    response = client.post(
        "/api/sessions",
        json={"day": 1, "date": "2026-12-06", "exercises": [{"exercise_id": picked}]},
    )
    assert response.status_code == 201, response.text


def test_saved_session_view_offers_no_composition_edit_controls(client):
    js = client.get("/static/app.js").text
    row = _js_function(js, "sessionExerciseRow")
    for marker in ("data-remove-id", "data-swap-id", "data-pick-id"):
        assert marker not in row, marker


def test_draft_exercise_row_offers_remove_swap_and_pick(client):
    js = client.get("/static/app.js").text
    tools = _js_function(js, "draftRowTools")
    for marker in ("data-remove-id", "data-swap-id", "data-pick-id"):
        assert marker in tools, marker
    for label in ("menu.removeDraft", "menu.swapAuto", "menu.pick"):
        assert f'T("{label}")' in tools, label
    # The row renders that action set through the shared card's ⋯ menu.
    assert "tools: draftRowTools(exercise, index, total)" in _js_function(js, "exerciseRow")


# ------------------------------------------------------------ draft behaviour
@needs_node
def test_draft_remove_drops_one_exercise_and_keeps_the_rest():
    result = _run_draft_case("remove")
    assert result["ids"] == [1, 3, 10]


@needs_node
def test_draft_replace_takes_the_slot_of_the_replaced_exercise():
    result = _run_draft_case("replace")
    assert result["ids"] == [1, 99, 3, 10]


@needs_node
def test_draft_picker_search_matches_ukrainian_and_english_names():
    result = _run_draft_case("filter")
    assert result["uk"] == [1, 2, 4]
    assert result["en"] == [2]


@needs_node
def test_draft_keeps_a_flagged_pick_with_its_warning_flag():
    result = _run_draft_case("flagged")
    assert result["risky"] is True
    assert result["canSave"] is True
    assert 77 in result["ids"]


@needs_node
def test_draft_warns_on_a_rotation_violating_pick_without_dropping_it():
    result = _run_draft_case("rotationWarning")
    assert result["kept"] is True
    assert len(result["warnings"]) == 1
    assert "Спина" in result["warnings"][0]


@needs_node
def test_draft_does_not_warn_about_generator_selections():
    assert _run_draft_case("noWarningForGeneratorPicks")["warnings"] == []


@needs_node
def test_draft_warns_when_a_pick_exceeds_the_repeat_budget():
    warnings = _run_draft_case("repeatBudgetWarning")["warnings"]
    assert len(warnings) == 1
    assert "дозволено 1" in warnings[0]


@needs_node
def test_draft_reads_the_per_group_editor_context_the_api_serves():
    warnings = _run_draft_case("repeatBudgetWarningFromPerGroupContext")["warnings"]
    assert len(warnings) == 1
    assert "дозволено 0" in warnings[0]


@needs_node
def test_draft_disables_saving_when_every_exercise_is_removed():
    result = _run_draft_case("removeAll")
    assert result["ids"] == []
    assert result["canSave"] is False


# ------------------------------------------------------- add exercises (2.x)
def test_add_control_is_rendered_on_every_group_header(client):
    js = client.get("/static/app.js").text
    render = _js_function(js, "renderWorkout")
    # The control is inside the per-group template, so every group gets one.
    assert 'data-add-group="${esc(group.muscle_group_id)}"' in render
    assert 'T("btn.catalogAdd")' in render

    picker = _js_function(js, "openPicker")
    assert 'target = "workout"' in js
    assert 'mode === "add"' in _js_function(js, "renderPickerChrome")
    assert "groupId,\n    exerciseId,\n    mode," in picker
    apply = _js_function(js, "applyPick")
    assert 'pick.mode === "add"' in apply
    assert "Draft.add(state.workout, pick.groupId, picked)" in apply


@needs_node
def test_draft_add_appends_the_picked_exercise_at_the_end_of_the_group():
    assert _run_draft_case("add")["ids"] == [1, 2, 3, 20, 10]


@needs_node
def test_draft_add_refuses_a_duplicate_exercise_already_in_the_plan():
    assert _run_draft_case("addDuplicate")["ids"] == [1, 2, 3, 10]


@needs_node
def test_draft_add_has_no_cap_on_group_size():
    result = _run_draft_case("addNoCap")
    assert result["size"] == 8
    assert len(result["ids"]) == 9


@needs_node
def test_draft_add_warns_on_a_rotation_violating_addition_but_keeps_it():
    result = _run_draft_case("addRotationWarning")
    assert result["kept"] is True
    assert len(result["warnings"]) == 1
    assert "Спина" in result["warnings"][0]


@needs_node
def test_draft_core_row_is_a_normal_abs_row():
    result = _run_draft_case("coreRow")
    assert 50 not in result["ids"]
    assert result["emptyCoreGroup"] == 0


def test_added_exercise_is_saved_with_the_session_exactly_as_drafted(client):
    workout = client.post(
        "/api/workouts/generate", json={**starter_selection(client, 1), "seed": 3}
    ).json()
    back = next(g for g in workout["groups"] if g["muscle_group_id"] == "back")
    planned = {exercise["id"] for g in workout["groups"] for exercise in g["exercises"]}
    extra = next(
        exercise for exercise in exercises_in(client, "back") if exercise["id"] not in planned
    )

    draft_ids = [exercise["id"] for g in workout["groups"] for exercise in g["exercises"]]
    draft_ids.append(extra["id"])  # the editor appends at the end of the group
    response = client.post(
        "/api/sessions",
        json={"day": 1, "date": "2026-12-06", "exercises": [{"exercise_id": i} for i in draft_ids]},
    )
    assert response.status_code == 201, response.text
    saved = response.json()
    assert [item["exercise_id"] for item in saved["exercises"]] == draft_ids
    assert saved["exercise_count"] == workout["total_exercises"] + 1
    assert extra["id"] not in back["exercise_ids"]


def test_core_replacement_is_saved_instead_of_the_default(client):
    replacement = client.post(
        "/api/exercises",
        json={
            "name": "Планка",
            "muscle_group_id": "abs",
            "type": "isolation",
            "equipment": "bodyweight",
            "rep_range": "30-60 с",
            "rest_seconds": 60,
        },
    )
    assert replacement.status_code == 201, replacement.text
    replacement_id = replacement.json()["id"]

    workout = client.post(
        "/api/workouts/generate", json={**starter_selection(client, 2), "seed": 4}
    ).json()
    core = next(
        exercise for group in workout["groups"] if group["muscle_group_id"] == "abs"
        for exercise in group["exercises"]
    )
    assert core["id"] != replacement_id

    draft_ids = [
        replacement_id if exercise["id"] == core["id"] else exercise["id"]
        for group in workout["groups"]
        for exercise in group["exercises"]
    ]
    saved = client.post(
        "/api/sessions",
        json={"day": 2, "date": "2026-12-06", "exercises": [{"exercise_id": i} for i in draft_ids]},
    ).json()
    assert [item["exercise_id"] for item in saved["exercises"]] == draft_ids
    abs_rows = [item for item in saved["exercises"] if item["muscle_group_id"] == "abs"]
    assert [row["exercise_id"] for row in abs_rows] == [replacement_id]
    assert core["id"] not in [item["exercise_id"] for item in saved["exercises"]]


def test_abs_pool_backs_the_core_rows_picker(client):
    core = next(
        exercise
        for group in client.post(
            "/api/workouts/generate",
            json={**starter_selection(client, 1), "seed": 2},
        ).json()["groups"]
        if group["muscle_group_id"] == "abs"
        for exercise in group["exercises"]
    )
    pool = exercises_in(client, "abs")
    assert core["id"] in {exercise["id"] for exercise in pool}
    assert all(exercise["muscle_group_id"] == "abs" for exercise in pool)
