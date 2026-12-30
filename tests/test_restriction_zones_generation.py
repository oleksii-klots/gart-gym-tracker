"""Restriction zones: the active set, the generator/swap filter and the snapshot.

Section §3 of `2026-12-11-restriction-zones`. The contract these tests state:

* `settings.active_restrictions` is the one source of truth, defaulting to
  `["shoulder"]` on a database that never stored it;
* every active zone is a hard filter over the `*_safe` columns, in generation
  and in quick swap, and an empty set means "no restrictions";
* a shallow pool returns what is safe plus one Ukrainian warning naming the
  group, the available count, the requested count and the zone(s);
* the `abs` default «Скручування» is used only while it passes the active set;
* a session snapshots the set it was created under, and a session logged before
  the change reads `restrictions: null`.

`tests/fixtures/v0134_generation.json` was captured from tag v0.1.34's
`backend/generator.py`; the two `v0134` tests compare against it.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from conftest import exercises_in, set_language
from backend import db, generator
from backend.main import RestrictionZone
from backend.seed import RESTRICTION_ZONES

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "v0134_generation.json"

# Zone slug -> the stored column that carries its truth. Tests write the column
# directly: that *is* the data the filter must read.
ZONE_COLUMNS = {
    "shoulder": "shoulder_safe",
    "knee": "knee_safe",
    "lower_back": "lower_back_safe",
    "elbow_wrist": "elbow_wrist_safe",
}
ZONE_LABELS = {
    "shoulder": "Плече",
    "knee": "Коліно",
    "lower_back": "Поперек",
    "elbow_wrist": "Лікоть / зап'ястя",
}


# --------------------------------------------------------------------- helpers
def _set_restrictions(client, zones: list[str]) -> list[str]:
    response = client.put("/api/restrictions", json={"restrictions": zones})
    assert response.status_code == 200, response.text
    return response.json()["restrictions"]


def _generate(client, groups: list[str], count: int | None = None, seed: int = 0) -> dict:
    payload: dict = {
        "groups": [
            {"muscle_group_id": group, **({"exercise_count": count} if count else {})}
            for group in groups
        ],
        "seed": seed,
    }
    response = client.post("/api/workouts/generate", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _flagged_ids(conn: sqlite3.Connection, zone: str, group_id: str | None = None) -> set[int]:
    sql = f"SELECT id FROM exercises WHERE {ZONE_COLUMNS[zone]} = 0 AND active = 1"
    params: list = []
    if group_id is not None:
        sql += " AND muscle_group_id = ?"
        params.append(group_id)
    return {row["id"] for row in conn.execute(sql, params)}


def _set_flags(ids, zone: str, safe: bool) -> None:
    if not ids:
        return
    conn = db.connect()
    try:
        placeholders = ",".join("?" for _ in ids)
        conn.execute(
            f"UPDATE exercises SET {ZONE_COLUMNS[zone]} = ? WHERE id IN ({placeholders})",
            [1 if safe else 0, *ids],
        )
        conn.commit()
    finally:
        conn.close()


def _deactivate(ids) -> None:
    if not ids:
        return
    conn = db.connect()
    try:
        placeholders = ",".join("?" for _ in ids)
        conn.execute(
            f"UPDATE exercises SET active = 0 WHERE id IN ({placeholders})", list(ids)
        )
        conn.commit()
    finally:
        conn.close()


def _add_abs(client, name: str) -> dict:
    response = client.post(
        "/api/exercises",
        json={
            "name": name,
            "muscle_group_id": "abs",
            "type": "isolation",
            "equipment": "bodyweight",
            "rep_range": "12-15",
            "rest_seconds": 60,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _group(workout: dict, group_id: str) -> dict | None:
    return next(
        (g for g in workout["groups"] if g["muscle_group_id"] == group_id), None
    )


def _require_group(workout: dict, group_id: str) -> dict:
    group = _group(workout, group_id)
    assert group is not None, f"group {group_id} missing (warnings: {workout['warnings']})"
    return group


def _ids(workout: dict) -> list[int]:
    return [ex["id"] for g in workout["groups"] for ex in g["exercises"]]


def _log_session(client, exercise_ids: list[int]) -> dict:
    response = client.post(
        "/api/sessions",
        json={"date": "2026-12-10", "exercises": [{"exercise_id": i} for i in exercise_ids]},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _starter_selection(conn: sqlite3.Connection, sort_order: int) -> list[dict]:
    """The resolved selection a starter template yields, as the route builds it."""
    template_id = conn.execute(
        "SELECT id FROM workout_templates WHERE sort_order = ?", (sort_order,)
    ).fetchone()["id"]
    rows = conn.execute(
        "SELECT g.muscle_group_id, g.exercise_count, m.name, m.optional"
        " FROM workout_template_groups g"
        " JOIN muscle_groups m ON m.id = g.muscle_group_id"
        " WHERE g.template_id = ? ORDER BY g.position",
        (template_id,),
    ).fetchall()
    return [
        {
            "muscle_group_id": row["muscle_group_id"],
            "muscle_group_name": row["name"],
            "optional": bool(row["optional"]),
            "exercise_count": row["exercise_count"],
        }
        for row in rows
    ]


# ------------------------------------------------------------ the stored set
def test_the_active_set_is_exposed_by_the_settings_payload(client):
    assert client.get("/api/settings").json()["active_restrictions"] == ["shoulder"]


def test_put_restrictions_stores_the_whole_set_in_canonical_order(client):
    stored = _set_restrictions(
        client, ["elbow_wrist", "knee", "shoulder", "knee"]
    )

    # Deduplicated and in the canonical order every payload and snapshot uses.
    assert stored == ["shoulder", "knee", "elbow_wrist"]
    assert client.get("/api/settings").json()["active_restrictions"] == stored


def test_put_restrictions_accepts_an_empty_set(client):
    assert _set_restrictions(client, []) == []
    assert client.get("/api/settings").json()["active_restrictions"] == []


def test_an_unknown_zone_is_refused_with_422_and_stores_nothing(client):
    before = client.get("/api/settings").json()["active_restrictions"]

    response = client.put("/api/restrictions", json={"restrictions": ["neck"]})

    assert response.status_code == 422
    assert client.get("/api/settings").json()["active_restrictions"] == before


def test_a_database_without_the_restriction_key_defaults_to_shoulder(client):
    """A v0.1.34 database upgrades to exactly today's protection."""
    conn = db.connect()
    try:
        conn.execute("DELETE FROM settings WHERE key = 'active_restrictions'")
        conn.commit()
        assert db.get_settings(conn)["active_restrictions"] == ["shoulder"]

        db.init_db(conn)
        row = conn.execute(
            "SELECT value FROM settings WHERE key = 'active_restrictions'"
        ).fetchone()
        assert json.loads(row["value"]) == ["shoulder"]
    finally:
        conn.close()


def test_a_stored_unknown_zone_fails_loudly_instead_of_being_ignored(client):
    conn = db.connect()
    try:
        conn.execute(
            "UPDATE settings SET value = ? WHERE key = 'active_restrictions'",
            (json.dumps(["neck"]),),
        )
        conn.commit()
        with pytest.raises(ValueError, match="unknown restriction zones"):
            db.get_settings(conn)
    finally:
        conn.close()


def test_the_api_zone_literal_matches_the_seed_taxonomy():
    assert tuple(RestrictionZone.__args__) == RESTRICTION_ZONES


# ------------------------------------------------------------ the hard filter
@pytest.mark.parametrize("zone", list(RESTRICTION_ZONES))
def test_each_zone_drops_exactly_its_flagged_exercises_from_the_pool(client, zone):
    conn = db.connect()
    try:
        group_id = conn.execute(
            f"SELECT muscle_group_id FROM exercises WHERE {ZONE_COLUMNS[zone]} = 0"
            f" AND active = 1 ORDER BY muscle_group_id, id LIMIT 1"
        ).fetchone()["muscle_group_id"]
        flagged = _flagged_ids(conn, zone, group_id)
        assert flagged, f"the seeded library must carry at least one {zone} flag"
        every_row = {ex["id"] for ex in exercises_in(client, group_id)}

        unfiltered = {
            ex["id"] for ex in generator.candidate_exercises(conn, group_id, [], "expert")
        }
        filtered = {
            ex["id"]
            for ex in generator.candidate_exercises(conn, group_id, [zone], "expert")
        }
    finally:
        conn.close()

    assert unfiltered == every_row
    assert filtered == every_row - flagged


def test_two_zones_exclude_the_union_of_their_flagged_exercises(client):
    conn = db.connect()
    try:
        knee = _flagged_ids(conn, "knee", "quads")
        lower_back = _flagged_ids(conn, "lower_back", "quads")
        every_quads = {ex["id"] for ex in exercises_in(client, "quads")}

        both = {
            ex["id"]
            for ex in generator.candidate_exercises(
                conn, "quads", ["knee", "lower_back"], "expert"
            )
        }
    finally:
        conn.close()

    assert knee and lower_back and knee != lower_back
    assert both == every_quads - (knee | lower_back)


def test_inactive_exercises_stay_out_of_every_restriction_pool(client):
    conn = db.connect()
    try:
        inactive = [ex["id"] for ex in exercises_in(client, "quads")][:1]
        _deactivate(inactive)
        pool = generator.candidate_exercises(conn, "quads", [], "expert")
        active_only = generator.candidate_exercises(conn, "quads", ["knee"], "expert")
    finally:
        conn.close()

    assert inactive[0] not in {ex["id"] for ex in pool}
    assert inactive[0] not in {ex["id"] for ex in active_only}


def test_an_unknown_zone_raises_instead_of_being_ignored(client):
    conn = db.connect()
    try:
        with pytest.raises(ValueError, match="unknown restriction zone"):
            generator.candidate_exercises(conn, "quads", ["neck"], "expert")
        with pytest.raises(ValueError, match="unknown restriction zone"):
            generator.generate_workout(
                conn,
                _starter_selection(conn, 1),
                db.get_settings(conn),
                seed=1,
                restrictions=["neck"],
            )
    finally:
        conn.close()


@pytest.mark.parametrize("zone", list(RESTRICTION_ZONES))
def test_generation_never_selects_an_exercise_flagged_for_an_active_zone(client, zone):
    conn = db.connect()
    try:
        row = conn.execute(
            f"SELECT id, muscle_group_id FROM exercises"
            f" WHERE {ZONE_COLUMNS[zone]} = 0 AND active = 1"
            f" ORDER BY muscle_group_id, id LIMIT 1"
        ).fetchone()
        group_id = row["muscle_group_id"]
        flagged = {
            r["id"]
            for r in conn.execute(
                f"SELECT id FROM exercises WHERE {ZONE_COLUMNS[zone]} = 0"
                f" AND muscle_group_id = ? AND active = 1",
                (group_id,),
            )
        }
        safe = {
            r["id"]
            for r in conn.execute(
                f"SELECT id FROM exercises WHERE {ZONE_COLUMNS[zone]} = 1"
                f" AND muscle_group_id = ? AND active = 1",
                (group_id,),
            )
        }
    finally:
        conn.close()

    _set_restrictions(client, [zone])
    for seed in range(10):
        workout = _generate(client, [group_id], count=4, seed=seed)
        picked = set(_ids(workout))
        assert picked <= safe, (zone, group_id, seed, picked & flagged)
        assert row["id"] not in picked


def test_turning_a_zone_off_admits_its_flagged_exercises_again(client):
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT id, knee_safe FROM exercises WHERE muscle_group_id = 'quads'"
            " AND active = 1 ORDER BY id"
        ).fetchall()
    finally:
        conn.close()
    flagged = next(row["id"] for row in rows if row["knee_safe"] == 0)
    keep = [flagged, rows[0]["id"] if rows[0]["knee_safe"] == 1 else rows[1]["id"]]
    # A two-row pool makes the outcome independent of the random tiebreak.
    _deactivate([row["id"] for row in rows if row["id"] not in keep])

    _set_restrictions(client, ["knee"])
    restricted = _generate(client, ["quads"], count=2, seed=3)
    assert _ids(restricted) == [keep[1]]
    assert any("Quads" in w and "Knee" in w for w in restricted["warnings"])

    _set_restrictions(client, [])
    unrestricted = _generate(client, ["quads"], count=2, seed=3)
    assert set(_ids(unrestricted)) == set(keep)
    assert unrestricted["warnings"] == []


def test_quick_swap_never_offers_an_exercise_flagged_for_an_active_zone(client):
    back = exercises_in(client, "back")
    safe = [back[0]["id"], back[1]["id"]]
    _set_flags([ex["id"] for ex in back[2:]], "shoulder", safe=False)
    _set_restrictions(client, ["shoulder"])

    response = client.post(
        "/api/workouts/swap",
        json={
            "muscle_group_id": "back",
            "replace_exercise_id": safe[0],
            "keep_exercise_ids": [],
            "seed": 1,
        },
    )

    assert response.status_code == 200, response.text
    replacement = response.json()["exercise"]
    assert replacement["id"] == safe[1]
    assert replacement["shoulder_safe"] is True


def test_swap_returns_409_when_every_alternative_is_restricted(client):
    back = exercises_in(client, "back")
    _set_flags([ex["id"] for ex in back], "shoulder", safe=False)
    _set_restrictions(client, ["shoulder"])

    response = client.post(
        "/api/workouts/swap",
        json={
            "muscle_group_id": "back",
            "replace_exercise_id": back[0]["id"],
            "keep_exercise_ids": [],
        },
    )

    assert response.status_code == 409


def test_swap_reads_the_stored_set_when_none_is_passed(client):
    """Quick swap needs no extra argument to honour today's restrictions."""
    back = exercises_in(client, "back")
    safe = [back[0]["id"], back[1]["id"]]
    _set_flags([ex["id"] for ex in back[2:]], "knee", safe=False)
    _set_restrictions(client, ["knee"])

    conn = db.connect()
    try:
        replacement = generator.swap_exercise(
            conn, "back", safe[0], [], db.get_settings(conn), seed=2
        )
    finally:
        conn.close()

    assert replacement is not None
    assert replacement["id"] == safe[1]


def test_generation_reads_the_stored_set_when_none_is_passed(client):
    conn = db.connect()
    try:
        db.save_settings(conn, {"active_restrictions": ["knee"]})
        settings = db.get_settings(conn)
        flagged = _flagged_ids(conn, "knee", "quads")
        workout = generator.generate_workout(
            conn, _starter_selection(conn, 1), settings, seed=4
        )
    finally:
        conn.close()

    assert not (set(_ids(workout)) & flagged)


# -------------------------------------------------------- the shallow-pool path
def _thin_quads_pool(client, keep_safe: int = 2) -> tuple[set[int], set[int]]:
    """Leave `keep_safe` knee-safe quads rows and flag or deactivate the rest."""
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT id, knee_safe FROM exercises WHERE muscle_group_id = 'quads'"
            " AND active = 1 ORDER BY id"
        ).fetchall()
    finally:
        conn.close()
    safe = [row["id"] for row in rows if row["knee_safe"] == 1][:keep_safe]
    assert len(safe) == keep_safe
    _set_flags([row["id"] for row in rows if row["id"] not in safe], "knee", safe=False)
    return set(safe), {row["id"] for row in rows} - set(safe)


def test_shallow_pool_warns_with_group_available_requested_and_zone(client):
    safe, _restricted = _thin_quads_pool(client)
    _set_restrictions(client, ["knee"])

    workout = _generate(client, ["quads"], count=3, seed=0)

    assert set(_ids(workout)) == safe
    assert (
        "Quads: 2 active exercises available with restrictions (Knee),"
        " requested 3"
    ) in workout["warnings"]


def test_the_shallow_warning_names_every_active_zone_in_canonical_order(client):
    _thin_quads_pool(client)
    _set_restrictions(client, ["lower_back", "knee"])

    workout = _generate(client, ["quads"], count=3, seed=0)

    assert any(
        "with restrictions (Knee, Lower back)" in warning
        for warning in workout["warnings"]
    ), workout["warnings"]

    set_language(client, "uk")
    ukrainian = _generate(client, ["quads"], count=3, seed=0)
    assert any(
        "з урахуванням обмежень (Коліно, Поперек)" in warning
        for warning in ukrainian["warnings"]
    ), ukrainian["warnings"]


def test_a_shallow_pool_still_answers_200_and_fills_the_other_groups(client):
    safe, restricted = _thin_quads_pool(client)
    _set_restrictions(client, ["knee"])
    template_id = client.get("/api/templates").json()[1]["id"]

    response = client.post(
        "/api/workouts/generate", json={"template_id": template_id, "seed": 5}
    )

    assert response.status_code == 200, response.text
    workout = response.json()
    quads = _group(workout, "quads")
    assert quads is not None
    assert set(quads["exercise_ids"]) == safe
    assert not (set(_ids(workout)) & restricted)
    assert len(_require_group(workout, "shoulders")["exercise_ids"]) == 3
    assert len(_require_group(workout, "hamstrings_glutes")["exercise_ids"]) == 3
    assert len(_require_group(workout, "calves")["exercise_ids"]) == 1


def test_a_restriction_is_never_relaxed_to_fill_a_slot(client):
    _thin_quads_pool(client, keep_safe=1)
    _set_restrictions(client, ["knee"])

    for seed in range(10):
        workout = _generate(client, ["quads"], count=4, seed=seed)
        conn = db.connect()
        try:
            flagged = _flagged_ids(conn, "knee", "quads")
        finally:
            conn.close()
        assert not (set(_ids(workout)) & flagged)
        assert len(_ids(workout)) == 1


# ------------------------------------------------------------------- the abs slot
def test_abs_default_is_kept_when_no_zone_is_active(client):
    _set_restrictions(client, [])

    workout = _generate(client, ["abs"], count=1, seed=0)

    abs_group = _require_group(workout, "abs")
    assert len(abs_group["exercise_ids"]) == 1
    assert abs_group["exercises"][0]["source_id"] == "Crunches"


def test_abs_default_is_skipped_when_its_zone_is_active(client):
    alternative = _add_abs(client, "Підйом ніг у висі")
    conn = db.connect()
    try:
        core_id = conn.execute(
            "SELECT id FROM exercises WHERE source_id = 'Crunches'"
        ).fetchone()["id"]
    finally:
        conn.close()
    _set_flags([core_id], "lower_back", safe=False)
    _set_restrictions(client, ["lower_back"])

    workout = _generate(client, ["abs"], count=1, seed=0)

    abs_group = _group(workout, "abs")
    assert abs_group is not None
    assert abs_group["exercise_ids"] == [alternative["id"]]
    assert abs_group["exercises"][0]["source_id"] != "Crunches"
    assert not (set(abs_group["exercise_ids"]) & {core_id})


def test_abs_group_is_dropped_with_a_warning_when_no_safe_abs_exercise_exists(client):
    _add_abs(client, "Підйом ніг у висі")
    conn = db.connect()
    try:
        every_abs = [
            row["id"]
            for row in conn.execute(
                "SELECT id FROM exercises WHERE muscle_group_id = 'abs' AND active = 1"
            )
        ]
    finally:
        conn.close()
    _set_flags(every_abs, "lower_back", safe=False)
    _set_restrictions(client, ["lower_back"])

    workout = _generate(client, ["abs"], count=1, seed=0)

    assert _group(workout, "abs") is None
    assert any(
        "Abs" in warning and "Lower back" in warning for warning in workout["warnings"]
    ), workout["warnings"]

    set_language(client, "uk")
    ukrainian = _generate(client, ["abs"], count=1, seed=0)
    assert any(
        "Прес" in warning and "Поперек" in warning
        for warning in ukrainian["warnings"]
    ), ukrainian["warnings"]


def test_an_unrestricted_abs_slot_is_exactly_the_shipped_default(client):
    _set_restrictions(client, [])

    workout = _generate(client, ["abs"], count=3, seed=2)

    assert _require_group(workout, "abs")["exercises"][0]["source_id"] == "Crunches"


# ------------------------------------------------------------- the snapshot
def test_session_snapshots_the_active_restrictions(client):
    _set_restrictions(client, ["knee", "shoulder"])

    session = _log_session(client, [ex["id"] for ex in exercises_in(client, "back")[:2]])

    assert session["restrictions"] == ["shoulder", "knee"]
    assert client.get(f"/api/sessions/{session['id']}").json()["restrictions"] == [
        "shoulder",
        "knee",
    ]


def test_ad_hoc_session_with_no_active_zone_snapshots_an_empty_list(client):
    _set_restrictions(client, [])

    session = _log_session(client, [exercises_in(client, "back")[0]["id"]])

    assert session["restrictions"] == []


def test_a_session_logged_before_the_change_reads_null_restrictions(client):
    ids = [exercises_in(client, "back")[0]["id"]]
    session = _log_session(client, ids)
    conn = db.connect()
    try:
        conn.execute(
            "UPDATE sessions SET restrictions = NULL WHERE id = ?", (session["id"],)
        )
        conn.commit()
    finally:
        conn.close()

    fetched = client.get(f"/api/sessions/{session['id']}").json()
    listed = client.get("/api/sessions").json()[0]

    assert fetched["restrictions"] is None
    assert listed["restrictions"] is None


def test_changing_todays_restrictions_does_not_rewrite_a_saved_snapshot(client):
    _set_restrictions(client, ["knee"])
    session = _log_session(client, [exercises_in(client, "back")[0]["id"]])

    _set_restrictions(client, ["shoulder"])
    client.patch(f"/api/sessions/{session['id']}", json={"user_notes": "важко"})

    assert client.get(f"/api/sessions/{session['id']}").json()["restrictions"] == [
        "knee"
    ]


# ------------------------------------------------------- v0.1.34 equivalence
def _v0134_picks(key: str) -> dict:
    return json.loads(FIXTURE.read_text())[key]


def _picks_for(workout: dict) -> dict:
    return {g["muscle_group_id"]: g["exercise_ids"] for g in workout["groups"]}


def _all_starter_generations(client, restrictions) -> dict:
    conn = db.connect()
    try:
        settings = db.get_settings(conn)
        result = {}
        for sort_order in (0, 1):
            for seed in range(10):
                workout = generator.generate_workout(
                    conn,
                    _starter_selection(conn, sort_order),
                    settings,
                    seed=seed,
                    restrictions=restrictions,
                )
                result[f"{sort_order}:{seed}"] = _picks_for(workout)
    finally:
        conn.close()
    return result


def test_empty_restriction_set_matches_the_v0134_shoulder_ignored_generation(client):
    """No zone active is exactly v0.1.34 with `shoulder_safe` ignored."""
    assert _all_starter_generations(client, []) == _v0134_picks(
        "shoulder_ignored"
    )


def test_shoulder_only_set_matches_the_v0134_shoulder_filter_generation(client):
    """The default set reproduces v0.1.34's shipped shoulder filter exactly."""
    assert _all_starter_generations(client, ["shoulder"]) == _v0134_picks(
        "shoulder_filter_on"
    )
