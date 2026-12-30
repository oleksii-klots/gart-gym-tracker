"""session-instructions-en: English execution steps travel in session payloads.

Contract: every session exercise row returned by `GET /api/sessions/{id}`,
`GET /api/sessions` and the session mutation responses carries
`instructions_en` decoded from the stored column right after `instructions`,
identical to the catalog detail's list; a hand-seeded exercise keeps both
lists `null`. The frontend needs no change because `I18n.exerciseSteps()`
already prefers `instructions_en` in `en`.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from backend import db
from scripts.import_exercises import (
    import_exercises,
    load_instruction_translations,
    load_sources,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
I18N_JS = (PROJECT_ROOT / "static" / "i18n.js").read_text(encoding="utf-8")

CURATED_SOURCE_ID = "Barbell_Deadlift"


@pytest.fixture(scope="module")
def sources():
    """The checked-in manifest, snapshot and Ukrainian names."""
    return load_sources()


@pytest.fixture(scope="module")
def instructions_uk():
    """The checked-in Ukrainian execution steps (`source_id` -> ordered steps)."""
    return load_instruction_translations()


def _import_into_client_db(sources) -> None:
    manifest, dataset, ua_names = sources
    conn = db.connect()
    try:
        import_exercises(
            conn,
            manifest=manifest,
            dataset=dataset,
            ua_names=ua_names,
            instructions_uk=load_instruction_translations(),
        )
        conn.commit()
    finally:
        conn.close()


def _curated_exercise(client, sources) -> dict:
    _import_into_client_db(sources)
    library = client.get("/api/exercises")
    assert library.status_code == 200
    listed = next(row for row in library.json() if row["source_id"] == CURATED_SOURCE_ID)
    detail = client.get(f"/api/exercises/{listed['id']}")
    assert detail.status_code == 200, detail.text
    return detail.json()


def _log_session(client, exercise_ids: list[int]) -> dict:
    created = client.post(
        "/api/sessions",
        json={
            "date": "2026-12-16",
            "exercises": [{"exercise_id": exercise_id} for exercise_id in exercise_ids],
        },
    )
    assert created.status_code == 201, created.text
    return created.json()


def _row(payload: dict, exercise_id: int) -> dict:
    return next(row for row in payload["exercises"] if row["exercise_id"] == exercise_id)


def test_curated_session_row_instructions_en_matches_catalog_detail(client, sources):
    detail = _curated_exercise(client, sources)
    assert isinstance(detail["instructions_en"], list) and detail["instructions_en"]
    assert isinstance(detail["instructions"], list) and detail["instructions"]
    assert len(detail["instructions_en"]) == len(detail["instructions"])

    created = _log_session(client, [detail["id"]])
    fetched = client.get(f"/api/sessions/{created['id']}")
    assert fetched.status_code == 200, fetched.text
    row = _row(fetched.json(), detail["id"])

    # Same decoded steps, order and count as the catalog detail; Ukrainian list
    # untouched. Invariant, not a copied snapshot.
    assert row["instructions_en"] == detail["instructions_en"]
    assert len(row["instructions_en"]) == len(detail["instructions_en"])
    assert row["instructions"] == detail["instructions"]
    assert list(row).index("instructions_en") == list(row).index("instructions") + 1


def test_hand_seeded_session_row_keeps_both_instruction_lists_null(client):
    created_exercise = client.post(
        "/api/exercises",
        json={
            "name": "Ручна вправа без кроків (F12)",
            "muscle_group_id": "back",
            "type": "isolation",
            "equipment": "dumbbell",
            "rep_range": "10-12",
            "rest_seconds": 60,
        },
    )
    assert created_exercise.status_code == 201, created_exercise.text
    exercise = created_exercise.json()
    detail = client.get(f"/api/exercises/{exercise['id']}").json()
    assert detail["instructions"] is None
    assert detail["instructions_en"] is None

    created = _log_session(client, [exercise["id"]])
    row = _row(client.get(f"/api/sessions/{created['id']}").json(), exercise["id"])
    assert "instructions" in row
    assert "instructions_en" in row
    assert row["instructions"] is None
    assert row["instructions_en"] is None


def test_session_mutation_responses_carry_instructions_en(client, sources):
    detail = _curated_exercise(client, sources)
    created = _log_session(client, [detail["id"]])
    session_id = created["id"]
    assert _row(created, detail["id"])["instructions_en"] == detail["instructions_en"]

    before = client.get(f"/api/sessions/{session_id}").json()
    before_steps = {
        row["exercise_id"]: row["instructions_en"] for row in before["exercises"]
    }
    row_id = created["exercises"][0]["id"]
    toggled = client.patch(
        f"/api/sessions/{session_id}/exercises/{row_id}", json={"completed": True}
    )
    assert toggled.status_code == 200, toggled.text
    toggled_payload = toggled.json()
    for row in toggled_payload["exercises"]:
        assert "instructions_en" in row
        assert row["instructions_en"] == before_steps[row["exercise_id"]]
    assert _row(toggled_payload, detail["id"])["instructions_en"] == detail["instructions_en"]

    # Replacing the row's exercise also returns the payload with the field.
    hand = client.post(
        "/api/exercises",
        json={
            "name": "Ручна вправа для заміни (F12)",
            "muscle_group_id": detail["muscle_group_id"],
            "type": "isolation",
            "equipment": "dumbbell",
            "rep_range": "10-12",
            "rest_seconds": 60,
        },
    )
    assert hand.status_code == 201, hand.text
    replaced = client.patch(
        f"/api/sessions/{session_id}/exercises/{row_id}",
        json={"exercise_id": hand.json()["id"]},
    )
    assert replaced.status_code == 200, replaced.text
    replaced_row = _row(replaced.json(), hand.json()["id"])
    assert "instructions_en" in replaced_row
    assert replaced_row["instructions_en"] is None
    assert replaced_row["instructions"] is None
    fetched = client.get(f"/api/sessions/{session_id}").json()
    assert _row(fetched, hand.json()["id"]) == replaced_row


def test_sessions_list_rows_carry_instructions_en(client, sources):
    detail = _curated_exercise(client, sources)
    created = _log_session(client, [detail["id"]])

    listed = client.get("/api/sessions", params={"limit": 50})
    assert listed.status_code == 200, listed.text
    entry = next(item for item in listed.json() if item["id"] == created["id"])
    row = _row(entry, detail["id"])
    assert row["instructions_en"] == detail["instructions_en"]
    assert row["instructions"] == detail["instructions"]


def test_exercise_steps_contract_reads_instructions_en_first_in_en_and_instructions_first_in_uk():
    """The payload key name is the one `I18n.exerciseSteps()` reads; check behaviour via node."""
    script = (
        "const I18n = require(process.argv[1]);"
        "const ex = { instructions: ['Укр крок'], instructions_en: ['English step', 'Second'] };"
        "const onlyUk = { instructions: ['Укр крок'], instructions_en: [] };"
        "const onlyEn = { instructions: [], instructions_en: ['English step'] };"
        "console.log(JSON.stringify({"
        "en: I18n.exerciseSteps('en', ex),"
        "uk: I18n.exerciseSteps('uk', ex),"
        "enFallback: I18n.exerciseSteps('en', onlyUk),"
        "ukFallback: I18n.exerciseSteps('uk', onlyEn)"
        "}));"
    )
    result = subprocess.run(
        ["node", "-e", script, str(PROJECT_ROOT / "static" / "i18n.js")],
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(result.stdout)
    assert data["en"] == ["English step", "Second"]
    assert data["uk"] == ["Укр крок"]
    assert data["enFallback"] == ["Укр крок"]
    assert data["ukFallback"] == ["English step"]
    assert "exercise.instructions_en" in I18N_JS
    assert "exercise.instructions" in I18N_JS
