"""exercise-management: the write path (validation, steps, note, pinned core slot).

Every rule from the `exercise-library` delta that can be proven without a browser
is pinned here: blank text is refused, the note is capped and normalized, steps
round-trip through the existing JSON column, `instructions_en` stays NULL for
user-authored rows, and the pinned core slot cannot be deactivated without
breaking every later generation.
"""

from __future__ import annotations

import json

from backend import db
from conftest import set_language, starter_selection

CORE_DEFAULT_DETAIL = "Pinned generator slot — cannot be disabled"


def _payload(**overrides) -> dict:
    payload = {
        "name": "Гак у тренажері",
        "muscle_group_id": "back",
        "type": "isolation",
        "equipment": "machine",
        "rep_range": "10-12",
        "rest_seconds": 90,
        "shoulder_safe": True,
    }
    payload.update(overrides)
    return payload


def _create(client, **overrides) -> dict:
    response = client.post("/api/exercises", json=_payload(**overrides))
    assert response.status_code == 201, response.text
    return response.json()


def _detail(client, exercise_id: int) -> dict:
    response = client.get(f"/api/exercises/{exercise_id}")
    assert response.status_code == 200, response.text
    return response.json()


def _pinned_core(client) -> dict:
    library = client.get("/api/exercises", params={"include_inactive": True}).json()
    return next(ex for ex in library if ex["source_id"] == "Crunches")


def _group(workout: dict, group_id: str) -> dict:
    return next(group for group in workout["groups"] if group["muscle_group_id"] == group_id)


# --------------------------------------------------------------- text fields
def test_blank_name_and_rep_range_are_rejected_on_create(client):
    blank_name = client.post("/api/exercises", json=_payload(name="   "))
    assert blank_name.status_code == 422, blank_name.text
    blank_reps = client.post("/api/exercises", json=_payload(rep_range="\t\n "))
    assert blank_reps.status_code == 422, blank_reps.text

    names = {ex["name"] for ex in client.get("/api/exercises").json()}
    assert "Гак у тренажері" not in names


def test_blank_name_and_rep_range_are_rejected_on_update(client):
    created = _create(client)
    for field, value in (("name", "   "), ("rep_range", " ")):
        response = client.patch(f"/api/exercises/{created['id']}", json={field: value})
        assert response.status_code == 422, (field, response.text)
    detail = _detail(client, created["id"])
    assert detail["name"] == "Гак у тренажері"
    assert detail["rep_range"] == "10-12"


def test_text_is_stored_trimmed(client):
    created = _create(
        client,
        name="  Тяга до пояса в Сміті  ",
        rep_range="  8-10 ",
        notes="  сидіння 4, блок 6  ",
    )
    assert created["name"] == "Тяга до пояса в Сміті"
    assert created["rep_range"] == "8-10"
    assert created["notes"] == "сидіння 4, блок 6"


# --------------------------------------------------------------------- notes
def test_note_length_is_capped_and_the_stored_note_is_unchanged(client):
    created = _create(client, notes="сидіння 4")
    too_long = client.patch(
        f"/api/exercises/{created['id']}", json={"notes": "я" * 1001}
    )
    assert too_long.status_code == 422, too_long.text
    assert _detail(client, created["id"])["notes"] == "сидіння 4"


def test_blank_note_clears_the_value_instead_of_storing_an_empty_string(client):
    created = _create(client, notes="сидіння 4")
    for blank in ("", "   ", None):
        response = client.patch(f"/api/exercises/{created['id']}", json={"notes": blank})
        assert response.status_code == 200, response.text
        assert response.json()["notes"] is None
        assert _detail(client, created["id"])["notes"] is None


def test_blank_note_on_create_is_stored_as_null(client):
    assert _create(client, name="Блок тяга", notes="   ")["notes"] is None


# --------------------------------------------------------------------- steps
def test_steps_round_trip_in_order_and_report_has_steps(client):
    created = _create(
        client,
        instructions=["  Станьте рівно ", "", "Тягніть до пояса", "  "],
    )
    detail = _detail(client, created["id"])
    assert detail["instructions"] == ["Станьте рівно", "Тягніть до пояса"]
    assert detail["has_steps"] is True

    listed = next(
        ex for ex in client.get("/api/exercises").json() if ex["id"] == created["id"]
    )
    assert listed["has_steps"] is True


def test_clearing_the_steps_stores_null_and_drops_has_steps(client):
    created = _create(client, instructions=["Крок один", "Крок два"])
    assert _detail(client, created["id"])["has_steps"] is True

    for cleared in ([], None, ["   ", ""]):
        response = client.patch(
            f"/api/exercises/{created['id']}", json={"instructions": cleared}
        )
        assert response.status_code == 200, response.text
        detail = _detail(client, created["id"])
        assert detail["instructions"] is None
        assert detail["has_steps"] is False


def test_oversized_step_input_is_rejected_and_the_stored_steps_stay(client):
    created = _create(client, instructions=["Крок один", "Крок два", "Крок три"])
    too_many = client.patch(
        f"/api/exercises/{created['id']}",
        json={"instructions": [f"Крок {index}" for index in range(21)]},
    )
    assert too_many.status_code == 422, too_many.text
    too_long = client.patch(
        f"/api/exercises/{created['id']}", json={"instructions": ["я" * 501]}
    )
    assert too_long.status_code == 422, too_long.text
    assert _detail(client, created["id"])["instructions"] == [
        "Крок один",
        "Крок два",
        "Крок три",
    ]


def test_user_authored_steps_never_write_the_english_column(client):
    created = _create(client, instructions=["Крок один", "Крок два"])
    detail = _detail(client, created["id"])
    assert detail["instructions_en"] is None
    assert detail["name_en"] is None
    assert detail["source_id"] is None


# ----------------------------------------------------- English translation fields
def test_patch_english_name_and_steps_round_trip_without_touching_ukrainian(client):
    created = _create(
        client, instructions=["Крок один", "Крок два"]
    )
    response = client.patch(
        f"/api/exercises/{created['id']}",
        json={
            "name_en": "Cable row",
            "instructions_en": ["Sit tall", "Pull to the waist"],
        },
    )
    assert response.status_code == 200, response.text
    detail = _detail(client, created["id"])
    assert detail["name_en"] == "Cable row"
    assert detail["instructions_en"] == ["Sit tall", "Pull to the waist"]
    assert detail["name"] == "Гак у тренажері"
    assert detail["instructions"] == ["Крок один", "Крок два"]

    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT name, instructions FROM exercises WHERE id = ?",
            (created["id"],),
        ).fetchone()
        assert row["name"] == "Гак у тренажері"
        assert row["instructions"] == json.dumps(
            ["Крок один", "Крок два"], ensure_ascii=False
        )
    finally:
        conn.close()


def test_patch_trims_english_name_and_english_steps(client):
    created = _create(client)
    response = client.patch(
        f"/api/exercises/{created['id']}",
        json={
            "name_en": "  Cable row  ",
            "instructions_en": ["  Sit tall  ", "", "   ", "Pull to the waist"],
        },
    )
    assert response.status_code == 200, response.text
    detail = _detail(client, created["id"])
    assert detail["name_en"] == "Cable row"
    assert detail["instructions_en"] == ["Sit tall", "Pull to the waist"]


def test_blank_english_name_is_rejected_with_localized_detail(client):
    created = _create(client)
    first = client.patch(
        f"/api/exercises/{created['id']}", json={"name_en": "Cable row"}
    )
    assert first.status_code == 200, first.text
    blank = client.patch(
        f"/api/exercises/{created['id']}", json={"name_en": "   "}
    )
    assert blank.status_code == 422, blank.text
    assert blank.json()["detail"] == 'Field "English name" cannot be empty'
    assert _detail(client, created["id"])["name_en"] == "Cable row"

    set_language(client, "uk")
    blank_uk = client.patch(
        f"/api/exercises/{created['id']}", json={"name_en": "\t\n "}
    )
    assert blank_uk.status_code == 422, blank_uk.text
    assert (
        blank_uk.json()["detail"]
        == "Поле «Англійська назва» не може бути порожнім"
    )
    assert _detail(client, created["id"])["name_en"] == "Cable row"


def test_null_english_name_clears_the_column(client):
    created = _create(client)
    client.patch(f"/api/exercises/{created['id']}", json={"name_en": "Cable row"})
    response = client.patch(
        f"/api/exercises/{created['id']}", json={"name_en": None}
    )
    assert response.status_code == 200, response.text
    assert response.json()["name_en"] is None
    assert _detail(client, created["id"])["name_en"] is None
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT name_en FROM exercises WHERE id = ?", (created["id"],)
        ).fetchone()
        assert row["name_en"] is None
    finally:
        conn.close()


def test_clearing_english_steps_stores_null(client):
    created = _create(client)
    seeded = client.patch(
        f"/api/exercises/{created['id']}",
        json={"instructions_en": ["Stand tall", "Pull"]},
    )
    assert seeded.status_code == 200, seeded.text
    assert _detail(client, created["id"])["instructions_en"] == ["Stand tall", "Pull"]
    for cleared in ([], None, ["   ", ""]):
        response = client.patch(
            f"/api/exercises/{created['id']}",
            json={"instructions_en": cleared},
        )
        assert response.status_code == 200, response.text
        assert _detail(client, created["id"])["instructions_en"] is None
        conn = db.connect()
        try:
            row = conn.execute(
                "SELECT instructions_en FROM exercises WHERE id = ?",
                (created["id"],),
            ).fetchone()
            assert row["instructions_en"] is None
        finally:
            conn.close()


def test_oversized_english_steps_are_rejected_and_stored_value_stays(client):
    created = _create(client)
    seeded = client.patch(
        f"/api/exercises/{created['id']}",
        json={"instructions_en": ["Stand tall", "Pull"]},
    )
    assert seeded.status_code == 200, seeded.text
    too_many = client.patch(
        f"/api/exercises/{created['id']}",
        json={"instructions_en": [f"Step {index}" for index in range(21)]},
    )
    assert too_many.status_code == 422, too_many.text
    too_long = client.patch(
        f"/api/exercises/{created['id']}",
        json={"instructions_en": ["x" * 501]},
    )
    assert too_long.status_code == 422, too_long.text
    assert _detail(client, created["id"])["instructions_en"] == ["Stand tall", "Pull"]


# ------------------------------------------------------- pinned core exercise
def test_deleting_the_pinned_core_exercise_is_refused_with_a_localized_reason(client):
    pinned = _pinned_core(client)
    response = client.delete(f"/api/exercises/{pinned['id']}")
    assert response.status_code == 400, response.text
    assert response.json()["detail"] == CORE_DEFAULT_DETAIL

    refreshed = _pinned_core(client)
    assert refreshed["active"] is True


def test_patching_the_pinned_core_exercise_to_inactive_is_refused(client):
    pinned = _pinned_core(client)
    response = client.patch(f"/api/exercises/{pinned['id']}", json={"active": False})
    assert response.status_code == 400, response.text
    assert response.json()["detail"] == CORE_DEFAULT_DETAIL
    assert _pinned_core(client)["active"] is True


def test_generation_still_fills_the_core_slot_after_both_rejected_attempts(client):
    pinned = _pinned_core(client)
    assert client.delete(f"/api/exercises/{pinned['id']}").status_code == 400
    assert (
        client.patch(f"/api/exercises/{pinned['id']}", json={"active": False}).status_code
        == 400
    )

    for day in (1, 2):
        response = client.post(
            "/api/workouts/generate",
            json={**starter_selection(client, day), "seed": 3},
        )
        assert response.status_code == 200, response.text
        assert pinned["id"] in _group(response.json(), "abs")["exercise_ids"]


def test_other_exercises_still_deactivate_and_keep_their_history(client):
    created = _create(client, name="Тяга в нахилі в Сміті")
    session = client.post(
        "/api/sessions",
        json={"day": 1, "date": "2026-12-10", "exercises": [{"exercise_id": created["id"]}]},
    )
    assert session.status_code == 201, session.text

    assert client.delete(f"/api/exercises/{created['id']}").status_code == 200
    assert created["id"] not in {
        ex["id"] for ex in client.get("/api/exercises").json()
    }
    assert created["id"] in {
        ex["id"]
        for ex in client.get("/api/exercises", params={"include_inactive": True}).json()
    }

    for seed in range(3):
        workout = client.post(
            "/api/workouts/generate",
            json={**starter_selection(client, 1), "seed": seed},
        ).json()
        assert created["id"] not in _group(workout, "back")["exercise_ids"]

    history = client.get(f"/api/sessions/{session.json()['id']}").json()
    assert [row["exercise_id"] for row in history["exercises"]] == [created["id"]]


# ------------------------------------------------------- session payload note
def test_session_payload_carries_the_note_after_a_patch(client):
    created = _create(client, name="Блок-тяга сидячи")
    session = client.post(
        "/api/sessions",
        json={"day": 1, "date": "2026-12-10", "exercises": [{"exercise_id": created["id"]}]},
    )
    assert session.status_code == 201, session.text
    session_id = session.json()["id"]
    assert session.json()["exercises"][0]["notes"] is None

    patched = client.patch(
        f"/api/exercises/{created['id']}", json={"notes": "сидіння 4, блок 6, 40 кг"}
    )
    assert patched.status_code == 200, patched.text

    payload = client.get(f"/api/sessions/{session_id}").json()
    assert payload["exercises"][0]["notes"] == "сидіння 4, блок 6, 40 кг"
