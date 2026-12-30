"""Per-set tracking contract (`2026-12-22-session-set-tracking`, issue #120).

Covers the backend layer only:
- `session_exercise_sets` is created idempotently on fresh and pre-change
  databases, cascades on row/session deletion, and stays out of
  `BACKUP_REQUIRED_TABLES`.
- `PUT /api/sessions/{id}/exercises/{row}/sets` replaces the whole list
  atomically with localized `404`/`422` refusals that store nothing.
- Session payloads carry `sets` on every row, `last_sets` on single-session
  payloads only (from the most recent other session with sets, skipping
  sessions without sets), and `GET /api/sessions` omits `last_sets`.
- Set-completion transitions auto-mark / auto-unmark the row while manual
  `PATCH .../exercises/{id}` stays independent and never touches sets.
- Replacing the exercise in place clears its sets; a backup from a release
  predating sets is accepted and gains the table on import.
"""

from __future__ import annotations

import sqlite3

import pytest

from backend import db, i18n
from conftest import exercises_in, set_language

# The schema as shipped by v0.1.5: no `session_exercise_sets` table and no
# later columns. A backup from that release must still inspect and import.
LEGACY_SCHEMA = """
CREATE TABLE muscle_groups (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    day         INTEGER NOT NULL CHECK (day IN (1, 2)),
    optional    INTEGER NOT NULL DEFAULT 0 CHECK (optional IN (0, 1)),
    sort_order  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE exercises (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL UNIQUE,
    muscle_group_id TEXT NOT NULL REFERENCES muscle_groups(id),
    type            TEXT NOT NULL CHECK (type IN ('compound', 'isolation')),
    equipment       TEXT NOT NULL CHECK (equipment IN ('barbell', 'dumbbell', 'machine', 'cable', 'bodyweight')),
    rep_range       TEXT NOT NULL,
    rest_seconds    INTEGER NOT NULL CHECK (rest_seconds > 0),
    shoulder_safe   INTEGER NOT NULL DEFAULT 1 CHECK (shoulder_safe IN (0, 1)),
    active          INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    notes           TEXT,
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE sessions (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    day              INTEGER NOT NULL CHECK (day IN (1, 2)),
    date             TEXT NOT NULL,
    duration_minutes INTEGER,
    calories         INTEGER,
    created_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE session_exercises (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id      INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    exercise_id     INTEGER NOT NULL REFERENCES exercises(id),
    muscle_group_id TEXT NOT NULL REFERENCES muscle_groups(id),
    position        INTEGER NOT NULL DEFAULT 0,
    completed       INTEGER NOT NULL DEFAULT 0 CHECK (completed IN (0, 1)),
    completed_at    TEXT
);

CREATE TABLE settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


# ------------------------------------------------------------------ helpers
def _exercise_ids(client, group: str = "back", n: int = 2) -> list[int]:
    return [exercise["id"] for exercise in exercises_in(client, group)[:n]]


def _create_session(
    client,
    when: str = "2026-12-01",
    exercise_ids: list[int] | None = None,
    completed: bool = False,
) -> dict:
    if exercise_ids is None:
        exercise_ids = [_exercise_ids(client, n=1)[0]]
    response = client.post(
        "/api/sessions",
        json={
            "date": when,
            "exercises": [
                {"exercise_id": exercise_id, "completed": completed}
                for exercise_id in exercise_ids
            ],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _set(
    weight: float | None = None,
    reps: int | None = None,
    duration: int | None = None,
    completed: bool = False,
) -> dict:
    return {
        "weight_kg": weight,
        "reps": reps,
        "duration_seconds": duration,
        "completed": completed,
    }


def _put_sets(client, session_id: int, row_id: int, sets: list[dict]):
    return client.put(
        f"/api/sessions/{session_id}/exercises/{row_id}/sets",
        json={"sets": sets},
    )


def _stored_sets(row_id: int) -> list[sqlite3.Row]:
    conn = db.connect()
    try:
        return conn.execute(
            "SELECT set_number, weight_kg, reps, duration_seconds, completed"
            " FROM session_exercise_sets WHERE session_exercise_id = ?"
            " ORDER BY set_number, id",
            (row_id,),
        ).fetchall()
    finally:
        conn.close()


def _row_completion(row_id: int) -> tuple[int, str | None]:
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT completed, completed_at FROM session_exercises WHERE id = ?",
            (row_id,),
        ).fetchone()
        return row["completed"], row["completed_at"]
    finally:
        conn.close()


def _table_names(conn: sqlite3.Connection) -> set[str]:
    return {
        row["name"]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }


def _legacy_backup(path) -> bytes:
    conn = sqlite3.connect(path)
    try:
        conn.executescript(LEGACY_SCHEMA)
        conn.execute(
            "INSERT INTO muscle_groups (id, name, day, optional, sort_order)"
            " VALUES ('chest', 'Груди', 1, 0, 2)"
        )
        conn.execute(
            "INSERT INTO exercises (name, muscle_group_id, type, equipment,"
            " rep_range, rest_seconds, shoulder_safe, active, notes)"
            " VALUES ('Legacy Press', 'chest', 'compound', 'barbell', '6-10',"
            " 120, 1, 1, 'legacy note')"
        )
        conn.execute(
            "INSERT INTO sessions (day, date, duration_minutes, calories)"
            " VALUES (1, '2026-11-20', 72, 510)"
        )
        conn.execute(
            "INSERT INTO session_exercises (session_id, exercise_id,"
            " muscle_group_id, position, completed, completed_at)"
            " VALUES (1, 1, 'chest', 0, 1, '2026-11-20T10:00:00Z')"
        )
        conn.execute("INSERT INTO settings (key, value) VALUES ('per_group_count', '4')")
        conn.execute("INSERT INTO settings (key, value) VALUES ('language', 'uk')")
        conn.commit()
    finally:
        conn.close()
    return path.read_bytes()


# ------------------------------------------------------- schema & persistence
def test_fresh_boot_creates_sets_table_with_cascade_and_index(tmp_path):
    conn = db.connect(tmp_path / "fresh.db")
    try:
        db.init_db(conn)
        assert "session_exercise_sets" in _table_names(conn)
        assert "CREATE TABLE IF NOT EXISTS session_exercise_sets" in db.SCHEMA
        columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(session_exercise_sets)")
        }
        assert columns == {
            "id",
            "session_exercise_id",
            "set_number",
            "weight_kg",
            "reps",
            "duration_seconds",
            "completed",
        }
        foreign_keys = conn.execute(
            "PRAGMA foreign_key_list(session_exercise_sets)"
        ).fetchall()
        assert [(fk["table"], fk["on_delete"]) for fk in foreign_keys] == [
            ("session_exercises", "CASCADE")
        ]
        index_columns = [
            row["name"]
            for row in conn.execute("PRAGMA index_info(idx_session_exercise_sets_row)")
        ]
        assert index_columns == ["session_exercise_id", "set_number"]
    finally:
        conn.close()


def test_prechange_database_gains_empty_sets_table_on_boot_and_reboot_is_noop(tmp_path):
    path = tmp_path / "prechange.db"
    conn = db.connect(path)
    try:
        db.init_db(conn)
        exercise = conn.execute(
            "SELECT id, muscle_group_id FROM exercises"
            " WHERE muscle_group_id = 'back' AND active = 1 LIMIT 1"
        ).fetchone()
        conn.execute(
            "INSERT INTO sessions (date, template_name) VALUES ('2026-12-01', 'Pre-change')"
        )
        session_id = conn.execute(
            "SELECT id FROM sessions WHERE date = '2026-12-01'"
        ).fetchone()["id"]
        conn.execute(
            "INSERT INTO session_exercises"
            " (session_id, exercise_id, muscle_group_id, position, completed, completed_at)"
            " VALUES (?, ?, ?, 0, 1, '2026-12-01T10:00:00Z')",
            (session_id, exercise["id"], exercise["muscle_group_id"]),
        )
        conn.commit()
        before = {
            "sessions": conn.execute("SELECT * FROM sessions ORDER BY id").fetchall(),
            "session_exercises": conn.execute(
                "SELECT * FROM session_exercises ORDER BY id"
            ).fetchall(),
            "settings": conn.execute("SELECT * FROM settings ORDER BY key").fetchall(),
        }
        conn.execute("DROP TABLE session_exercise_sets")
        conn.commit()

        db.init_db(conn)
        assert "session_exercise_sets" in _table_names(conn)
        assert (
            conn.execute("SELECT COUNT(*) FROM session_exercise_sets").fetchone()[0] == 0
        )
        after_first = {
            "sessions": conn.execute("SELECT * FROM sessions ORDER BY id").fetchall(),
            "session_exercises": conn.execute(
                "SELECT * FROM session_exercises ORDER BY id"
            ).fetchall(),
            "settings": conn.execute("SELECT * FROM settings ORDER BY key").fetchall(),
        }
        assert [tuple(row) for row in after_first["sessions"]] == [
            tuple(row) for row in before["sessions"]
        ]
        assert [tuple(row) for row in after_first["session_exercises"]] == [
            tuple(row) for row in before["session_exercises"]
        ]
        assert [tuple(row) for row in after_first["settings"]] == [
            tuple(row) for row in before["settings"]
        ]

        db.init_db(conn)
        assert {
            "sessions": conn.execute("SELECT * FROM sessions ORDER BY id").fetchall(),
            "session_exercises": conn.execute(
                "SELECT * FROM session_exercises ORDER BY id"
            ).fetchall(),
            "settings": conn.execute("SELECT * FROM settings ORDER BY key").fetchall(),
        } == after_first
        assert "session_exercise_sets" in _table_names(conn)
    finally:
        conn.close()


def test_backup_required_tables_is_unchanged_and_excludes_sets(client):
    assert db.BACKUP_REQUIRED_TABLES == (
        "muscle_groups",
        "exercises",
        "sessions",
        "session_exercises",
        "settings",
    )
    assert "session_exercise_sets" not in db.BACKUP_REQUIRED_TABLES


def test_deleting_session_exercise_row_cascades_to_its_sets(client):
    exercise_ids = _exercise_ids(client, n=2)
    session = _create_session(client, exercise_ids=exercise_ids)
    first, second = session["exercises"]
    assert _put_sets(
        client, session["id"], first["id"], [_set(55, 10, completed=True)]
    ).status_code == 200
    assert _put_sets(
        client, session["id"], second["id"], [_set(40, 12, completed=True)]
    ).status_code == 200

    removed = client.delete(f"/api/sessions/{session['id']}/exercises/{first['id']}")
    assert removed.status_code == 200, removed.text
    assert _stored_sets(first["id"]) == []
    assert len(_stored_sets(second["id"])) == 1
    conn = db.connect()
    try:
        orphans = conn.execute(
            "SELECT COUNT(*) FROM session_exercise_sets WHERE session_exercise_id = ?",
            (first["id"],),
        ).fetchone()[0]
    finally:
        conn.close()
    assert orphans == 0


def test_deleting_session_cascades_to_all_sets(client):
    exercise_ids = _exercise_ids(client, n=2)
    session = _create_session(client, exercise_ids=exercise_ids)
    for row in session["exercises"]:
        response = _put_sets(
            client, session["id"], row["id"], [_set(50, 8), _set(50, 8, completed=True)]
        )
        assert response.status_code == 200, response.text
    row_ids = [row["id"] for row in session["exercises"]]

    assert client.delete(f"/api/sessions/{session['id']}").status_code == 204

    conn = db.connect()
    try:
        remaining = conn.execute(
            "SELECT COUNT(*) FROM session_exercise_sets WHERE session_exercise_id IN (?, ?)",
            row_ids,
        ).fetchone()[0]
    finally:
        conn.close()
    assert remaining == 0


# ------------------------------------------------------------ sets endpoint
def test_put_sets_replaces_all_sets_in_request_order(client):
    session = _create_session(client)
    row = session["exercises"][0]
    payload = [
        _set(55.0, 10, None, True),
        _set(57.5, 9, None, False),
        _set(57.5, 8, None, False),
    ]

    response = _put_sets(client, session["id"], row["id"], payload)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["id"] == session["id"]
    updated = body["exercises"][0]
    assert [item["set_number"] for item in updated["sets"]] == [1, 2, 3]
    assert updated["sets"] == [
        {
            "id": updated["sets"][0]["id"],
            "set_number": 1,
            "weight_kg": 55.0,
            "reps": 10,
            "duration_seconds": None,
            "completed": True,
        },
        {
            "id": updated["sets"][1]["id"],
            "set_number": 2,
            "weight_kg": 57.5,
            "reps": 9,
            "duration_seconds": None,
            "completed": False,
        },
        {
            "id": updated["sets"][2]["id"],
            "set_number": 3,
            "weight_kg": 57.5,
            "reps": 8,
            "duration_seconds": None,
            "completed": False,
        },
    ]
    assert "last_sets" in updated
    assert body["exercise_count"] == 1
    assert body["completed_count"] == 0
    assert body["complete"] is False

    # A second PUT replaces rather than appends: old ids disappear.
    old_ids = {item["id"] for item in updated["sets"]}
    replaced = _put_sets(
        client, session["id"], row["id"], [_set(60.0, 6, None, False)]
    )
    assert replaced.status_code == 200, replaced.text
    sets = replaced.json()["exercises"][0]["sets"]
    assert len(sets) == 1
    assert sets[0]["set_number"] == 1
    assert sets[0]["weight_kg"] == 60.0
    assert sets[0]["reps"] == 6
    assert sets[0]["id"] not in old_ids


def test_put_empty_sets_list_clears_the_row(client):
    session = _create_session(client)
    row = session["exercises"][0]
    assert _put_sets(
        client, session["id"], row["id"], [_set(55, 10), _set(55, 9)]
    ).status_code == 200

    response = _put_sets(client, session["id"], row["id"], [])
    assert response.status_code == 200, response.text
    assert response.json()["exercises"][0]["sets"] == []
    assert _stored_sets(row["id"]) == []


def test_boundary_set_values_are_accepted(client):
    session = _create_session(client)
    row = session["exercises"][0]
    response = _put_sets(
        client,
        session["id"],
        row["id"],
        [
            _set(0, 1, None, False),
            _set(999.99, 999, None, False),
            _set(None, None, 3600, False),
            _set(None, None, 1, False),
        ],
    )
    assert response.status_code == 200, response.text
    sets = response.json()["exercises"][0]["sets"]
    assert [item["weight_kg"] for item in sets] == [0.0, 999.99, None, None]
    assert [item["reps"] for item in sets] == [1, 999, None, None]
    assert [item["duration_seconds"] for item in sets] == [None, None, 3600, 1]


def test_more_than_fifty_sets_is_refused_in_the_stored_language_and_stores_nothing(
    client,
):
    session = _create_session(client)
    row = session["exercises"][0]
    assert _put_sets(client, session["id"], row["id"], [_set(40, 10)]).status_code == 200
    previous = _stored_sets(row["id"])

    too_many = [_set(40, 10) for _ in range(51)]
    for lang in ("en", "uk"):
        set_language(client, lang)
        response = _put_sets(client, session["id"], row["id"], too_many)
        assert response.status_code == 422, (lang, response.text)
        assert response.json() == {
            "detail": i18n.t(lang, "sets_max", max=50)
        }
        assert [tuple(item) for item in _stored_sets(row["id"])] == [
            tuple(item) for item in previous
        ]


@pytest.mark.parametrize(
    ("lang", "sets", "key", "params"),
    [
        ("en", [_set(-0.01, 10)], "set_weight_range", {"min": 0, "max": 999.99}),
        ("uk", [_set(1000.0, 10)], "set_weight_range", {"min": 0, "max": 999.99}),
        ("en", [_set(55.0, 0)], "set_reps_range", {"min": 1, "max": 999}),
        ("uk", [_set(55.0, 1000)], "set_reps_range", {"min": 1, "max": 999}),
        ("en", [_set(None, None, 0)], "set_duration_range", {"min": 1, "max": 3600}),
        ("uk", [_set(None, None, 3601)], "set_duration_range", {"min": 1, "max": 3600}),
    ],
)
def test_out_of_range_set_value_is_refused_and_keeps_previous_sets(
    client, lang, sets, key, params
):
    set_language(client, lang)
    session = _create_session(client)
    row = session["exercises"][0]
    assert _put_sets(client, session["id"], row["id"], [_set(55.0, 10)]).status_code == 200
    previous = [tuple(item) for item in _stored_sets(row["id"])]

    response = _put_sets(client, session["id"], row["id"], sets)
    assert response.status_code == 422, response.text
    assert response.json() == {"detail": i18n.t(lang, key, **params)}
    assert [tuple(item) for item in _stored_sets(row["id"])] == previous
    fetched = client.get(f"/api/sessions/{session['id']}").json()
    assert len(fetched["exercises"][0]["sets"]) == 1


def test_non_integer_and_non_bool_set_fields_are_refused_with_422(client):
    session = _create_session(client)
    row = session["exercises"][0]
    bad_bodies = [
        {"sets": [{"weight_kg": 55, "reps": 10.5, "duration_seconds": None, "completed": True}]},
        {"sets": [{"weight_kg": 55, "reps": None, "duration_seconds": 12.5, "completed": True}]},
        {"sets": [{"weight_kg": 55, "reps": 10, "duration_seconds": None, "completed": "yes"}]},
    ]
    for body in bad_bodies:
        response = client.put(
            f"/api/sessions/{session['id']}/exercises/{row['id']}/sets", json=body
        )
        assert response.status_code == 422, (body, response.text)
    assert _stored_sets(row["id"]) == []


@pytest.mark.parametrize("lang", ["en", "uk"])
def test_unknown_session_or_row_is_refused_with_localized_404(client, lang):
    set_language(client, lang)
    session = _create_session(client)
    row = session["exercises"][0]
    other = _create_session(client, when="2026-12-02")
    other_row = other["exercises"][0]

    missing_session = client.put(
        f"/api/sessions/999999/exercises/{row['id']}/sets",
        json={"sets": [_set(55, 10)]},
    )
    assert missing_session.status_code == 404, missing_session.text
    assert missing_session.json() == {
        "detail": i18n.t(lang, "session_not_found")
    }

    missing_row = _put_sets(client, session["id"], 999999, [_set(55, 10)])
    assert missing_row.status_code == 404, missing_row.text
    assert missing_row.json() == {
        "detail": i18n.t(lang, "session_exercise_not_found")
    }

    foreign_row = _put_sets(client, session["id"], other_row["id"], [_set(55, 10)])
    assert foreign_row.status_code == 404, foreign_row.text
    assert foreign_row.json() == {
        "detail": i18n.t(lang, "session_exercise_not_found")
    }
    assert _stored_sets(row["id"]) == []
    assert _stored_sets(other_row["id"]) == []


# ------------------------------------------------------- completion transitions
def test_ticking_last_set_marks_exercise_complete(client):
    session = _create_session(client)
    row = session["exercises"][0]
    partial = _put_sets(
        client,
        session["id"],
        row["id"],
        [_set(55, 10, completed=True), _set(55, 9, completed=False)],
    )
    assert partial.status_code == 200, partial.text
    assert partial.json()["exercises"][0]["completed"] is False
    assert partial.json()["exercises"][0]["completed_at"] is None
    assert partial.json()["completed_count"] == 0
    assert partial.json()["complete"] is False

    response = _put_sets(
        client,
        session["id"],
        row["id"],
        [_set(55, 10, completed=True), _set(55, 9, completed=True)],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["exercises"][0]["completed"] is True
    assert body["exercises"][0]["completed_at"] is not None
    assert body["completed_count"] == 1
    assert body["complete"] is True
    assert _row_completion(row["id"]) == (1, body["exercises"][0]["completed_at"])


def test_unticking_a_set_unmarks_all_completed_exercise(client):
    session = _create_session(client)
    row = session["exercises"][0]
    all_done = _put_sets(
        client,
        session["id"],
        row["id"],
        [_set(55, 10, completed=True), _set(55, 9, completed=True)],
    )
    assert all_done.status_code == 200, all_done.text
    assert all_done.json()["exercises"][0]["completed"] is True

    response = _put_sets(
        client,
        session["id"],
        row["id"],
        [_set(55, 10, completed=True), _set(55, 9, completed=False)],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["exercises"][0]["completed"] is False
    assert body["exercises"][0]["completed_at"] is None
    assert body["completed_count"] == 0
    assert body["complete"] is False
    assert _row_completion(row["id"]) == (0, None)


def test_editing_values_only_leaves_completion_and_completed_at_unchanged(client):
    session = _create_session(client)
    row = session["exercises"][0]
    first = _put_sets(
        client,
        session["id"],
        row["id"],
        [_set(55, 10, completed=True), _set(55, 9, completed=True)],
    )
    assert first.status_code == 200, first.text
    completed_at = first.json()["exercises"][0]["completed_at"]
    assert completed_at is not None

    edited = _put_sets(
        client,
        session["id"],
        row["id"],
        [_set(57.5, 10, completed=True), _set(57.5, 8, completed=True)],
    )
    assert edited.status_code == 200, edited.text
    body = edited.json()
    assert body["exercises"][0]["completed"] is True
    assert body["exercises"][0]["completed_at"] == completed_at
    assert body["exercises"][0]["sets"][0]["weight_kg"] == 57.5
    assert body["exercises"][0]["sets"][1]["reps"] == 8
    assert _row_completion(row["id"]) == (1, completed_at)


def test_clearing_sets_from_all_completed_row_leaves_completion_untouched(client):
    session = _create_session(client)
    row = session["exercises"][0]
    all_done = _put_sets(
        client,
        session["id"],
        row["id"],
        [_set(55, 10, completed=True), _set(55, 9, completed=True)],
    )
    assert all_done.status_code == 200, all_done.text
    completed_at = all_done.json()["exercises"][0]["completed_at"]

    response = _put_sets(client, session["id"], row["id"], [])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["exercises"][0]["sets"] == []
    assert body["exercises"][0]["completed"] is True
    assert body["exercises"][0]["completed_at"] == completed_at
    assert _row_completion(row["id"]) == (1, completed_at)


def test_already_completed_row_keeps_its_completed_at_when_sets_become_all_ticked(client):
    session = _create_session(client)
    row = session["exercises"][0]
    conn = db.connect()
    try:
        conn.execute(
            "UPDATE session_exercises SET completed = 1, completed_at = ? WHERE id = ?",
            ("2025-01-01T00:00:00Z", row["id"]),
        )
        conn.commit()
    finally:
        conn.close()
    assert _put_sets(
        client,
        session["id"],
        row["id"],
        [_set(55, 10, completed=True), _set(55, 9, completed=False)],
    ).status_code == 200

    response = _put_sets(
        client,
        session["id"],
        row["id"],
        [_set(55, 10, completed=True), _set(55, 9, completed=True)],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["exercises"][0]["completed"] is True
    assert body["exercises"][0]["completed_at"] == "2025-01-01T00:00:00Z"
    assert _row_completion(row["id"]) == (1, "2025-01-01T00:00:00Z")


# ----------------------------------------------------- manual completion stays
def test_manual_unmark_with_all_sets_ticked_keeps_sets(client):
    session = _create_session(client)
    row = session["exercises"][0]
    all_done = _put_sets(
        client,
        session["id"],
        row["id"],
        [_set(55, 10, completed=True), _set(55, 9, completed=True)],
    )
    assert all_done.status_code == 200, all_done.text
    before = all_done.json()["exercises"][0]["sets"]

    response = client.patch(
        f"/api/sessions/{session['id']}/exercises/{row['id']}",
        json={"completed": False},
    )
    assert response.status_code == 200, response.text
    updated = response.json()["exercises"][0]
    assert updated["completed"] is False
    assert updated["completed_at"] is None
    assert updated["sets"] == before


def test_manual_mark_with_partial_sets_keeps_sets(client):
    session = _create_session(client)
    row = session["exercises"][0]
    partial = _put_sets(
        client,
        session["id"],
        row["id"],
        [_set(55, 10, completed=True), _set(55, 9, completed=False)],
    )
    assert partial.status_code == 200, partial.text
    before = partial.json()["exercises"][0]["sets"]

    response = client.patch(
        f"/api/sessions/{session['id']}/exercises/{row['id']}",
        json={"completed": True},
    )
    assert response.status_code == 200, response.text
    updated = response.json()["exercises"][0]
    assert updated["completed"] is True
    assert updated["completed_at"] is not None
    assert updated["sets"] == before


def test_manual_mark_with_no_sets_creates_no_sets(client):
    session = _create_session(client)
    row = session["exercises"][0]
    response = client.patch(
        f"/api/sessions/{session['id']}/exercises/{row['id']}",
        json={"completed": True},
    )
    assert response.status_code == 200, response.text
    updated = response.json()["exercises"][0]
    assert updated["completed"] is True
    assert updated["sets"] == []
    assert _stored_sets(row["id"]) == []


# ----------------------------------------------------------- replace in place
def test_replacing_exercise_in_place_clears_its_stored_sets(client):
    exercise_ids = _exercise_ids(client, n=3)
    session = _create_session(client, exercise_ids=exercise_ids[:2])
    row = session["exercises"][0]
    assert _put_sets(
        client,
        session["id"],
        row["id"],
        [_set(55, 10, completed=True)],
    ).status_code == 200

    response = client.patch(
        f"/api/sessions/{session['id']}/exercises/{row['id']}",
        json={"exercise_id": exercise_ids[2]},
    )
    assert response.status_code == 200, response.text
    replaced = response.json()["exercises"][0]
    assert replaced["exercise_id"] == exercise_ids[2]
    assert replaced["sets"] == []
    assert replaced["completed"] is False
    assert _stored_sets(row["id"]) == []


# ------------------------------------------------------------------- payload
def test_payload_rows_carry_empty_sets_and_last_sets_without_history(client):
    session = _create_session(client)
    for row in session["exercises"]:
        assert row["sets"] == []
        assert row["last_sets"] == []

    fetched = client.get(f"/api/sessions/{session['id']}")
    assert fetched.status_code == 200
    for row in fetched.json()["exercises"]:
        assert row["sets"] == []
        assert row["last_sets"] == []


def test_last_sets_comes_from_the_most_recent_other_session_with_sets(client):
    exercise_id = _exercise_ids(client, n=1)[0]
    older = _create_session(client, "2026-12-01", [exercise_id])
    older_row = older["exercises"][0]
    assert _put_sets(
        client,
        older["id"],
        older_row["id"],
        [_set(50.0, 12, None, True), _set(50.0, 10, None, True)],
    ).status_code == 200
    newer = _create_session(client, "2026-12-10", [exercise_id])
    newer_row = newer["exercises"][0]
    assert _put_sets(
        client,
        newer["id"],
        newer_row["id"],
        [_set(55.0, 10, None, True), _set(57.5, 9, None, False)],
    ).status_code == 200
    current = _create_session(client, "2026-12-12", [exercise_id])
    current_row = current["exercises"][0]
    assert _put_sets(
        client,
        current["id"],
        current_row["id"],
        [_set(60.0, 8, None, False)],
    ).status_code == 200

    response = _put_sets(
        client,
        current["id"],
        current_row["id"],
        [_set(60.0, 8, None, True)],
    )
    assert response.status_code == 200, response.text
    row = response.json()["exercises"][0]
    assert row["sets"][0]["weight_kg"] == 60.0
    assert row["last_sets"] == [
        {"set_number": 1, "weight_kg": 55.0, "reps": 10, "duration_seconds": None},
        {"set_number": 2, "weight_kg": 57.5, "reps": 9, "duration_seconds": None},
    ]
    fetched = client.get(f"/api/sessions/{current['id']}").json()
    assert fetched["exercises"][0]["last_sets"] == row["last_sets"]

    # Reading an older session reads the most recent other session (current),
    # and the current session never reads its own sets as `last_sets`.
    older_fetched = client.get(f"/api/sessions/{older['id']}").json()
    assert older_fetched["exercises"][0]["last_sets"] == [
        {"set_number": 1, "weight_kg": 60.0, "reps": 8, "duration_seconds": None}
    ]


def test_last_sets_skips_more_recent_sessions_without_logged_sets(client):
    exercise_id = _exercise_ids(client, n=1)[0]
    with_sets = _create_session(client, "2026-12-01", [exercise_id])
    assert _put_sets(
        client,
        with_sets["id"],
        with_sets["exercises"][0]["id"],
        [_set(45.0, None, 45, True)],
    ).status_code == 200
    empty = _create_session(client, "2026-12-15", [exercise_id])
    assert empty["exercises"][0]["sets"] == []

    fetched = client.get(f"/api/sessions/{empty['id']}").json()
    assert fetched["exercises"][0]["last_sets"] == [
        {"set_number": 1, "weight_kg": 45.0, "reps": None, "duration_seconds": 45}
    ]


def test_last_sets_breaks_same_date_tie_by_highest_session_id(client):
    exercise_id = _exercise_ids(client, n=1)[0]
    first = _create_session(client, "2026-12-10", [exercise_id])
    assert _put_sets(
        client,
        first["id"],
        first["exercises"][0]["id"],
        [_set(50.0, 10, None, True)],
    ).status_code == 200
    second = _create_session(client, "2026-12-10", [exercise_id])
    assert _put_sets(
        client,
        second["id"],
        second["exercises"][0]["id"],
        [_set(52.5, 8, None, True)],
    ).status_code == 200
    current = _create_session(client, "2026-12-11", [exercise_id])

    fetched = client.get(f"/api/sessions/{current['id']}").json()
    assert fetched["exercises"][0]["last_sets"] == [
        {"set_number": 1, "weight_kg": 52.5, "reps": 8, "duration_seconds": None}
    ]


def test_list_sessions_carries_sets_and_omits_last_sets_key(client):
    exercise_id = _exercise_ids(client, n=1)[0]
    session = _create_session(client, "2026-12-01", [exercise_id])
    assert _put_sets(
        client,
        session["id"],
        session["exercises"][0]["id"],
        [_set(55.0, 10, None, True)],
    ).status_code == 200

    listing = client.get("/api/sessions")
    assert listing.status_code == 200
    sessions = listing.json()
    assert len(sessions) == 1
    row = sessions[0]["exercises"][0]
    assert len(row["sets"]) == 1
    assert row["sets"][0]["weight_kg"] == 55.0
    assert row["sets"][0]["completed"] is True
    assert "last_sets" not in row


# ---------------------------------------------------------------- old backup
def test_backup_from_a_release_before_sets_passes_inspect_and_import(client, tmp_path):
    legacy = _legacy_backup(tmp_path / "legacy-v0.1.5.db")

    inspect = client.post(
        "/api/backup/inspect",
        content=legacy,
        headers={"Content-Type": "application/x-sqlite3"},
    )
    assert inspect.status_code == 200, inspect.text
    assert inspect.json()["incoming"]["sessions_count"] == 1
    assert inspect.json()["incoming"]["latest_session_date"] == "2026-11-20"

    imported = client.post(
        "/api/backup/import",
        content=legacy,
        headers={"Content-Type": "application/x-sqlite3"},
    )
    assert imported.status_code == 200, imported.text
    assert imported.json()["restored"]["sessions_count"] == 1

    conn = db.connect()
    try:
        assert "session_exercise_sets" in _table_names(conn)
        assert conn.execute("SELECT COUNT(*) FROM session_exercise_sets").fetchone()[0] == 0
    finally:
        conn.close()
    sessions = client.get("/api/sessions").json()
    assert [session["date"] for session in sessions] == ["2026-11-20"]
    assert sessions[0]["exercises"][0]["name"] == "Legacy Press"
    assert sessions[0]["exercises"][0]["sets"] == []
    detail = client.get(f"/api/sessions/{sessions[0]['id']}").json()
    assert detail["exercises"][0]["last_sets"] == []
    settings = client.get("/api/settings").json()
    assert settings["language"] == "uk"
    assert settings["per_group_count"] == 4
