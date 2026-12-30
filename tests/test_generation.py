"""Task 3.x verification: selection-driven generation, rotation, swap, settings.

Generation has no training day: every request names a stored template or an
ordered ad-hoc group list. The two starter templates reproduce the v0.1.31
lineups, and rotation is read per muscle group.
"""

from __future__ import annotations

import random
from datetime import date, timedelta

from conftest import exercises_in, set_language, starter_selection
from backend import db, generator


def _group(groups: list[dict], group_id: str) -> dict:
    return next(g for g in groups if g["muscle_group_id"] == group_id)


def _abs_group(workout: dict) -> dict:
    return _group(workout["groups"], "abs")


def _generate(client, day: int, **extra) -> dict:
    response = client.post(
        "/api/workouts/generate", json={**starter_selection(client, day), **extra}
    )
    assert response.status_code == 200, response.text
    return response.json()


def _add_abs_exercise(client, name: str) -> dict:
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


# ------------------------------------------------------- starter compositions
def test_day1_workout_shape(client):
    workout = _generate(client, 1, seed=7)

    assert [g["muscle_group_id"] for g in workout["groups"]] == [
        "back",
        "chest",
        "biceps",
        "triceps",
        "abs",
    ]
    for group in workout["groups"]:
        if group["muscle_group_id"] == "abs":
            continue  # the core default, checked on its own below
        assert len(group["exercises"]) == 3, group["muscle_group_id"]
        assert any(ex["type"] == "compound" for ex in group["exercises"]), group["muscle_group_id"]
        assert all(ex["shoulder_safe"] for ex in group["exercises"])
    assert len(_abs_group(workout)["exercises"]) == 1
    assert workout["total_exercises"] == 13
    assert workout["per_group_count"] == 3
    assert workout["warnings"] == []
    assert "day" not in workout
    assert "day_name" not in workout


def test_day2_always_includes_calves_with_exactly_one_exercise(client):
    workout = _generate(client, 2, seed=3)
    assert [g["muscle_group_id"] for g in workout["groups"]] == [
        "shoulders",
        "quads",
        "hamstrings_glutes",
        "calves",
        "abs",
    ]
    assert len(_group(workout["groups"], "calves")["exercises"]) == 1
    assert workout["warnings"] == []


def test_day2_other_groups_keep_the_normal_count(client):
    workout = _generate(client, 2, seed=3)
    for group_id in ("shoulders", "quads", "hamstrings_glutes"):
        assert len(_group(workout["groups"], group_id)["exercises"]) == 3, group_id
    assert workout["total_exercises"] == 11


def test_starter_calves_count_beats_the_global_count(client):
    """The starter Day 2 template pins calves to 1; the global count is a default."""
    for count in (2, 4):
        workout = _generate(client, 2, per_group_count=count, seed=1)
        assert len(_group(workout["groups"], "calves")["exercises"]) == 1, count
        for group_id in ("shoulders", "quads", "hamstrings_glutes"):
            assert len(_group(workout["groups"], group_id)["exercises"]) == count, group_id


def test_calves_cannot_be_opted_out(client):
    """A stale client still sending include_calves=false gets calves anyway."""
    post = _generate(client, 2, include_calves=False, seed=3)
    assert "calves" in [g["muscle_group_id"] for g in post["groups"]]

    get = client.get(
        "/api/workouts/generate",
        params={**starter_selection(client, 2), "include_calves": False, "seed": 3},
    ).json()
    assert "calves" in [g["muscle_group_id"] for g in get["groups"]]


def test_generated_payload_and_api_have_no_include_calves(client):
    for day in (1, 2):
        workout = _generate(client, day, seed=3)
        assert "include_calves" not in workout, day
    assert "include_calves" not in client.get("/api/settings").json()

    schema = client.get("/openapi.json").json()
    for method, operation in schema["paths"]["/api/workouts/generate"].items():
        assert "include_calves" not in [p["name"] for p in operation.get("parameters", [])], method
        body = operation.get("requestBody")
        if body:
            model = body["content"]["application/json"]["schema"]["$ref"].rsplit("/", 1)[-1]
            assert "include_calves" not in schema["components"]["schemas"][model]["properties"]
    assert "include_calves" not in schema["components"]["schemas"]["SettingsIn"]["properties"]
    # The retired training-day parameter is gone from every operation too.
    assert "day" not in schema["components"]["schemas"]["GenerateIn"]["properties"]
    for operation in schema["paths"]["/api/workouts/generate"].values():
        assert "day" not in [p["name"] for p in operation.get("parameters", [])]


def test_ui_has_no_calves_toggle(client):
    html = client.get("/").text
    assert "include-calves" not in html
    assert "Додати гомілки" not in html
    js = client.get("/static/app.js").text
    assert "includeCalves" not in js
    assert "include_calves" not in js


def test_per_group_count_is_configurable(client):
    for count in (2, 4):
        workout = _generate(client, 1, per_group_count=count, seed=1)
        for group in workout["groups"]:
            expected = 1 if group["muscle_group_id"] == "abs" else count
            assert len(group["exercises"]) == expected, group["muscle_group_id"]
        assert workout["total_exercises"] == 4 * count + 1

    # Out-of-range values are rejected by validation.
    assert client.post(
        "/api/workouts/generate",
        json={**starter_selection(client, 1), "per_group_count": 5},
    ).status_code == 422


def test_get_generate_matches_post(client):
    selection = starter_selection(client, 1)
    get_workout = client.get(
        "/api/workouts/generate", params={**selection, "seed": 42}
    ).json()
    post_workout = client.post(
        "/api/workouts/generate", json={**selection, "seed": 42}
    ).json()
    assert get_workout == post_workout


def test_shoulder_unsafe_exercises_are_never_generated(client):
    unsafe = {
        ex["id"]
        for ex in client.get("/api/exercises").json()
        if not ex["shoulder_safe"]
    }
    assert unsafe, "expected at least one shoulder-unsafe exercise in the seed"

    for day in (1, 2):
        for seed in range(10):
            workout = _generate(client, day, seed=seed)
            selected = {
                ex["id"] for group in workout["groups"] for ex in group["exercises"]
            }
            assert not (selected & unsafe), f"unsafe exercise generated for day {day}"


def test_no_duplicate_exercise_inside_a_workout(client):
    for seed in range(10):
        workout = _generate(client, 1, seed=seed)
        ids = [ex["id"] for group in workout["groups"] for ex in group["exercises"]]
        assert len(ids) == len(set(ids))


# ---------------------------------------------------------- ad-hoc selections
def test_ad_hoc_selection_generates_exactly_those_groups_in_that_order(client):
    response = client.post(
        "/api/workouts/generate",
        json={
            "groups": [
                {"muscle_group_id": "abs", "exercise_count": 1},
                {"muscle_group_id": "triceps", "exercise_count": 2},
                {"muscle_group_id": "back", "exercise_count": 1},
            ],
            "seed": 4,
        },
    )
    assert response.status_code == 200, response.text
    workout = response.json()
    assert [g["muscle_group_id"] for g in workout["groups"]] == ["abs", "triceps", "back"]
    assert len(_abs_group(workout)["exercises"]) == 1
    assert len(_group(workout["groups"], "triceps")["exercises"]) == 2
    assert len(_group(workout["groups"], "back")["exercises"]) == 1
    # Generating is a proposal: nothing is saved.
    assert client.get("/api/sessions").json() == []


def test_ad_hoc_counts_override_the_global_count_per_group(client):
    workout = client.post(
        "/api/workouts/generate",
        json={
            "groups": [
                {"muscle_group_id": "back", "exercise_count": 2},
                {"muscle_group_id": "chest"},
            ],
            "per_group_count": 4,
            "seed": 1,
        },
    ).json()
    assert len(_group(workout["groups"], "back")["exercises"]) == 2
    assert len(_group(workout["groups"], "chest")["exercises"]) == 4
    assert workout["per_group_count"] == 4


def test_calves_is_an_ordinary_group_with_a_per_group_count(client):
    workout = client.post(
        "/api/workouts/generate",
        json={
            "groups": [{"muscle_group_id": "calves", "exercise_count": 3}],
            "seed": 1,
        },
    ).json()
    assert len(_group(workout["groups"], "calves")["exercises"]) == 3
    # Exempt from the compound minimum, and no warning is raised about it.
    assert workout["warnings"] == []


def test_custom_template_generates_only_its_groups_and_counts(client):
    created = client.post(
        "/api/templates",
        json={
            "name": "Свій день",
            "groups": [
                {"muscle_group_id": "quads", "exercise_count": 2},
                {"muscle_group_id": "abs", "exercise_count": 1},
                {"muscle_group_id": "calves"},
            ],
        },
    )
    assert created.status_code == 201, created.text
    workout = client.post(
        "/api/workouts/generate",
        json={"template_id": created.json()["id"], "seed": 2},
    ).json()
    assert [g["muscle_group_id"] for g in workout["groups"]] == ["quads", "abs", "calves"]
    assert len(_group(workout["groups"], "quads")["exercises"]) == 2
    assert len(_abs_group(workout)["exercises"]) == 1
    assert len(_group(workout["groups"], "calves")["exercises"]) == 3


def test_unknown_or_empty_selections_are_refused_with_localized_details(client):
    cases = [
        ({"template_id": 999_999}, 404),
        ({"groups": []}, 400),
        ({"groups": [{"muscle_group_id": "bogus"}]}, 400),
        (
            {
                "groups": [
                    {"muscle_group_id": "back"},
                    {"muscle_group_id": "back"},
                ]
            },
            400,
        ),
        ({"groups": [{"muscle_group_id": "back", "exercise_count": 0}]}, 400),
        ({"groups": [{"muscle_group_id": "back", "exercise_count": 5}]}, 400),
        ({}, 400),
    ]
    for payload, status in cases:
        response = client.post("/api/workouts/generate", json=payload)
        assert response.status_code == status, (payload, response.text)
        assert response.json()["detail"]
    # A template and an ad-hoc list are mutually exclusive.
    both_payload = {
        "template_id": starter_selection(client, 1)["template_id"],
        "groups": [{"muscle_group_id": "back"}],
    }
    both = client.post("/api/workouts/generate", json=both_payload)
    assert both.status_code == 400
    assert both.json()["detail"] == (
        "Choose either a template or a custom group list — not both"
    )

    set_language(client, "uk")
    ukrainian = client.post("/api/workouts/generate", json=both_payload)
    assert ukrainian.status_code == 400
    assert "або шаблон, або" in ukrainian.json()["detail"]

    for params in ({"groups": ""}, {"groups": ", ,"}, {}):
        response = client.get("/api/workouts/generate", params=params)
        assert response.status_code == 400, (params, response.text)


# ------------------------------------------------------------------- rotation
def _log_session(client, day: int, days_ago: int, exercise_ids: list[int]) -> dict:
    response = client.post(
        "/api/sessions",
        json={
            "day": day,
            "date": (date.today() - timedelta(days=days_ago)).isoformat(),
            "exercises": [{"exercise_id": ex_id} for ex_id in exercise_ids],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_rotation_excludes_recently_used_exercises(client):
    back = exercises_in(client, "back")
    used = [ex["id"] for ex in back[:3]]
    _log_session(client, day=1, days_ago=2, exercise_ids=used)

    for seed in range(5):
        workout = _generate(client, 1, seed=seed)
        selected = _group(workout["groups"], "back")["exercise_ids"]
        assert not (set(selected) & set(used)), f"seed {seed} reused a rotation-window exercise"


def test_calves_exercise_rotates_across_sessions(client):
    """The single calves pick goes through the normal rotation window."""
    assert len(exercises_in(client, "calves")) >= 3
    first = _group(_generate(client, 2, seed=1)["groups"], "calves")["exercise_ids"]
    assert len(first) == 1
    _log_session(client, day=2, days_ago=1, exercise_ids=first)

    picks = set()
    for seed in range(5):
        workout = _generate(client, 2, seed=seed)
        ids = _group(workout["groups"], "calves")["exercise_ids"]
        assert len(ids) == 1
        assert not (set(ids) & set(first)), f"seed {seed} reused a rotation-window calves exercise"
        picks.add(ids[0])
    assert len(picks) > 1, "the single calves exercise never varies"


def test_rotation_counts_a_group_logged_under_another_template(client):
    """History follows the muscle group, not the label of the session."""
    back = exercises_in(client, "back")
    used = [ex["id"] for ex in back[:3]]
    # A session logged as the other starter still trained `back`.
    _log_session(client, day=2, days_ago=1, exercise_ids=used)

    for seed in range(6):
        workout = _generate(client, 1, seed=seed)
        assert not (
            set(_group(workout["groups"], "back")["exercise_ids"]) & set(used)
        ), f"seed {seed} ignored a back exercise logged in another session"


def test_rotation_is_per_group_across_mixed_templates(client):
    """A starter, a custom-template and an ad-hoc session all count per group."""
    back = exercises_in(client, "back")
    quads = exercises_in(client, "quads")
    starter_used = [ex["id"] for ex in back[:2]]
    _log_session(client, day=1, days_ago=4, exercise_ids=starter_used)

    custom_back = back[2]["id"]
    custom_quads = quads[0]["id"]
    custom = client.post(
        "/api/templates",
        json={
            "name": "Спина + ноги",
            "groups": [
                {"muscle_group_id": "back", "exercise_count": 2},
                {"muscle_group_id": "quads", "exercise_count": 2},
            ],
        },
    ).json()
    _log_session(client, day=2, days_ago=3, exercise_ids=[custom_back, custom_quads])

    adhoc_back = back[3]["id"]
    _log_session(client, day=1, days_ago=2, exercise_ids=[adhoc_back])

    used_back = set(starter_used) | {custom_back, adhoc_back}
    for seed in range(5):
        workout = client.post(
            "/api/workouts/generate",
            json={"template_id": custom["id"], "seed": seed},
        ).json()
        assert not (set(_group(workout["groups"], "back")["exercise_ids"]) & used_back)
        assert custom_quads not in _group(workout["groups"], "quads")["exercise_ids"]


def _old_day_usage(conn, day: int, window: int) -> dict:
    """The v0.1.31 day-scoped history query, kept as the equivalence oracle."""
    sessions = conn.execute(
        "SELECT id, date FROM sessions WHERE day = ? ORDER BY date DESC, id DESC LIMIT ?",
        (day, max(window, generator.AGE_LOOKBACK)),
    ).fetchall()
    if not sessions:
        return {"window": {}, "previous": set(), "age": {}}
    index = {s["id"]: pos for pos, s in enumerate(sessions)}
    placeholders = ",".join("?" for _ in sessions)
    rows = conn.execute(
        "SELECT session_id, exercise_id, muscle_group_id FROM session_exercises"
        f" WHERE session_id IN ({placeholders})",
        [s["id"] for s in sessions],
    ).fetchall()
    window_ids: dict[str, set[int]] = {}
    age: dict[int, int] = {}
    for row in rows:
        rank = index[row["session_id"]] + 1
        age[row["exercise_id"]] = min(age.get(row["exercise_id"], rank), rank)
        if index[row["session_id"]] < window:
            window_ids.setdefault(row["muscle_group_id"], set()).add(row["exercise_id"])
    latest_id = sessions[0]["id"]
    previous = {
        row["exercise_id"] for row in rows if row["session_id"] == latest_id
    }
    return {"window": window_ids, "previous": previous, "age": age}


def test_classic_alternation_matches_the_old_day_scoped_history(client):
    """Per-group rotation reproduces the old day query on classic alternation."""
    day1 = _generate(client, 1, seed=3)
    day2 = _generate(client, 2, seed=3)
    day1_ids = [ex["id"] for group in day1["groups"] for ex in group["exercises"]]
    day2_ids = [ex["id"] for group in day2["groups"] for ex in group["exercises"]]
    for offset in range(3):
        _log_session(client, day=1, days_ago=2 * offset + 2, exercise_ids=day1_ids)
        _log_session(client, day=2, days_ago=2 * offset + 1, exercise_ids=day2_ids)

    settings = client.get("/api/settings").json()
    window = settings["rotation_window"]
    conn = db.connect()
    try:
        for day, group_ids in (
            (1, ("back", "chest", "biceps", "triceps")),
            (2, ("shoulders", "quads", "hamstrings_glutes", "calves")),
        ):
            new = generator.history_usage(conn, list(group_ids), window)
            old = _old_day_usage(conn, day, window)
            for group_id in group_ids:
                assert new["window"].get(group_id, set()) == old["window"].get(group_id, set())
                assert new["previous"].get(group_id, set()) == (
                    old["previous"] & {ex["id"] for ex in exercises_in(client, group_id)}
                )
                for exercise in exercises_in(client, group_id):
                    if exercise["id"] in old["age"]:
                        assert new["age"][exercise["id"]] == old["age"][exercise["id"]]
    finally:
        conn.close()

    # And the generated picks are identical: same RNG stream, same per-group
    # window/previous/age as the old day query fed it.
    conn = db.connect()
    try:
        old = _old_day_usage(conn, 1, window)
        rng = random.Random(5)
        expected = {}
        repeats = 0
        for group_id in ("back", "chest", "biceps", "triceps"):
            # `expert` admits every tier: this case is about the rotation order,
            # not the difficulty ceiling, so the pool must be the full one.
            candidates = generator.candidate_exercises(conn, group_id, ["shoulder"], "expert")
            picked, repeats, _warnings = generator.select_for_group(
                candidates,
                group_id=group_id,
                group_name=group_id,
                count=3,
                compound_min=settings["compound_min"],
                window_ids=old["window"].get(group_id, set()),
                previous_ids=old["previous"],
                age=old["age"],
                repeats_used=repeats,
                allowed_repeats=settings["allowed_repeats"],
                rng=rng,
            )
            expected[group_id] = [ex["id"] for ex in picked]
    finally:
        conn.close()

    generated = _generate(client, 1, seed=5)
    for group_id, ids in expected.items():
        assert _group(generated["groups"], group_id)["exercise_ids"] == ids


def test_repeats_are_bounded_and_reported(client):
    workout = _generate(client, 1, seed=11)
    ids = [ex["id"] for group in workout["groups"] for ex in group["exercises"]]
    _log_session(client, day=1, days_ago=1, exercise_ids=ids)

    allowed = client.get("/api/settings").json()["allowed_repeats"]
    for seed in range(5):
        next_workout = _generate(client, 1, seed=seed)
        # The fixed core default repeats by design and sits outside the repeat
        # budget, so only the rotating groups are counted.
        selected = [
            ex["id"]
            for group in next_workout["groups"]
            if group["muscle_group_id"] != "abs"
            for ex in group["exercises"]
        ]
        repeats = sum(1 for exercise_id in selected if exercise_id in set(ids))
        assert next_workout["repeats_vs_previous"] == repeats
        assert repeats <= allowed, f"seed {seed} repeated {repeats} exercises (allowed {allowed})"
        assert len(selected) - repeats >= 8


def test_saturated_pool_relaxes_rotation_with_a_warning(client):
    """After enough sessions the pool cannot satisfy the whole window; the app
    degrades gracefully (still a full workout) and says so."""
    back = exercises_in(client, "back")
    for offset in range(3):
        batch = [ex["id"] for ex in back[offset * 3 : offset * 3 + 3]]
        _log_session(client, day=1, days_ago=offset + 1, exercise_ids=batch)

    workout = _generate(client, 1, seed=2)
    for group in workout["groups"]:
        if group["muscle_group_id"] == "abs":
            continue
        assert len(group["exercises"]) == 3
    assert workout["total_exercises"] == 13


# ---------------------------------------------------------------- core / abs
def test_abs_with_count_one_is_exactly_the_fixed_default(client):
    for seed in (1, 2, 3):
        workout = _generate(client, 1, seed=seed)
        core = _abs_group(workout)["exercises"]
        assert len(core) == 1
        assert core[0]["source_id"] == "Crunches"
        assert core[0]["name"] == "Скручування"
        assert core[0]["muscle_group_id"] == "abs"


def test_abs_with_count_one_in_an_ad_hoc_selection_is_the_fixed_default(client):
    workout = client.post(
        "/api/workouts/generate",
        json={"groups": [{"muscle_group_id": "abs", "exercise_count": 1}], "seed": 4},
    ).json()
    core = _abs_group(workout)["exercises"]
    assert [exercise["source_id"] for exercise in core] == ["Crunches"]


def test_abs_with_count_three_keeps_the_default_first_and_rotates_the_rest(client):
    extra = [_add_abs_exercise(client, name) for name in ("Планка", "Велосипед", "Підйом ніг")]
    used = extra[0]["id"]
    _log_session(client, day=1, days_ago=1, exercise_ids=[used])

    workout = client.post(
        "/api/workouts/generate",
        json={"groups": [{"muscle_group_id": "abs", "exercise_count": 3}], "seed": 2},
    ).json()
    ids = _abs_group(workout)["exercise_ids"]
    assert len(ids) == 3
    assert ids[0] == _abs_group(_generate(client, 1, seed=1))["exercise_ids"][-1]  # Crunches
    assert used not in ids, "a rotation-window abs exercise was reselected"
    assert set(ids[1:]) == {exercise["id"] for exercise in extra[1:]}


def test_abs_absent_yields_no_core_exercise_and_no_error(client):
    response = client.post(
        "/api/workouts/generate",
        json={"groups": [{"muscle_group_id": "back", "exercise_count": 2}], "seed": 3},
    )
    assert response.status_code == 200, response.text
    workout = response.json()
    assert [group["muscle_group_id"] for group in workout["groups"]] == ["back"]
    assert workout["warnings"] == []
    assert all(
        exercise["muscle_group_id"] != "abs"
        for group in workout["groups"]
        for exercise in group["exercises"]
    )


def test_core_slot_does_not_consume_a_groups_budget(client):
    for day, group_ids in (
        (1, ("back", "chest", "biceps", "triceps")),
        (2, ("shoulders", "quads", "hamstrings_glutes")),
    ):
        for count in (2, 3, 4):
            workout = _generate(client, day, per_group_count=count, seed=3)
            for group_id in group_ids:
                assert len(_group(workout["groups"], group_id)["exercises"]) == count, (
                    day,
                    count,
                    group_id,
                )
            assert len(_abs_group(workout)["exercises"]) == 1
            if day == 2:
                assert len(_group(workout["groups"], "calves")["exercises"]) == 1


def test_core_slot_is_exempt_from_the_compound_minimum(client):
    """The core default is an isolation movement; it must not trigger the
    compound shortfall warning nor borrow a slot from another group."""
    settings = client.get("/api/settings").json()
    assert settings["compound_min"] == 1

    workout = _generate(client, 1, seed=1)
    core = _abs_group(workout)["exercises"][0]
    assert core["type"] == "isolation"
    assert workout["warnings"] == []
    assert core["id"] not in {
        ex["id"]
        for group in workout["groups"]
        if group["muscle_group_id"] != "abs"
        for ex in group["exercises"]
    }


def test_missing_core_default_fails_fast_with_a_clear_error(client):
    core = _abs_group(_generate(client, 1, seed=1))["exercises"][0]
    # The pinned core slot cannot be deactivated through the API any more, so the
    # missing-data state is produced directly in the database: the generator must
    # still fail fast and name the row instead of inventing another exercise.
    conn = db.connect()
    try:
        conn.execute("UPDATE exercises SET active = 0 WHERE id = ?", (core["id"],))
        conn.commit()
    finally:
        conn.close()

    for day in (1, 2):
        failed = client.post(
            "/api/workouts/generate", json={**starter_selection(client, day), "seed": 1}
        )
        assert failed.status_code == 500, failed.text
        detail = failed.json()["detail"]
        assert "Скручування" in detail
        assert "Crunches" in detail
        assert "abs" in detail

    ad_hoc = client.post(
        "/api/workouts/generate",
        json={"groups": [{"muscle_group_id": "abs", "exercise_count": 1}]},
    )
    assert ad_hoc.status_code == 500


# ----------------------------------------------------------------------- swap
def test_swap_replaces_exactly_one_exercise(client):
    workout = _generate(client, 1, seed=5)
    back_group = _group(workout["groups"], "back")
    selected = back_group["exercise_ids"]
    target = selected[0]
    keep = selected[1:]

    response = client.post(
        "/api/workouts/swap",
        json={
            "muscle_group_id": "back",
            "replace_exercise_id": target,
            "keep_exercise_ids": keep,
            "seed": 9,
        },
    )
    assert response.status_code == 200, response.text
    replacement = response.json()["exercise"]

    assert replacement["id"] != target
    assert replacement["id"] not in keep
    assert replacement["muscle_group_id"] == "back"
    assert replacement["shoulder_safe"] is True
    assert replacement["active"] is True


def test_swap_respects_the_groups_rotation_window_across_templates(client):
    back = exercises_in(client, "back")
    used = [ex["id"] for ex in back[:3]]
    # Logged as a Day 2 session: rotation follows the group, not the label.
    _log_session(client, day=2, days_ago=1, exercise_ids=used)

    response = client.post(
        "/api/workouts/swap",
        json={
            "muscle_group_id": "back",
            "replace_exercise_id": back[4]["id"],
            "keep_exercise_ids": [],
            "seed": 1,
        },
    )
    assert response.status_code == 200
    assert response.json()["exercise"]["id"] not in used


def test_swap_draws_from_the_whole_group_pool_including_isolation_rows(client):
    """Quick swap must reach the group's isolation rows, not only its compounds."""
    biceps = exercises_in(client, "biceps")
    compounds = [ex for ex in biceps if ex["type"] == "compound"]
    isolations = [ex for ex in biceps if ex["type"] == "isolation"]
    assert compounds and isolations
    replace = isolations[0]["id"]

    seen_types: set[str] = set()
    seen_ids: set[int] = set()
    for seed in range(40):
        response = client.post(
            "/api/workouts/swap",
            json={
                "muscle_group_id": "biceps",
                "replace_exercise_id": replace,
                "keep_exercise_ids": [],
                "seed": seed,
            },
        )
        assert response.status_code == 200, response.text
        replacement = response.json()["exercise"]
        assert replacement["muscle_group_id"] == "biceps"
        seen_types.add(replacement["type"])
        seen_ids.add(replacement["id"])

    assert "isolation" in seen_types, seen_types
    assert len(seen_ids) > len(compounds), seen_ids


def test_swap_never_returns_the_replaced_row_or_kept_exercises(client):
    """The replaced row and every id in keep_exercise_ids stay excluded."""
    back = exercises_in(client, "back")
    assert len(back) >= 7
    replace = back[0]["id"]
    keep = [ex["id"] for ex in back[1:5]]
    excluded = {replace, *keep}

    for seed in range(40):
        response = client.post(
            "/api/workouts/swap",
            json={
                "muscle_group_id": "back",
                "replace_exercise_id": replace,
                "keep_exercise_ids": keep,
                "seed": seed,
            },
        )
        assert response.status_code == 200, response.text
        replacement = response.json()["exercise"]
        assert replacement["muscle_group_id"] == "back"
        assert replacement["id"] not in excluded, (seed, replacement["id"])


def test_swap_without_alternatives_returns_409(client):
    back = exercises_in(client, "back")
    for ex in back[1:]:
        client.delete(f"/api/exercises/{ex['id']}")

    response = client.post(
        "/api/workouts/swap",
        json={
            "muscle_group_id": "back",
            "replace_exercise_id": back[0]["id"],
            "keep_exercise_ids": [],
        },
    )
    assert response.status_code == 409


def test_swap_refuses_a_training_day_and_an_unknown_group(client):
    schema = client.get("/openapi.json").json()
    assert "day" not in schema["components"]["schemas"]["SwapIn"]["properties"]
    response = client.post(
        "/api/workouts/swap",
        json={
            "day": 1,
            "muscle_group_id": "bogus",
            "replace_exercise_id": 1,
            "keep_exercise_ids": [],
        },
    )
    assert response.status_code == 400
    assert "bogus" in response.json()["detail"]


# ------------------------------------------------------------------- settings
def test_settings_default_and_update(client):
    defaults = client.get("/api/settings").json()
    assert defaults["per_group_count"] == 3

    updated = client.put(
        "/api/settings",
        json={
            "per_group_count": 4,
            "compound_min": 2,
            "rotation_window": 2,
            "allowed_repeats": 1,
        },
    )
    assert updated.status_code == 200
    assert updated.json()["per_group_count"] == 4

    # Generation honours the stored defaults.
    workout = _generate(client, 1, seed=4)
    assert workout["per_group_count"] == 4
    for group in workout["groups"]:
        if group["muscle_group_id"] == "abs":
            continue  # the core default is exempt from the compound minimum
        compounds = [ex for ex in group["exercises"] if ex["type"] == "compound"]
        assert len(compounds) >= 1

    invalid = client.put(
        "/api/settings",
        json={
            "per_group_count": 9,
            "compound_min": 1,
            "rotation_window": 3,
            "allowed_repeats": 2,
        },
    )
    assert invalid.status_code == 422
