"""Task 1.x verification: scaffolding, schema, seeding."""

from __future__ import annotations

import re
from collections import Counter

import pytest

from backend import db
from backend.seed import EXERCISES, MUSCLE_GROUPS, STARTER_TEMPLATES
from conftest import starter_selection, uk_name

CYRILLIC = re.compile(r"[А-Яа-яІіЇїЄєҐґ]")

EQUIPMENT = {"barbell", "dumbbell", "machine", "cable", "bodyweight"}
TYPES = {"compound", "isolation"}


def test_health_endpoint(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_fresh_database_has_eleven_muscle_groups(client):
    response = client.get("/api/muscle-groups")
    assert response.status_code == 200
    groups = response.json()
    assert len(groups) == 11
    assert {g["id"] for g in groups} == {g["id"] for g in MUSCLE_GROUPS}
    assert {g["id"] for g in groups if g["day"] == 1} == {"back", "chest", "biceps", "triceps"}
    assert {g["id"] for g in groups if g["day"] == 2} == {
        "shoulders",
        "quads",
        "hamstrings_glutes",
        "calves",
    }
    # Day-agnostic groups: `abs` and the two optional pools of
    # 2026-12-13-exercise-library-expansion belong to neither training day.
    assert {g["id"] for g in groups if g["day"] == 0} == {"abs", "forearms", "warmup"}
    assert [g["id"] for g in groups if g["optional"]] == ["calves", "forearms", "warmup"]


def test_every_group_has_at_least_six_active_exercises(client):
    response = client.get("/api/exercises")
    assert response.status_code == 200
    counts = Counter(ex["muscle_group_id"] for ex in response.json())
    for group in MUSCLE_GROUPS:
        if group["day"] == 0:
            continue  # the abs pool arrives with the curated import, not the seed
        assert counts[group["id"]] >= 6, f"{group['id']} has only {counts[group['id']]} active exercises"


def test_every_group_except_the_core_and_calves_has_a_safe_compound(client):
    """Every group except calves and the core slot can satisfy the compound minimum.

    Calves (one slot, no compound exercises) and `abs` (the core slot) are both
    exempt from the compound minimum by construction. `forearms` is exempt too
    (2026-12-13-exercise-library-expansion), but its pool does carry one compound
    — `Фермерська ходьба` — so it is checked here like a training group rather
    than skipped.
    """
    library = client.get("/api/exercises").json()
    by_group: dict[str, list[dict]] = {}
    for ex in library:
        by_group.setdefault(ex["muscle_group_id"], []).append(ex)
    for group_id, group_exercises in by_group.items():
        if group_id in ("calves", "abs"):
            continue
        assert any(ex["type"] == "compound" and ex["shoulder_safe"] for ex in group_exercises), group_id


def test_seeded_attributes_are_complete(client):
    for ex in client.get("/api/exercises").json():
        assert ex["name"]
        assert ex["muscle_group_id"]
        assert ex["type"] in TYPES
        assert ex["equipment"] in EQUIPMENT
        assert ex["rep_range"]
        assert isinstance(ex["rest_seconds"], int) and ex["rest_seconds"] > 0
        assert isinstance(ex["shoulder_safe"], bool)
        assert ex["active"] is True


def test_shoulder_safety_flags_match_the_brief(client):
    library = {ex["name"]: ex for ex in client.get("/api/exercises").json()}
    # Face pull and external-rotation work must stay available.
    assert library[uk_name("Face pull")]["shoulder_safe"] is True
    assert library[uk_name("Rear-delt fly (reverse pec-deck)")]["shoulder_safe"] is True
    # Risky overhead / rotational / deep-dip movements are never marked safe.
    for risky in ("Upright row", "Behind-the-neck press", "Bench dips"):
        assert library[uk_name(risky)]["shoulder_safe"] is False, risky


def test_names_are_ukrainian_with_english_identifiers(client):
    """Display names are Ukrainian; slugs and enum values stay English."""
    groups = client.get("/api/muscle-groups").json()
    assert all(CYRILLIC.search(group["name"]) for group in groups), groups
    assert [group["id"] for group in groups] == [
        "back",
        "chest",
        "biceps",
        "triceps",
        "shoulders",
        "quads",
        "hamstrings_glutes",
        "calves",
        "abs",
        "forearms",
        "warmup",
    ]

    library = client.get("/api/exercises").json()
    # The starter pool plus the fixed core default (the curated `Crunches` row).
    assert len(library) == len(EXERCISES) + 1 == 70
    for exercise in library:
        assert CYRILLIC.search(exercise["name"]), exercise["name"]
        assert exercise["muscle_group_id"] in {g["id"] for g in MUSCLE_GROUPS}
        assert exercise["type"] in TYPES
        assert exercise["equipment"] in EQUIPMENT
        assert exercise["rep_range"].strip()

    workout = client.post(
        "/api/workouts/generate", json={**starter_selection(client, 1), "seed": 7}
    ).json()
    assert [group["muscle_group_id"] for group in workout["groups"]] == [
        "back",
        "chest",
        "biceps",
        "triceps",
        "abs",
    ]
    assert all(CYRILLIC.search(group["muscle_group_name"]) for group in workout["groups"])


def test_migration_renames_english_seed_data_and_keeps_sessions(tmp_path):
    """A database seeded by the previous release is renamed in place at startup."""
    conn = db.connect(tmp_path / "legacy.db")
    conn.executescript(db.SCHEMA)
    for group in MUSCLE_GROUPS:
        conn.execute(
            "INSERT INTO muscle_groups (id, name, day, optional, sort_order) VALUES (?, ?, ?, ?, ?)",
            (group["id"], group["legacy_name"], group["day"], 1 if group["optional"] else 0, group["sort_order"]),
        )
    for exercise in EXERCISES:
        conn.execute(
            "INSERT INTO exercises (name, muscle_group_id, type, equipment, rep_range,"
            " rest_seconds, shoulder_safe, active, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                exercise["legacy_name"],
                exercise["muscle_group_id"],
                exercise["type"],
                exercise["equipment"],
                exercise["legacy_rep_range"] or exercise["rep_range"],
                exercise["rest_seconds"],
                1 if exercise["shoulder_safe"] else 0,
                1 if exercise["active"] else 0,
                exercise["legacy_notes"],
            ),
        )
    conn.execute("INSERT INTO settings (key, value) VALUES ('per_group_count', '4')")
    conn.execute(
        "INSERT INTO sessions (day, date, duration_minutes, calories)"
        " VALUES (1, '2026-11-20', 72, 510)"
    )
    conn.commit()
    session_id = conn.execute("SELECT id FROM sessions").fetchone()[0]
    lat_id = conn.execute("SELECT id FROM exercises WHERE name = 'Lat pulldown'").fetchone()[0]
    conn.execute(
        "INSERT INTO session_exercises (session_id, exercise_id, muscle_group_id, position, completed)"
        " VALUES (?, ?, 'back', 0, 1)",
        (session_id, lat_id),
    )
    conn.commit()

    db.init_db(conn)

    names = {row["name"] for row in conn.execute("SELECT name FROM exercises")}
    assert "Lat pulldown" not in names
    assert uk_name("Lat pulldown") in names
    assert not any(name in names for name in (ex["legacy_name"] for ex in EXERCISES))
    assert conn.execute("SELECT COUNT(*) FROM exercises").fetchone()[0] == 69

    group_names = {row["name"] for row in conn.execute("SELECT name FROM muscle_groups")}
    assert "Back" not in group_names
    assert "Спина" in group_names

    # The rename keeps the row identity, so the logged session is untouched.
    logged = conn.execute(
        "SELECT s.date, s.duration_minutes, s.calories, e.name, se.completed"
        " FROM session_exercises se"
        " JOIN sessions s ON s.id = se.session_id"
        " JOIN exercises e ON e.id = se.exercise_id"
        " WHERE se.session_id = ?",
        (session_id,),
    ).fetchone()
    assert logged["date"] == "2026-11-20"
    assert logged["duration_minutes"] == 72
    assert logged["calories"] == 510
    assert logged["name"] == uk_name("Lat pulldown")
    assert logged["completed"] == 1
    assert conn.execute("SELECT value FROM settings WHERE key = 'per_group_count'").fetchone()[0] == "4"

    # Idempotent: a second start changes nothing.
    assert db.migrate_names(conn) == (0, 0)
    assert conn.execute("SELECT COUNT(*) FROM exercises").fetchone()[0] == 69
    conn.close()


def test_migration_only_touches_english_seed_names(tmp_path):
    """User-created rows keep their names."""
    conn = db.connect(tmp_path / "user.db")
    db.init_db(conn)
    conn.execute(
        "INSERT INTO exercises (name, muscle_group_id, type, equipment, rep_range, rest_seconds)"
        " VALUES ('Моя вправа', 'back', 'compound', 'machine', '10-12', 90)"
    )
    conn.commit()

    assert db.migrate_names(conn) == (0, 0)
    assert conn.execute(
        "SELECT COUNT(*) FROM exercises WHERE name = 'Моя вправа'"
    ).fetchone()[0] == 1
    conn.close()


def test_seeding_is_idempotent(tmp_path, monkeypatch):
    path = tmp_path / "idem.db"
    conn = db.connect(path)
    db.init_db(conn)
    first = conn.execute("SELECT COUNT(*) FROM exercises").fetchone()[0]
    db.init_db(conn)
    second = conn.execute("SELECT COUNT(*) FROM exercises").fetchone()[0]
    conn.close()
    assert first == second == 69


def test_settings_defaults(client):
    settings = client.get("/api/settings").json()
    assert settings == {
        "language": "en",
        "per_group_count": 3,
        "compound_min": 1,
        "rotation_window": 3,
        "allowed_repeats": 2,
        # A v0.1.34 database keeps exactly today's single protection.
        "active_restrictions": ["shoulder"],
        # The ceiling every row of the shipped library is at or below, so the
        # default plan is the pre-ceiling plan.
        "max_level": "intermediate",
    }


def test_fresh_database_seeds_the_two_starter_templates(client):
    """The shipped lineups arrive as data, not as a rule in the generator."""
    templates = client.get("/api/templates").json()

    assert [template["name"] for template in templates] == [
        template_config["name"] for template_config in STARTER_TEMPLATES
    ]
    assert [template["sort_order"] for template in templates] == [0, 1]
    for template, expected in zip(templates, STARTER_TEMPLATES):
        assert [
            (group["muscle_group_id"], group["exercise_count"])
            for group in template["groups"]
        ] == [
            (group["muscle_group_id"], group["exercise_count"]) for group in expected["groups"]
        ]


def test_templates_seeded_flag_is_stored_but_is_not_a_setting(client):
    """`templates_seeded` guards the seeder; it is not user-editable settings."""
    assert "templates_seeded" not in client.get("/api/settings").json()

    conn = db.connect()
    try:
        value = conn.execute(
            "SELECT value FROM settings WHERE key = 'templates_seeded'"
        ).fetchone()[0]
    finally:
        conn.close()
    assert value == "1"


def test_deleted_templates_stay_deleted_after_a_restart(client):
    for template in client.get("/api/templates").json():
        assert client.delete(f"/api/templates/{template['id']}").status_code == 204

    # A restart is `init_db` on the same file, exactly what the app does on boot.
    conn = db.connect()
    try:
        db.init_db(conn)
    finally:
        conn.close()

    assert client.get("/api/templates").json() == []


@pytest.mark.parametrize("path", ["/", "/manifest.webmanifest", "/sw.js"])
def test_frontend_assets_are_served(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert response.content
