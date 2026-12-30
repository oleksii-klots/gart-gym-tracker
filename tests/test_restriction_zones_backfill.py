"""Schema, curated zone tagging and the one-time backfill (§2 of restriction-zones).

The fixture is a v0.1.34-shaped database — the shape production ran before this
change: 340 exercises (62 seeded, 277 curated, 1 user row), 5 sessions, two
starter templates, and no `knee_safe` / `lower_back_safe` / `elbow_wrist_safe` /
`restrictions` columns. Every test upgrades it with the real `db.init_db`.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend import db
from backend.seed import (
    DAY_NAMES,
    EXERCISES,
    MUSCLE_GROUPS,
    RISK_ZONES_BACKFILLED_KEY,
    RISK_ZONE_TAGS,
    STARTER_TEMPLATES,
)
from scripts.import_exercises import ImportAborted, import_exercises, validate_manifest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = PROJECT_ROOT / "scripts" / "fedb" / "import_manifest.json"
UA_NAMES_PATH = PROJECT_ROOT / "scripts" / "fedb" / "ua_names.json"
DATASET_PATH = PROJECT_ROOT / "scripts" / "fedb" / "exercises.json"

ZONE_COLUMNS = {
    "knee": "knee_safe",
    "lower_back": "lower_back_safe",
    "elbow_wrist": "elbow_wrist_safe",
}
# Applied counts from `tagging-decisions.md`'s row-level decisions:
# knee = 23 settled + 3 leg extension / step-up rows;
# lower_back = 26 settled + Front Squat + Hyperextension (both explicit "yes"
# resolutions in the conflict table, which the summary column counts only as the
# Front Squat); elbow_wrist = 27 settled, every conflict resolved "no", plus the
# hand-seeded reverse wrist curl of 2026-12-13-exercise-library-expansion (its
# flag comes from the seed definition, not from this backfill).
# §3 of that change added six tagged rows to the map; a v0.1.34 database holds
# none of them, so they do not move these counts (see `NEW_CURATED_IDS`).
APPLIED_COUNTS = {"knee": 26, "lower_back": 28, "elbow_wrist": 28}

# The three rows §2 adds so `quads × Коліно` reaches the required depth of 6.
NEW_QUADS_ROWS = {
    "Присід біля стіни": {
        "legacy_name": "Wall sit",
        "type": "isolation",
        "equipment": "bodyweight",
        "rep_range": "30-45 с",
        "rest_seconds": 60,
        "notes": "Ізометрія: коліно під статичним, а не динамічним навантаженням",
    },
    "Термінальна екстензія коліна": {
        "legacy_name": "Terminal knee extension",
        "type": "isolation",
        "equipment": "cable",
        "rep_range": "12-15",
        "rest_seconds": 45,
        "notes": "Реабілітаційна: коротка амплітуда, легкий опір",
    },
    "Жим ногами (укорочена амплітуда)": {
        "legacy_name": "Leg press, short range",
        "type": "compound",
        "equipment": "machine",
        "rep_range": "10-12",
        "rest_seconds": 90,
        "notes": "Обмежена амплітуда: без глибокого згинання коліна",
    },
}

# The four grip rows of 2026-12-13-exercise-library-expansion did not exist in
# v0.1.34 either: neither their two groups nor the rows themselves.
NEW_POOL_GROUPS = {"forearms", "warmup"}

# The rows the curated import appends in §3 of 2026-12-13-exercise-library-
# expansion (three expert, sixteen mobility). A v0.1.34 database holds none of
# them, so the fixture leaves them out — the upgrade path is what this file tests,
# and the mobility rows' group (`warmup`) does not exist in that schema either.
NEW_CURATED_IDS = frozenset(
    {
        "Front_Barbell_Squat",
        "Hanging_Leg_Raise",
        "Barbell_Ab_Rollout_-_On_Knees",
        "90_90_Hamstring",
        "All_Fours_Quad_Stretch",
        "Front_Leg_Raises",
        "Groiners",
        "Hip_Circles_prone",
        "Inchworm",
        "Knee_Circles",
        "Lower_Back_Curl",
        "Rear_Leg_Raises",
        "Scissor_Kick",
        "Side_Leg_Raises",
        "Standing_Hip_Circles",
        "Stomach_Vacuum",
        "Superman",
        "Toe_Touchers",
        "Wrist_Circles",
    }
)

# The schema v0.1.34 shipped: templates and the nullable session day are present,
# the three zone flags and `sessions.restrictions` are not.
V0134_SCHEMA = """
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

CREATE INDEX idx_exercises_group ON exercises(muscle_group_id, active);

CREATE TABLE workout_templates (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    sort_order  INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE workout_template_groups (
    template_id     INTEGER NOT NULL REFERENCES workout_templates(id) ON DELETE CASCADE,
    muscle_group_id TEXT NOT NULL REFERENCES muscle_groups(id),
    position        INTEGER NOT NULL,
    exercise_count  INTEGER CHECK (exercise_count IS NULL OR exercise_count BETWEEN 1 AND 4),
    PRIMARY KEY (template_id, muscle_group_id)
);

CREATE TABLE sessions (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    day              INTEGER CHECK (day IS NULL OR day IN (1, 2)),
    date             TEXT NOT NULL,
    duration_minutes INTEGER,
    calories         INTEGER,
    body_weight      REAL,
    feel_rating      INTEGER,
    discomfort       INTEGER,
    user_notes       TEXT,
    template_id      INTEGER REFERENCES workout_templates(id) ON DELETE SET NULL,
    template_name    TEXT,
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

EXERCISE_COLUMNS_V0134 = (
    "id, name, name_en, muscle_group_id, type, equipment, rep_range, rest_seconds,"
    " shoulder_safe, active, notes, source_id, level, secondary_muscles,"
    " instructions, instructions_en"
)
SESSION_COLUMNS_V0134 = (
    "id, day, date, duration_minutes, calories, body_weight, feel_rating, discomfort,"
    " user_notes, template_id, template_name"
)
# (day, date, duration, calories, body_weight, feel_rating, discomfort, notes)
V0134_SESSIONS = [
    (1, "2026-11-03", 72, 510, 84.6, 3, 1, "боліло переднє плече"),
    (2, "2026-11-07", 65, 470, None, None, None, None),
    (1, "2026-11-10", None, None, 85.1, 4, 0, None),
    (2, "2026-11-14", 58, 455, 84.9, 5, 0, "легко"),
    (None, "2026-11-18", 40, 300, None, None, None, "свій день"),
]


def _manifest_and_names() -> tuple[list[dict], dict[str, str]]:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    ua_names = json.loads(UA_NAMES_PATH.read_text(encoding="utf-8"))
    return manifest, ua_names


def _v0134_db(tmp_path, filename: str = "v0134.db"):
    """Build the production shape v0.1.34 runs on: 340 exercises, 5 sessions."""
    conn = db.connect(tmp_path / filename)
    conn.executescript(V0134_SCHEMA)

    for group in MUSCLE_GROUPS:
        if group["id"] in NEW_POOL_GROUPS:
            continue
        conn.execute(
            "INSERT INTO muscle_groups (id, name, day, optional, sort_order)"
            " VALUES (?, ?, ?, ?, ?)",
            (group["id"], group["name"], group["day"], 1 if group["optional"] else 0,
             group["sort_order"]),
        )

    # The 62 seeded rows v0.1.34 shipped (the three §2 rows and the four grip rows
    # did not exist yet).
    for exercise in EXERCISES:
        if exercise["name"] in NEW_QUADS_ROWS:
            continue
        if exercise["muscle_group_id"] in NEW_POOL_GROUPS:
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

    # The 277 curated rows v0.1.34's library held, and one user-created row.
    manifest, ua_names = _manifest_and_names()
    template_ids: dict[int, int] = {}
    for template in STARTER_TEMPLATES:
        cursor = conn.execute(
            "INSERT INTO workout_templates (name, sort_order) VALUES (?, ?)",
            (template["name"], template["sort_order"]),
        )
        template_id = cursor.lastrowid
        assert template_id is not None
        for position, group in enumerate(template["groups"]):
            conn.execute(
                "INSERT INTO workout_template_groups"
                " (template_id, muscle_group_id, position, exercise_count)"
                " VALUES (?, ?, ?, ?)",
                (template_id, group["muscle_group_id"], position, group["exercise_count"]),
            )
        template_ids[template["day"]] = template_id
    conn.execute(
        "INSERT INTO settings (key, value) VALUES ('templates_seeded', '1')"
    )

    for item in manifest:
        if item["source_id"] in NEW_CURATED_IDS:
            continue
        conn.execute(
            "INSERT INTO exercises (name, name_en, source_id, muscle_group_id, type,"
            " equipment, rep_range, rest_seconds, shoulder_safe, active, level)"
            " VALUES (?, ?, ?, ?, ?, ?, '8-12', 90, ?, 1, ?)",
            (
                ua_names[item["source_id"]].strip(),
                item["name_en"],
                item["source_id"],
                item["muscle_group_id"],
                item["type"],
                item["equipment"],
                0 if item["shoulder_risk"] else 1,
                item["level"],
            ),
        )
    conn.execute(
        "INSERT INTO exercises (name, muscle_group_id, type, equipment, rep_range,"
        " rest_seconds, active) VALUES ('Моя вправа', 'back', 'compound', 'machine',"
        " '10-12', 90, 1)"
    )

    conn.execute("INSERT INTO settings (key, value) VALUES ('per_group_count', '4')")
    for session in V0134_SESSIONS:
        day = session[0]
        template_id = template_ids.get(day)
        conn.execute(
            "INSERT INTO sessions (day, date, duration_minutes, calories, body_weight,"
            " feel_rating, discomfort, user_notes, template_id, template_name)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            session + (template_id, DAY_NAMES.get(day)),
        )
    for index, session_id in enumerate(
        row["id"] for row in conn.execute("SELECT id FROM sessions ORDER BY id")
    ):
        for slot, name in enumerate(("Тяга верхнього блока", "Присідання зі штангою")):
            exercise = conn.execute(
                "SELECT id, muscle_group_id FROM exercises WHERE name = ?", (name,)
            ).fetchone()
            conn.execute(
                "INSERT INTO session_exercises"
                " (session_id, exercise_id, muscle_group_id, position, completed)"
                " VALUES (?, ?, ?, ?, ?)",
                (session_id, exercise["id"], exercise["muscle_group_id"], slot,
                 1 if slot == 0 and index % 2 == 0 else 0),
            )
    conn.commit()
    assert conn.execute("SELECT COUNT(*) FROM exercises").fetchone()[0] == 340
    assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 5
    return conn


def _rows(conn, columns: str) -> list[dict]:
    return [dict(row) for row in conn.execute(f"SELECT {columns} FROM exercises ORDER BY id")]


def _flagged(conn, column: str) -> set[str]:
    return {
        row["name"]
        for row in conn.execute(f"SELECT name FROM exercises WHERE {column} = 0")
    }


def test_upgrade_adds_the_three_zone_columns_as_not_null_default_safe(tmp_path):
    conn = _v0134_db(tmp_path)
    db.init_db(conn)

    columns = {row["name"]: row for row in conn.execute("PRAGMA table_info(exercises)")}
    for column in ZONE_COLUMNS.values():
        assert column in columns, column
        assert columns[column]["notnull"] == 1, column
        assert str(columns[column]["dflt_value"]) == "1", column

    # A column only ever goes 1 -> 0: every row holds a value, and the safe ones
    # are 1, not NULL.
    nulls = conn.execute(
        "SELECT COUNT(*) FROM exercises WHERE knee_safe IS NULL"
        " OR lower_back_safe IS NULL OR elbow_wrist_safe IS NULL"
    ).fetchone()[0]
    assert nulls == 0
    # The columns arrive by ALTER TABLE (appended, not inserted): a rebuild would
    # have written them into the middle of the table and changed every row id.
    order = [row["name"] for row in conn.execute("PRAGMA table_info(exercises)")]
    assert order[-3:] == ["knee_safe", "lower_back_safe", "elbow_wrist_safe"]
    tables = {
        row["name"]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    assert "exercises_new" not in tables
    conn.close()


def test_upgrade_adds_a_nullable_restrictions_snapshot_to_every_session(tmp_path):
    conn = _v0134_db(tmp_path)
    db.init_db(conn)

    columns = {row["name"]: row for row in conn.execute("PRAGMA table_info(sessions)")}
    assert columns["restrictions"]["notnull"] == 0
    assert columns["restrictions"]["type"] == "TEXT"
    # Sessions logged before the change keep no snapshot: NULL means "unknown",
    # never a guessed set.
    values = [row[0] for row in conn.execute("SELECT restrictions FROM sessions")]
    assert values == [None] * 5
    conn.close()


def test_upgrade_applies_exactly_the_approved_zone_flags(tmp_path):
    conn = _v0134_db(tmp_path)
    db.init_db(conn)

    present = {row["name"] for row in conn.execute("SELECT name FROM exercises")}
    for zone, column in ZONE_COLUMNS.items():
        # The backfill can only flag a row that exists, and this fixture predates
        # the §3 rows — so the expectation is the tag map narrowed to its rows.
        expected = {
            name for name, zones in RISK_ZONE_TAGS.items() if zone in zones and name in present
        }
        assert _flagged(conn, column) == expected, zone
        assert len(expected) == APPLIED_COUNTS[zone], zone
    conn.close()


def test_the_resolved_conflicts_carry_the_approved_verdict(tmp_path):
    conn = _v0134_db(tmp_path)
    db.init_db(conn)

    def flags(name: str) -> dict[str, int]:
        row = conn.execute(
            "SELECT knee_safe, lower_back_safe, elbow_wrist_safe FROM exercises"
            " WHERE name = ?", (name,)
        ).fetchone()
        return dict(row)

    # Approved "yes": leg extension ×2 and the step-up with a knee raise.
    for name in (
        "Розгинання ніг у тренажері",
        "Розгинання ніг по одній",
        "Зашагування з підйомом коліна",
    ):
        assert flags(name)["knee_safe"] == 0, name
    # Approved "yes": front squat (lower back) and the seeded hyperextension.
    assert flags("Фронтальні присідання (хват для чистого підйому)")["lower_back_safe"] == 0
    assert flags("Гіперекстензія")["lower_back_safe"] == 0
    # Approved "no": the six deadlift / stiff-leg rows are not a knee problem.
    for name in (
        "Станова тяга на блоці",
        "Станова тяга у важелевому тренажері",
        "Румунська тяга",
        "Тяга на прямих ногах з гантелями",
        "Тяга на прямих ногах зі штангою",
        "Тяга на прямих ногах у Сміті",
    ):
        assert flags(name)["knee_safe"] == 1, name
    # Approved "no": the cambered bar exists to unload the wrist.
    for name in (
        "Згинання рук з EZ-грифом",
        "Згинання рук з EZ-грифом вузьким хватом",
        "Згинання рук з EZ-грифом вузьким хватом з еспандером",
    ):
        assert flags(name)["elbow_wrist_safe"] == 1, name
    # Approved "no": the side split squat loads the knee, not lumbar shear.
    side_split = flags("Бічний спліт-присід зі штангою")
    assert side_split["lower_back_safe"] == 1
    assert side_split["knee_safe"] == 0
    conn.close()


def test_backfill_is_idempotent_and_writes_its_marker(tmp_path):
    conn = _v0134_db(tmp_path)
    db.init_db(conn)
    first = {
        zone: _flagged(conn, column) for zone, column in ZONE_COLUMNS.items()
    }
    assert conn.execute(
        "SELECT value FROM settings WHERE key = ?", (RISK_ZONES_BACKFILLED_KEY,)
    ).fetchone()["value"] == "1"

    assert db.backfill_risk_zones(conn) == 0
    second = {
        zone: _flagged(conn, column) for zone, column in ZONE_COLUMNS.items()
    }
    assert second == first
    conn.close()


def test_a_manually_cleared_flag_survives_the_guarded_rerun(tmp_path):
    conn = _v0134_db(tmp_path)
    db.init_db(conn)
    cleared, hand_flagged = "Присідання зі штангою", "Жим ногами"
    # The user makes the flagged squat safe again, and flags a row the tagging
    # left alone. Both edits are theirs and must outlive every later start.
    conn.execute("UPDATE exercises SET knee_safe = 1 WHERE name = ?", (cleared,))
    conn.execute("UPDATE exercises SET knee_safe = 0 WHERE name = ?", (hand_flagged,))
    conn.commit()

    db.init_db(conn)  # marker present: the backfill never runs again
    assert conn.execute(
        "SELECT knee_safe FROM exercises WHERE name = ?", (cleared,)
    ).fetchone()[0] == 1
    assert conn.execute(
        "SELECT knee_safe FROM exercises WHERE name = ?", (hand_flagged,)
    ).fetchone()[0] == 0

    # The backfill itself only ever moves a column 1 -> 0: with the marker removed
    # it still cannot undo the user's own 0, whatever it does to the curated set.
    conn.execute("DELETE FROM settings WHERE key = ?", (RISK_ZONES_BACKFILLED_KEY,))
    conn.commit()
    db.backfill_risk_zones(conn)
    conn.commit()
    assert conn.execute(
        "SELECT knee_safe FROM exercises WHERE name = ?", (hand_flagged,)
    ).fetchone()[0] == 0
    conn.close()


def test_upgrade_changes_no_other_exercise_or_session_value(tmp_path):
    conn = _v0134_db(tmp_path)
    before_rows = _rows(conn, EXERCISE_COLUMNS_V0134)
    before_sessions = [dict(row) for row in conn.execute(
        f"SELECT {SESSION_COLUMNS_V0134} FROM sessions ORDER BY id"
    )]
    before_links = [dict(row) for row in conn.execute(
        "SELECT * FROM session_exercises ORDER BY id"
    )]
    last_old_id = conn.execute("SELECT MAX(id) FROM exercises").fetchone()[0]

    db.init_db(conn)

    after_rows = [
        dict(row) for row in conn.execute(
            f"SELECT {EXERCISE_COLUMNS_V0134} FROM exercises WHERE id <= ? ORDER BY id",
            (last_old_id,),
        )
    ]
    # `level` is filled by the level-backfill startup repair; `name_en` is
    # filled by the bilingual-ui seed backfill. Every other value of every row
    # is byte-identical.
    seed_names_en = {
        exercise["name"]: exercise["legacy_name"] for exercise in EXERCISES
    }
    for before_row, after_row in zip(before_rows, after_rows):
        expected = {
            column: value for column, value in before_row.items() if column != "level"
        }
        if after_row["name"] in seed_names_en:
            assert after_row["name_en"] == seed_names_en[after_row["name"]]
            expected["name_en"] = seed_names_en[after_row["name"]]
        assert {
            column: value for column, value in after_row.items() if column != "level"
        } == expected, before_row["id"]
    assert [row["id"] for row in after_rows] == [row["id"] for row in before_rows]
    assert [dict(row) for row in conn.execute(
        f"SELECT {SESSION_COLUMNS_V0134} FROM sessions ORDER BY id"
    )] == before_sessions
    assert [dict(row) for row in conn.execute(
        "SELECT * FROM session_exercises ORDER BY id"
    )] == before_links
    # The approved tagging touched only the three new columns: the 27 stored
    # `shoulder_safe` values are untouched by construction (compared above).
    conn.close()


def test_the_three_new_quads_rows_are_seeded_once_with_their_prescription(tmp_path):
    conn = _v0134_db(tmp_path)
    db.init_db(conn)

    for name, expected in NEW_QUADS_ROWS.items():
        rows = [dict(row) for row in conn.execute(
            "SELECT * FROM exercises WHERE name = ?", (name,)
        )]
        assert len(rows) == 1, name
        row = rows[0]
        assert row["muscle_group_id"] == "quads"
        assert row["type"] == expected["type"]
        assert row["equipment"] == expected["equipment"]
        assert row["rep_range"] == expected["rep_range"]
        assert row["rest_seconds"] == expected["rest_seconds"]
        assert row["notes"] == expected["notes"]
        assert row["active"] == 1
        # Safe for every zone, including the one the row exists to relieve.
        assert row["knee_safe"] == 1
        assert row["lower_back_safe"] == 1
        assert row["elbow_wrist_safe"] == 1
        assert row["shoulder_safe"] == 1
    # Idempotent: a second start does not duplicate them.
    db.init_db(conn)
    assert conn.execute(
        "SELECT COUNT(*) FROM exercises WHERE name IN (?, ?, ?)",
        tuple(NEW_QUADS_ROWS),
    ).fetchone()[0] == 3
    conn.close()


def test_seed_rows_carry_the_flags_the_tag_map_names():
    """The seeded pool and the backfill map are one contract, not two."""
    for exercise in EXERCISES:
        zones = set(RISK_ZONE_TAGS.get(exercise["name"], ()))
        for zone, column in ZONE_COLUMNS.items():
            assert exercise[column] == (0 if zone in zones else 1), (
                exercise["name"], zone
            )


def test_manifest_rows_carry_the_flags_the_tag_map_names():
    manifest, ua_names = _manifest_and_names()
    flagged = 0
    for item in manifest:
        name = ua_names[item["source_id"]].strip()
        zones = set(RISK_ZONE_TAGS.get(name, ()))
        for zone in ZONE_COLUMNS:
            assert bool(item.get(f"{zone}_risk")) == (zone in zones), (
                item["name_en"], zone
            )
        if zones:
            flagged += 1
    assert flagged == 66  # 84 tagged rows, 18 of them seeded
    # A row the report only proposed (union) is not tagged: the EZ-bar curls are
    # the approved "no", the straight-bar curl is the approved "yes".
    curls = {item["name_en"]: item for item in manifest}
    assert "elbow_wrist_risk" not in curls["Close-Grip EZ Bar Curl"]
    assert curls["Barbell Curl"]["elbow_wrist_risk"] is True


def test_the_import_carries_the_zone_flags_into_the_library(tmp_path):
    """The manifest is the second delivery path: a fresh import lands the same set."""
    conn = db.connect(tmp_path / "library.db")
    db.init_db(conn)
    manifest, ua_names = _manifest_and_names()
    dataset = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    report = import_exercises(
        conn, manifest=manifest, dataset=dataset, ua_names=ua_names
    )
    conn.commit()
    assert report.added == 296

    for zone, column in ZONE_COLUMNS.items():
        expected = {
            name for name, zones in RISK_ZONE_TAGS.items() if zone in zones
        }
        assert _flagged(conn, column) == expected, zone
    conn.close()


@pytest.mark.parametrize(
    ("zone", "source_id", "marker"),
    [
        ("knee", "Smith_Machine_Squat", "Squat"),
        ("lower_back", "Barbell_Deadlift", "Deadlift"),
        ("elbow_wrist", "Barbell_Curl", "Barbell Curl"),
    ],
)
def test_import_rejects_a_zone_risky_row_the_manifest_does_not_flag(
    zone, source_id, marker
):
    manifest, _ = _manifest_and_names()
    dataset = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    items = [dict(item) for item in manifest]
    target = next(item for item in items if item["source_id"] == source_id)
    target.pop(f"{zone}_risk")

    with pytest.raises(ImportAborted) as error:
        validate_manifest(items, dataset)

    message = str(error.value)
    assert marker in message
    assert f"{zone}_risk" in message
