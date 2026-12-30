"""Seed-level backfill on an upgraded database (§1–§2 of level-backfill, issue #72).

The fixture is the shape production reached after the v0.1.40 upgrade: a library
built before levels shipped — 365 rows, the 51 hand-levelled seed rows (47 plus
the four grip rows added by 2026-12-13-exercise-library-expansion) still at
`level IS NULL`, the other 18 levelled by the curated import — and nothing else
touched. `backend/db.py` `seed()` cannot repair it because it inserts with
`INSERT OR IGNORE`, so the startup backfill owns the repair.

Each test names the rule it proves; the DOM-free cases do not exist — this change
has no UI.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import db, generator
from backend.main import app
from backend.seed import EXERCISES
from scripts.import_exercises import import_exercises, load_sources

# The 51 seed definitions that carry their own level; the other 18 take the
# curated snapshot's level at import time.
SEED_LEVELED_ROWS = [exercise for exercise in EXERCISES if exercise.get("level") is not None]
BUG_ROW = "Жим штанги лежачи"  # id 13: intermediate, admitted by `beginner` while NULL


def _build_library(path: Path) -> None:
    """A fresh shipped library: `init_db` plus the curated import (365 rows)."""
    conn = db.connect(path)
    try:
        db.init_db(conn)
        manifest, dataset, ua_names = load_sources()
        import_exercises(conn, manifest=manifest, dataset=dataset, ua_names=ua_names)
        conn.commit()
    finally:
        conn.close()


def _upgrade_from_v0139(path: Path):
    """Turn a fresh library into the state a database built at `7058c7f` has.

    At that revision `seed()` did not write `level` and `_enrich_seed_rows` only
    filled the 18 seed rows present in the curated snapshot, so the 47 rows that
    now carry a seed level were left NULL. The released startup never repaired
    them: this is the database issue #72 is about.
    """
    conn = db.connect(path)
    for exercise in SEED_LEVELED_ROWS:
        conn.execute("UPDATE exercises SET level = NULL WHERE name = ?", (exercise["name"],))
    conn.commit()
    return conn


def _nulls(conn) -> int:
    return conn.execute("SELECT COUNT(*) FROM exercises WHERE level IS NULL").fetchone()[0]


def _distribution(conn) -> dict[str | None, int]:
    return {
        row["level"]: row["n"]
        for row in conn.execute("SELECT level, COUNT(*) AS n FROM exercises GROUP BY level")
    }


def _level_map_digest(conn) -> str:
    payload = "".join(
        f"{row['id']}:{row['level']}\n"
        for row in conn.execute("SELECT id, level FROM exercises ORDER BY id")
    )
    return hashlib.md5(payload.encode("utf-8")).hexdigest()


def _seed_level(name: str) -> str | None:
    return next(exercise["level"] for exercise in EXERCISES if exercise["name"] == name)


@pytest.fixture()
def upgraded(tmp_path):
    """The v0.1.40-upgraded database: 365 rows, 51 of them at `level IS NULL`."""
    path = tmp_path / "upgraded.db"
    _build_library(path)
    conn = _upgrade_from_v0139(path)
    assert conn.execute("SELECT COUNT(*) FROM exercises").fetchone()[0] == 365
    assert _nulls(conn) == 51
    yield conn
    conn.close()


# ------------------------------------------------- §2.1 the upgrade is complete
def test_an_upgraded_database_ends_up_levelled_like_a_fresh_build(upgraded, tmp_path):
    db.init_db(upgraded)

    assert _nulls(upgraded) == 0
    # 47 pre-existing hand-levelled rows plus the four grip rows of
    # 2026-12-13-exercise-library-expansion, all `beginner`, plus the 19 curated
    # rows this change imports (fourteen beginner stretches, two intermediate,
    # three expert).
    assert _distribution(upgraded) == {"beginner": 257, "intermediate": 105, "expert": 3}
    assert upgraded.execute("SELECT COUNT(*) FROM exercises").fetchone()[0] == 365

    fresh_path = tmp_path / "fresh.db"
    _build_library(fresh_path)
    fresh = db.connect(fresh_path)
    try:
        assert _distribution(fresh) == _distribution(upgraded)
    finally:
        fresh.close()


# ------------------------------------------------------ §2.2 a restart is a no-op
def test_a_second_start_repairs_nothing_and_keeps_the_id_level_map(upgraded, caplog):
    caplog.set_level(logging.INFO, logger="uvicorn.error")

    db.init_db(upgraded)
    assert "seed level backfill: 51 row(s) repaired" in caplog.text
    first = _level_map_digest(upgraded)

    assert db.backfill_seed_levels(upgraded) == 0
    db.init_db(upgraded)
    assert "seed level backfill: 0 row(s) repaired" in caplog.text
    assert _level_map_digest(upgraded) == first


# ---------------------------------------------------- §2.3 a stored level wins
def test_a_stored_level_that_disagrees_with_the_seed_definition_is_kept(upgraded):
    row = upgraded.execute(
        "SELECT id FROM exercises WHERE name = ?", (SEED_LEVELED_ROWS[0]["name"],)
    ).fetchone()
    upgraded.execute("UPDATE exercises SET level = 'expert' WHERE id = ?", (row["id"],))
    upgraded.commit()

    db.init_db(upgraded)

    kept = upgraded.execute(
        "SELECT level FROM exercises WHERE id = ?", (row["id"],)
    ).fetchone()[0]
    assert kept == "expert"
    # The other 50 rows are still repaired: one stored verdict blocks only itself.
    assert _nulls(upgraded) == 0
    assert _distribution(upgraded) == {"beginner": 256, "intermediate": 105, "expert": 4}


# --------------------------------------- §2.4 a non-seed row is out of scope
def test_a_row_whose_name_is_not_a_seed_definition_stays_as_it_is(upgraded):
    upgraded.execute(
        "INSERT INTO exercises (name, muscle_group_id, type, equipment, rep_range,"
        " rest_seconds, active, level) VALUES ('Моя вправа', 'back', 'compound',"
        " 'machine', '10-12', 90, 1, NULL)"
    )
    upgraded.commit()
    before = dict(
        upgraded.execute("SELECT * FROM exercises WHERE name = 'Моя вправа'").fetchone()
    )

    db.init_db(upgraded)

    after = dict(
        upgraded.execute("SELECT * FROM exercises WHERE name = 'Моя вправа'").fetchone()
    )
    assert after == before
    assert after["level"] is None


# --------------------------------------------- §2.5 only the level column moves
def test_the_repair_moves_only_the_level_column_on_a_production_shaped_database(upgraded):
    # Production holds one extra inactive row the user created: 366 rows.
    upgraded.execute(
        "INSERT INTO exercises (name, muscle_group_id, type, equipment, rep_range,"
        " rest_seconds, active, level) VALUES ('Своя вправа', 'back', 'compound',"
        " 'machine', '10-12', 90, 0, NULL)"
    )
    upgraded.commit()
    before = [dict(row) for row in upgraded.execute("SELECT * FROM exercises ORDER BY id")]
    assert len(before) == 366

    db.init_db(upgraded)

    after = [dict(row) for row in upgraded.execute("SELECT * FROM exercises ORDER BY id")]
    assert len(after) == 366
    assert [row["id"] for row in after] == [row["id"] for row in before]
    changed = 0
    for old_row, new_row in zip(before, after):
        assert {
            column: value for column, value in old_row.items() if column != "level"
        } == {
            column: value for column, value in new_row.items() if column != "level"
        }, old_row["id"]
        if old_row["level"] != new_row["level"]:
            changed += 1
            assert old_row["level"] is None, old_row["id"]
            assert new_row["level"] == _seed_level(new_row["name"]), old_row["id"]
    assert changed == 51
    # The inactive user row is not a seed definition, so it keeps its NULL level.
    assert after[-1]["level"] is None


# ------------------------------------- §2.6 the bug's own proof: the ceiling binds
def test_the_beginner_ceiling_cannot_reach_a_row_the_upgrade_left_unlevelled(
    tmp_path, monkeypatch
):
    path = tmp_path / "upgraded.db"
    _build_library(path)
    conn = _upgrade_from_v0139(path)
    try:
        row = conn.execute(
            "SELECT id, muscle_group_id FROM exercises WHERE name = ?", (BUG_ROW,)
        ).fetchone()
        assert row["muscle_group_id"] == "chest"
        assert conn.execute(
            "SELECT level FROM exercises WHERE id = ?", (row["id"],)
        ).fetchone()[0] is None
        # On 054c0c2 the NULL level admitted the intermediate row under `beginner`.
        assert row["id"] in {
            exercise["id"]
            for exercise in generator.candidate_exercises(conn, "chest", [], "beginner")
        }
    finally:
        conn.close()

    monkeypatch.setenv("GYM_DB_PATH", str(path))
    with TestClient(app) as client:
        settings = client.get("/api/settings").json()
        response = client.put(
            "/api/settings",
            json={
                "per_group_count": settings["per_group_count"],
                "compound_min": settings["compound_min"],
                "rotation_window": settings["rotation_window"],
                "allowed_repeats": settings["allowed_repeats"],
                "max_level": "beginner",
            },
        )
        assert response.status_code == 200, response.text
        template = next(
            template
            for template in client.get("/api/templates").json()
            if template["sort_order"] == 0
        )
        response = client.post(
            "/api/workouts/generate", json={"template_id": template["id"], "seed": 7}
        )
        assert response.status_code == 200, response.text
        workout = response.json()

    returned = [exercise["id"] for group in workout["groups"] for exercise in group["exercises"]]
    assert returned
    assert row["id"] not in returned
    conn = db.connect(path)
    try:
        levels = {
            exercise["id"]: exercise["level"]
            for exercise in conn.execute("SELECT id, level FROM exercises")
        }
    finally:
        conn.close()
    assert {levels[exercise_id] for exercise_id in returned} <= {"beginner"}
