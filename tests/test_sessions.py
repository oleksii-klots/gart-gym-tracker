"""Task 4.x verification: session logging, per-exercise completion, history."""

from __future__ import annotations

from datetime import date, timedelta

from conftest import exercises_in, starter_selection

from backend import db as db_module
from backend.seed import DAY_NAMES


def _ids(client, group="back", n=3) -> list[int]:
    return [ex["id"] for ex in exercises_in(client, group)[:n]]


def test_create_session_persists_metrics_exercises_and_its_template_label(client):
    ids = _ids(client)
    template = client.get("/api/templates").json()[0]
    payload = {
        "template_id": template["id"],
        "date": "2026-11-30",
        "duration_minutes": 62,
        "calories": 430,
        "exercises": [{"exercise_id": ex_id} for ex_id in ids],
    }
    created = client.post("/api/sessions", json=payload)
    assert created.status_code == 201, created.text
    session = created.json()

    assert session["date"] == "2026-11-30"
    assert session["duration_minutes"] == 62
    assert session["calories"] == 430
    assert session["exercise_count"] == 3
    assert session["completed_count"] == 0
    assert session["complete"] is False
    assert [ex["exercise_id"] for ex in session["exercises"]] == ids
    # The label is the template snapshot, and it is the one label the payload shows.
    assert session["day"] is None
    assert session["template_id"] == template["id"]
    assert session["template_name"] == template["name"]
    assert session["day_name"] == template["name"]

    fetched = client.get(f"/api/sessions/{session['id']}")
    assert fetched.status_code == 200
    assert fetched.json() == session


def test_ad_hoc_session_stores_no_template_and_names_itself(client):
    response = client.post(
        "/api/sessions",
        json={"date": "2026-12-02", "exercises": [{"exercise_id": _ids(client, n=1)[0]}]},
    )
    assert response.status_code == 201, response.text
    session = response.json()
    assert session["template_id"] is None
    assert session["template_name"] == "Свій день"
    assert session["day_name"] == "Свій день"
    assert session["day"] is None


def test_unknown_template_is_refused_before_anything_is_stored(client):
    response = client.post(
        "/api/sessions",
        json={"template_id": 999999, "exercises": [{"exercise_id": _ids(client, n=1)[0]}]},
    )
    assert response.status_code == 404
    assert client.get("/api/sessions").json() == []


def test_renaming_then_deleting_a_template_keeps_the_session_label(client):
    """The snapshot is display state, not a join: rename and delete cannot move it."""
    ids = _ids(client)
    template = client.get("/api/templates").json()[0]
    session = client.post(
        "/api/sessions",
        json={
            "template_id": template["id"],
            "date": "2026-11-28",
            "exercises": [{"exercise_id": i} for i in ids],
        },
    ).json()
    label = template["name"]

    renamed = client.patch(
        f"/api/templates/{template['id']}", json={"name": "Перейменований день"}
    )
    assert renamed.status_code == 200, renamed.text
    after_rename = client.get(f"/api/sessions/{session['id']}").json()
    assert after_rename["template_name"] == label
    assert after_rename["day_name"] == label

    assert client.delete(f"/api/templates/{template['id']}").status_code == 204
    after_delete = client.get(f"/api/sessions/{session['id']}").json()
    assert after_delete["template_id"] is None
    assert after_delete["template_name"] == label
    assert after_delete["day_name"] == label
    # History carries the same snapshot, so the card keeps its label.
    history = client.get("/api/sessions").json()
    assert [item["day_name"] for item in history] == [label]


def _insert_raw_session(day: int | None, template_name: str | None) -> int:
    """Write a pre-template row directly: the API never produces this shape."""
    conn = db_module.connect()
    try:
        cursor = conn.execute(
            "INSERT INTO sessions (day, date, template_name) VALUES (?, ?, ?)",
            (day, "2026-01-01", template_name),
        )
        conn.commit()
        assert cursor.lastrowid is not None
        return cursor.lastrowid
    finally:
        conn.close()


def test_day_name_falls_back_to_the_shipped_day_name_without_a_snapshot(client):
    session_id = _insert_raw_session(day=1, template_name=None)
    body = client.get(f"/api/sessions/{session_id}").json()
    assert body["template_name"] is None
    assert body["day_name"] == DAY_NAMES[1]


def test_day_name_is_neutral_when_a_row_has_neither_label_nor_day(client):
    session_id = _insert_raw_session(day=None, template_name=None)
    body = client.get(f"/api/sessions/{session_id}").json()
    assert body["day"] is None
    assert body["day_name"] == "Тренування"


def test_session_requires_known_exercises(client):
    response = client.post(
        "/api/sessions",
        json={"exercises": [{"exercise_id": 999999}]},
    )
    assert response.status_code == 400


def test_session_rejects_duplicate_exercises(client):
    ids = _ids(client, n=1)
    response = client.post(
        "/api/sessions",
        json={"exercises": [{"exercise_id": ids[0]}, {"exercise_id": ids[0]}]},
    )
    assert response.status_code == 400


def test_session_defaults_date_to_today(client):
    response = client.post(
        "/api/sessions",
        json={"exercises": [{"exercise_id": _ids(client, n=1)[0]}]},
    )
    assert response.status_code == 201
    assert response.json()["date"] == date.today().isoformat()


def test_marking_exercise_complete_persists(client):
    ids = _ids(client)
    session = client.post(
        "/api/sessions",
        json={"date": "2026-11-29", "exercises": [{"exercise_id": i} for i in ids]},
    ).json()

    first = session["exercises"][0]
    response = client.patch(
        f"/api/sessions/{session['id']}/exercises/{first['id']}",
        json={"completed": True},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["exercises"][0]["completed"] is True
    assert body["exercises"][0]["completed_at"]
    assert body["completed_count"] == 1
    assert body["complete"] is False

    reread = client.get(f"/api/sessions/{session['id']}").json()
    assert reread["exercises"][0]["completed"] is True

    # Un-checking is supported too.
    unset = client.patch(
        f"/api/sessions/{session['id']}/exercises/{first['id']}",
        json={"completed": False},
    ).json()
    assert unset["exercises"][0]["completed"] is False
    assert unset["exercises"][0]["completed_at"] is None


def test_session_is_complete_only_when_every_exercise_is_done(client):
    ids = _ids(client)
    session = client.post(
        "/api/sessions",
        json={"exercises": [{"exercise_id": i} for i in ids]},
    ).json()

    for item in session["exercises"][:-1]:
        body = client.patch(
            f"/api/sessions/{session['id']}/exercises/{item['id']}",
            json={"completed": True},
        ).json()
        assert body["complete"] is False

    last = session["exercises"][-1]
    final = client.patch(
        f"/api/sessions/{session['id']}/exercises/{last['id']}",
        json={"completed": True},
    ).json()
    assert final["complete"] is True
    assert final["completed_count"] == final["exercise_count"]


def test_marking_unknown_session_exercise_404s(client):
    session = client.post(
        "/api/sessions",
        json={"exercises": [{"exercise_id": _ids(client, n=1)[0]}]},
    ).json()
    assert client.patch(
        f"/api/sessions/{session['id']}/exercises/99999", json={"completed": True}
    ).status_code == 404
    assert client.patch(
        "/api/sessions/99999/exercises/1", json={"completed": True}
    ).status_code == 404


def test_update_session_metrics(client):
    session = client.post(
        "/api/sessions",
        json={"date": "2026-11-20", "exercises": [{"exercise_id": _ids(client, "quads", 1)[0]}]},
    ).json()

    updated = client.patch(
        f"/api/sessions/{session['id']}",
        json={"duration_minutes": 55, "calories": 380},
    )
    assert updated.status_code == 200
    assert updated.json()["duration_minutes"] == 55
    assert updated.json()["calories"] == 380


def test_history_is_reverse_chronological_with_fields(client):
    ids = _ids(client)
    dates = ["2026-11-10", "2026-11-24", "2026-11-17"]
    for offset, session_date in enumerate(dates):
        client.post(
            "/api/sessions",
            json={
                "date": session_date,
                "duration_minutes": 60 + offset,
                "calories": 400 + offset,
                "exercises": [{"exercise_id": i} for i in ids],
            },
        )

    history = client.get("/api/sessions").json()
    assert [item["date"] for item in history] == [
        "2026-11-24",
        "2026-11-17",
        "2026-11-10",
    ]
    newest = history[0]
    assert newest["duration_minutes"] == 61
    assert newest["calories"] == 401
    assert len(newest["exercises"]) == 3
    for field in (
        "date",
        "duration_minutes",
        "calories",
        "exercises",
        "day",
        "template_id",
        "template_name",
        "day_name",
    ):
        assert field in newest


def test_history_day_filter_and_limit(client):
    """`?day=` stays a compatibility filter over the nullable legacy column."""
    ids = _ids(client)
    client.post("/api/sessions", json={"day": 1, "date": "2026-11-01", "exercises": [{"exercise_id": ids[0]}]})
    client.post(
        "/api/sessions",
        json={"day": 2, "date": "2026-11-02", "exercises": [{"exercise_id": _ids(client, "quads", 1)[0]}]},
    )

    day2 = client.get("/api/sessions", params={"day": 2}).json()
    assert len(day2) == 1
    assert day2[0]["day"] == 2

    limited = client.get("/api/sessions", params={"limit": 1}).json()
    assert len(limited) == 1
    assert limited[0]["date"] == "2026-11-02"


def test_history_is_empty_when_nothing_logged(client):
    assert client.get("/api/sessions").json() == []
    assert client.get("/api/sessions/12345").status_code == 404


def test_generated_workout_can_be_logged_verbatim(client):
    """The generator output is directly loggable (the UI path)."""
    workout = client.post(
        "/api/workouts/generate", json={**starter_selection(client, 2), "seed": 8}
    ).json()
    ids = [ex["id"] for group in workout["groups"] for ex in group["exercises"]]
    response = client.post(
        "/api/sessions",
        json={
            **starter_selection(client, 2),
            "date": (date.today() - timedelta(days=1)).isoformat(),
            "duration_minutes": 58,
            "calories": 410,
            "exercises": [{"exercise_id": i} for i in ids],
        },
    )
    assert response.status_code == 201
    assert response.json()["exercise_count"] == len(ids)
    assert response.json()["day_name"] == client.get("/api/templates").json()[1]["name"]


def _session_exercise_count(session_id: int) -> int:
    """Read the raw table so the ON DELETE CASCADE is proven, not inferred."""
    conn = db_module.connect()
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM session_exercises WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        return row["n"]
    finally:
        conn.close()


def test_delete_session_removes_it_and_its_exercises(client):
    ids = _ids(client)
    kept = client.post(
        "/api/sessions",
        json={"date": "2026-11-01", "exercises": [{"exercise_id": i} for i in ids]},
    ).json()
    doomed = client.post(
        "/api/sessions",
        json={"date": "2026-11-02", "exercises": [{"exercise_id": i} for i in ids]},
    ).json()
    assert _session_exercise_count(doomed["id"]) == len(ids)

    response = client.delete(f"/api/sessions/{doomed['id']}")
    assert response.status_code == 204, response.text
    assert response.content == b""

    # Gone from the API and from history...
    assert client.get(f"/api/sessions/{doomed['id']}").status_code == 404
    history = client.get("/api/sessions").json()
    assert [item["id"] for item in history] == [kept["id"]]

    # ...and its exercise rows are gone, while the other session is untouched.
    assert _session_exercise_count(doomed["id"]) == 0
    assert _session_exercise_count(kept["id"]) == len(ids)


def test_delete_unknown_session_returns_404(client):
    assert client.delete("/api/sessions/999999").status_code == 404
    assert client.get("/api/sessions").json() == []

