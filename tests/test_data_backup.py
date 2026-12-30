"""Data backup contract: WAL-safe export, isolated inspect, atomic import.

Covers the `data-backup` capability added by `db-backup-and-webp-media`:
- `GET /api/backup/export` returns a self-contained, WAL-consistent SQLite
  snapshot (`Cache-Control: no-store`, dated attachment filename).
- `POST /api/backup/inspect` validates an upload in an isolated temp file and
  returns current/incoming summaries without touching live data.
- `POST /api/backup/import` validates, migrates (`db.init_db`) and atomically
  replaces the live DB, keeps a `<db>.pre-import.bak` safety copy and rolls back
  to it on any failure.
- Rejections are HTTP 400 with a localized message in the stored
  `settings.language` (`en` + `uk`), and existing data stays identical.
"""

from __future__ import annotations

import os
import re
import sqlite3
from datetime import date
from pathlib import Path

import pytest

from backend import db, i18n
from backend.seed import EXERCISES
from conftest import set_language

CYRILLIC = re.compile(r"[А-Яа-яІіЇїЄєҐґ]")
SQLITE_HEADER = b"SQLite format 3\x00"
SUMMARY_KEYS = {
    "sessions_count",
    "exercises_count",
    "templates_count",
    "latest_session_date",
}

# The schema as shipped by v0.1.5: `muscle_groups.day` allows 1 and 2 only,
# `exercises` has neither `name_en` nor `source_id` nor later columns, `sessions`
# has no template columns, and `workout_templates` does not exist yet. A backup
# from that release must still pass inspect and migrate during import staging.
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
def _live_path() -> Path:
    return Path(os.environ["GYM_DB_PATH"])


def _connect_plain(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path, check_same_thread=False)


def _snapshot(path: Path | None = None) -> dict:
    """Every user-visible table as ordered rows, for exact equality checks."""
    conn = _connect_plain(path or _live_path())
    try:
        return {
            "muscle_groups": conn.execute(
                "SELECT * FROM muscle_groups ORDER BY id"
            ).fetchall(),
            "exercises": conn.execute("SELECT * FROM exercises ORDER BY id").fetchall(),
            "sessions": conn.execute("SELECT * FROM sessions ORDER BY id").fetchall(),
            "session_exercises": conn.execute(
                "SELECT * FROM session_exercises ORDER BY id"
            ).fetchall(),
            "workout_templates": conn.execute(
                "SELECT * FROM workout_templates ORDER BY id"
            ).fetchall(),
            "workout_template_groups": conn.execute(
                "SELECT * FROM workout_template_groups ORDER BY template_id, position"
            ).fetchall(),
            "settings": conn.execute("SELECT * FROM settings ORDER BY key").fetchall(),
        }
    finally:
        conn.close()


def _summary_from(path: Path) -> dict:
    conn = _connect_plain(path)
    try:
        return db.backup_summary(conn)
    finally:
        conn.close()


def _export(client) -> bytes:
    response = client.get("/api/backup/export")
    assert response.status_code == 200, response.text
    return response.content


def _exercise_id(client) -> int:
    return client.get("/api/exercises").json()[0]["id"]


def _create_session(client, when: str, notes: str) -> dict:
    response = client.post(
        "/api/sessions",
        json={
            "date": when,
            "duration_minutes": 45,
            "calories": 320,
            "body_weight": 80.5,
            "feel_rating": 4,
            "discomfort": False,
            "user_notes": notes,
            "exercises": [{"exercise_id": _exercise_id(client), "completed": True}],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _post_backup(client, endpoint: str, payload: bytes):
    return client.post(
        endpoint,
        content=payload,
        headers={"Content-Type": "application/x-sqlite3"},
    )


def _temp_artifacts(directory: Path) -> list[str]:
    """Staged uploads/exports must be cleaned up, never left beside the DB."""
    return sorted(path.name for path in directory.iterdir() if path.name.startswith(".gym-"))


def _invalid_cases(tmp_path: Path, valid_export: bytes):
    unrelated_path = tmp_path / "unrelated.db"
    conn = sqlite3.connect(unrelated_path)
    try:
        conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT)")
        conn.execute("INSERT INTO notes (body) VALUES ('not a gym tracker schema')")
        conn.commit()
    finally:
        conn.close()
    return [
        ("empty", b"", "backup_empty", {}),
        (
            "plain text",
            b"this is not a sqlite database",
            "backup_invalid_format",
            {},
        ),
        ("truncated bytes", valid_export[:160], "backup_corrupt", {}),
        ("corrupt header", SQLITE_HEADER + b"\xff" * 4096, "backup_corrupt", {}),
        (
            "unrelated sqlite schema",
            unrelated_path.read_bytes(),
            "backup_incompatible_schema",
            {"tables": "muscle_groups, exercises, sessions, session_exercises, settings"},
        ),
    ]


def _legacy_backup(path: Path) -> bytes:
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


# -------------------------------------------------------------------- export
def test_export_is_a_consistent_self_contained_snapshot_with_uncheckpointed_wal_commits(
    client, tmp_path
):
    _create_session(client, "2026-12-15", "logged before export")
    settings = client.put(
        "/api/settings",
        json={"language": "en", "per_group_count": 3, "allowed_repeats": 2},
    )
    assert settings.status_code == 200, settings.text
    template = client.post(
        "/api/templates",
        json={
            "name": "Export template",
            "groups": [{"muscle_group_id": "chest", "exercise_count": 2}],
        },
    )
    assert template.status_code == 201, template.text

    live_path = _live_path()
    # Hold a WAL writer open with autocheckpoint off: the row below exists only
    # in the `-wal` sidecar and is absent from the main database file's bytes.
    writer = db.connect(live_path)
    writer.execute("PRAGMA wal_autocheckpoint = 0")
    writer.execute(
        "INSERT INTO sessions (day, date, user_notes) VALUES (NULL, '2026-12-16',"
        " 'uncheckpointed wal commit')"
    )
    writer.commit()
    wal_path = Path(str(live_path) + "-wal")
    assert wal_path.is_file() and wal_path.stat().st_size > 0
    assert b"uncheckpointed wal commit" not in live_path.read_bytes()
    try:
        expected_snapshot = _snapshot(live_path)
        response = client.get("/api/backup/export")
    finally:
        writer.close()

    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/x-sqlite3"
    assert response.headers["cache-control"] == "no-store"
    filename = f"gym-tracker-backup-{date.today().isoformat()}.db"
    assert response.headers["content-disposition"] == (
        f'attachment; filename="{filename}"'
    )
    payload = response.content
    assert payload.startswith(SQLITE_HEADER)

    snapshot_path = tmp_path / "downloaded-backup.db"
    snapshot_path.write_bytes(payload)
    assert not Path(str(snapshot_path) + "-wal").exists()
    conn = _connect_plain(snapshot_path)
    try:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
        notes = [row[0] for row in conn.execute("SELECT user_notes FROM sessions ORDER BY id")]
    finally:
        conn.close()
    assert notes == ["logged before export", "uncheckpointed wal commit"]
    assert _snapshot(snapshot_path) == expected_snapshot
    assert not Path(str(snapshot_path) + "-shm").exists()
    assert _temp_artifacts(tmp_path) == []


# ------------------------------------------------------------------- inspect
def test_inspect_returns_current_and_incoming_summaries_without_touching_live_data(
    client, tmp_path
):
    _create_session(client, "2026-11-01", "older")
    _create_session(client, "2026-12-01", "newer in backup")
    backup = _export(client)
    reference = tmp_path / "inspect-reference.db"
    reference.write_bytes(backup)
    expected_incoming = _summary_from(reference)

    _create_session(client, "2026-12-16", "added after backup")
    expected_current = _summary_from(_live_path())
    before = _snapshot()

    response = _post_backup(client, "/api/backup/inspect", backup)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"current", "incoming"}
    assert set(body["incoming"]) == SUMMARY_KEYS
    assert set(body["current"]) == SUMMARY_KEYS
    assert body["incoming"] == expected_incoming
    assert body["incoming"]["sessions_count"] == 2
    assert body["incoming"]["latest_session_date"] == "2026-12-01"
    assert body["current"] == expected_current
    assert body["current"]["sessions_count"] == 3
    assert body["current"]["latest_session_date"] == "2026-12-16"
    assert _snapshot() == before
    assert _temp_artifacts(tmp_path) == []


# --------------------------------------------------------- localized rejects
@pytest.mark.parametrize("lang", ["en", "uk"])
def test_invalid_uploads_get_400_localized_errors_and_leave_live_data_untouched(
    client, tmp_path, lang
):
    set_language(client, lang)
    cases = _invalid_cases(tmp_path, _export(client))
    before = _snapshot()
    for kind, payload, key, params in cases:
        expected = i18n.t(lang, key, **params)
        if lang == "en":
            assert not CYRILLIC.search(expected), kind
        else:
            assert CYRILLIC.search(expected), kind
        for endpoint in ("/api/backup/inspect", "/api/backup/import"):
            response = _post_backup(client, endpoint, payload)
            assert response.status_code == 400, (kind, endpoint, response.text)
            assert response.json() == {"detail": expected}, (kind, endpoint)
            assert _snapshot() == before, (kind, endpoint)
            assert client.get("/api/settings").json()["language"] == lang
            assert _temp_artifacts(tmp_path) == [], (kind, endpoint)


def test_upload_over_the_size_limit_is_rejected_before_staging(tmp_path):
    payload = SQLITE_HEADER + b"\x00" * db.BACKUP_MAX_BYTES
    assert len(payload) > db.BACKUP_MAX_BYTES
    with pytest.raises(db.BackupError) as raised:
        db.stage_backup_file(payload, tmp_path / "test.db")
    assert raised.value.message_key == "backup_too_large"
    assert raised.value.params == {"max_mb": 50}
    assert _temp_artifacts(tmp_path) == []


# -------------------------------------------------------------------- import
def test_import_replaces_active_data_atomically_and_returns_the_restored_summary(
    client, tmp_path
):
    _create_session(client, "2026-12-01", "kept session")
    settings = client.put("/api/settings", json={"language": "en", "per_group_count": 3})
    assert settings.status_code == 200, settings.text
    template = client.post(
        "/api/templates",
        json={
            "name": "Kept template",
            "groups": [{"muscle_group_id": "back", "exercise_count": 2}],
        },
    )
    assert template.status_code == 201, template.text
    backup = _export(client)
    backup_file = tmp_path / "backup-for-import.db"
    backup_file.write_bytes(backup)
    expected_restored = _summary_from(backup_file)
    snapshot_before_mutation = _snapshot()

    # Mutate the live database: extra session, extra template, new settings.
    _create_session(client, "2026-12-16", "dropped by restore")
    extra = client.post(
        "/api/templates",
        json={
            "name": "Dropped template",
            "groups": [{"muscle_group_id": "chest", "exercise_count": 1}],
        },
    )
    assert extra.status_code == 201, extra.text
    changed = client.put("/api/settings", json={"language": "uk", "per_group_count": 2})
    assert changed.status_code == 200, changed.text
    snapshot_before_import = _snapshot()
    assert snapshot_before_import != snapshot_before_mutation

    response = _post_backup(client, "/api/backup/import", backup)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"restored"}
    assert set(body["restored"]) == SUMMARY_KEYS
    assert body["restored"] == expected_restored
    assert expected_restored["sessions_count"] == 1
    assert expected_restored["templates_count"] == 3
    assert expected_restored["latest_session_date"] == "2026-12-01"

    assert _snapshot() == snapshot_before_mutation
    sessions = client.get("/api/sessions").json()
    assert [session["date"] for session in sessions] == ["2026-12-01"]
    assert client.get("/api/settings").json()["per_group_count"] == 3
    names = [item["name"] for item in client.get("/api/templates").json()]
    assert names.count("Kept template") == 1
    assert "Dropped template" not in names

    pre_import = Path(str(_live_path()) + ".pre-import.bak")
    assert pre_import.is_file()
    assert _snapshot(pre_import) == snapshot_before_import
    assert _temp_artifacts(tmp_path) == []


def test_older_schema_backup_is_migrated_during_staging_before_the_swap(
    client, tmp_path
):
    legacy = _legacy_backup(tmp_path / "legacy-v0.1.5.db")
    before_import = _snapshot()

    preview = _post_backup(client, "/api/backup/inspect", legacy)
    assert preview.status_code == 200, preview.text
    assert preview.json()["incoming"] == {
        "sessions_count": 1,
        "exercises_count": 1,
        "templates_count": 0,
        "latest_session_date": "2026-11-20",
    }
    assert _snapshot() == before_import
    assert _temp_artifacts(tmp_path) == []

    response = _post_backup(client, "/api/backup/import", legacy)
    assert response.status_code == 200, response.text
    assert response.json()["restored"] == {
        "sessions_count": 1,
        "exercises_count": len(EXERCISES) + 1,
        "templates_count": 2,
        "latest_session_date": "2026-11-20",
    }

    live_path = _live_path()
    conn = _connect_plain(live_path)
    try:
        exercise_columns = {
            row[1] for row in conn.execute("PRAGMA table_info(exercises)")
        }
        sessions_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'sessions'"
        ).fetchone()[0]
    finally:
        conn.close()
    assert {
        "name_en",
        "source_id",
        "instructions_en",
        "measure",
        "knee_safe",
    } <= exercise_columns
    assert "day IS NULL OR day IN (1, 2)" in sessions_sql

    sessions = client.get("/api/sessions").json()
    assert len(sessions) == 1
    assert sessions[0]["date"] == "2026-11-20"
    detail = client.get(f"/api/sessions/{sessions[0]['id']}").json()
    assert detail["exercises"][0]["name"] == "Legacy Press"
    settings = client.get("/api/settings").json()
    assert settings["language"] == "uk"
    assert settings["per_group_count"] == 4
    assert any(
        row["name"] == "Legacy Press" for row in client.get("/api/exercises").json()
    )
    pre_import = Path(str(live_path) + ".pre-import.bak")
    assert pre_import.is_file()
    assert _snapshot(pre_import) == before_import


def test_failed_import_after_swap_rolls_back_to_the_pre_import_data(
    client, tmp_path, monkeypatch
):
    set_language(client, "en")
    _create_session(client, "2026-12-01", "first live session")
    incoming = _export(client)
    _create_session(client, "2026-12-12", "second live session")
    switched = client.put("/api/settings", json={"language": "uk", "per_group_count": 2})
    assert switched.status_code == 200, switched.text
    before = _snapshot()

    def fail_verification(_path):
        raise db.BackupError("backup_import_failed")

    monkeypatch.setattr(db, "_verify_live_database", fail_verification)
    response = _post_backup(client, "/api/backup/import", incoming)
    assert response.status_code == 400, response.text
    assert response.json() == {"detail": i18n.t("uk", "backup_import_failed")}
    assert _snapshot() == before
    assert client.get("/api/settings").json()["language"] == "uk"
    assert len(client.get("/api/sessions").json()) == 2
    pre_import = Path(str(_live_path()) + ".pre-import.bak")
    assert pre_import.is_file()
    assert _snapshot(pre_import) == before
    rollback_temp = _live_path().with_name(f".{_live_path().name}.rollback.tmp")
    assert not rollback_temp.exists()
    assert _temp_artifacts(tmp_path) == []


def test_failed_import_during_staging_leaves_the_live_database_and_no_safety_copy(
    client, tmp_path, monkeypatch
):
    _create_session(client, "2026-12-14", "live data stays")
    incoming = _export(client)
    before = _snapshot()

    def exploding_init(_conn):
        raise RuntimeError("migration failed")

    monkeypatch.setattr(db, "init_db", exploding_init)
    response = _post_backup(client, "/api/backup/import", incoming)
    assert response.status_code == 400, response.text
    assert response.json() == {"detail": i18n.t("en", "backup_import_failed")}
    assert _snapshot() == before
    assert not Path(str(_live_path()) + ".pre-import.bak").exists()
    assert _temp_artifacts(tmp_path) == []
