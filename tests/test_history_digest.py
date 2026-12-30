"""Periodic training & balance digest (`2026-12-28-history-periodic-digest`, #36).

The contracts named here are the deterministic backend ones: one pure
aggregation over the inclusive window, every metric null (or `[]`) when its
inputs are absent, completion/balance/skip/sets/progress math, restrictions
snapshots, settings snapshot, and localization in `en` and `uk`.
"""

from __future__ import annotations

import json
from datetime import date, timedelta

from backend import db, digest, i18n
from backend.generator import CORE_GROUP_ID
from backend.seed import DAY_NAMES, LEGACY_DAY_NAMES, NEUTRAL_LABELS
from conftest import exercises_in, set_language

TODAY = date(2026, 12, 28)


# --------------------------------------------------------------------- helpers
def _compute(days: int = 30, today: date = TODAY) -> dict:
    conn = db.connect()
    try:
        return digest.build_digest(conn, days, today=today)
    finally:
        conn.close()


def _exercise(client, group: str, index: int = 0) -> dict:
    return exercises_in(client, group)[index]


def _create_exercise(
    client,
    name: str,
    group: str,
    *,
    type_: str = "isolation",
    name_en: str | None = None,
    measure: str = "reps",
) -> dict:
    response = client.post(
        "/api/exercises",
        json={
            "name": name,
            "muscle_group_id": group,
            "type": type_,
            "equipment": "bodyweight",
            "rep_range": "8-12",
            "rest_seconds": 60,
        },
    )
    assert response.status_code == 201, response.text
    exercise = response.json()
    fields: dict = {}
    if name_en is not None:
        fields["name_en"] = name_en
    if fields or measure != "reps":
        if fields:
            patched = client.patch(
                f"/api/exercises/{exercise['id']}", json=fields
            )
            assert patched.status_code == 200, patched.text
            exercise = patched.json()
        if measure != "reps":
            conn = db.connect()
            try:
                conn.execute(
                    "UPDATE exercises SET measure = ? WHERE id = ?",
                    (measure, exercise["id"]),
                )
                conn.commit()
            finally:
                conn.close()
    return exercise


def _raw_session(
    client,
    when: str,
    exercises: list[tuple[dict, bool]] | None = None,
    *,
    day: int | None = None,
    template_id: int | None = None,
    template_name: str | None = None,
    restrictions: str | None = None,
    duration: int | None = None,
    calories: int | None = None,
    body_weight: float | None = None,
    feel: int | None = None,
    discomfort: bool | None = None,
) -> int:
    conn = db.connect()
    try:
        cursor = conn.execute(
            "INSERT INTO sessions (day, date, duration_minutes, calories,"
            " body_weight, feel_rating, discomfort, template_id, template_name,"
            " restrictions) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                day,
                when,
                duration,
                calories,
                body_weight,
                feel,
                None if discomfort is None else int(discomfort),
                template_id,
                template_name,
                restrictions,
            ),
        )
        session_id = cursor.lastrowid
        for position, (exercise, completed) in enumerate(exercises or []):
            conn.execute(
                "INSERT INTO session_exercises (session_id, exercise_id,"
                " muscle_group_id, position, completed, completed_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (
                    session_id,
                    exercise["id"],
                    exercise["muscle_group_id"],
                    position,
                    int(completed),
                    "2026-12-01T10:00:00Z" if completed else None,
                ),
            )
        conn.commit()
        return session_id
    finally:
        conn.close()


def _row_id(session_id: int, exercise_id: int) -> int:
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT id FROM session_exercises WHERE session_id = ? AND exercise_id = ?",
            (session_id, exercise_id),
        ).fetchone()
        assert row is not None
        return row["id"]
    finally:
        conn.close()


def _put_sets(client, session_id: int, exercise_id: int, sets: list[dict]) -> None:
    response = client.put(
        f"/api/sessions/{session_id}/exercises/{_row_id(session_id, exercise_id)}/sets",
        json={"sets": sets},
    )
    assert response.status_code == 200, response.text


def _restrictions_session(client, when: str, zones: list[str], exercises=None) -> int:
    response = client.put("/api/restrictions", json={"restrictions": zones})
    assert response.status_code == 200, response.text
    created = client.post(
        "/api/sessions",
        json={
            "date": when,
            "exercises": [
                {"exercise_id": item["id"], "completed": True}
                for item in (exercises or [_exercise(client, "back")])
            ],
        },
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


# ------------------------------------------------------------------ window/API
def test_default_window_reports_last_30_days_and_inclusive_edges(client):
    today = date.today()
    _raw_session(client, (today - timedelta(days=29)).isoformat())
    _raw_session(client, today.isoformat())
    _raw_session(client, (today - timedelta(days=30)).isoformat())
    _raw_session(client, (today + timedelta(days=1)).isoformat())

    response = client.get("/api/history/digest")
    assert response.status_code == 200
    payload = response.json()
    assert payload["period_days"] == 30
    assert payload["date_from"] == (today - timedelta(days=29)).isoformat()
    assert payload["date_to"] == today.isoformat()
    assert payload["session_count"] == 2


def test_days_query_out_of_range_or_non_integer_answers_422(client):
    for value in ("6", "366", "0", "-1", "abc", "7.5"):
        response = client.get(f"/api/history/digest?days={value}")
        assert response.status_code == 422, (value, response.text)
    assert client.get("/api/history/digest?days=7").status_code == 200
    assert client.get("/api/history/digest?days=365").status_code == 200


def test_digest_is_not_capped_at_fifty_sessions(client):
    exercise = _exercise(client, "back")
    for offset in range(60):
        _raw_session(
            client,
            (TODAY - timedelta(days=offset % 28)).isoformat(),
            [(exercise, True)],
        )
    payload = _compute(days=30)
    assert payload["session_count"] == 60
    assert payload["completed_sessions_count"] == 60
    assert payload["total_exercises"] == 60
    assert payload["completed_exercises"] == 60
    assert payload["unique_exercises_count"] == 1


def test_window_bounds_use_pinned_today_and_order_by_date_then_id(client):
    exercise = _exercise(client, "back")
    _raw_session(client, "2026-11-28", [(exercise, True)])
    _raw_session(client, "2026-11-29", [(exercise, True)])
    _raw_session(client, "2026-12-28", [(exercise, True)])
    _raw_session(client, "2026-12-29", [(exercise, True)])

    payload = _compute(days=30)
    assert payload["date_from"] == "2026-11-29"
    assert payload["date_to"] == "2026-12-28"
    assert payload["session_count"] == 2


# ------------------------------------------------------------- empty / nulls
def test_empty_window_keeps_null_metrics_and_empty_collections(client):
    payload = _compute()
    assert payload["session_count"] == 0
    assert payload["completed_sessions_count"] == 0
    assert payload["sessions_per_week"] == 0.0
    assert payload["avg_gap_days"] is None
    assert payload["weekly_cadence"] == []
    assert payload["workout_breakdown"] == []
    assert payload["total_exercises"] == 0
    assert payload["completed_exercises"] == 0
    assert payload["completion_rate"] is None
    assert payload["muscle_balance"] is None
    assert payload["muscle_group_coverage"] == []
    assert payload["most_skipped_groups"] == []
    assert payload["most_skipped_exercises"] == []
    assert payload["top_weight_progress"] == []
    assert payload["avg_duration_minutes"] is None
    assert payload["duration_sessions_count"] == 0
    assert payload["avg_calories"] is None
    assert payload["calories_sessions_count"] == 0
    assert payload["body_weight"] == {
        "first": None,
        "last": None,
        "delta": None,
        "entries_count": 0,
        "points": [],
    }
    assert payload["feedback"] == {
        "rated_count": 0,
        "avg_feel_rating": None,
        "discomfort_count": 0,
        "distribution": {"1": 0, "2": 0, "3": 0, "4": 0},
    }
    assert payload["restrictions_sessions"] == []
    assert payload["unique_exercises_count"] == 0
    assert payload["compound_share_pct"] is None
    assert payload["avg_same_template_repeats"] is None
    assert payload["sets"] == {
        "logged_sessions_count": 0,
        "total_sets": 0,
        "completed_sets": 0,
        "total_reps": None,
        "total_volume_kg": None,
        "total_hold_seconds": None,
        "volume_points": [],
    }
    # No NaN/Infinity anywhere in the serialized payload.
    json.dumps(payload, allow_nan=False)


def test_single_session_has_no_gap_and_null_body_weight_delta(client):
    exercise = _exercise(client, "back")
    _raw_session(
        client,
        "2026-12-10",
        [(exercise, True)],
        body_weight=82.5,
    )
    payload = _compute()
    assert payload["session_count"] == 1
    assert payload["avg_gap_days"] is None
    assert payload["body_weight"]["first"] == 82.5
    assert payload["body_weight"]["last"] == 82.5
    assert payload["body_weight"]["delta"] is None
    assert payload["body_weight"]["entries_count"] == 1
    assert payload["body_weight"]["points"] == [
        {"date": "2026-12-10", "body_weight": 82.5}
    ]


def test_absent_metrics_are_null_not_zero_or_nan(client):
    exercise = _exercise(client, "back")
    _raw_session(client, "2026-12-10", [(exercise, True)])
    payload = _compute()
    assert payload["avg_gap_days"] is None
    assert payload["avg_duration_minutes"] is None
    assert payload["avg_calories"] is None
    assert payload["completion_rate"] == 100.0
    assert payload["compound_share_pct"] == 100.0
    assert payload["avg_same_template_repeats"] is None
    assert payload["sets"]["total_reps"] is None
    assert payload["sets"]["total_volume_kg"] is None
    assert payload["sets"]["total_hold_seconds"] is None
    assert payload["muscle_balance"] == {
        "upper_pct": 100,
        "lower_pct": 0,
        "core_pct": 0,
    }
    json.dumps(payload, allow_nan=False)


# ------------------------------------------------------------------- cadence
def test_zero_session_weeks_stay_visible_in_weekly_cadence(client):
    exercise = _exercise(client, "back")
    _raw_session(client, "2026-12-08", [(exercise, True)])
    _raw_session(client, "2026-12-10", [(exercise, False)])
    _raw_session(client, "2026-12-15", [(exercise, True)])

    payload = _compute(days=28)  # 2026-12-01 .. 2026-12-28 → 5 Monday weeks
    cadence = payload["weekly_cadence"]
    assert [item["week_start"] for item in cadence] == [
        "2026-11-30",
        "2026-12-07",
        "2026-12-14",
        "2026-12-21",
        "2026-12-28",
    ]
    by_week = {item["week_start"]: item for item in cadence}
    assert by_week["2026-11-30"] == {
        "week_start": "2026-11-30",
        "sessions_count": 0,
        "completed_sessions_count": 0,
    }
    assert by_week["2026-12-07"]["sessions_count"] == 2
    assert by_week["2026-12-07"]["completed_sessions_count"] == 1
    assert by_week["2026-12-14"]["sessions_count"] == 1
    assert by_week["2026-12-14"]["completed_sessions_count"] == 1
    assert by_week["2026-12-21"]["sessions_count"] == 0
    assert by_week["2026-12-28"]["sessions_count"] == 0


def test_gap_metric_averages_calendar_days_and_completion_counts(client):
    exercise = _exercise(client, "back")
    _raw_session(client, "2026-12-01", [(exercise, True)])
    _raw_session(client, "2026-12-05", [(exercise, True), (exercise, False)])
    second = _exercise(client, "chest")
    _raw_session(client, "2026-12-10", [(second, True)])
    payload = _compute()
    # Gaps: 4 and 5 days → 4.5.
    assert payload["avg_gap_days"] == 4.5
    assert payload["session_count"] == 3
    assert payload["completed_sessions_count"] == 2
    assert payload["sessions_per_week"] == round(3 / (30 / 7), 1)


# --------------------------------------------------------- split & balance
def test_workout_breakdown_splits_templates_and_ad_hoc_sessions(client):
    exercise = _exercise(client, "back")
    templates = client.get("/api/templates").json()
    first = templates[0]
    second = templates[1]
    _raw_session(client, "2026-12-01", [(exercise, True)], template_id=first["id"], template_name=first["name"])
    _raw_session(client, "2026-12-02", [(exercise, True)], template_id=first["id"], template_name=first["name"])
    _raw_session(client, "2026-12-03", [(exercise, True)], template_id=second["id"], template_name=second["name"])
    for when in ("2026-12-04", "2026-12-05"):
        _raw_session(
            client,
            when,
            [(exercise, True)],
            template_name=NEUTRAL_LABELS["uk"]["ad_hoc"],
        )

    payload = _compute()
    breakdown = payload["workout_breakdown"]
    assert [(item["label"], item["count"]) for item in breakdown] == [
        ("Custom day", 2),
        (first["name"], 2),
        (second["name"], 1),
    ]
    assert breakdown[0]["label"] == NEUTRAL_LABELS["en"]["ad_hoc"]


def test_workout_breakdown_follows_language(client):
    exercise = _exercise(client, "back")
    set_language(client, "uk")
    _raw_session(
        client,
        "2026-12-04",
        [(exercise, True)],
        template_name=NEUTRAL_LABELS["uk"]["ad_hoc"],
    )
    payload = _compute()
    assert payload["workout_breakdown"][0]["label"] == NEUTRAL_LABELS["uk"]["ad_hoc"]


def test_legacy_day_sessions_use_localized_day_name(client):
    _raw_session(client, "2026-12-04", day=1, template_name=None)
    assert _compute()["workout_breakdown"][0]["label"] == LEGACY_DAY_NAMES[1]
    set_language(client, "uk")
    assert _compute()["workout_breakdown"][0]["label"] == DAY_NAMES[1]


def test_muscle_balance_sums_to_100_and_excludes_warmup(client):
    back = _exercise(client, "back", 0)
    back_two = _exercise(client, "back", 1)
    quads = _exercise(client, "quads")
    core = _exercise(client, "abs")
    warmup = _create_exercise(client, "Розминка тест", "warmup")
    _raw_session(
        client,
        "2026-12-10",
        [
            (back, True),
            (back_two, True),
            (quads, True),
            (core, True),
            (warmup, True),
        ],
    )
    payload = _compute()
    balance = payload["muscle_balance"]
    assert balance == {"upper_pct": 50, "lower_pct": 25, "core_pct": 25}
    assert (
        balance["upper_pct"] + balance["lower_pct"] + balance["core_pct"] == 100
    )
    assert payload["completed_exercises"] == 5
    # Warm-up rows never enter any bucket: the eligible total is 4.
    assert payload["muscle_group_coverage"][-1]["muscle_group_id"] == "warmup"


def test_muscle_balance_is_null_when_only_warmup_or_no_completed_rows(client):
    warmup = _create_exercise(client, "Розминка тест", "warmup")
    _raw_session(client, "2026-12-10", [(warmup, True)])
    assert _compute()["muscle_balance"] is None

    back = _exercise(client, "back")
    _raw_session(client, "2026-12-11", [(back, False)])
    assert _compute()["muscle_balance"] is None


# ----------------------------------------------------- completion & metrics
def test_completion_rate_is_rounded_percentage(client):
    back = [_exercise(client, "back", index) for index in range(3)]
    chest = [_exercise(client, "chest", index) for index in range(3)]
    biceps = _exercise(client, "biceps")
    triceps = _exercise(client, "triceps")
    rows = [(item, True) for item in back + chest + [biceps]]
    rows.append((triceps, False))
    _raw_session(client, "2026-12-10", rows)
    payload = _compute()
    assert payload["total_exercises"] == 8
    assert payload["completed_exercises"] == 7
    assert payload["completion_rate"] == 87.5


def test_session_without_exercise_rows_has_null_completion_rate(client):
    _raw_session(client, "2026-12-10", [])
    payload = _compute()
    assert payload["total_exercises"] == 0
    assert payload["completed_exercises"] == 0
    assert payload["completion_rate"] is None
    json.dumps(payload, allow_nan=False)


def test_metric_counts_reflect_only_sessions_that_recorded_them(client):
    exercise = _exercise(client, "back")
    _raw_session(client, "2026-12-01", [(exercise, True)], duration=60)
    _raw_session(
        client, "2026-12-02", [(exercise, True)], duration=90, calories=400
    )
    _raw_session(client, "2026-12-03", [(exercise, True)], duration=30)
    payload = _compute()
    assert payload["duration_sessions_count"] == 3
    assert payload["avg_duration_minutes"] == 60.0
    assert payload["calories_sessions_count"] == 1
    assert payload["avg_calories"] == 400.0


# --------------------------------------------- coverage & skip leaderboards
def test_muscle_group_coverage_orders_groups_and_reports_null_sets(client):
    back = _exercise(client, "back")
    chest = _exercise(client, "chest")
    calves = _exercise(client, "calves")
    forearms = _exercise(client, "forearms")
    first = _raw_session(
        client,
        "2026-12-01",
        [
            (back, True),
            (chest, True),
            (calves, False),
            (forearms, False),
        ],
    )
    _raw_session(client, "2026-12-02", [(back, True), (chest, False)])

    payload = _compute()
    coverage = payload["muscle_group_coverage"]
    assert [
        (
            item["muscle_group_id"],
            item["sessions_count"],
            item["exercises_completed"],
            item["exercises_total"],
        )
        for item in coverage
    ] == [
        ("back", 2, 2, 2),
        ("chest", 2, 1, 2),
        ("calves", 1, 0, 1),
        ("forearms", 1, 0, 1),
    ]
    assert all(item["sets_completed"] is None for item in coverage)
    assert coverage[0]["muscle_group_name"] == i18n.MUSCLE_GROUP_NAMES_BY_LANG["en"]["back"]

    _put_sets(
        client,
        first,
        back["id"],
        [{"weight_kg": 20, "reps": 8, "duration_seconds": None, "completed": True}],
    )
    after = {item["muscle_group_id"]: item for item in _compute()["muscle_group_coverage"]}
    assert after["back"]["sets_completed"] == 1
    assert after["chest"]["sets_completed"] is None


def test_skip_leaderboards_keep_only_skipped_entries_and_top_five(client):
    groups = ["back", "chest", "biceps", "triceps", "shoulders", "quads"]
    skipped = [(_exercise(client, group), False) for group in groups]
    _raw_session(client, "2026-12-01", skipped)
    payload = _compute()
    assert [item["muscle_group_id"] for item in payload["most_skipped_groups"]] == [
        "back",
        "biceps",
        "chest",
        "quads",
        "shoulders",
    ]
    assert all(item["skipped"] == 1 for item in payload["most_skipped_groups"])
    assert len(payload["most_skipped_exercises"]) == 5
    assert all(item["skipped"] == 1 for item in payload["most_skipped_exercises"])


def test_skip_leaderboards_order_by_skipped_count_and_exclude_completed(client):
    repeated = _exercise(client, "back", 0)
    once = _exercise(client, "back", 1)
    done = _exercise(client, "back", 2)
    _raw_session(client, "2026-12-01", [(repeated, False), (once, False), (done, True)])
    _raw_session(client, "2026-12-02", [(repeated, False)])
    payload = _compute()
    assert [
        (item["exercise_id"], item["skipped"]) for item in payload["most_skipped_exercises"]
    ] == [(repeated["id"], 2), (once["id"], 1)]
    assert [
        (item["muscle_group_id"], item["skipped"]) for item in payload["most_skipped_groups"]
    ] == [("back", 3)]


def test_no_skips_yields_empty_leaderboards(client):
    exercise = _exercise(client, "back")
    _raw_session(client, "2026-12-01", [(exercise, True)])
    payload = _compute()
    assert payload["most_skipped_groups"] == []
    assert payload["most_skipped_exercises"] == []


# ------------------------------------------------------------ sets & progress
def test_sets_volume_sums_only_weighted_completed_sets(client):
    exercise = _exercise(client, "back")
    session_id = _raw_session(client, "2026-12-10", [(exercise, True)])
    _put_sets(
        client,
        session_id,
        exercise["id"],
        [
            {"weight_kg": 20, "reps": 10, "duration_seconds": None, "completed": True},
            {"weight_kg": 0, "reps": 12, "duration_seconds": None, "completed": True},
            {"weight_kg": 30, "reps": 5, "duration_seconds": None, "completed": False},
        ],
    )
    sets = _compute()["sets"]
    assert sets["logged_sessions_count"] == 1
    assert sets["total_sets"] == 3
    assert sets["completed_sets"] == 2
    assert sets["total_reps"] == 22
    assert sets["total_volume_kg"] == 200.0
    assert sets["total_hold_seconds"] is None
    assert sets["volume_points"] == [{"date": "2026-12-10", "volume_kg": 200.0}]


def test_no_weighted_sets_leaves_volume_null_and_points_empty(client):
    exercise = _exercise(client, "back")
    session_id = _raw_session(client, "2026-12-10", [(exercise, True)])
    _put_sets(
        client,
        session_id,
        exercise["id"],
        [
            {"weight_kg": 0, "reps": 12, "duration_seconds": None, "completed": True},
            {"weight_kg": 30, "reps": 5, "duration_seconds": None, "completed": False},
        ],
    )
    sets = _compute()["sets"]
    assert sets["total_volume_kg"] is None
    assert sets["volume_points"] == []
    assert sets["total_reps"] == 12
    assert sets["completed_sets"] == 1


def test_hold_seconds_aggregate_from_completed_sets(client):
    hold = _exercise(client, "forearms")
    assert hold["measure"] == "seconds"
    session_id = _raw_session(client, "2026-12-10", [(hold, True)])
    _put_sets(
        client,
        session_id,
        hold["id"],
        [
            {"weight_kg": None, "reps": None, "duration_seconds": 45, "completed": True},
            {"weight_kg": None, "reps": None, "duration_seconds": 30, "completed": False},
        ],
    )
    sets = _compute()["sets"]
    assert sets["total_hold_seconds"] == 45
    assert sets["total_volume_kg"] is None
    assert sets["total_reps"] is None


def test_top_weight_progress_covers_both_measures_ordered_by_delta(client):
    press = _exercise(client, "back")
    hold = _exercise(client, "forearms")
    assert hold["measure"] == "seconds"
    first_session = _raw_session(
        client, "2026-12-01", [(press, True), (hold, True)]
    )
    _put_sets(
        client,
        first_session,
        press["id"],
        [{"weight_kg": 20, "reps": 8, "duration_seconds": None, "completed": True}],
    )
    _put_sets(
        client,
        first_session,
        hold["id"],
        [{"weight_kg": None, "reps": None, "duration_seconds": 30, "completed": True}],
    )
    second_session = _raw_session(
        client, "2026-12-10", [(press, True), (hold, True)]
    )
    _put_sets(
        client,
        second_session,
        press["id"],
        [{"weight_kg": 25, "reps": 8, "duration_seconds": None, "completed": True}],
    )
    _put_sets(
        client,
        second_session,
        hold["id"],
        [{"weight_kg": None, "reps": None, "duration_seconds": 45, "completed": True}],
    )

    progress = _compute()["top_weight_progress"]
    assert [item["exercise_id"] for item in progress] == [hold["id"], press["id"]]
    hold_item, press_item = progress
    assert hold_item["measure"] == "seconds"
    assert (hold_item["first_max"], hold_item["latest_max"], hold_item["delta"]) == (
        30,
        45,
        15,
    )
    assert press_item["measure"] == "reps"
    assert (
        press_item["first_max"],
        press_item["latest_max"],
        press_item["delta"],
    ) == (20.0, 25.0, 5.0)


def test_top_weight_progress_empty_without_improvement(client):
    exercise = _exercise(client, "back")
    for when, weight in (("2026-12-01", 20), ("2026-12-10", 20)):
        session_id = _raw_session(client, when, [(exercise, True)])
        _put_sets(
            client,
            session_id,
            exercise["id"],
            [
                {
                    "weight_kg": weight,
                    "reps": 8,
                    "duration_seconds": None,
                    "completed": True,
                }
            ],
        )
    assert _compute()["top_weight_progress"] == []


# ---------------------------------------------- body weight / feedback / rest
def test_body_weight_delta_requires_two_entries_and_keeps_order(client):
    exercise = _exercise(client, "back")
    _raw_session(client, "2026-12-01", [(exercise, True)], body_weight=82.0)
    _raw_session(client, "2026-12-05", [(exercise, True)])
    _raw_session(client, "2026-12-10", [(exercise, True)], body_weight=80.5)
    body_weight = _compute()["body_weight"]
    assert body_weight["first"] == 82.0
    assert body_weight["last"] == 80.5
    assert body_weight["delta"] == -1.5
    assert body_weight["entries_count"] == 2
    assert body_weight["points"] == [
        {"date": "2026-12-01", "body_weight": 82.0},
        {"date": "2026-12-10", "body_weight": 80.5},
    ]


def test_feedback_reports_rating_distribution_and_discomfort_count(client):
    exercise = _exercise(client, "back")
    _raw_session(client, "2026-12-01", [(exercise, True)], feel=1, discomfort=True)
    _raw_session(client, "2026-12-02", [(exercise, True)], feel=2, discomfort=False)
    _raw_session(client, "2026-12-03", [(exercise, True)], feel=3)
    _raw_session(client, "2026-12-04", [(exercise, True)], feel=4, discomfort=False)
    _raw_session(client, "2026-12-05", [(exercise, True)])
    feedback = _compute()["feedback"]
    assert feedback["rated_count"] == 4
    assert feedback["avg_feel_rating"] == 2.5
    assert feedback["discomfort_count"] == 1
    assert feedback["distribution"] == {"1": 1, "2": 1, "3": 1, "4": 1}


def test_restrictions_snapshots_count_per_zone_and_ignore_null(client):
    exercise = _exercise(client, "back")
    _restrictions_session(client, "2026-12-01", ["shoulder"], [exercise])
    _restrictions_session(client, "2026-12-02", ["shoulder"], [exercise])
    _restrictions_session(client, "2026-12-03", ["shoulder", "knee"], [exercise])
    _raw_session(
        client,
        "2026-12-04",
        [(exercise, True)],
        restrictions=None,
    )
    restrictions = _compute()["restrictions_sessions"]
    assert restrictions == [
        {
            "zone": "shoulder",
            "label": i18n.RESTRICTION_ZONE_NAMES_BY_LANG["en"]["shoulder"],
            "sessions_count": 3,
        },
        {
            "zone": "knee",
            "label": i18n.RESTRICTION_ZONE_NAMES_BY_LANG["en"]["knee"],
            "sessions_count": 1,
        },
    ]
    set_language(client, "uk")
    uk = _compute()["restrictions_sessions"]
    assert uk[0]["label"] == i18n.RESTRICTION_ZONE_NAMES_BY_LANG["uk"]["shoulder"]


# ------------------------------------- repeats / compound / settings / locale
def test_abs_core_excluded_from_avg_same_template_repeats(client):
    templates = client.get("/api/templates").json()
    template = templates[0]
    back_one = _exercise(client, "back", 0)
    back_two = _exercise(client, "back", 1)
    core = _exercise(client, "abs")
    assert core["muscle_group_id"] == CORE_GROUP_ID
    for when in ("2026-12-01", "2026-12-02"):
        _raw_session(
            client,
            when,
            [(back_one, True), (back_two, True), (core, True)],
            template_id=template["id"],
            template_name=template["name"],
        )
    payload = _compute()
    assert payload["avg_same_template_repeats"] == 2.0


def test_avg_same_template_repeats_null_for_ad_hoc_or_single_template_session(
    client,
):
    back = _exercise(client, "back")
    for when in ("2026-12-01", "2026-12-02"):
        _raw_session(
            client,
            when,
            [(back, True)],
            template_name=NEUTRAL_LABELS["uk"]["ad_hoc"],
        )
    assert _compute()["avg_same_template_repeats"] is None

    template = client.get("/api/templates").json()[0]
    _raw_session(
        client,
        "2026-12-03",
        [(back, True)],
        template_id=template["id"],
        template_name=template["name"],
    )
    assert _compute()["avg_same_template_repeats"] is None


def test_compound_share_pct_and_null_without_completed_exercises(client):
    compound = _exercise(client, "back")  # seeded back rows are compound
    isolation = _exercise(client, "biceps")  # seeded biceps rows are isolation
    assert compound["type"] == "compound"
    assert isolation["type"] == "isolation"
    _raw_session(
        client,
        "2026-12-01",
        [(compound, True), (isolation, True), (isolation, False)],
    )
    payload = _compute()
    assert payload["compound_share_pct"] == 50.0

    _raw_session(client, "2026-12-02", [(compound, False)])
    # Completed set is still one compound of one isolation → 50.0; drop the
    # earlier completed rows to prove the null path.
    conn = db.connect()
    try:
        conn.execute("DELETE FROM session_exercises WHERE session_id IN (SELECT id FROM sessions)")
        conn.commit()
    finally:
        conn.close()
    assert _compute()["compound_share_pct"] is None


def test_settings_snapshot_reflects_stored_settings(client):
    response = client.put(
        "/api/settings",
        json={
            "per_group_count": 4,
            "compound_min": 2,
            "rotation_window": 5,
            "allowed_repeats": 1,
            "max_level": "expert",
            "active_restrictions": ["knee"],
            "language": "en",
        },
    )
    assert response.status_code == 200, response.text
    assert _compute()["settings"] == {
        "per_group_count": 4,
        "compound_min": 2,
        "rotation_window": 5,
        "allowed_repeats": 1,
        "max_level": "expert",
        "active_restrictions": ["knee"],
    }


def test_labels_localize_in_english_and_ukrainian(client):
    template = client.get("/api/templates").json()[0]
    exercise = _create_exercise(
        client, "Тяга тест", "back", name_en="Test row", type_="compound"
    )
    _raw_session(
        client,
        "2026-12-01",
        [(exercise, False)],
        template_id=template["id"],
        template_name=template["name"],
        restrictions=json.dumps(["shoulder"]),
    )
    _raw_session(
        client,
        "2026-12-02",
        [(exercise, True)],
        template_name=NEUTRAL_LABELS["uk"]["ad_hoc"],
    )

    english = _compute()
    assert english["workout_breakdown"][0]["label"] in {
        "Custom day",
        template["name"],
    }
    labels_en = {item["label"] for item in english["workout_breakdown"]}
    assert "Custom day" in labels_en
    assert template["name"] in labels_en
    assert english["most_skipped_exercises"][0]["name"] == "Test row"
    assert english["muscle_group_coverage"][0]["muscle_group_name"] == (
        i18n.MUSCLE_GROUP_NAMES_BY_LANG["en"]["back"]
    )
    assert english["restrictions_sessions"][0]["label"] == (
        i18n.RESTRICTION_ZONE_NAMES_BY_LANG["en"]["shoulder"]
    )

    set_language(client, "uk")
    ukrainian = _compute()
    labels_uk = {item["label"] for item in ukrainian["workout_breakdown"]}
    assert NEUTRAL_LABELS["uk"]["ad_hoc"] in labels_uk
    assert "Свій день" in labels_uk
    assert ukrainian["most_skipped_exercises"][0]["name"] == "Тяга тест"
    assert ukrainian["muscle_group_coverage"][0]["muscle_group_name"] == (
        i18n.MUSCLE_GROUP_NAMES_BY_LANG["uk"]["back"]
    )
    assert ukrainian["restrictions_sessions"][0]["label"] == (
        i18n.RESTRICTION_ZONE_NAMES_BY_LANG["uk"]["shoulder"]
    )
