"""SQLite storage layer: connection handling, schema DDL, and seeding."""

from __future__ import annotations

import json
import logging
import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

from .seed import (
    DAY_NAMES,
    DEFAULT_SETTINGS,
    EXERCISE_RENAMES,
    EXERCISES,
    LANGUAGES,
    MUSCLE_GROUPS,
    MUSCLE_GROUP_RENAMES,
    RESTRICTION_ZONE_SAFE_COLUMNS,
    RESTRICTION_ZONES,
    RISK_ZONES_BACKFILLED_KEY,
    RISK_ZONE_TAGS,
    STARTER_TEMPLATES,
    TEMPLATES_SEEDED_KEY,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "gym.db"

# uvicorn configures only its own loggers: a record from `backend.db` at INFO has
# no handler to print it, while the server's error logger is the channel the
# container log actually shows. Startup repairs log through it so an operator can
# tell a real repair from a silent no-op.
LOGGER = logging.getLogger("uvicorn.error")

MUSCLE_GROUPS_TABLE = """
CREATE TABLE {if_not_exists}{table} (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    day         INTEGER NOT NULL CHECK (day IN (0, 1, 2)),
    optional    INTEGER NOT NULL DEFAULT 0 CHECK (optional IN (0, 1)),
    sort_order  INTEGER NOT NULL DEFAULT 0
);
"""

EXERCISES_TABLE = """
CREATE TABLE IF NOT EXISTS exercises (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL UNIQUE,
    name_en         TEXT,
    muscle_group_id TEXT NOT NULL REFERENCES muscle_groups(id),
    type            TEXT NOT NULL CHECK (type IN ('compound', 'isolation')),
    equipment       TEXT NOT NULL CHECK (equipment IN ('barbell', 'dumbbell', 'machine', 'cable', 'bodyweight')),
    rep_range       TEXT NOT NULL,
    rest_seconds    INTEGER NOT NULL CHECK (rest_seconds > 0),
    shoulder_safe   INTEGER NOT NULL DEFAULT 1 CHECK (shoulder_safe IN (0, 1)),
    knee_safe       INTEGER NOT NULL DEFAULT 1 CHECK (knee_safe IN (0, 1)),
    lower_back_safe INTEGER NOT NULL DEFAULT 1 CHECK (lower_back_safe IN (0, 1)),
    elbow_wrist_safe INTEGER NOT NULL DEFAULT 1 CHECK (elbow_wrist_safe IN (0, 1)),
    active          INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    notes           TEXT,
    notes_en        TEXT,
    source_id       TEXT UNIQUE,
    level           TEXT,
    secondary_muscles TEXT,
    instructions    TEXT,
    instructions_en TEXT,
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_exercises_group ON exercises(muscle_group_id, active);
"""

# Workout templates (workout-templates change). A template is a name, a cycle
# position and an ordered group list; `exercise_count` NULL means «Авто» (the
# global `per_group_count`), and the composite primary key makes a duplicate
# group impossible in the database, not only in the API validator.
WORKOUT_TEMPLATES_TABLES = """
CREATE TABLE IF NOT EXISTS workout_templates (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    sort_order  INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS workout_template_groups (
    template_id     INTEGER NOT NULL REFERENCES workout_templates(id) ON DELETE CASCADE,
    muscle_group_id TEXT NOT NULL REFERENCES muscle_groups(id),
    position        INTEGER NOT NULL,
    exercise_count  INTEGER CHECK (exercise_count IS NULL OR exercise_count BETWEEN 1 AND 4),
    PRIMARY KEY (template_id, muscle_group_id)
);

CREATE INDEX IF NOT EXISTS idx_workout_template_groups_template
    ON workout_template_groups(template_id, position);
"""

# `day` is a nullable historical label, not a training day any more: an ad-hoc
# «Свій день» session stores NULL, and no endpoint accepts a day. `template_id`
# is the live pointer (NULLed when the template is deleted) while
# `template_name` is the display snapshot and survives a rename or delete.
SESSIONS_TABLE = """
CREATE TABLE {if_not_exists}{table} (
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
    restrictions     TEXT,
    created_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
"""

SESSION_TABLES = SESSIONS_TABLE.format(if_not_exists="IF NOT EXISTS ", table="sessions") + """
CREATE INDEX IF NOT EXISTS idx_sessions_day_date ON sessions(day, date DESC, id DESC);

CREATE TABLE IF NOT EXISTS session_exercises (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id      INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    exercise_id     INTEGER NOT NULL REFERENCES exercises(id),
    muscle_group_id TEXT NOT NULL REFERENCES muscle_groups(id),
    position        INTEGER NOT NULL DEFAULT 0,
    completed       INTEGER NOT NULL DEFAULT 0 CHECK (completed IN (0, 1)),
    completed_at    TEXT
);

CREATE INDEX IF NOT EXISTS idx_session_exercises_session ON session_exercises(session_id, position);

CREATE TABLE IF NOT EXISTS session_exercise_sets (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    session_exercise_id INTEGER NOT NULL REFERENCES session_exercises(id) ON DELETE CASCADE,
    set_number          INTEGER NOT NULL CHECK (set_number >= 1),
    weight_kg           REAL CHECK (weight_kg IS NULL OR (weight_kg >= 0 AND weight_kg <= 999.99)),
    reps                INTEGER CHECK (reps IS NULL OR (reps >= 1 AND reps <= 999)),
    duration_seconds    INTEGER CHECK (duration_seconds IS NULL OR (duration_seconds >= 1 AND duration_seconds <= 3600)),
    completed           INTEGER NOT NULL DEFAULT 0 CHECK (completed IN (0, 1))
);

CREATE INDEX IF NOT EXISTS idx_session_exercise_sets_row
    ON session_exercise_sets(session_exercise_id, set_number);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

# Custom exercise photos (2026-12-23-custom-exercise-photos, issue #119). One row
# per frame, composite PK `(exercise_id, frame)`: a pair is two rows and the API
# is the only writer that keeps it complete. `IF NOT EXISTS` runs on every boot
# (Docker, staged backup restore, IndexedDB local runtime), so no
# `migrate_schema` branch is needed; `connect()` sets `PRAGMA foreign_keys = ON`,
# so `ON DELETE CASCADE` removes the frames with their exercise. Deliberately
# NOT in `BACKUP_REQUIRED_TABLES`: a backup exported before this table existed
# must still pass inspection (restore runs `init_db()` on the staged copy, which
# creates the empty table).
EXERCISE_PHOTOS_TABLE = """
CREATE TABLE IF NOT EXISTS exercise_photos (
    exercise_id INTEGER NOT NULL REFERENCES exercises(id) ON DELETE CASCADE,
    frame       INTEGER NOT NULL CHECK (frame IN (0, 1)),
    data        BLOB NOT NULL,
    updated_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (exercise_id, frame)
);
"""

SCHEMA = (
    MUSCLE_GROUPS_TABLE.format(if_not_exists="IF NOT EXISTS ", table="muscle_groups")
    + EXERCISES_TABLE
    + WORKOUT_TEMPLATES_TABLES
    + SESSION_TABLES
    + EXERCISE_PHOTOS_TABLE
)

# Columns added to `exercises` by the exercise-library-import, exercise-catalog
# and exercise-instructions changes. Existing rows keep NULL until the import
# enriches them, so pre-existing data stays valid: `level` is
# `beginner | intermediate | expert`, `secondary_muscles` a JSON array of
# snapshot muscle slugs, `instructions` a JSON array of Ukrainian execution
# steps and `instructions_en` the English originals. All four are NULL for
# hand-seeded rows that have no snapshot provenance.
#
# The three risk-zone flags arrive with 2026-12-11-restriction-zones. They mirror
# `shoulder_safe` (which is not renamed or dropped): NOT NULL with a constant
# default, so `ALTER TABLE ADD COLUMN` backfills every existing row with 1
# ("safe") without rewriting the table. The one-time curated backfill in
# `backfill_risk_zones` then zeroes the rows the approved tagging names.
EXERCISE_COLUMNS = {
    "name_en": "TEXT",
    "notes_en": "TEXT",
    "source_id": "TEXT",
    "level": "TEXT",
    "secondary_muscles": "TEXT",
    "instructions": "TEXT",
    "instructions_en": "TEXT",
    # The measurement axis (2026-12-13): `rep_range` counts repetitions or
    # seconds. NOT NULL with a constant default, so `ALTER TABLE ADD COLUMN`
    # backfills every existing row with 'reps' — a repetition count is the truth
    # for every row that predates holds and stretches, so no backfill runs.
    "measure": "TEXT NOT NULL DEFAULT 'reps' CHECK (measure IN ('reps', 'seconds'))",
    "knee_safe": "INTEGER NOT NULL DEFAULT 1 CHECK (knee_safe IN (0, 1))",
    "lower_back_safe": "INTEGER NOT NULL DEFAULT 1 CHECK (lower_back_safe IN (0, 1))",
    "elbow_wrist_safe": "INTEGER NOT NULL DEFAULT 1 CHECK (elbow_wrist_safe IN (0, 1))",
}

# Settings whose stored value is a closed string enum. They are validated
# strictly both on read (a corrupt row raises ValueError, never a silent
# fallback) and on write (an unknown value raises before anything is stored).
STRING_ENUM_SETTINGS = {
    "language": LANGUAGES,
}

# Zone slug -> the `exercises` column that stores it. `shoulder` is deliberately
# absent: its stored truth is `shoulder_safe`, which the new zones never touch.
RISK_ZONE_COLUMNS = {
    zone: column
    for zone, column in RESTRICTION_ZONE_SAFE_COLUMNS.items()
    if zone != "shoulder"
}

# Curated rows whose group the trainer moved after `v0.1.43` shipped them under
# `warmup` (2026-12-14-warmup-recategorisation): the snapshot labels all three
# `stretching`, but the movements train `abdominals` / `lower back`. The import is
# a separate script, so `backfill_curated_groups` re-homes an existing database.
CURATED_GROUP_MOVES = {
    "Scissor_Kick": "abs",
    "Stomach_Vacuum": "abs",
    "Superman": "back",
}

# Columns added to `sessions` by the session-body-weight and session-debrief
# changes. Nullable by design: a session may be logged without a recorded body
# weight, without feedback, and rows created before a column existed stay valid
# with NULL. `discomfort` is the 0/1 form of the flag; `user_notes` is free text.
#
# `template_id` / `template_name` arrive with the workout-templates change and are
# added through the same path, so a v0.1.31 database upgrades without a row
# rewrite. Both are nullable; the `ON DELETE SET NULL` reference is accepted by
# SQLite on `ADD COLUMN` because the column's default is NULL.
#
# `restrictions` arrives with 2026-12-11-restriction-zones: a JSON array snapshot
# of the active zone slugs at the moment the session was created. Nullable, so
# every session logged before that change reads NULL, which the API renders as
# "unknown"; nothing guesses a set for those rows.
SESSION_COLUMNS = {
    "body_weight": "REAL",
    "feel_rating": "INTEGER",
    "discomfort": "INTEGER",
    "user_notes": "TEXT",
    "template_id": "INTEGER REFERENCES workout_templates(id) ON DELETE SET NULL",
    "template_name": "TEXT",
    "restrictions": "TEXT",
}


def resolve_db_path(db_path: str | os.PathLike[str] | None = None) -> Path:
    """Resolve the database path from an explicit value, the env, or the default."""
    if db_path is not None:
        return Path(db_path)
    return Path(os.environ.get("GYM_DB_PATH", str(DEFAULT_DB_PATH)))


def connect(db_path: str | os.PathLike[str] | None = None) -> sqlite3.Connection:
    path = resolve_db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # FastAPI runs sync endpoints in a worker thread and finalizes the `get_db`
    # generator (which calls `conn.close()`) from another; a connection is only
    # ever used by one request at a time, so the thread-affinity guard would
    # otherwise turn dependency teardown into an intermittent 500.
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    # Pyodide's in-memory MEMFS would split committed writes into `-wal`/`-shm`
    # sidecars; single-file DELETE mode keeps every commit inside `/gym.db` so
    # the browser runtime can persist one atomic snapshot to IndexedDB.
    journal_mode = "DELETE" if sys.platform == "emscripten" else "WAL"
    conn.execute(f"PRAGMA journal_mode = {journal_mode}")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    """Create the schema, migrate older databases, then seed a fresh library."""
    conn.executescript(SCHEMA)
    migrate_schema(conn)
    # Rename before seeding: `seed` keys on the unique name, so a pre-existing
    # English row must already carry its Ukrainian name to be recognised.
    migrate_names(conn)
    # Existing pre-bilingual databases keep Ukrainian. This must run BEFORE
    # `seed` inserts DEFAULT_SETTINGS (fresh `settings` is empty here, so a
    # fresh database falls through to the English default).
    if _default_upgraded_language(conn):
        LOGGER.info("language setting absent on existing database: set to 'uk'")
    seed(conn)
    # `seed` inserts with OR IGNORE, so a row that already exists — every seed
    # row of a database created by an older release — keeps its NULL level, and
    # a NULL level passes every ceiling. Fill only the missing ones.
    repaired_levels = backfill_seed_levels(conn)
    LOGGER.info("seed level backfill: %d row(s) repaired", repaired_levels)
    # English seed name/note backfills for rows that predate bilingual data.
    filled_names = backfill_seed_name_en(conn)
    LOGGER.info("seed name_en backfill: %d row(s) filled", filled_names)
    filled_notes = backfill_seed_notes_en(conn)
    LOGGER.info("seed notes_en backfill: %d row(s) filled", filled_notes)
    # Curated zone flags for rows that predate the three new columns. Guarded by
    # its own marker, so a user's manual edit survives every later start.
    backfill_risk_zones(conn)
    # The three curated rows `v0.1.43` filed under `warmup` though they train
    # `abs` / `back`. Guarded by the old group, so a user's own choice survives.
    moved_groups = backfill_curated_groups(conn)
    LOGGER.info("curated group backfill: %d row(s) moved", moved_groups)
    # The starters and their `templates_seeded` flag share this transaction.
    seed_templates(conn)
    conn.commit()


def _default_upgraded_language(conn: sqlite3.Connection) -> bool:
    """Persist Ukrainian for an upgraded pre-bilingual database.

    Called before `seed(conn)`: a fresh database's `settings` table is empty at
    that point, so only a database that already carries settings rows and has
    no `language` key is repaired. Idempotent — once the key exists this is a
    no-op, so a later explicit switch to `en` is never undone.
    """
    has_rows = conn.execute("SELECT 1 FROM settings LIMIT 1").fetchone() is not None
    if not has_rows or _setting_present(conn, "language"):
        return False
    conn.execute("INSERT INTO settings (key, value) VALUES ('language', 'uk')")
    return True


def migrate_schema(conn: sqlite3.Connection) -> tuple[bool, bool]:
    """Bring a database created by an older release up to the current schema.

    Idempotent: every step inspects the live schema first, so a second call is a
    no-op. Existing exercise rows, sessions, and settings keep their values; new
    columns start NULL.

    Returns ``(columns_added, tables_rebuilt)`` for the caller's logging.
    """
    columns_added = _add_exercise_columns(conn)
    columns_added = _add_session_columns(conn) or columns_added
    groups_rebuilt = _rebuild_muscle_groups_for_day_agnostic_rows(conn)
    sessions_rebuilt = _rebuild_sessions_for_nullable_day(conn)
    _ensure_source_id_is_unique(conn)
    conn.commit()
    return columns_added, groups_rebuilt or sessions_rebuilt


def _add_session_columns(conn: sqlite3.Connection) -> bool:
    """Add every missing `sessions` column declared in `SESSION_COLUMNS`.

    `ALTER TABLE ... ADD COLUMN` leaves every existing row's values untouched;
    the new column reads NULL until a session records a value.
    """
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(sessions)")}
    added = False
    for column, column_type in SESSION_COLUMNS.items():
        if column not in existing:
            conn.execute(f"ALTER TABLE sessions ADD COLUMN {column} {column_type}")
            added = True
    return added


def _add_exercise_columns(conn: sqlite3.Connection) -> bool:
    """Add every missing `exercises` column declared in `EXERCISE_COLUMNS`.

    That map carries the import/enrichment columns and the three risk-zone flags;
    `ALTER TABLE ... ADD COLUMN` backfills the flags with 1 for existing rows.
    """
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(exercises)")}
    added = False
    for column, column_type in EXERCISE_COLUMNS.items():
        if column not in existing:
            conn.execute(f"ALTER TABLE exercises ADD COLUMN {column} {column_type}")
            added = True
    return added


def _rebuild_muscle_groups_for_day_agnostic_rows(conn: sqlite3.Connection) -> bool:
    """Relax the `day` CHECK to allow 0 (day-agnostic) by rebuilding the table.

    SQLite cannot alter a CHECK constraint, so the table is recreated with the
    current DDL and every row is copied across verbatim (ids, names, days,
    optional flags, sort order). Foreign keys are disabled for the swap because
    `session_exercises` references this table; they are re-enabled right after.
    """
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'muscle_groups'"
    ).fetchone()
    if row is None or "day IN (0, 1, 2)" in row["sql"]:
        return False

    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            MUSCLE_GROUPS_TABLE.format(if_not_exists="", table="muscle_groups_new")
        )
        conn.execute(
            "INSERT INTO muscle_groups_new (id, name, day, optional, sort_order)"
            " SELECT id, name, day, optional, sort_order FROM muscle_groups"
        )
        conn.execute("DROP TABLE muscle_groups")
        conn.execute("ALTER TABLE muscle_groups_new RENAME TO muscle_groups")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")
    return True


def _rebuild_sessions_for_nullable_day(conn: sqlite3.Connection) -> bool:
    """Relax `sessions.day` to NULL and add the template label columns.

    SQLite cannot alter a CHECK constraint, so the table is recreated with the
    current DDL and every row copied across verbatim (same ids, dates, metrics,
    feedback, template labels). Foreign keys are disabled for the swap because
    `session_exercises` references this table; they are re-enabled right after.
    Skipped when the live CHECK already allows NULL, so a second start is a no-op.
    """
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'sessions'"
    ).fetchone()
    if row is None or "day IS NULL OR day IN (1, 2)" in row["sql"]:
        return False

    columns = [info["name"] for info in conn.execute("PRAGMA table_info(sessions)")]
    column_list = ", ".join(columns)

    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(SESSIONS_TABLE.format(if_not_exists="", table="sessions_new"))
        conn.execute(
            f"INSERT INTO sessions_new ({column_list})"
            f" SELECT {column_list} FROM sessions"
        )
        conn.execute("DROP TABLE sessions")
        conn.execute("ALTER TABLE sessions_new RENAME TO sessions")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_sessions_day_date"
            " ON sessions(day, date DESC, id DESC)"
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")
    return True


def _ensure_source_id_is_unique(conn: sqlite3.Connection) -> None:
    """Guarantee `source_id` is unique even on a migrated table.

    `ALTER TABLE ADD COLUMN` cannot carry UNIQUE, so a migrated database gets an
    explicit unique index instead (fresh databases get the column constraint).
    """
    if _has_unique_index_on(conn, "exercises", "source_id"):
        return
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_exercises_source_id ON exercises(source_id)"
    )


def _has_unique_index_on(conn: sqlite3.Connection, table: str, column: str) -> bool:
    for index in conn.execute(f"PRAGMA index_list({table})"):
        if not index["unique"]:
            continue
        columns = [row["name"] for row in conn.execute(f"PRAGMA index_info({index['name']})")]
        if columns == [column]:
            return True
    return False


def migrate_names(conn: sqlite3.Connection) -> tuple[int, int]:
    """Rename English seed names to Ukrainian in an already-seeded database.

    Idempotent: every statement matches the exact previous English seed text, so
    a second run updates nothing. Rows the user created or renamed themselves are
    untouched. Exercise IDs, sessions, and settings are never modified, so logged
    sessions keep pointing at the same rows.

    Returns ``(renamed_groups, renamed_exercises)`` for the caller's logging.
    """
    renamed_groups = 0
    for legacy_name, name in MUSCLE_GROUP_RENAMES.items():
        if legacy_name == name:
            continue
        cursor = conn.execute(
            "UPDATE muscle_groups SET name = ? WHERE name = ?", (name, legacy_name)
        )
        renamed_groups += cursor.rowcount

    renamed_exercises = 0
    for legacy_name, target in EXERCISE_RENAMES.items():
        if legacy_name == target["name"]:
            continue
        # OR IGNORE: if a row with the Ukrainian name already exists, keep both
        # rows (sessions reference the old id) instead of failing the unique index.
        cursor = conn.execute(
            "UPDATE OR IGNORE exercises SET name = ?, notes = ?, rep_range = ? WHERE name = ?",
            (target["name"], target["notes"], target["rep_range"], legacy_name),
        )
        renamed_exercises += cursor.rowcount

    return renamed_groups, renamed_exercises


def seed(conn: sqlite3.Connection) -> None:
    """Insert the fixed taxonomy, starter exercise pool, and default settings.

    Idempotent: existing rows are left alone so user edits/deactivations survive
    a restart.
    """
    for group in MUSCLE_GROUPS:
        conn.execute(
            "INSERT OR IGNORE INTO muscle_groups (id, name, day, optional, sort_order)"
            " VALUES (?, ?, ?, ?, ?)",
            (group["id"], group["name"], group["day"], 1 if group["optional"] else 0, group["sort_order"]),
        )

    for ex in EXERCISES:
        conn.execute(
            "INSERT OR IGNORE INTO exercises"
            " (name, name_en, muscle_group_id, type, equipment, rep_range, measure, rest_seconds, shoulder_safe,"
            "  knee_safe, lower_back_safe, elbow_wrist_safe, active, notes, notes_en, level)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                ex["name"],
                ex["legacy_name"],
                ex["muscle_group_id"],
                ex["type"],
                ex["equipment"],
                ex["rep_range"],
                # Absent means repetitions: only a hold or a stretch declares a
                # duration range, and it says so in its seed definition.
                ex.get("measure", "reps"),
                ex["rest_seconds"],
                1 if ex.get("shoulder_safe", True) else 0,
                1 if ex.get("knee_safe", True) else 0,
                1 if ex.get("lower_back_safe", True) else 0,
                1 if ex.get("elbow_wrist_safe", True) else 0,
                1 if ex.get("active", True) else 0,
                ex.get("notes"),
                ex.get("legacy_notes"),
                # The trainer's tier, or NULL for a row the curated import will
                # level from the snapshot (`_enrich_seed_rows`).
                ex.get("level"),
            ),
        )

    for key, value in DEFAULT_SETTINGS.items():
        conn.execute(
            "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
            (key, _encode_setting(value)),
        )


def backfill_seed_levels(conn: sqlite3.Connection) -> int:
    """Give every seed row created before `level` existed its seed-defined tier.

    `seed()` inserts with `INSERT OR IGNORE`: on a database from an older
    release the seed rows already exist, so the `level` the INSERT now carries is
    never written and the row stays at NULL — which the generator admits under
    every ceiling. This startup repair levels exactly those rows.

    The guard is `level IS NULL`, so a row that already carries a level — from
    the curated import, a manual edit, or a later curator decision — is never
    overwritten, and a second start matches nothing. No marker key and no schema
    change: the statement is idempotent and cannot undo anything, so a marker
    would only add state that could be wrong. The seed definitions whose own
    ``level`` is ``None`` are levelled by the curated import
    (`_enrich_seed_rows`), so they are skipped rather than written as NULL.

    Returns the number of rows repaired (0 when the library is already levelled).
    """
    repaired = 0
    for exercise in EXERCISES:
        level = exercise.get("level")
        if level is None:
            continue
        cursor = conn.execute(
            "UPDATE exercises SET level = ? WHERE name = ? AND level IS NULL",
            (level, exercise["name"]),
        )
        repaired += cursor.rowcount
    return repaired


def backfill_seed_name_en(conn: sqlite3.Connection) -> int:
    """Fill `name_en` on seed rows created before the bilingual data existed.

    `seed()` uses INSERT OR IGNORE, so an existing database's rows never receive
    a newly added column value. Only `name_en IS NULL` is touched — a value from
    the curated import or a user edit is never overwritten. Matching is by the
    seed row's own Ukrainian `name`, so a user-renamed row is left alone.
    Returns the number of rows filled (0 on the second and every later start).
    """
    filled = 0
    for exercise in EXERCISES:
        legacy_name = exercise.get("legacy_name")
        if not legacy_name:
            continue
        filled += conn.execute(
            "UPDATE exercises SET name_en = ? WHERE name = ? AND name_en IS NULL",
            (legacy_name, exercise["name"]),
        ).rowcount
    return filled


def backfill_seed_notes_en(conn: sqlite3.Connection) -> int:
    """Fill `notes_en` only where the stored note is still the seed Ukrainian note.

    A user-edited `notes` value must never receive the seed translation, so the
    guard compares `notes` to the seed definition as well as `notes_en IS NULL`.
    Returns the number of rows filled (0 on the second and every later start).
    """
    filled = 0
    for exercise in EXERCISES:
        notes_en = exercise.get("legacy_notes")
        notes = exercise.get("notes")
        if not notes or not notes_en:
            continue
        filled += conn.execute(
            "UPDATE exercises SET notes_en = ?"
            " WHERE name = ? AND notes_en IS NULL AND notes = ?",
            (notes_en, exercise["name"], notes),
        ).rowcount
    return filled


def backfill_risk_zones(conn: sqlite3.Connection) -> int:
    """Apply the approved zone tags to an existing library exactly once.

    Runs on every start but does real work only until `settings.risk_zones_backfilled`
    exists; that marker is written in the same transaction as the updates, so the
    tagging is never applied twice. Each column only ever moves from 1 ("safe") to
    0 ("risky") — never the reverse — so the backfill can never undo a row the user
    flagged, and the marker is what keeps the user's own "safe again" edit intact.

    Returns the number of zone flags switched (0 on every run after the first).
    """
    if _setting_present(conn, RISK_ZONES_BACKFILLED_KEY):
        return 0

    switched = 0
    for name, zones in RISK_ZONE_TAGS.items():
        for zone in zones:
            column = RISK_ZONE_COLUMNS.get(zone)
            if column is None:
                raise ValueError(f"unknown risk zone in RISK_ZONE_TAGS: {zone!r}")
            cursor = conn.execute(
                f"UPDATE exercises SET {column} = 0 WHERE name = ? AND {column} = 1",
                (name,),
            )
            switched += cursor.rowcount
    conn.execute(
        "INSERT INTO settings (key, value) VALUES (?, '1')", (RISK_ZONES_BACKFILLED_KEY,)
    )
    return switched


def _setting_present(conn: sqlite3.Connection, key: str) -> bool:
    row = conn.execute("SELECT 1 FROM settings WHERE key = ?", (key,)).fetchone()
    return row is not None


def backfill_curated_groups(conn: sqlite3.Connection) -> int:
    """Re-home the curated rows the trainer moved, once, and only from `warmup`.

    `v0.1.43` imported three movements into the mobility group because the
    snapshot's category says `stretching`; their primary muscles say otherwise
    (`CURATED_GROUP_MOVES`). The curated import is a standalone script, so the
    manifest change alone would only reach a fresh database — this runs on every
    start and repairs an existing one.

    The guard is `muscle_group_id = 'warmup'`: a row the user has already filed
    under another group keeps that choice, and a second start matches nothing, so
    no marker key is needed. `session_exercises.muscle_group_id` is its own
    snapshot and is never touched, so logged history keeps its group.

    Returns the number of rows moved (0 once the library is repaired).
    """
    moved = 0
    for source_id, group in CURATED_GROUP_MOVES.items():
        moved += conn.execute(
            "UPDATE exercises SET muscle_group_id = ?"
            " WHERE source_id = ? AND muscle_group_id = 'warmup'",
            (group, source_id),
        ).rowcount
    return moved


def seed_templates(conn: sqlite3.Connection) -> int:
    """Insert the two starter templates once, then label the pre-template sessions.

    Guarded by ``settings.templates_seeded``, which is written in the same
    transaction as the starter rows: a user who deletes a starter template — or
    every template — keeps that state after a restart, and the app then runs
    «Свій день» only. Returns the number of templates inserted (0 when the flag
    is already present).
    """
    if _templates_seeded(conn):
        return 0

    starter_ids: dict[int, int] = {}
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
        starter_ids[template["day"]] = template_id

    _backfill_session_templates(conn, starter_ids)
    conn.execute(
        "INSERT INTO settings (key, value) VALUES (?, '1')", (TEMPLATES_SEEDED_KEY,)
    )
    return len(STARTER_TEMPLATES)


def _templates_seeded(conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        "SELECT 1 FROM settings WHERE key = ?", (TEMPLATES_SEEDED_KEY,)
    ).fetchone()
    return row is not None


def _backfill_session_templates(
    conn: sqlite3.Connection, starter_ids: dict[int, int]
) -> int:
    """Label sessions logged before templates existed with the matching starter.

    Keyed on ``template_id IS NULL``: idempotent, and a session that already
    carries a template (and therefore a name snapshot) is never rewritten.
    """
    updated = 0
    for day, template_id in starter_ids.items():
        cursor = conn.execute(
            "UPDATE sessions SET template_id = ?, template_name = ?"
            " WHERE template_id IS NULL AND day = ?",
            (template_id, DAY_NAMES[day], day),
        )
        updated += cursor.rowcount
    return updated


def get_settings(conn: sqlite3.Connection) -> dict:
    """Return settings coerced to their declared types.

    Integers are coerced, booleans read as 0/1, and the restriction set is a
    JSON array decoded back into a list. A stored value that cannot be decoded
    or names an unknown zone is a hard error, not a silent default: the
    generator's whole guarantee rests on this set being exactly what the user
    chose.
    """
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    stored = {row["key"]: row["value"] for row in rows}
    settings: dict = {}
    for key, default in DEFAULT_SETTINGS.items():
        raw = stored.get(key, _encode_setting(default))
        if key in STRING_ENUM_SETTINGS:
            settings[key] = _decode_string_enum(key, raw)
        elif isinstance(default, bool):
            settings[key] = raw.strip().lower() in {"1", "true", "yes", "on"}
        elif isinstance(default, list):
            settings[key] = _decode_restrictions(key, raw)
        else:
            try:
                settings[key] = int(raw)
            except (TypeError, ValueError):
                settings[key] = default
    return settings


def _decode_string_enum(key: str, raw: str) -> str:
    """Validate a stored closed-enum setting; a corrupt value is a hard error."""
    allowed = STRING_ENUM_SETTINGS[key]
    if raw not in allowed:
        raise ValueError(
            f"settings.{key} has unsupported value {raw!r}"
            f" (allowed: {list(allowed)})"
        )
    return raw


def _encode_setting(value) -> str:
    """Store a setting: a list as its JSON array, anything else as plain text."""
    if isinstance(value, list):
        return json.dumps(value)
    return str(value)


def _decode_restrictions(key: str, raw: str) -> list[str]:
    """Decode and validate a stored restriction array.

    Unknown slugs and non-array JSON raise: an edited database must fail loudly
    rather than quietly relaxing (or inventing) a restriction.
    """
    try:
        value = json.loads(raw)
    except (TypeError, ValueError) as error:
        raise ValueError(
            f"settings.{key} is not valid JSON: {raw!r}"
        ) from error
    if not isinstance(value, list):
        raise ValueError(f"settings.{key} must be a JSON array, got {raw!r}")
    unknown = [zone for zone in value if zone not in RESTRICTION_ZONES]
    if unknown:
        raise ValueError(
            f"settings.{key} names unknown restriction zones: {unknown}"
            f" (allowed: {list(RESTRICTION_ZONES)})"
        )
    return normalise_restrictions(value)


def normalise_restrictions(zones) -> list[str]:
    """Deduplicate a restriction set and put it in the canonical zone order."""
    chosen = set(zones)
    return [zone for zone in RESTRICTION_ZONES if zone in chosen]


def save_settings(conn: sqlite3.Connection, values: dict) -> dict:
    """Persist the settings the caller sent, then return the stored set.

    `active_restrictions` is validated against the four zone slugs before
    anything is written: an unknown slug is a hard error (the API turns it into
    a 422), never a value dropped on the floor.
    """
    for key, value in values.items():
        if key not in DEFAULT_SETTINGS:
            continue
        if key in STRING_ENUM_SETTINGS:
            allowed = STRING_ENUM_SETTINGS[key]
            if not isinstance(value, str) or value not in allowed:
                raise ValueError(
                    f"settings.{key} value {value!r} is unsupported"
                    f" (allowed: {list(allowed)})"
                )
        if key == "active_restrictions":
            if not isinstance(value, list):
                raise ValueError("active_restrictions must be a list of zone slugs")
            unknown = [zone for zone in value if zone not in RESTRICTION_ZONES]
            if unknown:
                raise ValueError(
                    f"unknown restriction zones: {unknown}"
                    f" (allowed: {list(RESTRICTION_ZONES)})"
                )
            value = normalise_restrictions(value)
        if isinstance(value, bool):
            stored = "1" if value else "0"
        else:
            stored = _encode_setting(value)
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, stored),
        )
    conn.commit()
    return get_settings(conn)


# --------------------------------------------------------------------------- #
# Backup / restore (db-backup-and-webp-media, issue #90)
# --------------------------------------------------------------------------- #
# A backup is the raw SQLite file: no JSON re-encoding, no new dependency. The
# live database runs in WAL mode, so export/comparison never reads the live
# bytes directly — `sqlite3.Connection.backup()` produces a consistent snapshot
# that includes uncheckpointed WAL commits, and the output is switched to
# `journal_mode = DELETE` so the single file stands alone without sidecars.
BACKUP_MAX_MB = 50
BACKUP_MAX_BYTES = BACKUP_MAX_MB * 1024 * 1024
SQLITE_HEADER = b"SQLite format 3\x00"
BACKUP_REQUIRED_TABLES = (
    "muscle_groups",
    "exercises",
    "sessions",
    "session_exercises",
    "settings",
)
PRE_IMPORT_SUFFIX = ".pre-import.bak"

# Message keys raised by `BackupError` -> `backend.i18n.MESSAGES`.
BACKUP_ERROR_KEYS = (
    "backup_empty",
    "backup_too_large",
    "backup_invalid_format",
    "backup_corrupt",
    "backup_incompatible_schema",
    "backup_import_failed",
)


class BackupError(ValueError):
    """A backup upload failed validation or restore; the caller localizes it.

    `message_key` names a `backend.i18n.MESSAGES` template and `params` carries
    its `{placeholders}`, so neither `db` nor `main` hardcodes user-facing copy.
    """

    def __init__(self, message_key: str, **params: object) -> None:
        if message_key not in BACKUP_ERROR_KEYS:
            raise ValueError(f"unknown backup message key: {message_key!r}")
        super().__init__(message_key)
        self.message_key = message_key
        self.params = params


def _remove_sqlite_sidecars(path: Path) -> None:
    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = path.with_name(path.name + suffix)
        try:
            sidecar.unlink()
        except FileNotFoundError:
            pass


def _remove_sqlite_files(path: Path) -> None:
    _remove_sqlite_sidecars(path)
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def _write_sqlite_snapshot(source_path: Path, target_path: Path) -> None:
    """Copy `source_path` consistently into a self-contained `target_path`.

    `Connection.backup()` is WAL-safe and includes commits that still live only
    in the `-wal` file. The destination is then switched to `journal_mode =
    DELETE`, so no `-wal`/`-shm` sidecar is needed to read or move it.
    """
    source = sqlite3.connect(source_path)
    try:
        target = sqlite3.connect(target_path)
        try:
            source.backup(target)
            target.execute("PRAGMA journal_mode = DELETE")
            target.commit()
        finally:
            target.close()
    finally:
        source.close()
    _remove_sqlite_sidecars(target_path)


def export_database(db_path: str | os.PathLike[str] | None = None) -> bytes:
    """Return a consistent, standalone SQLite snapshot of the live database."""
    live_path = resolve_db_path(db_path)
    if not live_path.is_file():
        raise FileNotFoundError(f"database not found: {live_path}")
    live_path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(
        prefix=".gym-export-", suffix=".db", dir=str(live_path.parent)
    )
    os.close(fd)
    temp_path = Path(temp_name)
    _remove_sqlite_files(temp_path)
    try:
        _write_sqlite_snapshot(live_path, temp_path)
        return temp_path.read_bytes()
    finally:
        _remove_sqlite_files(temp_path)


def backup_summary(conn: sqlite3.Connection) -> dict:
    """Counts and latest session date shown in the inspect/restore previews.

    `workout_templates` arrived after the oldest supported schema; a backup that
    predates it summarizes as zero templates until import runs `init_db`.
    """
    tables = {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    templates_count = (
        conn.execute("SELECT COUNT(*) FROM workout_templates").fetchone()[0]
        if "workout_templates" in tables
        else 0
    )
    return {
        "sessions_count": conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0],
        "exercises_count": conn.execute("SELECT COUNT(*) FROM exercises").fetchone()[0],
        "templates_count": templates_count,
        "latest_session_date": conn.execute(
            "SELECT MAX(date) FROM sessions"
        ).fetchone()[0],
    }


def _validate_backup_payload(payload: bytes) -> None:
    if not payload:
        raise BackupError("backup_empty")
    if len(payload) > BACKUP_MAX_BYTES:
        raise BackupError("backup_too_large", max_mb=BACKUP_MAX_MB)
    if not payload.startswith(SQLITE_HEADER):
        raise BackupError("backup_invalid_format")


def _validate_staged_database(path: Path) -> None:
    """Check integrity and required tables on an isolated staged file."""
    conn = sqlite3.connect(path)
    try:
        try:
            row = conn.execute("PRAGMA integrity_check").fetchone()
            if row is None or row[0] != "ok":
                raise BackupError("backup_corrupt")
            tables = {
                table[0]
                for table in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
        except sqlite3.DatabaseError as error:
            raise BackupError("backup_corrupt") from error
    finally:
        conn.close()
    missing = [table for table in BACKUP_REQUIRED_TABLES if table not in tables]
    if missing:
        raise BackupError(
            "backup_incompatible_schema", tables=", ".join(missing)
        )


def stage_backup_file(
    payload: bytes, db_path: str | os.PathLike[str] | None = None
) -> Path:
    """Write and validate an upload in an isolated file beside the live DB.

    The file sits in the same directory as `GYM_DB_PATH` so a later
    `os.replace()` stays on one filesystem and is atomic. The live database is
    never opened or touched here; the caller removes the returned file.
    """
    _validate_backup_payload(payload)
    live_path = resolve_db_path(db_path)
    live_path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(
        prefix=".gym-backup-", suffix=".db", dir=str(live_path.parent)
    )
    os.close(fd)
    staged = Path(temp_name)
    try:
        _remove_sqlite_files(staged)
        staged.write_bytes(payload)
        _validate_staged_database(staged)
    except BaseException:
        _remove_sqlite_files(staged)
        raise
    return staged


def inspect_backup(
    payload: bytes, db_path: str | os.PathLike[str] | None = None
) -> dict:
    """Validate an upload in isolation and return its summary; live DB untouched."""
    staged = stage_backup_file(payload, db_path)
    try:
        conn = sqlite3.connect(staged)
        try:
            return backup_summary(conn)
        except sqlite3.DatabaseError as error:
            raise BackupError("backup_corrupt") from error
        finally:
            conn.close()
    finally:
        _remove_sqlite_files(staged)


def _prepare_staged_database(staged: Path) -> None:
    """Run startup migrations on the staged copy and make it single-file clean."""
    conn = sqlite3.connect(staged, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        init_db(conn)
        conn.commit()
        mode = conn.execute("PRAGMA journal_mode = DELETE").fetchone()[0]
        if str(mode).lower() != "delete":
            raise BackupError("backup_import_failed")
    finally:
        conn.close()
    _remove_sqlite_sidecars(staged)


def _pre_import_path(live_path: Path) -> Path:
    return live_path.with_name(live_path.name + PRE_IMPORT_SUFFIX)


def _snapshot_live_database(live_path: Path) -> Path:
    """Write the pre-import safety copy `<db>.pre-import.bak` atomically."""
    pre_import = _pre_import_path(live_path)
    fd, temp_name = tempfile.mkstemp(
        prefix=f".{pre_import.name}.", suffix=".tmp", dir=str(live_path.parent)
    )
    os.close(fd)
    temp_path = Path(temp_name)
    _remove_sqlite_files(temp_path)
    try:
        _write_sqlite_snapshot(live_path, temp_path)
        os.replace(temp_path, pre_import)
        _remove_sqlite_sidecars(pre_import)
    except BaseException:
        _remove_sqlite_files(temp_path)
        raise
    return pre_import


def _rollback_import(pre_import: Path, live_path: Path) -> None:
    """Put the pre-import safety copy back over the live database atomically."""
    rollback_path = live_path.with_name(f".{live_path.name}.rollback.tmp")
    _remove_sqlite_files(rollback_path)
    shutil.copyfile(pre_import, rollback_path)
    _remove_sqlite_sidecars(live_path)
    os.replace(rollback_path, live_path)
    _remove_sqlite_sidecars(live_path)


def _verify_live_database(path: Path) -> dict:
    """Read back the replaced database; raises BackupError if it is not usable."""
    conn = sqlite3.connect(path)
    try:
        try:
            row = conn.execute("PRAGMA integrity_check").fetchone()
            if row is None or row[0] != "ok":
                raise BackupError("backup_import_failed")
            return backup_summary(conn)
        except sqlite3.DatabaseError as error:
            raise BackupError("backup_import_failed") from error
    finally:
        conn.close()


def restore_backup(
    payload: bytes,
    live_conn: sqlite3.Connection | None = None,
    db_path: str | os.PathLike[str] | None = None,
) -> dict:
    """Validate, migrate and atomically replace the live DB with the upload.

    Validation and `init_db()` run on a staged copy first. The live connection
    (when given) is closed before the swap so no old handle or sidecar outlives
    the replaced file. A pre-import safety snapshot is kept at
    `<db>.pre-import.bak`; any failure after the swap restores it. Returns the
    verified restored summary.
    """
    live_path = resolve_db_path(db_path)
    staged = stage_backup_file(payload, live_path)
    pre_import: Path | None = None
    swapped = False
    try:
        _prepare_staged_database(staged)
        pre_import = _snapshot_live_database(live_path)
        if live_conn is not None:
            live_conn.close()
        _remove_sqlite_sidecars(live_path)
        os.replace(staged, live_path)
        swapped = True
        return _verify_live_database(live_path)
    except BackupError:
        if swapped and pre_import is not None:
            _rollback_import(pre_import, live_path)
        raise
    except Exception as error:  # noqa: BLE001 - any staging/swap failure is a 400
        if swapped and pre_import is not None:
            _rollback_import(pre_import, live_path)
        raise BackupError("backup_import_failed") from error
    finally:
        _remove_sqlite_files(staged)
