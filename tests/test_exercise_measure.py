"""The measurement axis (`measure`) — §1 of `2026-12-13-exercise-library-expansion`.

Three contracts, one each:

* `exercises.measure` is `reps` or `seconds`, NOT NULL with the default `reps`,
  added by the `EXERCISE_COLUMNS` walk — so an upgraded database needs **no
  backfill** and every pre-existing row reads `reps`, never NULL;
* the seed INSERT carries the definition's `measure` (absent means `reps`);
* every exercise payload — draft, picker/catalogue, session — carries the stored
  value next to `rep_range`, and the session payload gains **only** that key.

The `seconds` rows themselves arrive in the data sections of the change; here the
axis is proved with a hand-written row so §1 stands on its own.
"""

from __future__ import annotations

import inspect
import sqlite3
from pathlib import Path

from backend import db, generator
from backend.seed import EXERCISES, MUSCLE_GROUPS

# The pre-change seed INSERT, pinned: `v0.1.42` wrote these thirteen columns and
# the table had no `measure`. A database built by it is the "upgraded" fixture.
PRE_CHANGE_SEED_INSERT = (
    "INSERT INTO exercises"
    " (name, muscle_group_id, type, equipment, rep_range, rest_seconds, shoulder_safe,"
    "  knee_safe, lower_back_safe, elbow_wrist_safe, active, notes, level)"
    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
)

# The session row keys, in order: `measure` sits after `rep_range`;
# `has_custom_photos` / `photo_updated_at` arrive from
# `2026-12-23-custom-exercise-photos` immediately after `source_id`;
# `instructions_en` is the additive key from `2026-12-16-session-instructions-en`
# and sits immediately after `instructions`. Nothing else may move.
PRE_CHANGE_SESSION_ROW_KEYS = [
    "id",
    "exercise_id",
    "name",
    "name_en",
    "source_id",
    "has_custom_photos",
    "photo_updated_at",
    "muscle_group_id",
    "muscle_group_name",
    "type",
    "equipment",
    "level",
    "rep_range",
    "rest_seconds",
    "shoulder_safe",
    "risk_zones",
    "notes",
    "notes_en",
    "instructions",
    "instructions_en",
    "position",
    "completed",
    "completed_at",
]


def _fresh_library(path: Path) -> sqlite3.Connection:
    conn = db.connect(path)
    db.init_db(conn)
    return conn


def _build_with_previous_code(path: Path) -> sqlite3.Connection:
    """A library as `v0.1.42` built it: the schema is unchanged, the seed INSERT lacks `measure`."""
    conn = db.connect(path)
    # `db.SCHEMA` still creates `exercises` without `measure` — this change
    # deliberately leaves it alone and lets `EXERCISE_COLUMNS` migrate the table.
    conn.executescript(db.SCHEMA)
    for group in MUSCLE_GROUPS:
        conn.execute(
            "INSERT OR IGNORE INTO muscle_groups (id, name, day, optional, sort_order)"
            " VALUES (?, ?, ?, ?, ?)",
            (group["id"], group["name"], group["day"], 1 if group["optional"] else 0, group["sort_order"]),
        )
    for exercise in EXERCISES:
        conn.execute(
            PRE_CHANGE_SEED_INSERT,
            (
                exercise["name"],
                exercise["muscle_group_id"],
                exercise["type"],
                exercise["equipment"],
                exercise["rep_range"],
                exercise["rest_seconds"],
                1 if exercise.get("shoulder_safe", True) else 0,
                1 if exercise.get("knee_safe", True) else 0,
                1 if exercise.get("lower_back_safe", True) else 0,
                1 if exercise.get("elbow_wrist_safe", True) else 0,
                1 if exercise.get("active", True) else 0,
                exercise.get("notes"),
                exercise.get("level"),
            ),
        )
    conn.commit()
    return conn


def _columns(conn: sqlite3.Connection) -> dict[str, sqlite3.Row]:
    return {row["name"]: row for row in conn.execute("PRAGMA table_info(exercises)")}


def _measure_distribution(conn: sqlite3.Connection) -> dict[str, int]:
    return {
        row["measure"]: row["n"]
        for row in conn.execute("SELECT measure, COUNT(*) AS n FROM exercises GROUP BY measure")
    }


def _null_measures(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM exercises WHERE measure IS NULL").fetchone()[0]


def _seconds_row(conn: sqlite3.Connection) -> int:
    """Store a duration range on one seeded row and return its id.

    The pinned `seconds` rows land in the data sections; §1 only has to prove the
    stored value travels through every payload.
    """
    row = conn.execute(
        "SELECT id FROM exercises WHERE source_id IS NULL ORDER BY id LIMIT 1"
    ).fetchone()
    assert row is not None
    conn.execute(
        "UPDATE exercises SET measure = 'seconds', rep_range = '30-45' WHERE id = ?", (row["id"],)
    )
    conn.commit()
    return row["id"]


def _log_session(client, exercise_ids: list[int]) -> dict:
    created = client.post(
        "/api/sessions",
        json={"date": "2026-12-13", "exercises": [{"exercise_id": i} for i in exercise_ids]},
    )
    assert created.status_code == 201, created.text
    return created.json()


# ---------------------------------------------------- §1.1 the column and default
def test_a_fresh_database_defaults_to_reps_and_keeps_the_pinned_seconds_rows(tmp_path):
    conn = _fresh_library(tmp_path / "fresh.db")
    try:
        column = _columns(conn)["measure"]
        assert column["type"] == "TEXT"
        assert column["notnull"] == 1
        assert column["dflt_value"] == "'reps'"

        assert conn.execute("SELECT COUNT(*) FROM exercises").fetchone()[0] == len(EXERCISES) == 69
        assert _null_measures(conn) == 0
        # §2 declares three holds in seconds (`20-40`, `40-60`, `20-40`); every
        # other seed row takes the column default.
        assert _measure_distribution(conn) == {"reps": 66, "seconds": 3}
    finally:
        conn.close()


def test_the_column_rejects_a_measure_outside_reps_and_seconds(tmp_path):
    conn = _fresh_library(tmp_path / "fresh.db")
    try:
        exercise_id = conn.execute("SELECT id FROM exercises LIMIT 1").fetchone()["id"]
        try:
            conn.execute("UPDATE exercises SET measure = 'minutes' WHERE id = ?", (exercise_id,))
        except sqlite3.IntegrityError:
            pass
        else:  # pragma: no cover - a silent accept is the failure
            raise AssertionError("the CHECK constraint accepted measure = 'minutes'")
        assert conn.execute(
            "SELECT measure FROM exercises WHERE id = ?", (exercise_id,)
        ).fetchone()["measure"] == "reps"
    finally:
        conn.close()


# ------------------------------------------------------- §1.2 the seed INSERT
def test_the_seed_insert_stores_a_declared_seconds_measure(tmp_path, monkeypatch):
    """`seed()` reads `ex["measure"]`, so a hold seeds as `seconds` before the data cards land."""
    hold = {
        "name": "Вис на перекладині (тест)",
        "legacy_name": "Test hang",
        "muscle_group_id": "back",
        "type": "isolation",
        "equipment": "bodyweight",
        "rep_range": "20-40",
        "measure": "seconds",
        "rest_seconds": 60,
    }
    monkeypatch.setattr(db, "EXERCISES", [hold])
    conn = _fresh_library(tmp_path / "seed.db")
    try:
        row = conn.execute(
            "SELECT measure, rep_range FROM exercises WHERE name = ?", (hold["name"],)
        ).fetchone()
        assert row["measure"] == "seconds"
        assert row["rep_range"] == "20-40"
    finally:
        conn.close()


# ------------------------------------------------------- §1.1 the upgrade path
def test_an_upgraded_database_gets_reps_from_the_column_default_with_no_backfill(tmp_path):
    conn = _build_with_previous_code(tmp_path / "upgraded.db")
    try:
        assert "measure" not in _columns(conn)
        before = [
            (row["id"], row["name"])
            for row in conn.execute("SELECT id, name FROM exercises ORDER BY id")
        ]
        assert len(before) == 69

        db.init_db(conn)

        column = _columns(conn)["measure"]
        assert column["notnull"] == 1
        assert column["dflt_value"] == "'reps'"
        assert _null_measures(conn) == 0
        # Built by the pre-change INSERT, every row — including the three holds
        # §2 declares in seconds — reads the column default: the seed does not
        # rewrite a row that already exists (INSERT OR IGNORE).
        assert _measure_distribution(conn) == {"reps": 69}
        # The rows themselves are untouched: same ids, same names, same count.
        assert [
            (row["id"], row["name"])
            for row in conn.execute("SELECT id, name FROM exercises ORDER BY id")
        ] == before

        # No repair function writes the value: it arrives with `ALTER TABLE`.
        for repair in (db.backfill_seed_levels, db.backfill_risk_zones):
            assert "measure" not in inspect.getsource(repair), repair.__name__
    finally:
        conn.close()


# ------------------------------------------- §1.3 draft / picker / catalogue payloads
def test_every_catalogue_and_picker_payload_carries_the_measure(client):
    conn = db.connect()
    try:
        seconds_id = _seconds_row(conn)
    finally:
        conn.close()

    library = client.get("/api/exercises")
    assert library.status_code == 200
    rows = library.json()
    assert rows, "the library payload is empty"
    assert all(row["measure"] in {"reps", "seconds"} for row in rows)
    seconds = next(row for row in rows if row["id"] == seconds_id)
    assert seconds["measure"] == "seconds"

    # The picker reads the same endpoint with a group filter.
    picked = client.get("/api/exercises", params={"group": seconds["muscle_group_id"]}).json()
    assert picked
    assert all(row["measure"] in {"reps", "seconds"} for row in picked)

    detail = client.get(f"/api/exercises/{seconds_id}").json()
    assert detail["measure"] == "seconds"


def test_the_draft_payload_carries_the_measure_on_every_row(client):
    from conftest import starter_selection

    response = client.post(
        "/api/workouts/generate", json={**starter_selection(client, 1), "seed": 7}
    )
    assert response.status_code == 200, response.text
    workout = response.json()

    exercises = [exercise for group in workout["groups"] for exercise in group["exercises"]]
    assert exercises
    assert all(exercise["measure"] in {"reps", "seconds"} for exercise in exercises)


def test_serialize_exercise_reads_the_stored_value_not_a_constant(tmp_path):
    conn = _fresh_library(tmp_path / "fresh.db")
    try:
        seconds_id = _seconds_row(conn)
        row = conn.execute("SELECT * FROM exercises WHERE id = ?", (seconds_id,)).fetchone()
        payload = generator.serialize_exercise(dict(row))
        assert payload["measure"] == "seconds"
        assert list(payload).index("measure") == list(payload).index("rep_range") + 1
    finally:
        conn.close()


# ------------------------------------------------------- §1.4 session payload
def test_the_session_payload_gains_only_the_measure_key(client):
    """Re-run the pre-change SELECT and dict build: every other field is identical.

    `notes_en` arrived with the bilingual-ui data layer and is included on both
    sides here. `instructions_en` arrived later with
    `2026-12-16-session-instructions-en`; it is stripped alongside `measure` for
    the equality check and pinned immediately after `instructions` in the key
    order, so the test still proves no pre-existing field was renamed, reordered
    or dropped. `sets` and `last_sets` arrived last with
    `2026-12-22-session-set-tracking` and are pinned at the end of the row.
    """
    library = client.get("/api/exercises").json()
    hand_seeded = next(ex for ex in library if ex["source_id"] is None)
    curated = next(ex for ex in library if ex["source_id"] == "Crunches")
    session = _log_session(client, [hand_seeded["id"], curated["id"]])

    payload = client.get(f"/api/sessions/{session['id']}").json()
    assert payload["exercises"]
    for row in payload["exercises"]:
        expected_keys = list(PRE_CHANGE_SESSION_ROW_KEYS)
        expected_keys.insert(expected_keys.index("rep_range") + 1, "measure")
        assert list(row) == expected_keys + ["sets", "last_sets"]
        assert list(row).index("measure") == list(row).index("rep_range") + 1
        assert list(row).index("instructions_en") == list(row).index("instructions") + 1

    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT se.id, se.exercise_id, se.muscle_group_id, se.position, se.completed,"
            " se.completed_at, e.name, e.name_en, e.source_id, e.type, e.equipment, e.level,"
            " e.rep_range, e.rest_seconds,"
            " e.shoulder_safe, e.knee_safe, e.lower_back_safe, e.elbow_wrist_safe,"
            " e.notes, e.notes_en, g.name AS muscle_group_name, e.instructions"
            " FROM session_exercises se"
            " JOIN exercises e ON e.id = se.exercise_id"
            " JOIN muscle_groups g ON g.id = se.muscle_group_id"
            " WHERE se.session_id = ? ORDER BY se.position, se.id",
            (session["id"],),
        ).fetchall()
    finally:
        conn.close()

    from backend.main import _stored_steps
    from backend.zones import risk_zones

    before = [
        {
            "id": row["id"],
            "exercise_id": row["exercise_id"],
            "name": row["name"],
            "name_en": row["name_en"],
            "source_id": row["source_id"],
            "muscle_group_id": row["muscle_group_id"],
            "muscle_group_name": row["muscle_group_name"],
            "type": row["type"],
            "equipment": row["equipment"],
            "level": row["level"],
            "rep_range": row["rep_range"],
            "rest_seconds": row["rest_seconds"],
            "shoulder_safe": bool(row["shoulder_safe"]),
            "risk_zones": risk_zones(row),
            "notes": row["notes"],
            "notes_en": row["notes_en"],
            "instructions": _stored_steps(row["instructions"]),
            "position": row["position"],
            "completed": bool(row["completed"]),
            "completed_at": row["completed_at"],
        }
        for row in rows
    ]

    after = [
        {
            key: value
            for key, value in row.items()
            if key
            not in {
                "measure",
                "instructions_en",
                "has_custom_photos",
                "photo_updated_at",
                "sets",
                "last_sets",
            }
        }
        for row in payload["exercises"]
    ]
    assert after == before
    # Not merely equal — the same keys in the same order, with `measure`,
    # `instructions_en` and the later additive `sets` / `last_sets` the only
    # extras (so no pre-existing field was renamed, reordered or dropped).
    assert [list(row) for row in after] == [list(row) for row in before]
    assert [set(row) - set(expected) for row, expected in zip(payload["exercises"], before)] == [
        {"measure", "instructions_en", "has_custom_photos", "photo_updated_at", "sets", "last_sets"}
    ] * len(before)
    assert [row["position"] for row in payload["exercises"]] == [row["position"] for row in before]


def test_the_session_payload_reports_seconds_for_a_duration_row(client):
    library = client.get("/api/exercises").json()
    target = next(ex for ex in library if ex["measure"] == "reps" and ex["source_id"] is None)
    conn = db.connect()
    try:
        conn.execute(
            "UPDATE exercises SET measure = 'seconds', rep_range = '20-40' WHERE id = ?",
            (target["id"],),
        )
        conn.commit()
    finally:
        conn.close()

    session = _log_session(client, [target["id"]])
    reloaded = client.get(f"/api/sessions/{session['id']}").json()
    row = next(ex for ex in reloaded["exercises"] if ex["exercise_id"] == target["id"])
    assert row["measure"] == "seconds"
    assert row["rep_range"] == "20-40"
