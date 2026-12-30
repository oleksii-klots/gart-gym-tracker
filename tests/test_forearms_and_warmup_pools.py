"""Grip and mobility pools — §2 of `2026-12-13-exercise-library-expansion`.

The contract this file states, one test per rule:

* `forearms` («Передпліччя / хват») and `warmup` («Розминка / Мобільність») are
  seeded as optional, day-agnostic groups (`day = 0`), sort orders 10 and 11,
  after `abs`;
* the four hand-seeded grip rows carry exactly the values pinned in `design.md`
  D6 — names, equipment, types, `measure`, ranges, rests and risk flags — and
  none of them carries snapshot provenance (`source_id` stays NULL);
* `Фермерська ходьба` is typed `compound` on purpose, and both new groups opt
  out of the compound minimum (`generator.NO_COMPOUND_GROUPS`) while every other
  training group still enforces it;
* the shipped starter templates are untouched (still `abs` / `calves` only);
* an upgraded database gains the two groups and the four rows without touching
  an existing row, a template or a logged session.
"""

from __future__ import annotations

import sqlite3

import pytest

from backend import db, generator
from backend.seed import EXERCISES, MUSCLE_GROUPS, STARTER_TEMPLATES

FOREARMS = "forearms"
WARMUP = "warmup"

# `design.md` D6, verbatim: the four rows, in seed order.
PINNED_GRIP_ROWS = [
    {
        "name": "Вис на перекладині",
        "equipment": "bodyweight",
        "type": "isolation",
        "measure": "seconds",
        "rep_range": "20-40",
        "rest_seconds": 60,
        "shoulder_safe": 1,
        "knee_safe": 1,
        "lower_back_safe": 1,
        "elbow_wrist_safe": 1,
    },
    {
        "name": "Фермерська ходьба",
        "equipment": "dumbbell",
        "type": "compound",
        "measure": "seconds",
        "rep_range": "40-60",
        "rest_seconds": 90,
        "shoulder_safe": 1,
        "knee_safe": 1,
        "lower_back_safe": 1,
        "elbow_wrist_safe": 1,
    },
    {
        "name": "Щипкове утримання диска",
        "equipment": "dumbbell",
        "type": "isolation",
        "measure": "seconds",
        "rep_range": "20-40",
        "rest_seconds": 60,
        "shoulder_safe": 1,
        "knee_safe": 1,
        "lower_back_safe": 1,
        "elbow_wrist_safe": 1,
    },
    {
        "name": "Згинання зап'ястя (зворотний хват)",
        "equipment": "dumbbell",
        "type": "isolation",
        "measure": "reps",
        "rep_range": "12-15",
        "rest_seconds": 60,
        "shoulder_safe": 1,
        "knee_safe": 1,
        "lower_back_safe": 1,
        "elbow_wrist_safe": 0,
    },
]

# The pre-change seed INSERT: `v0.1.42`'s column list, before `measure` existed.
PRE_CHANGE_SEED_INSERT = (
    "INSERT INTO exercises"
    " (name, muscle_group_id, type, equipment, rep_range, rest_seconds, shoulder_safe,"
    "  knee_safe, lower_back_safe, elbow_wrist_safe, active, notes, level)"
    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
)

# The two groups this change introduces: absent from every pre-change fixture.
NEW_GROUPS = {FOREARMS, WARMUP}


def _generate(client, payload: dict) -> dict:
    response = client.post("/api/workouts/generate", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _group(workout: dict, group_id: str) -> dict:
    return next(group for group in workout["groups"] if group["muscle_group_id"] == group_id)


def _set_compound_minimum(client, compound_min: int) -> None:
    settings = client.get("/api/settings").json()
    response = client.put(
        "/api/settings",
        json={
            "per_group_count": settings["per_group_count"],
            "compound_min": compound_min,
            "rotation_window": settings["rotation_window"],
            "allowed_repeats": settings["allowed_repeats"],
            "max_level": settings["max_level"],
        },
    )
    assert response.status_code == 200, response.text


def _compound_warnings(workout: dict) -> list[str]:
    """The compound-shortfall warning of `select_for_group`, in Ukrainian."""
    return [
        warning
        for warning in workout["warnings"]
        if "базових вправ" in warning or "compound" in warning.lower()
    ]


def _fresh_grip_rows(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT name, muscle_group_id, equipment, type, measure, rep_range, rest_seconds,"
        " shoulder_safe, knee_safe, lower_back_safe, elbow_wrist_safe, source_id, notes"
        " FROM exercises WHERE muscle_group_id = ? ORDER BY id",
        (FOREARMS,),
    ).fetchall()


# --------------------------------------------------------------- §2.1 taxonomy
def test_the_two_new_groups_are_seeded_optional_and_day_agnostic(client):
    groups = client.get("/api/muscle-groups").json()
    assert len(groups) == 11
    assert [group["id"] for group in groups][-2:] == [FOREARMS, WARMUP]

    by_id = {group["id"]: group for group in groups}
    assert by_id[FOREARMS]["name"] == "Передпліччя / хват"
    assert by_id[WARMUP]["name"] == "Розминка / Мобільність"
    for group_id, sort_order in ((FOREARMS, 10), (WARMUP, 11)):
        assert by_id[group_id]["day"] == 0, group_id
        assert by_id[group_id]["optional"] is True, group_id
        assert by_id[group_id]["sort_order"] == sort_order, group_id
    # Both are day-agnostic like `abs`, so they never appear in a training day.
    assert {group["id"] for group in groups if group["day"] == 0} == {
        "abs",
        FOREARMS,
        WARMUP,
    }


# ------------------------------------------------------------- §2.2 pinned rows
def test_the_four_forearms_rows_carry_their_pinned_values(tmp_path):
    conn = db.connect(tmp_path / "fresh.db")
    try:
        db.init_db(conn)
        rows = _fresh_grip_rows(conn)
    finally:
        conn.close()

    assert len(rows) == 4
    for row, pinned in zip(rows, PINNED_GRIP_ROWS):
        assert {key: row[key] for key in pinned} == pinned
        # Hand-seeded: no snapshot identity, so no photos and no steps.
        assert row["source_id"] is None, row["name"]

    # The distance form of the carry's interval is the trainer's note, not a
    # second rep range.
    carry = next(row for row in rows if row["name"] == "Фермерська ходьба")
    assert "30–40 м" in (carry["notes"] or "")


def test_the_grip_carry_is_compound_and_the_group_has_exactly_one(client):
    library = client.get("/api/exercises", params={"group": FOREARMS}).json()
    assert len(library) == 4
    compounds = [exercise for exercise in library if exercise["type"] == "compound"]
    assert [exercise["name"] for exercise in compounds] == ["Фермерська ходьба"]
    assert {exercise["measure"] for exercise in compounds} == {"seconds"}
    # Three of the four rows are holds, so the group cannot meet a compound
    # minimum — but the carry is not retyped to dodge that.
    assert sum(1 for exercise in library if exercise["measure"] == "seconds") == 3


# --------------------------------------------------- §2.3 the exemption, both ways
def test_the_exempt_pools_are_exactly_the_core_calves_and_the_two_new_groups():
    assert generator.NO_COMPOUND_GROUPS == frozenset({"abs", "calves", FOREARMS, WARMUP})


def test_a_forearms_only_selection_never_asks_for_a_compound(client):
    # `compound_min = 2` is unmeetable by the pool (one compound row): without the
    # exemption the group would warn instead of generating.
    _set_compound_minimum(client, 2)

    workout = _generate(
        client, {"groups": [{"muscle_group_id": FOREARMS, "exercise_count": 2}], "seed": 5}
    )

    grip = _group(workout, FOREARMS)
    assert len(grip["exercises"]) == 2
    assert {exercise["muscle_group_id"] for exercise in grip["exercises"]} == {FOREARMS}
    assert _compound_warnings(workout) == []


def test_a_warmup_only_selection_never_asks_for_a_compound(client):
    """The mobility pool arrives with the curated import; a hold proves the rule."""
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO exercises (name, muscle_group_id, type, equipment, rep_range,"
            " measure, rest_seconds) VALUES ('Коло кистю (тест)', ?, 'isolation',"
            " 'bodyweight', '20-30', 'seconds', 15)",
            (WARMUP,),
        )
        conn.commit()
    finally:
        conn.close()
    _set_compound_minimum(client, 2)

    workout = _generate(
        client, {"groups": [{"muscle_group_id": WARMUP, "exercise_count": 1}], "seed": 2}
    )

    mobility = _group(workout, WARMUP)
    assert [exercise["name"] for exercise in mobility["exercises"]] == ["Коло кистю (тест)"]
    assert mobility["exercises"][0]["measure"] == "seconds"
    assert _compound_warnings(workout) == []


@pytest.mark.parametrize(
    "group_id",
    ["back", "chest", "biceps", "triceps", "shoulders", "quads", "hamstrings_glutes"],
)
def test_the_compound_minimum_still_binds_every_group_outside_the_exempt_pools(client, group_id):
    """Calves is the pre-existing exemption (isolation-only pool); nothing else moved."""
    workout = _generate(
        client, {"groups": [{"muscle_group_id": group_id, "exercise_count": 3}], "seed": 4}
    )

    selected = _group(workout, group_id)["exercises"]
    assert len(selected) == 3
    assert any(exercise["type"] == "compound" for exercise in selected), group_id
    assert _compound_warnings(workout) == []


# ------------------------------------------------- §2.4 starter templates stay put
def test_the_starter_templates_stay_untouched(client):
    templates = client.get("/api/templates").json()
    assert [template["name"] for template in templates] == [
        template_config["name"] for template_config in STARTER_TEMPLATES
    ]
    for template, expected in zip(templates, STARTER_TEMPLATES):
        assert [group["muscle_group_id"] for group in template["groups"]] == [
            group["muscle_group_id"] for group in expected["groups"]
        ]
    used_groups = {
        group["muscle_group_id"] for template in templates for group in template["groups"]
    }
    assert used_groups == {"back", "chest", "biceps", "triceps", "shoulders", "quads",
                           "hamstrings_glutes", "calves", "abs"}
    assert not used_groups & NEW_GROUPS


# ------------------------------------------------------- §2.4 the upgrade path
def test_an_upgraded_database_gains_the_two_groups_and_the_four_rows(tmp_path):
    conn = db.connect(tmp_path / "upgraded.db")
    try:
        # The pre-change shape: `db.SCHEMA` (no `measure` column yet), the nine
        # groups, the 65 seed rows, both starters and one logged session.
        conn.executescript(db.SCHEMA)
        for group in MUSCLE_GROUPS:
            if group["id"] in NEW_GROUPS:
                continue
            conn.execute(
                "INSERT INTO muscle_groups (id, name, day, optional, sort_order)"
                " VALUES (?, ?, ?, ?, ?)",
                (group["id"], group["name"], group["day"], 1 if group["optional"] else 0,
                 group["sort_order"]),
            )
        for exercise in EXERCISES:
            if exercise["muscle_group_id"] in NEW_GROUPS:
                continue
            conn.execute(
                PRE_CHANGE_SEED_INSERT,
                (
                    exercise["name"],
                    exercise["muscle_group_id"],
                    exercise["type"],
                    exercise["equipment"],
                    exercise["rep_range"],
                    exercise["rest_seconds"],
                    1 if exercise["shoulder_safe"] else 0,
                    1 if exercise["knee_safe"] else 0,
                    1 if exercise["lower_back_safe"] else 0,
                    1 if exercise["elbow_wrist_safe"] else 0,
                    1 if exercise["active"] else 0,
                    exercise["notes"],
                    exercise["level"],
                ),
            )
        for template in STARTER_TEMPLATES:
            cursor = conn.execute(
                "INSERT INTO workout_templates (name, sort_order) VALUES (?, ?)",
                (template["name"], template["sort_order"]),
            )
            for position, group in enumerate(template["groups"]):
                conn.execute(
                    "INSERT INTO workout_template_groups"
                    " (template_id, muscle_group_id, position, exercise_count)"
                    " VALUES (?, ?, ?, ?)",
                    (cursor.lastrowid, group["muscle_group_id"], position,
                     group["exercise_count"]),
                )
        conn.execute("INSERT INTO settings (key, value) VALUES ('templates_seeded', '1')")
        conn.execute(
            "INSERT INTO sessions (day, date, duration_minutes) VALUES (1, '2026-12-10', 55)"
        )
        conn.commit()

        before_rows = [
            dict(row) for row in conn.execute("SELECT * FROM exercises ORDER BY id")
        ]
        before_templates = [
            dict(row) for row in conn.execute(
                "SELECT t.id, t.name, g.muscle_group_id, g.position, g.exercise_count"
                " FROM workout_templates t"
                " JOIN workout_template_groups g ON g.template_id = t.id"
                " ORDER BY t.id, g.position"
            )
        ]
        assert len(before_rows) == 65

        db.init_db(conn)

        groups = {
            row["id"]: dict(row)
            for row in conn.execute("SELECT * FROM muscle_groups")
        }
        assert set(groups) == {
            "back",
            "chest",
            "biceps",
            "triceps",
            "shoulders",
            "quads",
            "hamstrings_glutes",
            "calves",
            "abs",
            FOREARMS,
            WARMUP,
        }
        for group_id, sort_order in ((FOREARMS, 10), (WARMUP, 11)):
            assert groups[group_id]["day"] == 0
            assert groups[group_id]["optional"] == 1
            assert groups[group_id]["sort_order"] == sort_order

        # Existing rows keep every value; the only additions are the `measure`
        # column default and the bilingual `name_en`/`notes_en` backfills.
        seed_by_name = {exercise["name"]: exercise for exercise in EXERCISES}
        after_rows = [
            dict(row) for row in conn.execute("SELECT * FROM exercises ORDER BY id")
        ]
        for before_row, after_row in zip(before_rows, after_rows[: len(before_rows)]):
            seed = seed_by_name.get(before_row["name"])
            expected = {
                **before_row,
                "measure": "reps",
                "name_en": seed["legacy_name"] if seed else before_row["name_en"],
                "notes_en": (
                    seed.get("legacy_notes") if seed and seed.get("notes") else before_row.get("notes_en")
                ),
            }
            assert after_row == expected

        grip = _fresh_grip_rows(conn)
        assert [row["name"] for row in grip] == [row["name"] for row in PINNED_GRIP_ROWS]
        assert [row["measure"] for row in grip] == [
            row["measure"] for row in PINNED_GRIP_ROWS
        ]
        assert conn.execute("SELECT COUNT(*) FROM exercises").fetchone()[0] == 69

        after_templates = [
            dict(row) for row in conn.execute(
                "SELECT t.id, t.name, g.muscle_group_id, g.position, g.exercise_count"
                " FROM workout_templates t"
                " JOIN workout_template_groups g ON g.template_id = t.id"
                " ORDER BY t.id, g.position"
            )
        ]
        assert after_templates == before_templates
        assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1
    finally:
        conn.close()
