"""session-exercise-editing (#24): add / remove / replace on a saved session.

Every test here names a contract the maintainer can observe: the row lands at
the end of its group, a rejected mutation writes nothing at all, untouched rows
keep their completion state byte-for-byte, positions stay contiguous, and the
counters in the returned payload are recomputed from the new row set.
"""

from __future__ import annotations

import re
from pathlib import Path

from conftest import exercises_in

from backend import db as db_module

PROJECT_ROOT = Path(__file__).resolve().parent.parent
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")


def _function(source: str, name: str) -> str:
    match = re.search(rf"(?:async )?function {name}\([^)]*\) \{{(.*?)\n\}}", source, re.DOTALL)
    assert match, f"missing function {name}()"
    return match.group(1)


def _ids(client, group: str, n: int | None = None) -> list[int]:
    ids = [ex["id"] for ex in exercises_in(client, group)]
    return ids[:n] if n is not None else ids


def _session(client, ids: list[int]) -> dict:
    response = client.post(
        "/api/sessions",
        json={"date": "2026-12-08", "exercises": [{"exercise_id": i} for i in ids]},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _rows(client, session_id: int) -> list[dict]:
    return client.get(f"/api/sessions/{session_id}").json()["exercises"]


def _complete(client, session_id: int, se_id: int, value: bool = True) -> dict:
    response = client.patch(
        f"/api/sessions/{session_id}/exercises/{se_id}", json={"completed": value}
    )
    assert response.status_code == 200, response.text
    return response.json()


def _set_active(exercise_id: int, active: int) -> None:
    conn = db_module.connect()
    try:
        conn.execute("UPDATE exercises SET active = ? WHERE id = ?", (active, exercise_id))
        conn.commit()
    finally:
        conn.close()


# ------------------------------------------------------------------- append
def test_append_places_the_exercise_at_the_end_of_its_group(client):
    back = _ids(client, "back", 3)
    chest = _ids(client, "chest", 1)
    session = _session(client, [back[0], back[1], chest[0]])

    response = client.post(
        f"/api/sessions/{session['id']}/exercises",
        json={"exercise_id": back[2], "muscle_group_id": "back"},
    )
    assert response.status_code == 201, response.text
    body = response.json()

    assert [row["exercise_id"] for row in body["exercises"]] == [
        back[0],
        back[1],
        back[2],
        chest[0],
    ]
    assert [row["position"] for row in body["exercises"]] == [0, 1, 2, 3]
    added = body["exercises"][2]
    assert added["completed"] is False
    assert added["completed_at"] is None
    assert body["exercise_count"] == 4
    assert body["completed_count"] == 0
    assert body["complete"] is False


def test_append_to_a_group_the_session_lacks_lands_at_the_end(client):
    back = _ids(client, "back", 1)
    chest = _ids(client, "chest", 1)
    session = _session(client, [back[0]])

    body = client.post(
        f"/api/sessions/{session['id']}/exercises",
        json={"exercise_id": chest[0], "muscle_group_id": "chest"},
    ).json()

    assert [row["exercise_id"] for row in body["exercises"]] == [back[0], chest[0]]
    assert body["exercises"][1]["position"] == 1


def test_append_rejects_a_duplicate_and_writes_nothing(client):
    back = _ids(client, "back", 2)
    session = _session(client, back)
    before = client.get(f"/api/sessions/{session['id']}").json()

    response = client.post(
        f"/api/sessions/{session['id']}/exercises",
        json={"exercise_id": back[0], "muscle_group_id": "back"},
    )
    assert response.status_code == 400
    assert client.get(f"/api/sessions/{session['id']}").json() == before


def test_append_rejects_unknown_and_inactive_exercises(client):
    back = _ids(client, "back", 3)
    session = _session(client, back[:2])
    before = client.get(f"/api/sessions/{session['id']}").json()

    unknown = client.post(
        f"/api/sessions/{session['id']}/exercises",
        json={"exercise_id": 999999, "muscle_group_id": "back"},
    )
    assert unknown.status_code == 400

    _set_active(back[2], 0)
    try:
        inactive = client.post(
            f"/api/sessions/{session['id']}/exercises",
            json={"exercise_id": back[2], "muscle_group_id": "back"},
        )
        assert inactive.status_code == 400
    finally:
        _set_active(back[2], 1)

    assert client.get(f"/api/sessions/{session['id']}").json() == before


def test_append_rejects_an_exercise_from_a_different_group(client):
    back = _ids(client, "back", 2)
    chest = _ids(client, "chest", 1)
    session = _session(client, back)
    before = client.get(f"/api/sessions/{session['id']}").json()

    response = client.post(
        f"/api/sessions/{session['id']}/exercises",
        json={"exercise_id": chest[0], "muscle_group_id": "back"},
    )
    assert response.status_code == 400
    assert client.get(f"/api/sessions/{session['id']}").json() == before


def test_append_to_an_unknown_session_is_404(client):
    response = client.post(
        "/api/sessions/999999/exercises",
        json={"exercise_id": _ids(client, "back", 1)[0], "muscle_group_id": "back"},
    )
    assert response.status_code == 404


def test_append_accepts_an_exercise_of_any_group_and_appends_a_new_block(client):
    """There is no training day: a missing group becomes a block after the last row."""
    back = _ids(client, "back", 2)
    calves = _ids(client, "calves", 1)
    session = _session(client, back)
    before = client.get(f"/api/sessions/{session['id']}").json()

    response = client.post(
        f"/api/sessions/{session['id']}/exercises",
        json={"exercise_id": calves[0], "muscle_group_id": "calves"},
    )
    assert response.status_code == 201, response.text
    body = response.json()

    assert [row["exercise_id"] for row in body["exercises"]] == [back[0], back[1], calves[0]]
    assert [row["muscle_group_id"] for row in body["exercises"]] == ["back", "back", "calves"]
    assert [row["position"] for row in body["exercises"]] == [0, 1, 2]
    # The counters are recomputed from the new row set, nothing else moved.
    assert body["exercise_count"] == before["exercise_count"] + 1
    assert body["completed_count"] == before["completed_count"]
    assert body["exercises"][2]["completed"] is False
    assert body["exercises"][2]["completed_at"] is None


def test_append_grows_the_block_it_just_created(client):
    back = _ids(client, "back", 1)
    calves = _ids(client, "calves", 2)
    session = _session(client, back)
    client.post(
        f"/api/sessions/{session['id']}/exercises",
        json={"exercise_id": calves[0], "muscle_group_id": "calves"},
    )
    body = client.post(
        f"/api/sessions/{session['id']}/exercises",
        json={"exercise_id": calves[1], "muscle_group_id": "calves"},
    ).json()

    assert [row["exercise_id"] for row in body["exercises"]] == [back[0], calves[0], calves[1]]
    assert [row["position"] for row in body["exercises"]] == [0, 1, 2]


# ------------------------------------------------------------------ replace
def test_replace_keeps_the_rows_group_and_position_and_starts_incomplete(client):
    back = _ids(client, "back", 4)
    session = _session(client, back[:3])
    rows = session["exercises"]
    completed = _complete(client, session["id"], rows[1]["id"])

    response = client.patch(
        f"/api/sessions/{session['id']}/exercises/{rows[1]['id']}",
        json={"exercise_id": back[3]},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    replaced = body["exercises"][1]

    assert replaced["id"] == rows[1]["id"]
    assert replaced["exercise_id"] == back[3]
    assert replaced["position"] == rows[1]["position"] == 1
    assert replaced["muscle_group_id"] == "back"
    assert replaced["completed"] is False
    assert replaced["completed_at"] is None
    assert [row["exercise_id"] for row in body["exercises"]] == [back[0], back[3], back[2]]
    assert body["completed_count"] == 0
    assert completed["completed_count"] == 1


def test_replace_rejects_cross_group_duplicate_and_unknown_inputs(client):
    back = _ids(client, "back", 3)
    chest = _ids(client, "chest", 1)
    session = _session(client, back[:2])
    before = client.get(f"/api/sessions/{session['id']}").json()
    row_id = session["exercises"][0]["id"]

    cross_group = client.patch(
        f"/api/sessions/{session['id']}/exercises/{row_id}", json={"exercise_id": chest[0]}
    )
    assert cross_group.status_code == 400

    duplicate = client.patch(
        f"/api/sessions/{session['id']}/exercises/{row_id}", json={"exercise_id": back[1]}
    )
    assert duplicate.status_code == 400

    missing_exercise = client.patch(
        f"/api/sessions/{session['id']}/exercises/{row_id}", json={"exercise_id": 999999}
    )
    assert missing_exercise.status_code == 400

    assert client.get(f"/api/sessions/{session['id']}").json() == before


def test_replace_on_a_row_of_another_session_is_404(client):
    back = _ids(client, "back", 3)
    first = _session(client, back[:2])
    second = _session(client, [back[2]])
    foreign_row = second["exercises"][0]["id"]

    response = client.patch(
        f"/api/sessions/{first['id']}/exercises/{foreign_row}", json={"exercise_id": back[0]}
    )
    assert response.status_code == 404
    assert [row["exercise_id"] for row in _rows(client, second["id"])] == [back[2]]


# ------------------------------------------------------------------- remove
def test_remove_renormalises_positions_and_keeps_other_completion_flags(client):
    back = _ids(client, "back", 4)
    session = _session(client, back)
    rows = session["exercises"]
    _complete(client, session["id"], rows[0]["id"])
    done = _complete(client, session["id"], rows[2]["id"])
    kept_completed_at = done["exercises"][2]["completed_at"]

    response = client.delete(f"/api/sessions/{session['id']}/exercises/{rows[1]['id']}")
    assert response.status_code == 200, response.text
    body = response.json()

    assert [row["exercise_id"] for row in body["exercises"]] == [back[0], back[2], back[3]]
    assert [row["position"] for row in body["exercises"]] == [0, 1, 2]
    assert body["exercises"][0]["completed"] is True
    assert body["exercises"][1]["completed"] is True
    assert body["exercises"][1]["completed_at"] == kept_completed_at
    assert body["exercises"][2]["completed"] is False
    assert body["exercise_count"] == 3
    assert body["completed_count"] == 2


def test_removing_the_last_exercise_is_rejected(client):
    back = _ids(client, "back", 1)
    session = _session(client, back)
    before = client.get(f"/api/sessions/{session['id']}").json()

    response = client.delete(
        f"/api/sessions/{session['id']}/exercises/{session['exercises'][0]['id']}"
    )
    assert response.status_code == 400
    assert client.get(f"/api/sessions/{session['id']}").json() == before


def test_remove_of_an_unknown_row_is_404(client):
    session = _session(client, _ids(client, "back", 2))
    assert client.delete(f"/api/sessions/{session['id']}/exercises/999999").status_code == 404
    assert client.delete("/api/sessions/999999/exercises/1").status_code == 404


# ---------------------------------------------------------------- completion
def test_adding_to_a_completed_session_makes_it_in_progress_again(client):
    back = _ids(client, "back", 3)
    session = _session(client, back[:2])
    body = session
    for row in session["exercises"]:
        body = _complete(client, session["id"], row["id"])
    assert body["complete"] is True
    assert body["completed_count"] == 2
    completed_at = [row["completed_at"] for row in body["exercises"]]

    added = client.post(
        f"/api/sessions/{session['id']}/exercises",
        json={"exercise_id": back[2], "muscle_group_id": "back"},
    ).json()

    assert added["complete"] is False
    assert added["completed_count"] == 2
    assert [row["completed_at"] for row in added["exercises"][:2]] == completed_at
    assert added["exercises"][2]["completed_at"] is None


# ------------------------------------------------------------------ contract
def test_malformed_bodies_are_422_and_store_nothing(client):
    session = _session(client, _ids(client, "back", 2))
    before = client.get(f"/api/sessions/{session['id']}").json()
    row_id = session["exercises"][0]["id"]

    assert client.post(f"/api/sessions/{session['id']}/exercises", json={}).status_code == 422
    assert (
        client.patch(
            f"/api/sessions/{session['id']}/exercises/{row_id}", json={}
        ).status_code
        == 422
    )
    assert (
        client.patch(
            f"/api/sessions/{session['id']}/exercises/{row_id}",
            json={"completed": True, "exercise_id": 1},
        ).status_code
        == 422
    )
    assert client.get(f"/api/sessions/{session['id']}").json() == before


def test_the_other_session_is_left_byte_for_byte_unchanged(client):
    back = _ids(client, "back", 4)
    edited = _session(client, back[:2])
    other = _session(client, [back[2], back[3]])
    untouched = client.get(f"/api/sessions/{other['id']}").json()

    client.post(
        f"/api/sessions/{edited['id']}/exercises",
        json={"exercise_id": back[3], "muscle_group_id": "back"},
    )
    client.delete(f"/api/sessions/{edited['id']}/exercises/{edited['exercises'][0]['id']}")

    assert client.get(f"/api/sessions/{other['id']}").json() == untouched


def test_the_existing_completion_toggle_still_works_after_the_extension(client):
    session = _session(client, _ids(client, "back", 2))
    row_id = session["exercises"][0]["id"]
    assert _complete(client, session["id"], row_id)["exercises"][0]["completed"] is True
    assert _complete(client, session["id"], row_id, False)["exercises"][0]["completed"] is False


# ------------------------------------------------------- no schema migration
def test_session_exercises_table_already_has_every_column_the_mutations_use(client):
    conn = db_module.connect()
    try:
        columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(session_exercises)").fetchall()
        }
    finally:
        conn.close()
    assert {"id", "session_id", "exercise_id", "muscle_group_id", "position", "completed",
            "completed_at"} <= columns


def test_reinitialising_the_database_does_not_alter_stored_session_rows(client):
    back = _ids(client, "back", 2)
    session = _session(client, back)
    _complete(client, session["id"], session["exercises"][0]["id"])

    def snapshot() -> list[tuple]:
        conn = db_module.connect()
        try:
            return [
                tuple(row)
                for row in conn.execute(
                    "SELECT id, session_id, exercise_id, muscle_group_id, position,"
                    " completed, completed_at FROM session_exercises ORDER BY id"
                ).fetchall()
            ]
        finally:
            conn.close()

    before = snapshot()
    conn = db_module.connect()
    try:
        db_module.init_db(conn)
    finally:
        conn.close()
    assert snapshot() == before


# ------------------------------------------------------------------ UI wiring
def test_the_session_screen_offers_add_remove_replace_on_every_group_and_row():
    render = _function(APP_JS, "renderSession")
    assert 'data-session-add="${esc(group.id)}"' in render
    assert 'T("btn.catalogAdd")' in render
    # The management actions live in the row's ⋯ menu; the card renders the
    # list, the session owns the attributes.
    tools = _function(APP_JS, "sessionRowTools")
    for control in ('data-session-pick="${item.id}"', 'data-session-swap="${item.id}"',
                    'data-session-remove="${item.id}"'):
        assert control in tools
    for label in ("menu.pick", "menu.swapAuto", "menu.removeSession"):
        assert f'T("{label}")' in tools, label
    row = _function(APP_JS, "sessionExerciseRow")
    assert "tools: sessionRowTools(item, index, total)" in row
    assert "exerciseMenuItems(opts.tools)" in _function(APP_JS, "exerciseCard")


def test_the_session_controls_hit_the_three_session_endpoints_with_a_session_target():
    picks = _function(APP_JS, "applySessionPick")
    assert "/api/sessions/${current.id}/exercises`" in picks
    assert "muscle_group_id: pick.groupId" in picks
    replace = _function(APP_JS, "replaceSessionExercise")
    assert "method: \"PATCH\"" in replace
    assert "JSON.stringify({ exercise_id: exerciseId })" in replace
    remove = _function(APP_JS, "removeSessionExercise")
    assert "method: \"DELETE\"" in remove
    # Always re-rendered from the endpoint's payload, never patched locally.
    mutate = _function(APP_JS, "sessionMutate")
    assert "state.session = payload;" in mutate
    assert "renderSession();" in mutate
    assert 'T("toast.notChanged", { error: err.message })' in mutate
    # The group head and the rows open a SESSION-targeted picker.
    wiring = APP_JS[APP_JS.index('on("#session-output", "click"'):]
    assert 'const groupId = addGroup.dataset.sessionAdd;' in wiring
    assert 'openPicker(groupId, null, "add", "session")' in wiring
    assert '"session",' in wiring


def test_the_last_exercise_cannot_be_removed_and_a_failure_keeps_the_screen():
    remove = _function(APP_JS, "removeSessionExercise")
    assert "session.exercises.length <= 1" in remove
    assert 'T("toast.oneExerciseMin")' in remove
    mutate = _function(APP_JS, "sessionMutate")
    # The catch names the failure and leaves state.session untouched.
    assert 'T("toast.notChanged", { error: err.message })' in mutate
    assert "state.session = payload;" not in mutate.split("catch", 1)[1]


def test_the_catalog_add_targets_the_active_session_and_shows_the_row_at_once():
    commit = _function(APP_JS, "commitCatalogAdd")
    session_branch = commit.split("if (session) {", 1)[1].split("if (!state.workout)", 1)[0]
    assert "/api/sessions/${session.id}/exercises" in session_branch
    assert "exercise_id: exercise.id, muscle_group_id: groupId" in session_branch
    assert "state.session = payload;" in session_branch
    assert "closeCatalogDetail();" in session_branch
    assert 'showView("session");' in session_branch
    # Never writes to the draft while a session is active.
    assert "Draft.add" not in session_branch
    assert "state.workout" not in session_branch


def test_the_catalog_add_panel_has_one_commit_control_and_no_day_chip_action():
    panel = _function(APP_JS, "renderCatalogAdd")
    assert 'data-catalog-add="session">${esc(T("catalog.add.commit"))}</button>' in panel
    assert 'data-catalog-add="draft">${esc(T("catalog.add.commit"))}</button>' in panel
    assert "data-catalog-day" not in APP_JS
    assert 'T("catalog.add.draftNewBlock")' in panel
    # The draft-only promise is in the draft branch, after the session return.
    assert panel.index("if (session) {") < panel.index('T("catalog.add.draftNewBlock")')


def test_every_catalog_add_no_op_path_names_its_outcome():
    commit = _function(APP_JS, "commitCatalogAdd")
    assert 'T("toast.alreadyInSession")' in commit
    assert 'T("toast.alreadyInDraft")' in commit
    assert 'T("toast.notAdded", { error: err.message })' in commit
    assert 'T("toast.generateFirstOrStart")' in commit
    # The refusals that only existed for the training day are gone for good.
    assert "Дню" not in commit
    assert ".day" not in commit
    # No silent early return without a message: every `return;` follows a toast.
    for chunk in commit.split("return;")[:-1]:
        assert "toast(" in chunk[-400:], chunk[-200:]


def test_the_catalog_add_session_branch_accepts_any_muscle_group():
    commit = _function(APP_JS, "commitCatalogAdd")
    session_branch = commit.split("if (session) {", 1)[1].split("if (!state.workout)", 1)[0]
    # No day guard: any group reaches the append endpoint, which creates a block.
    assert "targetDays" not in session_branch
    assert "days.includes" not in session_branch
    assert "/api/sessions/${session.id}/exercises" in session_branch
    assert "muscle_group_id: groupId" in session_branch


def test_the_catalog_add_panel_promises_the_new_block_without_a_day_caveat():
    panel = _function(APP_JS, "renderCatalogAdd")
    session_branch = panel.split("if (session) {", 1)[1].split("if (!state.workout)", 1)[0]
    assert "targetDays" not in session_branch
    assert "не належить до Дня" not in session_branch
    assert 'T("catalog.add.sessionHint")' in session_branch
    draft_branch = panel.split("if (!state.workout) {", 1)[1]
    assert 'T("catalog.add.draftNewBlock")' in draft_branch
    i18n = (PROJECT_ROOT / "static" / "i18n.js").read_text(encoding="utf-8")
    assert '"catalog.add.sessionHint": "The exercise will go at the end of the group; if the group is not there yet, a new block is added."' in i18n
    assert '"catalog.add.sessionHint": "Вправа стане в кінці групи; якщо групи ще немає — додасться новий блок."' in i18n
    assert '"catalog.add.draftNewBlock": "The draft has no such group yet — a new block will be added at the end. Regenerating the draft will remove it."' in i18n
    assert '"catalog.add.draftNewBlock": "Групи ще немає в чернетці — додасться новий блок у кінці. Нове генерування чернетки її прибере."' in i18n


def test_the_history_list_stays_read_only():
    history = _function(APP_JS, "loadHistory")
    for control in ("data-session-add", "data-session-remove", "data-session-swap",
                    "data-session-pick"):
        assert control not in history


def test_the_draft_editor_and_the_picker_draft_mode_are_unchanged():
    tools = _function(APP_JS, "draftRowTools")
    for control in ("data-pick-id", "data-swap-id", "data-remove-id"):
        assert control in tools
    assert "tools: draftRowTools(exercise, index, total)" in _function(APP_JS, "exerciseRow")
    assert 'async function openPicker(groupId, exerciseId, mode = "replace", target = "workout", sessionExerciseId = null)' in APP_JS
    assert 'const groupId = addButton.dataset.addGroup;' in APP_JS
    assert 'openPicker(groupId, null, "add")' in APP_JS
    apply_pick = _function(APP_JS, "applyPick")
    assert 'if (pick.target === "session")' in apply_pick
