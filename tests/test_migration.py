"""Migration tests: the exercise-library-import schema change on a pre-import database."""

from __future__ import annotations

import sqlite3

import pytest

from backend import db
from backend.seed import DAY_NAMES, EXERCISES, MUSCLE_GROUPS, STARTER_TEMPLATES

# The schema as shipped by v0.1.5: `muscle_groups.day` allows 1 and 2 only, and
# `exercises` has neither `name_en` nor `source_id`.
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


def _legacy_db(tmp_path):
    """Build a v0.1.5 database with one logged session and return (conn, session_id)."""
    conn = db.connect(tmp_path / "legacy.db")
    conn.executescript(LEGACY_SCHEMA)
    # Groups added after v0.1.5 did not exist here: `abs` arrived with the
    # curated import, `forearms` / `warmup` with 2026-12-13-exercise-library-expansion.
    legacy_groups = {group["id"] for group in MUSCLE_GROUPS if group["day"] != 0}
    for group in MUSCLE_GROUPS:
        if group["id"] not in legacy_groups:
            continue
        conn.execute(
            "INSERT INTO muscle_groups (id, name, day, optional, sort_order) VALUES (?, ?, ?, ?, ?)",
            (group["id"], group["name"], group["day"], 1 if group["optional"] else 0, group["sort_order"]),
        )
    for exercise in EXERCISES:
        if exercise["muscle_group_id"] not in legacy_groups:
            continue
        conn.execute(
            "INSERT INTO exercises (name, muscle_group_id, type, equipment, rep_range,"
            " rest_seconds, shoulder_safe, active, notes)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                exercise["name"],
                exercise["muscle_group_id"],
                exercise["type"],
                exercise["equipment"],
                exercise["rep_range"],
                exercise["rest_seconds"],
                1 if exercise["shoulder_safe"] else 0,
                1 if exercise["active"] else 0,
                exercise["notes"],
            ),
        )
    conn.execute("INSERT INTO settings (key, value) VALUES ('per_group_count', '4')")
    conn.execute(
        "INSERT INTO sessions (day, date, duration_minutes, calories)"
        " VALUES (1, '2026-11-20', 72, 510)"
    )
    session_id = conn.execute("SELECT id FROM sessions").fetchone()["id"]
    for position, name in enumerate(("Присідання зі штангою", "Тяга верхнього блока")):
        exercise_id = conn.execute(
            "SELECT id, muscle_group_id FROM exercises WHERE name = ?", (name,)
        ).fetchone()
        conn.execute(
            "INSERT INTO session_exercises"
            " (session_id, exercise_id, muscle_group_id, position, completed)"
            " VALUES (?, ?, ?, ?, ?)",
            (session_id, exercise_id["id"], exercise_id["muscle_group_id"], position, 1),
        )
    conn.commit()
    return conn, session_id


def test_migration_adds_english_name_and_source_id_columns(tmp_path):
    conn, _ = _legacy_db(tmp_path)
    db.init_db(conn)

    columns = {row["name"]: row for row in conn.execute("PRAGMA table_info(exercises)")}
    assert "name_en" in columns
    assert "source_id" in columns
    assert columns["name_en"]["notnull"] == 0  # existing rows keep NULL until imported

    conn.execute(
        "INSERT INTO exercises (name, muscle_group_id, type, equipment, rep_range,"
        " rest_seconds, source_id) VALUES ('Тест 1', 'abs', 'isolation', 'machine', '10-12', 60, 'SRC_1')"
    )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO exercises (name, muscle_group_id, type, equipment, rep_range,"
            " rest_seconds, source_id) VALUES ('Тест 2', 'abs', 'isolation', 'machine', '10-12', 60, 'SRC_1')"
        )
    conn.close()


def test_migration_preserves_sessions_and_seeded_rows(tmp_path):
    conn, session_id = _legacy_db(tmp_path)
    before = {
        row["name"]: row["id"] for row in conn.execute("SELECT id, name FROM exercises")
    }
    db.init_db(conn)

    after = {
        row["name"]: row["id"] for row in conn.execute("SELECT id, name FROM exercises")
    }
    # Every pre-existing row keeps its identity; the seed only *adds* the rows a
    # later release introduced — here the grip pool of
    # 2026-12-13-exercise-library-expansion.
    assert {name: after[name] for name in before} == before
    assert set(after) - set(before) == {
        "Вис на перекладині",
        "Фермерська ходьба",
        "Щипкове утримання диска",
        "Згинання зап'ястя (зворотний хват)",
    }

    logged = conn.execute(
        "SELECT s.date, s.duration_minutes, s.calories, COUNT(se.id) AS exercise_rows"
        " FROM sessions s JOIN session_exercises se ON se.session_id = s.id"
        " WHERE s.id = ? GROUP BY s.id",
        (session_id,),
    ).fetchone()
    assert logged["date"] == "2026-11-20"
    assert logged["duration_minutes"] == 72
    assert logged["calories"] == 510
    assert logged["exercise_rows"] == 2
    assert conn.execute("SELECT value FROM settings WHERE key = 'per_group_count'").fetchone()[0] == "4"
    conn.close()


def test_migration_keeps_group_rows_and_adds_the_abs_group(tmp_path):
    conn, _ = _legacy_db(tmp_path)
    db.init_db(conn)

    groups = {
        row["id"]: row
        for row in conn.execute("SELECT id, name, day, optional, sort_order FROM muscle_groups")
    }
    for group in MUSCLE_GROUPS:
        assert group["id"] in groups, group["id"]
        assert groups[group["id"]]["name"] == group["name"]
        assert groups[group["id"]]["day"] == group["day"]
        assert groups[group["id"]]["sort_order"] == group["sort_order"]
    assert groups["abs"]["name"] == "Прес"
    assert groups["abs"]["day"] == 0
    conn.close()


def test_migration_accepts_day_agnostic_groups_and_rejects_unknown_days(tmp_path):
    conn, _ = _legacy_db(tmp_path)
    db.init_db(conn)

    conn.execute(
        "INSERT INTO muscle_groups (id, name, day, optional, sort_order)"
        " VALUES ('mobility', 'Мобільність', 0, 1, 10)"
    )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO muscle_groups (id, name, day, optional, sort_order)"
            " VALUES ('bogus', 'Хиба', 3, 0, 11)"
        )
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    conn.close()


def test_migration_is_idempotent(tmp_path):
    conn, _ = _legacy_db(tmp_path)
    db.init_db(conn)
    first = (
        conn.execute("SELECT COUNT(*) FROM exercises").fetchone()[0],
        conn.execute("SELECT COUNT(*) FROM muscle_groups").fetchone()[0],
        conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'muscle_groups'"
        ).fetchone()[0],
    )

    assert db.migrate_schema(conn) == (False, False)
    db.init_db(conn)
    second = (
        conn.execute("SELECT COUNT(*) FROM exercises").fetchone()[0],
        conn.execute("SELECT COUNT(*) FROM muscle_groups").fetchone()[0],
        conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'muscle_groups'"
        ).fetchone()[0],
    )
    assert first == second
    conn.close()


# --------------------------------------------------------------------------- #
# body_weight (session-body-weight change)
# --------------------------------------------------------------------------- #
def _session_rows(conn) -> list[dict]:
    return [dict(row) for row in conn.execute("SELECT * FROM sessions ORDER BY id")]


def test_migration_adds_nullable_body_weight_to_sessions(tmp_path):
    conn, session_id = _legacy_db(tmp_path)
    db.init_db(conn)

    columns = {row["name"]: row for row in conn.execute("PRAGMA table_info(sessions)")}
    assert "body_weight" in columns
    assert columns["body_weight"]["type"] == "REAL"
    assert columns["body_weight"]["notnull"] == 0  # optional: existing rows read NULL

    logged = conn.execute(
        "SELECT day, date, duration_minutes, calories, body_weight FROM sessions WHERE id = ?",
        (session_id,),
    ).fetchone()
    assert (logged["day"], logged["date"], logged["duration_minutes"], logged["calories"]) == (
        1,
        "2026-11-20",
        72,
        510,
    )
    assert logged["body_weight"] is None
    conn.close()


def test_migration_preserves_existing_session_rows_exactly(tmp_path):
    """A user's logged sessions keep every pre-existing value; only new columns are added."""
    conn, _ = _legacy_db(tmp_path)
    before = _session_rows(conn)
    assert before  # the legacy database actually carries user data

    db.init_db(conn)
    after = _session_rows(conn)

    added = set(db.SESSION_COLUMNS)
    assert [{k: v for k, v in row.items() if k not in added} for row in after] == before
    assert [row["body_weight"] for row in after] == [None for _ in before]
    conn.close()


def test_migration_keeps_a_recorded_body_weight_and_rerun_is_a_no_op(tmp_path):
    conn, session_id = _legacy_db(tmp_path)
    db.init_db(conn)
    conn.execute("UPDATE sessions SET body_weight = 84.6 WHERE id = ?", (session_id,))
    conn.commit()

    assert db.migrate_schema(conn) == (False, False)
    columns = [row["name"] for row in conn.execute("PRAGMA table_info(sessions)")]
    assert columns.count("body_weight") == 1
    assert (
        conn.execute("SELECT body_weight FROM sessions WHERE id = ?", (session_id,)).fetchone()[0]
        == 84.6
    )
    conn.close()


# --------------------------------------------------------------------------- #
# session feedback (session-debrief change)
# --------------------------------------------------------------------------- #
def test_migration_adds_nullable_feedback_columns_to_sessions(tmp_path):
    """`feel_rating`, `discomfort` and `user_notes` arrive nullable; old rows keep NULL."""
    conn, session_id = _legacy_db(tmp_path)
    db.init_db(conn)

    columns = {row["name"]: row for row in conn.execute("PRAGMA table_info(sessions)")}
    expected = {"feel_rating": "INTEGER", "discomfort": "INTEGER", "user_notes": "TEXT"}
    for name, column_type in expected.items():
        assert name in columns, name
        assert columns[name]["type"] == column_type, name
        assert columns[name]["notnull"] == 0, name  # optional: existing rows read NULL

    logged = conn.execute(
        "SELECT feel_rating, discomfort, user_notes FROM sessions WHERE id = ?",
        (session_id,),
    ).fetchone()
    assert (logged["feel_rating"], logged["discomfort"], logged["user_notes"]) == (
        None,
        None,
        None,
    )
    conn.close()


def test_migration_keeps_recorded_feedback_and_rerun_is_a_no_op(tmp_path):
    conn, session_id = _legacy_db(tmp_path)
    db.init_db(conn)
    conn.execute(
        "UPDATE sessions SET feel_rating = 3, discomfort = 1, user_notes = ? WHERE id = ?",
        ("боліло переднє плече", session_id),
    )
    conn.commit()

    assert db.migrate_schema(conn) == (False, False)
    columns = [row["name"] for row in conn.execute("PRAGMA table_info(sessions)")]
    for name in ("feel_rating", "discomfort", "user_notes"):
        assert columns.count(name) == 1, name

    logged = conn.execute(
        "SELECT feel_rating, discomfort, user_notes FROM sessions WHERE id = ?",
        (session_id,),
    ).fetchone()
    assert (logged["feel_rating"], logged["discomfort"], logged["user_notes"]) == (
        3,
        1,
        "боліло переднє плече",
    )
    conn.close()


# --------------------------------------------------------------------------- #
# workout templates (workout-templates change)
# --------------------------------------------------------------------------- #
# The schema shipped by v0.1.31: `sessions.day` is still NOT NULL and checked to
# be 1 or 2, there is no template table and no template column. Written out in
# full on purpose — the upgrade must be proven against the shipped shape, not
# against the DDL this module is importing.
V0131_SCHEMA = """
CREATE TABLE muscle_groups (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    day         INTEGER NOT NULL CHECK (day IN (0, 1, 2)),
    optional    INTEGER NOT NULL DEFAULT 0 CHECK (optional IN (0, 1)),
    sort_order  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE exercises (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL UNIQUE,
    name_en         TEXT,
    muscle_group_id TEXT NOT NULL REFERENCES muscle_groups(id),
    type            TEXT NOT NULL CHECK (type IN ('compound', 'isolation')),
    equipment       TEXT NOT NULL CHECK (equipment IN ('barbell', 'dumbbell', 'machine', 'cable', 'bodyweight')),
    rep_range       TEXT NOT NULL,
    rest_seconds    INTEGER NOT NULL CHECK (rest_seconds > 0),
    shoulder_safe   INTEGER NOT NULL DEFAULT 1 CHECK (shoulder_safe IN (0, 1)),
    active          INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    notes           TEXT,
    source_id       TEXT UNIQUE,
    level           TEXT,
    secondary_muscles TEXT,
    instructions    TEXT,
    instructions_en TEXT,
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE sessions (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    day              INTEGER NOT NULL CHECK (day IN (1, 2)),
    date             TEXT NOT NULL,
    duration_minutes INTEGER,
    calories         INTEGER,
    body_weight      REAL,
    feel_rating      INTEGER,
    discomfort       INTEGER,
    user_notes       TEXT,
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

# (day, date, duration, calories, body_weight, feel_rating, discomfort, notes)
V0131_SESSIONS = [
    (1, "2026-11-03", 72, 510, 84.6, 3, 1, "боліло переднє плече"),
    (2, "2026-11-07", 65, 470, None, None, None, None),
    (1, "2026-11-10", None, None, 85.1, 4, 0, None),
]

SESSION_COLUMNS_V0131 = (
    "id, day, date, duration_minutes, calories, body_weight,"
    " feel_rating, discomfort, user_notes, created_at"
)


def _v0131_db(tmp_path, filename: str = "v0131.db"):
    """Build a v0.1.31 database with three logged sessions and their exercise rows."""
    conn = db.connect(tmp_path / filename)
    conn.executescript(V0131_SCHEMA)
    for group in MUSCLE_GROUPS:
        conn.execute(
            "INSERT INTO muscle_groups (id, name, day, optional, sort_order) VALUES (?, ?, ?, ?, ?)",
            (group["id"], group["name"], group["day"], 1 if group["optional"] else 0, group["sort_order"]),
        )
    for exercise in EXERCISES:
        conn.execute(
            "INSERT INTO exercises (name, muscle_group_id, type, equipment, rep_range,"
            " rest_seconds, shoulder_safe, active, notes)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                exercise["name"],
                exercise["muscle_group_id"],
                exercise["type"],
                exercise["equipment"],
                exercise["rep_range"],
                exercise["rest_seconds"],
                1 if exercise["shoulder_safe"] else 0,
                1 if exercise["active"] else 0,
                exercise["notes"],
            ),
        )
    conn.execute("INSERT INTO settings (key, value) VALUES ('per_group_count', '4')")
    for session in V0131_SESSIONS:
        conn.execute(
            "INSERT INTO sessions (day, date, duration_minutes, calories, body_weight,"
            " feel_rating, discomfort, user_notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            session,
        )
    # Two exercise rows per session, taken from the groups that day used.
    per_session = {
        1: ("Тяга верхнього блока", "Жим гантелей лежачи"),
        2: ("Присідання зі штангою", "Жим гантелей сидячи"),
        3: ("Тяга в тренажері", "Розведення гантелей лежачи"),
    }
    for position, session_id in enumerate(
        row["id"] for row in conn.execute("SELECT id FROM sessions ORDER BY id")
    ):
        for slot, name in enumerate(per_session[position + 1]):
            exercise = conn.execute(
                "SELECT id, muscle_group_id FROM exercises WHERE name = ?", (name,)
            ).fetchone()
            conn.execute(
                "INSERT INTO session_exercises"
                " (session_id, exercise_id, muscle_group_id, position, completed)"
                " VALUES (?, ?, ?, ?, ?)",
                (session_id, exercise["id"], exercise["muscle_group_id"], slot, 1 if slot == 0 else 0),
            )
    conn.commit()
    return conn


def _v0131_rows(conn) -> dict:
    return {
        "sessions": [
            dict(row)
            for row in conn.execute(f"SELECT {SESSION_COLUMNS_V0131} FROM sessions ORDER BY id")
        ],
        "exercise_rows": [
            dict(row)
            for row in conn.execute(
                "SELECT id, session_id, exercise_id, muscle_group_id, position, completed,"
                " completed_at FROM session_exercises ORDER BY id"
            )
        ],
        "exercise_ids": {
            row["name"]: row["id"] for row in conn.execute("SELECT id, name FROM exercises")
        },
    }


def _starter_ids(conn) -> dict[str, int]:
    return {
        row["name"]: row["id"]
        for row in conn.execute("SELECT id, name FROM workout_templates")
    }


@pytest.mark.parametrize("starter", STARTER_TEMPLATES, ids=[t["name"] for t in STARTER_TEMPLATES])
def test_v0131_upgrade_adds_the_template_tables_and_columns(tmp_path, starter):
    conn = _v0131_db(tmp_path)
    db.init_db(conn)

    tables = {
        row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    assert {"workout_templates", "workout_template_groups"} <= tables

    columns = {row["name"]: row for row in conn.execute("PRAGMA table_info(sessions)")}
    assert columns["template_id"]["notnull"] == 0
    assert columns["template_name"]["notnull"] == 0
    assert columns["day"]["notnull"] == 0  # relaxed by the rebuild

    seeded = conn.execute(
        "SELECT id, sort_order FROM workout_templates WHERE name = ?", (starter["name"],)
    ).fetchone()
    assert seeded is not None
    assert seeded["sort_order"] == starter["sort_order"]
    groups = conn.execute(
        "SELECT muscle_group_id, position, exercise_count FROM workout_template_groups"
        " WHERE template_id = ? ORDER BY position",
        (seeded["id"],),
    ).fetchall()
    assert [(g["muscle_group_id"], g["exercise_count"]) for g in groups] == [
        (g["muscle_group_id"], g["exercise_count"]) for g in starter["groups"]
    ]
    assert [g["position"] for g in groups] == list(range(len(starter["groups"])))
    conn.close()


def test_v0131_upgrade_keeps_every_session_value_and_exercise_row(tmp_path):
    """Nothing but the two new columns changes: same ids, metrics, feedback, rows."""
    conn = _v0131_db(tmp_path)
    before = _v0131_rows(conn)

    db.init_db(conn)
    after = _v0131_rows(conn)

    assert after["sessions"] == before["sessions"]
    assert after["exercise_rows"] == before["exercise_rows"]
    assert after["exercise_ids"] == before["exercise_ids"]


def test_v0131_upgrade_backfills_each_session_with_its_starter_label(tmp_path):
    conn = _v0131_db(tmp_path)
    db.init_db(conn)

    starters = _starter_ids(conn)
    rows = list(conn.execute("SELECT id, day, template_id, template_name FROM sessions ORDER BY id"))
    assert [row["template_name"] for row in rows] == [DAY_NAMES[row["day"]] for row in rows]
    by_name = {template["name"]: template["day"] for template in STARTER_TEMPLATES}
    for row in rows:
        expected = next(
            starters[name] for name, day in by_name.items() if day == row["day"]
        )
        assert row["template_id"] == expected
    conn.close()


def test_v0131_upgrade_seeds_both_starters_once_and_is_idempotent(tmp_path):
    conn = _v0131_db(tmp_path)
    db.init_db(conn)
    first = {
        "templates": [dict(row) for row in conn.execute("SELECT id, name, sort_order FROM workout_templates ORDER BY id")],
        "groups": [dict(row) for row in conn.execute("SELECT * FROM workout_template_groups ORDER BY template_id, position")],
        "sessions": _v0131_rows(conn)["sessions"],
        "ddl": conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'sessions'"
        ).fetchone()[0],
    }
    assert len(first["templates"]) == len(STARTER_TEMPLATES) == 2
    assert conn.execute(
        "SELECT value FROM settings WHERE key = 'templates_seeded'"
    ).fetchone()[0] == "1"

    db.init_db(conn)  # a restart, not a fresh database
    second = {
        "templates": [dict(row) for row in conn.execute("SELECT id, name, sort_order FROM workout_templates ORDER BY id")],
        "groups": [dict(row) for row in conn.execute("SELECT * FROM workout_template_groups ORDER BY template_id, position")],
        "sessions": _v0131_rows(conn)["sessions"],
        "ddl": conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'sessions'"
        ).fetchone()[0],
    }
    assert first == second
    assert db.seed_templates(conn) == 0
    conn.close()


def test_starter_templates_and_their_flag_share_one_transaction(tmp_path):
    """A rollback before commit leaves neither the starters nor `templates_seeded`."""
    conn = db.connect(tmp_path / "atomic.db")
    conn.executescript(db.SCHEMA)
    # `seed()` writes every migrated exercise column (measure included), and
    # `init_db` always migrates before it seeds — do the same here.
    db.migrate_schema(conn)
    db.seed(conn)
    conn.commit()

    assert db.seed_templates(conn) == 2
    conn.rollback()

    assert conn.execute("SELECT COUNT(*) FROM workout_templates").fetchone()[0] == 0
    assert conn.execute(
        "SELECT COUNT(*) FROM settings WHERE key = 'templates_seeded'"
    ).fetchone()[0] == 0

    assert db.seed_templates(conn) == 2
    conn.commit()
    assert conn.execute("SELECT COUNT(*) FROM workout_templates").fetchone()[0] == 2
    assert conn.execute(
        "SELECT COUNT(*) FROM settings WHERE key = 'templates_seeded'"
    ).fetchone()[0] == 1
    conn.close()


def test_deleted_starter_template_stays_deleted_after_a_reopen(tmp_path):
    conn = _v0131_db(tmp_path)
    db.init_db(conn)
    starter = conn.execute(
        "SELECT id FROM workout_templates WHERE name = ?", (STARTER_TEMPLATES[0]["name"],)
    ).fetchone()["id"]
    conn.execute("DELETE FROM workout_templates WHERE id = ?", (starter,))
    conn.commit()
    conn.close()

    reopened = db.connect(tmp_path / "v0131.db")
    try:
        db.init_db(reopened)
        remaining = [
            row["name"] for row in reopened.execute("SELECT name FROM workout_templates")
        ]
        assert remaining == [STARTER_TEMPLATES[1]["name"]]
        # The deleted starter's sessions keep their label, only the pointer is gone.
        assert reopened.execute(
            "SELECT COUNT(*) FROM sessions WHERE template_id IS NULL AND template_name IS NOT NULL"
        ).fetchone()[0] == 2
    finally:
        reopened.close()


def test_deleting_every_template_stays_possible_across_a_restart(tmp_path):
    conn = _v0131_db(tmp_path)
    db.init_db(conn)
    conn.execute("DELETE FROM workout_templates")
    conn.commit()
    conn.close()

    reopened = db.connect(tmp_path / "v0131.db")
    try:
        db.init_db(reopened)
        assert reopened.execute("SELECT COUNT(*) FROM workout_templates").fetchone()[0] == 0
    finally:
        reopened.close()


def test_deleted_template_nulls_the_session_pointer_and_keeps_the_name(tmp_path):
    """`ON DELETE SET NULL` survives the table rebuild (the pointer, never the label)."""
    conn = _v0131_db(tmp_path)
    db.init_db(conn)
    template_id = conn.execute("SELECT id FROM workout_templates ORDER BY sort_order").fetchone()[0]
    conn.execute("DELETE FROM workout_templates WHERE id = ?", (template_id,))
    conn.commit()

    rows = list(conn.execute("SELECT template_id, template_name FROM sessions WHERE day = 1"))
    assert rows
    assert all(row["template_id"] is None for row in rows)
    assert all(row["template_name"] == DAY_NAMES[1] for row in rows)
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    conn.close()


def test_upgraded_sessions_accept_a_null_day_and_still_refuse_unknown_ones(tmp_path):
    conn = _v0131_db(tmp_path)
    db.init_db(conn)

    conn.execute("INSERT INTO sessions (day, date) VALUES (NULL, '2026-12-01')")
    conn.commit()
    row = conn.execute(
        "SELECT id, day FROM sessions WHERE day IS NULL"
    ).fetchone()
    assert row["day"] is None
    # The rebuild keeps the AUTOINCREMENT counter: a new session never reuses an id.
    assert row["id"] > max(s["id"] for s in conn.execute("SELECT id FROM sessions WHERE day IS NOT NULL"))

    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO sessions (day, date) VALUES (3, '2026-12-02')")
    conn.close()


def test_upgraded_database_keeps_the_sessions_index_and_foreign_keys(tmp_path):
    conn = _v0131_db(tmp_path)
    db.init_db(conn)

    indexes = {
        row["name"] for row in conn.execute("PRAGMA index_list(sessions)")
    }
    assert "idx_sessions_day_date" in indexes
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    conn.close()


def test_fresh_and_upgraded_databases_share_the_same_schema_shape(tmp_path):
    """The migrated table is not a second, drifting shape of the same table."""
    upgraded = _v0131_db(tmp_path, "upgraded.db")
    db.init_db(upgraded)
    fresh = db.connect(tmp_path / "fresh.db")
    db.init_db(fresh)

    def shape(conn) -> dict:
        return {
            "columns": [
                (row["name"], row["type"], row["notnull"], row["dflt_value"])
                for row in conn.execute("PRAGMA table_info(sessions)")
            ],
            "foreign_keys": [
                tuple(row) for row in conn.execute("PRAGMA foreign_key_list(sessions)")
            ],
            "indexes": sorted(row["name"] for row in conn.execute("PRAGMA index_list(sessions)")),
            "template_columns": [
                (row["name"], row["type"], row["notnull"], row["dflt_value"])
                for row in conn.execute("PRAGMA table_info(workout_template_groups)")
            ],
            "tables": sorted(
                row["name"]
                for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            ),
        }

    assert shape(upgraded) == shape(fresh)
    upgraded.close()
    fresh.close()

