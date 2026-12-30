"""session-card-and-order (issue #43): one card, in-group reordering, durable session.

Two halves, both named after the contract they pin:

* the ``PATCH /api/sessions/{id}/order`` endpoint — a permutation is accepted,
  six rejection cases store nothing, positions stay a contiguous run across
  groups and completion state is untouched;
* the source shape that makes the compact row possible — both screens render
  through ``exerciseCard``, the session card carries no pin and the draft card
  no completion toggle, and the destructive item lives only inside the ``⋯``
  menu.

The in-group order arithmetic lives in ``static/draft.js`` as a pure helper, so
``tests/session_order.test.js`` exercises it under node.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import exercises_in

PROJECT_ROOT = Path(__file__).resolve().parent.parent
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
DRAFT_JS = (PROJECT_ROOT / "static" / "draft.js").read_text(encoding="utf-8")
STYLES_CSS = (PROJECT_ROOT / "static" / "styles.css").read_text(encoding="utf-8")
SW_JS = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")
ORDER_CASE_SCRIPT = PROJECT_ROOT / "tests" / "session_order.test.js"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def _run_case(case: str) -> dict:
    result = subprocess.run(
        ["node", str(ORDER_CASE_SCRIPT), case],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "{}")


def _function(source: str, name: str) -> str:
    match = re.search(rf"(?:async )?function {name}\(([^)]*)\) \{{(.*?)\n\}}", source, re.DOTALL)
    assert match, f"missing function {name}()"
    return match.group(1) + "\n" + match.group(2)


def _css_block(selector: str) -> str:
    match = re.search(rf"(?<![\w-]){re.escape(selector)} \{{(.*?)\}}", STYLES_CSS, re.DOTALL)
    assert match, f"missing CSS rule {selector}"
    return match.group(1)


def _ids(client, group: str, n: int) -> list[int]:
    return [exercise["id"] for exercise in exercises_in(client, group)[:n]]


def _two_group_session(client) -> dict:
    """A saved session with three «Спина» rows and two «Груди» rows."""
    back = _ids(client, "back", 3)
    chest = _ids(client, "chest", 2)
    created = client.post(
        "/api/sessions",
        json={"date": "2026-12-10", "exercises": [{"exercise_id": i} for i in back + chest]},
    )
    assert created.status_code == 201, created.text
    return created.json()


def _row_ids(session: dict, group: str) -> list[int]:
    return [row["id"] for row in session["exercises"] if row["muscle_group_id"] == group]


# ------------------------------------------------------------------ endpoint
def test_reordering_one_group_stores_the_order_and_keeps_every_position_contiguous(client):
    session = _two_group_session(client)
    back = _row_ids(session, "back")
    chest = _row_ids(session, "chest")

    response = client.patch(
        f"/api/sessions/{session['id']}/order",
        json={"muscle_group_id": "back", "ordered_ids": list(reversed(back))},
    )
    assert response.status_code == 200, response.text
    body = response.json()

    assert _row_ids(body, "back") == list(reversed(back))
    # The other group keeps its own order, untouched.
    assert _row_ids(body, "chest") == chest
    # One contiguous 0..N-1 run across every group.
    assert [row["position"] for row in body["exercises"]] == list(range(len(body["exercises"])))
    # The same payload shape as every other session mutation.
    assert body["exercise_count"] == 5
    assert body["completed_count"] == 0
    assert body["complete"] is False

    reread = client.get(f"/api/sessions/{session['id']}").json()
    assert _row_ids(reread, "back") == list(reversed(back))


def test_reordering_changes_only_the_position_of_a_completed_row(client):
    session = _two_group_session(client)
    back = _row_ids(session, "back")
    first = back[0]
    completed = client.patch(
        f"/api/sessions/{session['id']}/exercises/{first}", json={"completed": True}
    ).json()
    stamp = next(row["completed_at"] for row in completed["exercises"] if row["id"] == first)
    assert stamp

    body = client.patch(
        f"/api/sessions/{session['id']}/order",
        json={"muscle_group_id": "back", "ordered_ids": [back[1], back[2], first]},
    ).json()

    moved = next(row for row in body["exercises"] if row["id"] == first)
    assert moved["completed"] is True
    assert moved["completed_at"] == stamp
    assert body["completed_count"] == 1


@pytest.mark.parametrize(
    "case",
    [
        "unknown_session",
        "group_not_in_session",
        "id_from_another_group",
        "id_from_another_session",
        "duplicate_id",
        "missing_row",
    ],
)
def test_a_rejected_order_stores_nothing(client, case):
    session = _two_group_session(client)
    other = _two_group_session(client)
    back = _row_ids(session, "back")
    chest = _row_ids(session, "chest")
    before = client.get(f"/api/sessions/{session['id']}").json()

    session_id = session["id"]
    payload = {"muscle_group_id": "back", "ordered_ids": list(reversed(back))}
    expected = 400
    if case == "unknown_session":
        session_id, expected = 9_999_999, 404
    elif case == "group_not_in_session":
        payload["muscle_group_id"] = "calves"
    elif case == "id_from_another_group":
        payload["ordered_ids"] = [chest[0], back[1], back[2]]
    elif case == "id_from_another_session":
        payload["ordered_ids"] = [_row_ids(other, "back")[0], back[1], back[2]]
    elif case == "duplicate_id":
        payload["ordered_ids"] = [back[0], back[0], back[1]]
    elif case == "missing_row":
        payload["ordered_ids"] = back[:2]

    response = client.patch(f"/api/sessions/{session_id}/order", json=payload)
    assert response.status_code == expected, response.text

    after = client.get(f"/api/sessions/{session['id']}").json()
    assert after == before


def test_the_order_route_survives_the_session_exercise_id_path(client):
    """`/order` is a sibling route, not a session-exercise id.

    A static segment in the `{session_exercise_id}` position would be parsed as
    an int and answer 422 before any handler saw it.
    """
    session = _two_group_session(client)
    sibling = client.patch(
        f"/api/sessions/{session['id']}/exercises/order",
        json={"completed": True},
    )
    assert sibling.status_code == 422

    live = client.patch(
        f"/api/sessions/{session['id']}/order",
        json={"muscle_group_id": "back", "ordered_ids": _row_ids(session, "back")},
    )
    assert live.status_code == 200, live.text


# ---------------------------------------------------------------- node cases
@needs_node
def test_the_pure_helper_moves_a_row_down_and_up_within_its_group():
    case = _run_case("reorderedIds")
    assert case["down"] == [2, 1, 3]
    assert case["up"] == [1, 2, 3]


@needs_node
def test_an_out_of_range_move_is_a_no_op_instead_of_a_truncation():
    case = _run_case("reorderedIdsEdges")
    assert case["same"] == [1, 2, 3]
    assert case["beyondEnd"] == [1, 2, 3]
    assert case["negative"] == [1, 2, 3]


@needs_node
def test_the_draft_helper_reorders_one_group_and_renumbers_it(client):
    case = _run_case("moveWithinGroup")
    assert case["back"] == [2, 3, 1]
    assert case["chest"] == [10]
    assert case["exerciseIds"] == [2, 3, 1]
    assert case["total"] == 4


@needs_node
def test_the_draft_helper_refuses_a_group_the_draft_does_not_have():
    case = _run_case("moveWithinGroupMissing")
    assert case == {"result": None}


# ------------------------------------------------------- one shared card (UI)
def test_both_rows_render_through_the_one_card_renderer():
    draft = _function(APP_JS, "exerciseRow")
    session = _function(APP_JS, "sessionExerciseRow")
    assert "exerciseCard(exercise, {" in draft
    assert "exerciseCard(item, {" in session
    card = _function(APP_JS, "exerciseCard")
    for part in (
        '<div class="exercise__lead">',
        '<div class="exercise__controls">',
        '<div class="sheet exercise__menu"',
        "${opts.steps || \"\"}",
        "${opts.coachPanel || \"\"}",
    ):
        assert part in card, part


def test_the_session_card_cannot_emit_a_pin_and_the_draft_card_no_completion_toggle():
    assert "data-pin-id" not in _function(APP_JS, "sessionExerciseRow")
    assert "completeAttrs" not in _function(APP_JS, "exerciseRow")
    # The card only places what the caller hands over.
    card = _function(APP_JS, "exerciseCard")
    assert "opts.leadingChips ? opts.leadingChips(item)" in card
    assert "opts.completeAttrs" in card
    assert "pin" not in card.replace("pinned", "")


def test_the_overflow_trigger_announces_its_menu_and_starts_closed():
    card = _function(APP_JS, "exerciseCard")
    assert 'data-menu-toggle="${menuId}"' in card
    assert 'aria-controls="${menuId}"' in card
    assert 'aria-expanded="false"' in card
    assert 'id="${menuId}" hidden' in card


def test_the_destructive_action_lives_only_inside_the_menu():
    assert "sheet__item--danger" in _function(APP_JS, "exerciseMenuItems")
    assert "danger: true" in _function(APP_JS, "sessionRowTools")
    assert "danger: true" in _function(APP_JS, "draftRowTools")
    # No bordered destructive chip is left in either workout/session row. The
    # catalog detail screen is the deliberate exception: its «Приховати» chip is
    # the change's whole point (exercise-hide-chip), not a row-menu item.
    for row in ("exerciseCard", "sessionExerciseRow", "exerciseRow",
                "sessionRowTools", "draftRowTools"):
        assert "chip--danger" not in _function(APP_JS, row), row
    assert ".sheet__item--danger" in STYLES_CSS


def test_the_menu_is_a_plain_list_of_buttons_closed_by_any_action():
    items = _function(APP_JS, "exerciseMenuItems")
    assert '<button class="sheet__item' in items
    assert "aria-disabled" in items
    click = _function(APP_JS, "handleExerciseMenuClick")
    assert "closeExerciseMenus();" in click
    assert "toggleExerciseMenu" in click
    # The sweep runs on the document: passing a selector string here would call
    # `querySelectorAll` on a string and throw out of every row click.
    close = _function(APP_JS, "closeExerciseMenus")
    assert "$$(\"[data-menu-toggle]\").forEach" in close
    assert "document.getElementById(trigger.getAttribute(\"aria-controls\"))" in close
    assert 'handleExerciseMenuClick(event, "' not in APP_JS


def test_edge_moves_render_disabled_instead_of_hidden():
    for name in ("draftRowTools", "sessionRowTools"):
        tools = _function(APP_JS, name)
        assert "disabled: index <= 0" in tools, name
        assert "disabled: last" in tools, name


def test_the_chip_row_fits_one_phone_line_by_construction():
    controls = _css_block(".exercise__controls")
    assert "gap: 5px" in controls
    chip = _css_block(".chip")
    assert "padding: 6px 9px" in chip
    icon = _css_block(".chip--icon")
    assert "width: 30px" in icon


def test_the_drag_handle_is_the_only_element_that_suppresses_scrolling():
    grip = _css_block(".grip")
    assert "touch-action: none" in grip
    assert "touch-action" not in _css_block(".exercise")
    assert "touch-action" not in _css_block(".exercise__controls")


def test_drag_states_and_the_menu_visibility_rule_ship_in_the_shell():
    assert ".exercise--dragging" in STYLES_CSS
    assert ".exercise--ghost" in STYLES_CSS
    assert ".exercise__menu[hidden] { display: none; }" in STYLES_CSS
    assert _css_block(".exercise__menu[hidden]")
    assert "touch-action: none" in _css_block(".grip")


def test_drag_runs_on_pointer_events_and_the_html5_bindings_are_gone():
    # A finger never fires `dragstart`, so the pointer events are the only
    # implementation left on the handle — no second, dead copy.
    assert "dragstart" not in APP_JS
    assert "dragover" not in APP_JS
    assert "dragleave" not in APP_JS
    assert "dataTransfer" not in APP_JS
    assert 'draggable=' not in APP_JS
    wiring = APP_JS[APP_JS.index('["#workout-output", "#session-output"].forEach'):]
    for event_name in ("pointerdown", "pointermove", "pointerup", "pointercancel"):
        assert f'"{event_name}"' in wiring, event_name


def test_drag_only_starts_from_the_handle_and_only_within_the_group():
    start = _function(APP_JS, "startRowDrag")
    assert '[data-drag-handle]' in start
    assert 'handle.closest(".exercise")' in start
    assert "setPointerCapture(event.pointerId)" in start
    # A right-click is not a reorder; touch contacts arrive with button 0.
    assert 'event.pointerType === "mouse" && event.button !== 0' in start
    drop = _function(APP_JS, "rowAtPoint")
    assert "row.dataset.exerciseGroup !== drag.groupId" in drop
    assert "return null" in drop


def test_a_six_pixel_move_activates_the_drag_so_a_tap_commits_nothing():
    assert "const DRAG_ACTIVATION_PX = 6;" in APP_JS
    over = _function(APP_JS, "overRowDrag")
    assert "< DRAG_ACTIVATION_PX" in over
    assert "drag.active = true" in over
    drop = _function(APP_JS, "dropRowDrag")
    assert "drag.active ? rowAtPoint" in drop


def test_pointer_cancel_drops_the_drag_without_a_move_or_a_request():
    cancel = _function(APP_JS, "cancelRowDrag")
    assert "endRowDrag();" in cancel
    for forbidden in ("moveDraftRow(", "moveSessionRowToIndex(", "api("):
        assert forbidden not in cancel, forbidden
    end = _function(APP_JS, "endRowDrag")
    assert "releasePointerCapture" in end
    assert "clearDropIndicators();" in end


def test_the_session_row_persists_its_order_through_the_new_route():
    persist = _function(APP_JS, "persistSessionOrder")
    assert "/api/sessions/${session.id}/order" in persist
    assert "ordered_ids: orderedIds" in persist
    assert "muscle_group_id: muscleGroupId" in persist
    move = _function(APP_JS, "moveDraftRow")
    assert "Draft.moveWithinGroup(" in move
    assert "api(" not in move


def test_the_shell_cache_names_this_change():
    assert 'const CACHE_NAME = "gym-tracker-v78";' in SW_JS
    assert "reorderedIds" in DRAFT_JS


def test_a_failed_request_carries_its_http_status_so_404_is_distinguishable():
    api = _function(APP_JS, "api")
    assert "error.status = response.status" in api
    assert "throw error;" in api
