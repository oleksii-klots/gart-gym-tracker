"""§1 of `2026-12-14-bilingual-ui`: settings/DB language layer + English data.

Contracts covered:
- `settings.language` defaults to `en` on a fresh DB and upgrades to `uk` once
  on a pre-bilingual DB; unknown writes are refused; corrupt reads raise.
- every shipped seed row carries `name_en`, every noted seed row `notes_en`;
  startup backfills are idempotent and never overwrite user values.
- payloads expose `notes_en` / muscle-group `name_en`; PATCHing `notes` clears
  `notes_en`.
- fresh starter templates seed in English; the canonical display map localizes
  only unchanged shipped names.
"""

from __future__ import annotations

import pytest

from backend import db
from backend.seed import (
    DEFAULT_LANGUAGE,
    DEFAULT_SETTINGS,
    DISPLAY_NAMES_EN_UK,
    EXERCISES,
    LANGUAGES,
    MUSCLE_GROUPS,
    MUSCLE_GROUP_NAMES_EN,
    STARTER_TEMPLATE_NAMES,
    localize_display_name,
)
from conftest import starter_selection

SEED_BY_NAME = {exercise["name"]: exercise for exercise in EXERCISES}
NOTED_SEEDS = [exercise for exercise in EXERCISES if exercise.get("notes")]


# --------------------------------------------------------------- §1.1 seed data
def test_seed_language_constants_and_english_coverage():
    assert LANGUAGES == ("en", "uk")
    assert DEFAULT_LANGUAGE == "en"
    assert DEFAULT_SETTINGS["language"] == "en"
    assert len(EXERCISES) == 69
    assert all(exercise.get("legacy_name") for exercise in EXERCISES)
    assert len(NOTED_SEEDS) == 19
    assert all(exercise.get("legacy_notes") for exercise in NOTED_SEEDS)
    assert len(MUSCLE_GROUPS) == 11
    assert all(group.get("legacy_name") for group in MUSCLE_GROUPS)
    assert MUSCLE_GROUP_NAMES_EN == {
        group["id"]: group["legacy_name"] for group in MUSCLE_GROUPS
    }


# ------------------------------------------------------------ §1.2 settings DB
def test_fresh_database_defaults_language_to_english(client):
    settings = client.get("/api/settings").json()
    assert settings["language"] == "en"


def test_fresh_database_stores_english_language_in_settings_table(tmp_path):
    conn = db.connect(tmp_path / "fresh.db")
    try:
        db.init_db(conn)
        raw = conn.execute(
            "SELECT value FROM settings WHERE key = 'language'"
        ).fetchone()["value"]
        assert raw == "en"
    finally:
        conn.close()


def test_upgraded_pre_bilingual_database_keeps_ukrainian_once(tmp_path):
    conn = _pre_bilingual_db(tmp_path / "upgraded.db")
    try:
        assert "language" not in {
            row["key"] for row in conn.execute("SELECT key FROM settings")
        }
        db.init_db(conn)
        assert conn.execute(
            "SELECT value FROM settings WHERE key = 'language'"
        ).fetchone()["value"] == "uk"
        assert db.get_settings(conn)["language"] == "uk"

        # A second start never rewrites the user's choice.
        conn.execute("UPDATE settings SET value = 'en' WHERE key = 'language'")
        conn.commit()
        db.init_db(conn)
        assert db.get_settings(conn)["language"] == "en"
    finally:
        conn.close()


def test_upgraded_database_language_check_is_idempotent_for_uk(tmp_path):
    conn = _pre_bilingual_db(tmp_path / "upgraded.db")
    try:
        db.init_db(conn)
        assert db._default_upgraded_language(conn) is False
        assert db.get_settings(conn)["language"] == "uk"
    finally:
        conn.close()


def test_put_settings_accepts_both_languages_and_persists(client):
    body = _valid_settings_body()
    for language in ("uk", "en"):
        response = client.put("/api/settings", json={**body, "language": language})
        assert response.status_code == 200, response.text
        assert response.json()["language"] == language
        assert client.get("/api/settings").json()["language"] == language


@pytest.mark.parametrize("bad_language", ["de", "", "EN", "uk-UA"])
def test_put_settings_rejects_unsupported_language_and_keeps_stored_value(
    client, bad_language
):
    assert client.put("/api/settings", json=_valid_settings_body()).status_code == 200
    before = client.get("/api/settings").json()["language"]

    response = client.put(
        "/api/settings", json={**_valid_settings_body(), "language": bad_language}
    )
    assert response.status_code == 422
    assert client.get("/api/settings").json()["language"] == before


def test_put_settings_language_only_body_updates_language_and_keeps_other_settings_identical(
    client,
):
    for language in ("uk", "en"):
        before = client.get("/api/settings").json()
        before_rows = _raw_settings_rows(client)

        response = client.put("/api/settings", json={"language": language})

        assert response.status_code == 200, response.text
        assert response.json()["language"] == language
        assert client.get("/api/settings").json()["language"] == language
        assert {
            key: value for key, value in response.json().items() if key != "language"
        } == {key: value for key, value in before.items() if key != "language"}
        after_rows = _raw_settings_rows(client)
        assert {
            key: value for key, value in after_rows.items() if key != "language"
        } == {
            key: value for key, value in before_rows.items() if key != "language"
        }
        assert after_rows["language"] == language


@pytest.mark.parametrize("bad_language", ["de", ""])
def test_put_settings_language_only_body_rejects_unsupported_language_and_keeps_store(
    client, bad_language
):
    assert client.put("/api/settings", json={"language": "uk"}).status_code == 200
    before = client.get("/api/settings").json()
    before_rows = _raw_settings_rows(client)

    response = client.put("/api/settings", json={"language": bad_language})

    assert response.status_code == 422, response.text
    assert client.get("/api/settings").json() == before
    assert _raw_settings_rows(client) == before_rows


def test_put_settings_partial_body_without_language_changes_only_that_setting(client):
    assert client.put("/api/settings", json={"language": "uk"}).status_code == 200
    before = client.get("/api/settings").json()
    before_rows = _raw_settings_rows(client)
    assert before["per_group_count"] != 2

    response = client.put("/api/settings", json={"per_group_count": 2})

    assert response.status_code == 200, response.text
    after = response.json()
    assert after["per_group_count"] == 2
    assert after["language"] == before["language"] == "uk"
    assert {key: value for key, value in after.items() if key != "per_group_count"} == {
        key: value for key, value in before.items() if key != "per_group_count"
    }
    after_rows = _raw_settings_rows(client)
    assert after_rows["per_group_count"] == "2"
    assert {
        key: value for key, value in after_rows.items() if key != "per_group_count"
    } == {
        key: value for key, value in before_rows.items() if key != "per_group_count"
    }


@pytest.mark.parametrize(
    "payload",
    [
        {"per_group_count": 99},
        {"per_group_count": -1},
        {"compound_min": 5},
        {"compound_min": -1},
        {"rotation_window": 11},
        {"rotation_window": -1},
        {"allowed_repeats": 21},
        {"allowed_repeats": -1},
    ],
    ids=lambda payload: f"{next(iter(payload))}={next(iter(payload.values()))}",
)
def test_put_settings_partial_body_out_of_range_value_is_rejected(client, payload):
    before = client.get("/api/settings").json()
    before_rows = _raw_settings_rows(client)

    response = client.put("/api/settings", json=payload)

    assert response.status_code == 422, response.text
    assert client.get("/api/settings").json() == before
    assert _raw_settings_rows(client) == before_rows


def test_put_settings_empty_body_is_a_no_op(client):
    before = client.get("/api/settings").json()
    before_rows = _raw_settings_rows(client)

    response = client.put("/api/settings", json={})

    assert response.status_code == 200, response.text
    assert response.json() == before
    assert client.get("/api/settings").json() == before
    assert _raw_settings_rows(client) == before_rows


def test_corrupt_stored_language_raises_value_error(client):
    conn = db.connect()
    try:
        conn.execute("UPDATE settings SET value = 'de' WHERE key = 'language'")
        conn.commit()
        with pytest.raises(ValueError, match="language"):
            db.get_settings(conn)
    finally:
        conn.close()


def test_save_settings_rejects_unknown_language_with_value_error(client):
    conn = db.connect()
    try:
        with pytest.raises(ValueError, match="language"):
            db.save_settings(conn, {"language": "de"})
        assert db.get_settings(conn)["language"] == "en"
    finally:
        conn.close()


# -------------------------------------------- §1.3 notes_en + startup backfills
def test_fresh_database_seeds_english_name_and_note_for_every_shipped_row(tmp_path):
    conn = db.connect(tmp_path / "fresh.db")
    try:
        db.init_db(conn)
        rows = list(conn.execute("SELECT name, name_en, notes, notes_en FROM exercises"))
        assert len(rows) == len(EXERCISES) == 69
        assert all(row["name_en"] for row in rows)
        for row in rows:
            if row["notes"]:
                assert row["notes_en"], row["name"]
        for exercise in NOTED_SEEDS:
            row = conn.execute(
                "SELECT notes_en FROM exercises WHERE name = ?", (exercise["name"],)
            ).fetchone()
            assert row["notes_en"] == exercise["legacy_notes"]
    finally:
        conn.close()


def test_upgrade_adds_notes_en_and_backfills_without_overwriting_user_values(tmp_path):
    conn = _pre_bilingual_db(tmp_path / "upgraded.db")
    try:
        # User edits before the upgrade: a custom note on a noted seed row and a
        # custom name_en on another seed row must both survive untouched.
        noted_edit = NOTED_SEEDS[0]["name"]
        conn.execute(
            "UPDATE exercises SET notes = ? WHERE name = ?",
            ("моя власна нотатка", noted_edit),
        )
        name_en_edit = EXERCISES[0]["name"]
        conn.execute(
            "UPDATE exercises SET name_en = ? WHERE name = ?",
            ("My own English name", name_en_edit),
        )
        conn.commit()
        assert "notes_en" not in {
            row["name"] for row in conn.execute("PRAGMA table_info(exercises)")
        }

        db.init_db(conn)

        columns = {row["name"] for row in conn.execute("PRAGMA table_info(exercises)")}
        assert "notes_en" in columns

        # The edited note keeps its user text and gets no seed translation.
        edited = conn.execute(
            "SELECT notes, notes_en FROM exercises WHERE name = ?", (noted_edit,)
        ).fetchone()
        assert edited["notes"] == "моя власна нотатка"
        assert edited["notes_en"] is None

        # The explicitly-set English name is never overwritten.
        assert conn.execute(
            "SELECT name_en FROM exercises WHERE name = ?", (name_en_edit,)
        ).fetchone()["name_en"] == "My own English name"

        # Every other seed row gets both English fields.
        rows = list(conn.execute("SELECT name, notes, name_en, notes_en FROM exercises"))
        assert len(rows) == len(EXERCISES) == 69
        for row in rows:
            seed = SEED_BY_NAME[row["name"]]
            if row["name"] == name_en_edit:
                continue
            assert row["name_en"] == seed["legacy_name"]
            if row["notes"] and row["name"] != noted_edit:
                assert row["notes_en"] == seed["legacy_notes"]

        assert conn.execute(
            "SELECT COUNT(*) FROM exercises WHERE name_en IS NULL OR name_en = ''"
        ).fetchone()[0] == 0
        assert conn.execute(
            "SELECT COUNT(*) FROM exercises WHERE notes IS NOT NULL"
            " AND notes_en IS NULL AND name != ?",
            (noted_edit,),
        ).fetchone()[0] == 0

        # Second start is a no-op for both backfills.
        assert db.backfill_seed_name_en(conn) == 0
        assert db.backfill_seed_notes_en(conn) == 0
    finally:
        conn.close()


def test_renamed_seed_row_is_not_matched_by_the_backfill(tmp_path):
    conn = _pre_bilingual_db(tmp_path / "renamed.db")
    try:
        original = EXERCISES[0]["name"]
        conn.execute(
            "UPDATE exercises SET name = ? WHERE name = ?", ("Моя перейменована вправа", original)
        )
        conn.commit()
        db.init_db(conn)
        row = conn.execute(
            "SELECT name, name_en FROM exercises WHERE name = ?",
            ("Моя перейменована вправа",),
        ).fetchone()
        assert row["name_en"] is None
    finally:
        conn.close()


# ------------------------------------------------------- §1.4 API payload fields
def test_muscle_groups_expose_english_name_for_every_group(client):
    groups = client.get("/api/muscle-groups").json()
    assert len(groups) == 11
    for group in groups:
        assert group["name_en"] == MUSCLE_GROUP_NAMES_EN[group["id"]]
        assert group["name_en"]


def test_exercise_library_and_detail_expose_notes_en(client):
    noted = NOTED_SEEDS[0]
    library = client.get("/api/exercises").json()
    row = next(ex for ex in library if ex["name"] == noted["name"])
    assert row["notes_en"] == noted["legacy_notes"]

    detail = client.get(f"/api/exercises/{row['id']}").json()
    assert detail["notes_en"] == noted["legacy_notes"]


def test_session_payload_exposes_notes_en(client):
    noted = NOTED_SEEDS[0]
    exercise = next(
        ex for ex in client.get("/api/exercises").json() if ex["name"] == noted["name"]
    )
    created = client.post(
        "/api/sessions",
        json={"date": "2026-12-14", "exercises": [{"exercise_id": exercise["id"]}]},
    )
    assert created.status_code == 201, created.text
    row = created.json()["exercises"][0]
    assert row["notes_en"] == noted["legacy_notes"]


def test_draft_payload_exposes_notes_en(client):
    response = client.post(
        "/api/workouts/generate", json={**starter_selection(client, 1), "seed": 7}
    )
    assert response.status_code == 200, response.text
    exercises = [
        exercise
        for group in response.json()["groups"]
        for exercise in group["exercises"]
    ]
    assert all("notes_en" in exercise for exercise in exercises)
    assert any(exercise["notes_en"] for exercise in exercises)


def test_patch_notes_clears_stale_notes_en(client):
    noted = NOTED_SEEDS[0]
    exercise = next(
        ex for ex in client.get("/api/exercises").json() if ex["name"] == noted["name"]
    )
    assert exercise["notes_en"] == noted["legacy_notes"]

    response = client.patch(
        f"/api/exercises/{exercise['id']}", json={"notes": "Моя нотатка"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["notes"] == "Моя нотатка"
    assert body["notes_en"] is None
    assert client.get(f"/api/exercises/{exercise['id']}").json()["notes_en"] is None


def test_patch_unrelated_field_keeps_notes_en(client):
    noted = NOTED_SEEDS[0]
    exercise = next(
        ex for ex in client.get("/api/exercises").json() if ex["name"] == noted["name"]
    )
    response = client.patch(
        f"/api/exercises/{exercise['id']}", json={"rest_seconds": 75}
    )
    assert response.status_code == 200, response.text
    assert response.json()["notes_en"] == noted["legacy_notes"]


# ------------------------------------------- §1.5 starter templates + display map
def test_fresh_database_seeds_starter_templates_in_english(client):
    templates = client.get("/api/templates").json()
    assert [template["name"] for template in templates] == list(
        STARTER_TEMPLATE_NAMES["en"]
    )


def test_canonical_display_map_localizes_shipped_names_both_ways():
    pairs = {
        "🏋️ День 1 · Спина / Груди / Руки": "🏋️ Day 1 · Back / Chest / Arms",
        "🦵 День 2 · Плечі / Ноги": "🦵 Day 2 · Shoulders / Legs",
        "Свій день": "Custom day",
        "Тренування": "Workout",
    }
    assert DISPLAY_NAMES_EN_UK == pairs
    for uk, en in pairs.items():
        assert localize_display_name(uk, "en") == en
        assert localize_display_name(en, "uk") == uk
        assert localize_display_name(uk, "uk") == uk
        assert localize_display_name(en, "en") == en


def test_user_renamed_template_never_matches_the_display_map(client):
    assert localize_display_name("Мій день 1", "en") == "Мій день 1"
    template = client.get("/api/templates").json()[0]
    renamed = "Мій день 1"
    response = client.patch(f"/api/templates/{template['id']}", json={"name": renamed})
    assert response.status_code == 200, response.text
    assert localize_display_name(response.json()["name"], "en") == renamed


def test_existing_database_keeps_its_ukrainian_template_rows(tmp_path):
    conn = _pre_bilingual_db(tmp_path / "templates.db")
    try:
        db.init_db(conn)
        names = [
            row["name"]
            for row in conn.execute("SELECT name FROM workout_templates ORDER BY sort_order")
        ]
        assert names == list(STARTER_TEMPLATE_NAMES["uk"])
    finally:
        conn.close()


# ------------------------------------------------------------------- fixtures
def _raw_settings_rows(client) -> dict:
    conn = db.connect()
    try:
        return {
            row["key"]: row["value"]
            for row in conn.execute("SELECT key, value FROM settings ORDER BY key")
        }
    finally:
        conn.close()


def _valid_settings_body() -> dict:
    return {
        "per_group_count": 3,
        "compound_min": 1,
        "rotation_window": 3,
        "allowed_repeats": 2,
        "max_level": "intermediate",
    }


def _pre_bilingual_db(path):
    """A v0.1.44-shaped database: no `notes_en`, no `language`, NULL name_en."""
    conn = db.connect(path)
    conn.executescript(db.SCHEMA)
    # `db.SCHEMA` is the current DDL; migrate it once and then drop the one
    # column this change adds to reproduce the v0.1.44 table shape.
    db.migrate_schema(conn)
    conn.execute("ALTER TABLE exercises DROP COLUMN notes_en")

    for group in MUSCLE_GROUPS:
        conn.execute(
            "INSERT INTO muscle_groups (id, name, day, optional, sort_order)"
            " VALUES (?, ?, ?, ?, ?)",
            (
                group["id"],
                group["name"],
                group["day"],
                1 if group["optional"] else 0,
                group["sort_order"],
            ),
        )
    for exercise in EXERCISES:
        conn.execute(
            "INSERT INTO exercises (name, muscle_group_id, type, equipment, rep_range,"
            " measure, rest_seconds, shoulder_safe, knee_safe, lower_back_safe,"
            " elbow_wrist_safe, active, notes, level)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                exercise["name"],
                exercise["muscle_group_id"],
                exercise["type"],
                exercise["equipment"],
                exercise["rep_range"],
                exercise.get("measure", "reps"),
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
    for key in ("per_group_count", "compound_min", "rotation_window", "allowed_repeats"):
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?)",
            (key, str(DEFAULT_SETTINGS[key])),
        )
    conn.execute(
        "INSERT INTO settings (key, value) VALUES ('active_restrictions', '[\"shoulder\"]')"
    )
    conn.execute("INSERT INTO settings (key, value) VALUES ('templates_seeded', '1')")
    for day, name in enumerate(STARTER_TEMPLATE_NAMES["uk"], start=1):
        conn.execute(
            "INSERT INTO workout_templates (name, sort_order) VALUES (?, ?)",
            (name, day - 1),
        )
    conn.execute(
        "INSERT INTO sessions (day, date, duration_minutes) VALUES (1, '2026-12-01', 50)"
    )
    conn.commit()
    return conn
