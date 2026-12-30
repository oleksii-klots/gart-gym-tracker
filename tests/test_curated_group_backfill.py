"""Curated group repair — `2026-12-14-warmup-recategorisation` §2–§3.

The contract, one test per rule:

* a fresh 365-row library stores the three movements the snapshot mislabels
  `stretching` in the group they train — `Scissor_Kick` and `Stomach_Vacuum`
  under `abs`, `Superman` under `back` — and changes nothing else about them
  (`curated_set: mobility`, `measure: "seconds"`, pinned range, rest, risk flag);
* the `warmup` pool holds thirteen rows and no longer offers those three;
* a database shaped like `v0.1.43` (all three still under `warmup`) is repaired
  by the next `init_db`, and only those three rows move;
* a second `init_db` moves nothing and leaves the id/group map identical;
* a row the user re-filed under `quads` keeps `quads`;
* a logged session keeps the `session_exercises.muscle_group_id` it was recorded
  under, and the API renders that same group;
* generation on a fresh library answers `warmup` with mobility rows only and
  pins «Скручування» ahead of the two timed `abs` rows.
"""

from __future__ import annotations

import hashlib
import logging
import random
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import db, generator
from backend.main import app
from scripts.import_exercises import import_exercises, load_sources

# `design.md` D1: the trainer's verdict, verbatim.
MOVED = {"Scissor_Kick": "abs", "Stomach_Vacuum": "abs", "Superman": "back"}
MOVED_NAMES = {"«Ножиці»", "Вакуум живота", "«Супермен»"}
TIMED_ABS_NAMES = {"«Ножиці»", "Вакуум живота"}
CORE_DEFAULT_NAME = "Скручування"
TIMED_MEASURE = "seconds"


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


def _rehome_to_v0143(conn) -> None:
    """Put the three rows back where `v0.1.43` shipped them: under `warmup`."""
    for source_id in MOVED:
        conn.execute(
            "UPDATE exercises SET muscle_group_id = 'warmup' WHERE source_id = ?",
            (source_id,),
        )
    conn.commit()


def _group_of(conn, source_id: str) -> str:
    return conn.execute(
        "SELECT muscle_group_id FROM exercises WHERE source_id = ?", (source_id,)
    ).fetchone()[0]


def _exercise_row(conn, source_id: str) -> dict:
    return dict(
        conn.execute("SELECT * FROM exercises WHERE source_id = ?", (source_id,)).fetchone()
    )


def _id_group_digest(conn, excluded_ids: set[int]) -> str:
    payload = "".join(
        f"{row['id']}:{row['muscle_group_id']}\n"
        for row in conn.execute("SELECT id, muscle_group_id FROM exercises ORDER BY id")
        if row["id"] not in excluded_ids
    )
    return hashlib.md5(payload.encode("utf-8")).hexdigest()


def _moved_ids(conn) -> set[int]:
    return {
        row["id"]
        for row in conn.execute(
            "SELECT id FROM exercises WHERE source_id IN (?, ?, ?)", tuple(MOVED)
        )
    }


def _seconds_rows(conn) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM exercises WHERE measure = ?", (TIMED_MEASURE,)
    ).fetchone()[0]


def _group_rows(conn, group_id: str) -> list[dict]:
    return [
        dict(row)
        for row in conn.execute(
            "SELECT * FROM exercises WHERE muscle_group_id = ? ORDER BY id", (group_id,)
        )
    ]


@pytest.fixture()
def library(tmp_path):
    """A fresh 365-row library, independent of the API test client."""
    path = tmp_path / "library.db"
    _build_library(path)
    conn = db.connect(path)
    yield conn
    conn.close()


@pytest.fixture()
def upgraded(tmp_path):
    """The v0.1.43 shape: 365 rows with the three movements still in `warmup`."""
    path = tmp_path / "upgraded.db"
    _build_library(path)
    conn = db.connect(path)
    _rehome_to_v0143(conn)
    assert {_group_of(conn, source_id) for source_id in MOVED} == {"warmup"}
    assert conn.execute("SELECT COUNT(*) FROM exercises").fetchone()[0] == 365
    yield conn
    conn.close()


# ------------------------------------------- §1/§3.2 a fresh build is grouped right
def test_a_fresh_library_stores_the_three_moved_rows_in_the_group_they_train(library):
    assert {source_id: _group_of(library, source_id) for source_id in MOVED} == MOVED
    # Nothing else about the rows moved: the set still says where they came from,
    # the prescription is the pinned seconds range, and the lumbar flag survives
    # a row that now trains `back`.
    pinned = {
        "Scissor_Kick": {"rep_range": "30-45", "rest_seconds": 20},
        "Stomach_Vacuum": {"rep_range": "15-20", "rest_seconds": 20},
        "Superman": {"rep_range": "20-30", "rest_seconds": 20},
    }
    for source_id, expected in pinned.items():
        row = _exercise_row(library, source_id)
        assert row["measure"] == TIMED_MEASURE, source_id
        assert row["type"] in {"isolation", "compound"}, source_id
        assert {key: row[key] for key in expected} == expected, source_id
    assert _exercise_row(library, "Superman")["lower_back_safe"] == 0
    assert _exercise_row(library, "Scissor_Kick")["lower_back_safe"] == 1
    # Counts from `design.md` D4: nothing added or removed, seconds rows unchanged.
    assert library.execute("SELECT COUNT(*) FROM exercises").fetchone()[0] == 365
    assert _seconds_rows(library) == 19
    assert len(_group_rows(library, "warmup")) == 13
    assert len([row for row in _group_rows(library, "abs") if row["measure"] == TIMED_MEASURE]) == 2
    assert (
        len([row for row in _group_rows(library, "back") if row["measure"] == TIMED_MEASURE]) == 1
    )


def test_a_fresh_library_never_offers_a_moved_row_in_the_warmup_pool(library):
    warmup_names = {row["name"] for row in _group_rows(library, "warmup")}
    assert MOVED_NAMES & warmup_names == set()
    assert {row["measure"] for row in _group_rows(library, "warmup")} == {TIMED_MEASURE}


# ------------------------------------------------ §2.1 the upgrade repairs the library
def test_a_v0143_shaped_database_is_repaired_by_the_next_start(upgraded):
    excluded = _moved_ids(upgraded)
    before = _id_group_digest(upgraded, excluded)
    before_rows = upgraded.execute("SELECT COUNT(*) FROM exercises").fetchone()[0]

    moved = db.backfill_curated_groups(upgraded)

    assert moved == 3
    assert {source_id: _group_of(upgraded, source_id) for source_id in MOVED} == MOVED
    # 0 other rows moved, nothing added or deleted, the seconds count is unchanged.
    assert _id_group_digest(upgraded, excluded) == before
    assert upgraded.execute("SELECT COUNT(*) FROM exercises").fetchone()[0] == before_rows == 365
    assert _seconds_rows(upgraded) == 19
    assert len(_group_rows(upgraded, "warmup")) == 13


def test_init_db_repairs_the_v0143_shape_once_and_logs_the_count(upgraded, caplog):
    caplog.set_level(logging.INFO, logger="uvicorn.error")

    db.init_db(upgraded)

    assert "curated group backfill: 3 row(s) moved" in caplog.text
    assert {source_id: _group_of(upgraded, source_id) for source_id in MOVED} == MOVED


def test_a_second_start_moves_nothing_and_keeps_the_group_map(upgraded, caplog):
    caplog.set_level(logging.INFO, logger="uvicorn.error")
    db.init_db(upgraded)
    first = _id_group_digest(upgraded, set())

    assert db.backfill_curated_groups(upgraded) == 0
    db.init_db(upgraded)

    assert "curated group backfill: 0 row(s) moved" in caplog.text
    assert _id_group_digest(upgraded, set()) == first


# ------------------------------------------- §2.1 a manual re-categorisation wins
def test_a_row_the_user_filed_under_quads_keeps_quads(upgraded):
    scissor = _exercise_row(upgraded, "Scissor_Kick")
    upgraded.execute(
        "UPDATE exercises SET muscle_group_id = 'quads' WHERE id = ?", (scissor["id"],)
    )
    upgraded.commit()

    moved = db.backfill_curated_groups(upgraded)

    assert moved == 2
    assert _group_of(upgraded, "Scissor_Kick") == "quads"
    assert _group_of(upgraded, "Stomach_Vacuum") == "abs"
    assert _group_of(upgraded, "Superman") == "back"


# --------------------------------------- §2.1 logged history keeps its own snapshot
def test_a_logged_session_keeps_the_group_it_was_recorded_under(upgraded, tmp_path, monkeypatch):
    superman = _exercise_row(upgraded, "Superman")
    upgraded.execute("INSERT INTO sessions (day, date) VALUES (NULL, '2026-12-13')")
    session_id = upgraded.execute("SELECT MAX(id) FROM sessions").fetchone()[0]
    upgraded.execute(
        "INSERT INTO session_exercises (session_id, exercise_id, muscle_group_id, position,"
        " completed) VALUES (?, ?, 'warmup', 0, 1)",
        (session_id, superman["id"]),
    )
    upgraded.commit()
    before = [
        dict(row)
        for row in upgraded.execute("SELECT * FROM session_exercises ORDER BY id").fetchall()
    ]

    db.init_db(upgraded)

    after = [
        dict(row)
        for row in upgraded.execute("SELECT * FROM session_exercises ORDER BY id").fetchall()
    ]
    assert after == before
    assert after[0]["muscle_group_id"] == "warmup"
    # The exercise row itself did move — history is a separate snapshot, not a copy
    # of the current group.
    assert _group_of(upgraded, "Superman") == "back"

    monkeypatch.setenv("GYM_DB_PATH", str(tmp_path / "upgraded.db"))
    with TestClient(app) as client:
        rendered = client.get(f"/api/sessions/{session_id}").json()
    logged = [row for row in rendered["exercises"] if row["exercise_id"] == superman["id"]]
    assert logged, rendered["exercises"]
    assert logged[0]["muscle_group_id"] == "warmup"


# ------------------------------------------------------ §3.2 generation on 365 rows
def _generate(client, payload: dict) -> dict:
    response = client.post("/api/workouts/generate", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _group(workout: dict, group_id: str) -> dict:
    return next(group for group in workout["groups"] if group["muscle_group_id"] == group_id)


@pytest.fixture()
def shipped_client(tmp_path, monkeypatch):
    """A TestClient over the full 365-row library, not the starter pool.

    The fixture also leaves `GYM_DB_PATH` pointing at that library, so a test can
    open the same database with `db.connect()` and inspect the pools.
    """
    path = tmp_path / "shipped.db"
    _build_library(path)
    monkeypatch.setenv("GYM_DB_PATH", str(path))
    with TestClient(app) as client:
        yield client


def test_the_warmup_pool_generates_mobility_rows_and_nothing_else(shipped_client):
    workout = _generate(
        shipped_client,
        {"groups": [{"muscle_group_id": "warmup", "exercise_count": 4}], "seed": 3},
    )

    mobility = _group(workout, "warmup")["exercises"]
    assert len(mobility) == 4
    assert {row["muscle_group_id"] for row in mobility} == {"warmup"}
    assert {row["measure"] for row in mobility} == {TIMED_MEASURE}
    assert {row["name"] for row in mobility} & MOVED_NAMES == set()
    assert [warning for warning in workout["warnings"] if "базових вправ" in warning] == []

    pool_conn = db.connect()
    try:
        pool = _group_rows(pool_conn, "warmup")
    finally:
        pool_conn.close()
    assert len(pool) == 13
    assert {row["name"] for row in mobility} <= {row["name"] for row in pool}


def test_the_abs_pool_pins_its_core_default_ahead_of_every_other_row(shipped_client):
    for seed in range(1, 21):
        workout = _generate(
            shipped_client,
            {"groups": [{"muscle_group_id": "abs", "exercise_count": 4}], "seed": seed},
        )
        selected = _group(workout, "abs")["exercises"]
        assert len(selected) == 4
        assert {row["muscle_group_id"] for row in selected} == {"abs"}
        # The fixed default owns the first slot; every timed row rotates in behind.
        assert selected[0]["name"] == CORE_DEFAULT_NAME, seed


def test_the_two_timed_abs_rows_join_the_rotation_behind_the_fixed_default(shipped_client):
    conn = db.connect()
    try:
        settings = db.get_settings(conn)
        pool = generator.candidate_exercises(conn, "abs", [], settings["max_level"])
        core = generator.core_slot(conn)[1]
        assert core["name"] == CORE_DEFAULT_NAME
        rest = [exercise for exercise in pool if exercise["id"] != core["id"]]
        picked, _, warnings = generator.select_for_group(
            rest,
            group_id="abs",
            group_name="Прес",
            count=len(rest),
            compound_min=0,
            window_ids=set(),
            previous_ids=set(),
            age={},
            repeats_used=0,
            allowed_repeats=settings["allowed_repeats"],
            rng=random.Random(1),
            restriction_zones=settings["active_restrictions"],
            max_level=settings["max_level"],
        )
    finally:
        conn.close()

    assert warnings == []
    assert len(picked) == len(rest)
    names = [exercise["name"] for exercise in picked]
    # Both drills are selectable, and never in the slot the default owns.
    assert TIMED_ABS_NAMES <= set(names)
    for name in TIMED_ABS_NAMES:
        assert names.index(name) > 0
    assert {
        exercise["measure"] for exercise in picked if exercise["name"] in TIMED_ABS_NAMES
    } == {TIMED_MEASURE}
