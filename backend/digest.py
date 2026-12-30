"""Deterministic periodic training & balance digest (issue #36).

One pure aggregation function, `build_digest(conn, days, today=None)`, owns
every statistic and the exact response shape the History screen and the AI
overview consume. Nothing here writes, estimates or zero-fills: a metric
whose inputs are absent stays `None` (or `[]` for collections), never `0`
and never `NaN`.

The module resolves the stored language itself (the same resolution as
`stored_language(conn)`) and reimplements the session-label precedence locally,
so it never imports from `backend.main` (which imports this module).
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from datetime import date, timedelta

from . import db, i18n
from .generator import CORE_GROUP_ID, stored_max_level
from .seed import (
    DAY_NAMES,
    LEGACY_DAY_NAMES,
    NEUTRAL_LABELS,
    localize_display_name,
)

# The three buckets the balance bar shows. `warmup` (and any unknown group) is
# deliberately outside all of them.
UPPER_GROUPS = ("back", "chest", "shoulders", "biceps", "triceps", "forearms")
LOWER_GROUPS = ("quads", "hamstrings_glutes", "calves")
CORE_GROUPS = ("abs",)

SKIP_LEADERBOARD_LIMIT = 5
PROGRESS_LIMIT = 3


# --------------------------------------------------------------------------- #
# Label resolution (local copy of the `main._session_label` precedence)
# --------------------------------------------------------------------------- #
def _localize_label(raw: str, lang: str) -> str:
    """Canonical shipped labels localize; user-authored names stay verbatim."""
    for day, day_name in DAY_NAMES.items():
        if raw == day_name:
            return LEGACY_DAY_NAMES[day] if lang == "en" else day_name
    return localize_display_name(raw, lang)


def _raw_session_label(session: sqlite3.Row) -> str | None:
    """`template_name` snapshot, then legacy `day` name, else None."""
    if session["template_name"]:
        return session["template_name"]
    if session["day"] is not None:
        return DAY_NAMES.get(session["day"])
    return None


def _session_label(session: sqlite3.Row, lang: str) -> str:
    """The localized label of one session: snapshot → legacy day → neutral."""
    raw = _raw_session_label(session)
    if raw:
        return _localize_label(raw, lang)
    return NEUTRAL_LABELS[lang]["workout"]


def _is_ad_hoc(raw: str | None) -> bool:
    if not raw:
        return True
    for lang in ("en", "uk"):
        if _localize_label(raw, lang) == NEUTRAL_LABELS[lang]["ad_hoc"]:
            return True
    return False


def _canonical_template_label(raw: str) -> str:
    """Language-independent key for a label-only (no `template_id`) session."""
    return _localize_label(raw, "en")


def _localized_exercise_name(row: sqlite3.Row | dict, lang: str) -> str:
    name = row["name"]
    name_en = row["name_en"]
    if lang == "en":
        return name_en or name or ""
    return name or name_en or ""


def _group_name(group_id: str, lang: str) -> str:
    return i18n.MUSCLE_GROUP_NAMES_BY_LANG[lang].get(group_id, group_id)


def _round(value: float, places: int = 1) -> float:
    return round(float(value), places)


def _mean(values: Sequence[float], places: int = 1) -> float | None:
    if not values:
        return None
    return _round(sum(values) / len(values), places)


# --------------------------------------------------------------------------- #
# Bucket helpers
# --------------------------------------------------------------------------- #
def _balance_bucket(group_id: str) -> str | None:
    if group_id in UPPER_GROUPS:
        return "upper"
    if group_id in LOWER_GROUPS:
        return "lower"
    if group_id in CORE_GROUPS:
        return "core"
    return None


def _largest_remainder(counts: dict[str, int]) -> dict[str, int] | None:
    """Integer percentages that sum to exactly 100; `None` on no rows."""
    total = sum(counts.values())
    if total == 0:
        return None
    order = ("upper", "lower", "core")
    raw = {key: counts[key] * 100 / total for key in order}
    floors = {key: int(raw[key]) for key in order}
    remaining = 100 - sum(floors.values())
    ranked = sorted(order, key=lambda key: (-(raw[key] - floors[key]), order.index(key)))
    for key in ranked[:remaining]:
        floors[key] += 1
    return {
        "upper_pct": floors["upper"],
        "lower_pct": floors["lower"],
        "core_pct": floors["core"],
    }


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


# --------------------------------------------------------------------------- #
# Main aggregation
# --------------------------------------------------------------------------- #
def build_digest(
    conn: sqlite3.Connection, days: int, today: date | None = None
) -> dict:
    """Aggregate every saved session inside `[today - (days - 1), today]`."""
    if isinstance(days, bool) or not isinstance(days, int) or not 7 <= days <= 365:
        raise ValueError(f"days must be an integer in 7..365, got {days!r}")
    today = today or date.today()
    date_from = today - timedelta(days=days - 1)
    from_iso = date_from.isoformat()
    to_iso = today.isoformat()

    settings = db.get_settings(conn)
    lang = i18n.resolve_language(settings.get("language"))

    sessions = conn.execute(
        "SELECT * FROM sessions WHERE date >= ? AND date <= ? ORDER BY date ASC, id ASC",
        (from_iso, to_iso),
    ).fetchall()
    session_ids = [row["id"] for row in sessions]

    rows = conn.execute(
        "SELECT se.id, se.session_id, se.exercise_id, se.muscle_group_id,"
        " se.position, se.completed, e.name, e.name_en, e.type, e.measure"
        " FROM session_exercises se"
        " JOIN sessions s ON s.id = se.session_id"
        " JOIN exercises e ON e.id = se.exercise_id"
        " WHERE s.date >= ? AND s.date <= ?"
        " ORDER BY se.session_id, se.position, se.id",
        (from_iso, to_iso),
    ).fetchall()

    set_rows = conn.execute(
        "SELECT ses.session_exercise_id, ses.set_number, ses.weight_kg, ses.reps,"
        " ses.duration_seconds, ses.completed, se.session_id"
        " FROM session_exercise_sets ses"
        " JOIN session_exercises se ON se.id = ses.session_exercise_id"
        " JOIN sessions s ON s.id = se.session_id"
        " WHERE s.date >= ? AND s.date <= ?"
        " ORDER BY se.session_id, se.position, se.id, ses.set_number, ses.id",
        (from_iso, to_iso),
    ).fetchall()

    rows_by_session: dict[int, list[sqlite3.Row]] = {sid: [] for sid in session_ids}
    for row in rows:
        rows_by_session[row["session_id"]].append(row)
    sets_by_row: dict[int, list[sqlite3.Row]] = {}
    for set_row in set_rows:
        sets_by_row.setdefault(set_row["session_exercise_id"], []).append(set_row)
    sets_by_session: dict[int, list[sqlite3.Row]] = {sid: [] for sid in session_ids}
    for set_row in set_rows:
        sets_by_session[set_row["session_id"]].append(set_row)

    # -------- window / cadence -------------------------------------------- #
    session_count = len(sessions)
    completed_sessions: dict[int, bool] = {}
    session_dates: dict[int, date] = {}
    for session in sessions:
        own_rows = rows_by_session[session["id"]]
        completed_sessions[session["id"]] = bool(own_rows) and all(
            bool(row["completed"]) for row in own_rows
        )
        session_dates[session["id"]] = date.fromisoformat(session["date"])

    completed_sessions_count = sum(1 for flag in completed_sessions.values() if flag)
    sessions_per_week = round(session_count / (days / 7), 1) if session_count else 0.0

    if session_count >= 2:
        ordered_dates = [session_dates[session["id"]] for session in sessions]
        gaps = [
            (ordered_dates[index + 1] - ordered_dates[index]).days
            for index in range(len(ordered_dates) - 1)
        ]
        avg_gap_days: float | None = _mean(gaps)
    else:
        avg_gap_days = None

    weekly_cadence: list[dict] = []
    if session_count:
        counts_by_week: dict[date, list[int]] = {}
        for session in sessions:
            week_start = _monday(session_dates[session["id"]])
            bucket = counts_by_week.setdefault(week_start, [0, 0])
            bucket[0] += 1
            if completed_sessions[session["id"]]:
                bucket[1] += 1
        cursor = _monday(date_from)
        last_week = _monday(today)
        while cursor <= last_week:
            counts = counts_by_week.get(cursor, [0, 0])
            weekly_cadence.append(
                {
                    "week_start": cursor.isoformat(),
                    "sessions_count": counts[0],
                    "completed_sessions_count": counts[1],
                }
            )
            cursor += timedelta(days=7)

    # -------- workout split ------------------------------------------------ #
    breakdown_counts: dict[tuple[int | None, str], int] = {}
    for session in sessions:
        label = _session_label(session, lang)
        key = (session["template_id"], label)
        breakdown_counts[key] = breakdown_counts.get(key, 0) + 1
    workout_breakdown = [
        {"label": label, "count": count}
        for (template_id, label), count in sorted(
            breakdown_counts.items(),
            key=lambda item: (-item[1], item[0][1]),
        )
    ]

    # -------- completion --------------------------------------------------- #
    total_exercises = len(rows)
    completed_rows = [row for row in rows if row["completed"]]
    completed_exercises = len(completed_rows)
    completion_rate: float | None = (
        _round(completed_exercises * 100 / total_exercises)
        if total_exercises
        else None
    )

    # -------- muscle balance ---------------------------------------------- #
    balance_counts = {"upper": 0, "lower": 0, "core": 0}
    for row in completed_rows:
        bucket = _balance_bucket(row["muscle_group_id"])
        if bucket:
            balance_counts[bucket] += 1
    muscle_balance = _largest_remainder(balance_counts)

    # -------- muscle-group coverage & skip leaderboards -------------------- #
    coverage: dict[str, dict] = {}
    skipped_groups: dict[str, int] = {}
    skipped_exercises: dict[int, dict] = {}
    for row in rows:
        group_id = row["muscle_group_id"]
        entry = coverage.setdefault(
            group_id,
            {
                "sessions": set(),
                "exercises_completed": 0,
                "exercises_total": 0,
                "sets_total": 0,
                "sets_completed": 0,
            },
        )
        entry["sessions"].add(row["session_id"])
        entry["exercises_total"] += 1
        if row["completed"]:
            entry["exercises_completed"] += 1
        if not row["completed"]:
            skipped_groups[group_id] = skipped_groups.get(group_id, 0) + 1
            exercise_entry = skipped_exercises.setdefault(
                row["exercise_id"],
                {
                    "exercise_id": row["exercise_id"],
                    "name": _localized_exercise_name(row, lang),
                    "muscle_group_id": group_id,
                    "skipped": 0,
                },
            )
            exercise_entry["skipped"] += 1
        for set_row in sets_by_row.get(row["id"], []):
            entry["sets_total"] += 1
            if set_row["completed"]:
                entry["sets_completed"] += 1

    muscle_group_coverage = []
    for group_id, entry in coverage.items():
        muscle_group_coverage.append(
            {
                "muscle_group_id": group_id,
                "muscle_group_name": _group_name(group_id, lang),
                "sessions_count": len(entry["sessions"]),
                "exercises_completed": entry["exercises_completed"],
                "exercises_total": entry["exercises_total"],
                "sets_completed": (
                    entry["sets_completed"] if entry["sets_total"] else None
                ),
            }
        )
    muscle_group_coverage.sort(
        key=lambda item: (
            -item["sessions_count"],
            -item["exercises_completed"],
            item["muscle_group_id"],
        )
    )

    most_skipped_groups = [
        {
            "muscle_group_id": group_id,
            "muscle_group_name": _group_name(group_id, lang),
            "skipped": skipped,
        }
        for group_id, skipped in sorted(
            skipped_groups.items(), key=lambda item: (-item[1], item[0])
        )
        if skipped > 0
    ][:SKIP_LEADERBOARD_LIMIT]

    most_skipped_exercises = [
        {
            "exercise_id": item["exercise_id"],
            "name": item["name"],
            "muscle_group_id": item["muscle_group_id"],
            "muscle_group_name": _group_name(item["muscle_group_id"], lang),
            "skipped": item["skipped"],
        }
        for item in sorted(
            skipped_exercises.values(),
            key=lambda item: (-item["skipped"], item["exercise_id"]),
        )
        if item["skipped"] > 0
    ][:SKIP_LEADERBOARD_LIMIT]

    # -------- per-set workload -------------------------------------------- #
    logged_sessions_count = sum(1 for sid in session_ids if sets_by_session[sid])
    total_sets = len(set_rows)
    completed_set_rows = [set_row for set_row in set_rows if set_row["completed"]]
    completed_sets = len(completed_set_rows)

    rep_values = [
        set_row["reps"]
        for set_row in completed_set_rows
        if set_row["reps"] is not None
    ]
    total_reps = sum(rep_values) if rep_values else None

    volume_values = [
        float(set_row["weight_kg"]) * set_row["reps"]
        for set_row in completed_set_rows
        if set_row["weight_kg"] is not None
        and set_row["weight_kg"] > 0
        and set_row["reps"] is not None
        and set_row["reps"] > 0
    ]
    total_volume_kg = _round(sum(volume_values), 2) if volume_values else None

    hold_values = [
        set_row["duration_seconds"]
        for set_row in completed_set_rows
        if set_row["duration_seconds"] is not None
    ]
    total_hold_seconds = sum(hold_values) if hold_values else None

    volume_points: list[dict] = []
    for session in sessions:
        session_volume = 0.0
        has_weighted = False
        for set_row in sets_by_session[session["id"]]:
            if not set_row["completed"]:
                continue
            weight = set_row["weight_kg"]
            reps = set_row["reps"]
            if weight is not None and weight > 0 and reps is not None and reps > 0:
                session_volume += float(weight) * reps
                has_weighted = True
        if has_weighted:
            volume_points.append(
                {
                    "date": session["date"],
                    "volume_kg": _round(session_volume, 2),
                }
            )

    # -------- strength progress ------------------------------------------- #
    # Per exercise: session id -> best value on its measurement axis.
    progress_history: dict[int, dict] = {}
    for session in sessions:
        for row in rows_by_session[session["id"]]:
            measure = row["measure"]
            best_value: float | int | None = None
            for set_row in sets_by_row.get(row["id"], []):
                if not set_row["completed"]:
                    continue
                if measure == "seconds":
                    value = set_row["duration_seconds"]
                else:
                    value = set_row["weight_kg"]
                if value is None:
                    continue
                if best_value is None or value > best_value:
                    best_value = value
            if best_value is None:
                continue
            info = progress_history.setdefault(
                row["exercise_id"],
                {
                    "exercise_id": row["exercise_id"],
                    "name": _localized_exercise_name(row, lang),
                    "muscle_group_id": row["muscle_group_id"],
                    "measure": measure,
                    "sessions": [],
                },
            )
            # A repeated row of the same exercise within one session keeps the max.
            if info["sessions"] and info["sessions"][-1][0] == session["id"]:
                if best_value > info["sessions"][-1][1]:
                    info["sessions"][-1] = (session["id"], best_value)
            else:
                info["sessions"].append((session["id"], best_value))

    progress_candidates: list[dict] = []
    for info in progress_history.values():
        if len(info["sessions"]) < 2:
            continue
        first_max = info["sessions"][0][1]
        latest_max = info["sessions"][-1][1]
        if info["measure"] == "seconds":
            first_max = int(first_max)
            latest_max = int(latest_max)
            delta: float | int = latest_max - first_max
        else:
            first_max = _round(first_max, 2)
            latest_max = _round(latest_max, 2)
            delta = _round(latest_max - first_max, 2)
        if delta <= 0:
            continue
        progress_candidates.append(
            {
                "exercise_id": info["exercise_id"],
                "name": info["name"],
                "muscle_group_id": info["muscle_group_id"],
                "muscle_group_name": _group_name(info["muscle_group_id"], lang),
                "measure": info["measure"],
                "first_max": first_max,
                "latest_max": latest_max,
                "delta": delta,
            }
        )
    progress_candidates.sort(
        key=lambda item: (-item["delta"], item["exercise_id"])
    )
    top_weight_progress = progress_candidates[:PROGRESS_LIMIT]

    # -------- recovery, feedback, body weight ----------------------------- #
    durations = [
        session["duration_minutes"]
        for session in sessions
        if session["duration_minutes"] is not None
    ]
    calories = [
        session["calories"]
        for session in sessions
        if session["calories"] is not None
    ]
    avg_duration_minutes = _mean(durations)
    avg_calories = _mean(calories)

    body_weight_points = [
        {"date": session["date"], "body_weight": session["body_weight"]}
        for session in sessions
        if session["body_weight"] is not None
    ]
    body_weight_entries = len(body_weight_points)
    if body_weight_entries:
        first_weight = body_weight_points[0]["body_weight"]
        last_weight = body_weight_points[-1]["body_weight"]
        weight_delta = (
            _round(last_weight - first_weight, 2)
            if body_weight_entries >= 2
            else None
        )
    else:
        first_weight = None
        last_weight = None
        weight_delta = None
    body_weight = {
        "first": first_weight,
        "last": last_weight,
        "delta": weight_delta,
        "entries_count": body_weight_entries,
        "points": body_weight_points,
    }

    ratings = [
        session["feel_rating"]
        for session in sessions
        if session["feel_rating"] is not None
    ]
    distribution = {"1": 0, "2": 0, "3": 0, "4": 0}
    for rating in ratings:
        key = str(rating)
        if key in distribution:
            distribution[key] += 1
    feedback = {
        "rated_count": len(ratings),
        "avg_feel_rating": _mean(ratings),
        "discomfort_count": sum(
            1 for session in sessions if session["discomfort"]
        ),
        "distribution": distribution,
    }

    # -------- restrictions snapshots -------------------------------------- #
    zone_counts: dict[str, int] = {}
    for session in sessions:
        raw = session["restrictions"]
        if raw is None:
            continue
        try:
            zones = json.loads(raw)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"session {session['id']} has malformed restrictions snapshot"
            ) from exc
        if not isinstance(zones, list):
            raise ValueError(
                f"session {session['id']} restrictions snapshot is not a list"
            )
        for zone in {item for item in zones if isinstance(item, str)}:
            zone_counts[zone] = zone_counts.get(zone, 0) + 1
    zone_labels = i18n.RESTRICTION_ZONE_NAMES_BY_LANG[lang]
    restrictions_sessions = [
        {"zone": zone, "label": zone_labels.get(zone, zone), "sessions_count": count}
        for zone, count in sorted(
            zone_counts.items(), key=lambda item: (-item[1], item[0])
        )
    ]

    # -------- structural counters ----------------------------------------- #
    unique_exercises_count = len({row["exercise_id"] for row in rows})
    compound_completed = sum(
        1 for row in completed_rows if row["type"] == "compound"
    )
    compound_share_pct: float | None = (
        _round(compound_completed * 100 / completed_exercises)
        if completed_exercises
        else None
    )

    # -------- avg_same_template_repeats ----------------------------------- #
    template_sessions: dict[tuple, list[list[int]]] = {}
    for session in sessions:
        if session["template_id"] is not None:
            template_key: tuple | None = ("id", session["template_id"])
        else:
            raw = _raw_session_label(session)
            if _is_ad_hoc(raw):
                template_key = None
            else:
                assert raw is not None
                template_key = ("label", _canonical_template_label(raw))
        if template_key is None:
            continue
        exercise_ids = [
            row["exercise_id"]
            for row in rows_by_session[session["id"]]
            if row["muscle_group_id"] != CORE_GROUP_ID
        ]
        template_sessions.setdefault(template_key, []).append(exercise_ids)

    repeat_pair_counts: list[int] = []
    for session_exercise_lists in template_sessions.values():
        if len(session_exercise_lists) < 2:
            continue
        for index in range(len(session_exercise_lists) - 1):
            earlier = set(session_exercise_lists[index])
            later = set(session_exercise_lists[index + 1])
            repeat_pair_counts.append(len(earlier & later))
    avg_same_template_repeats: float | None = (
        _mean(repeat_pair_counts) if repeat_pair_counts else None
    )

    # -------- settings snapshot ------------------------------------------- #
    settings_snapshot = {
        "per_group_count": settings["per_group_count"],
        "compound_min": settings["compound_min"],
        "rotation_window": settings["rotation_window"],
        "allowed_repeats": settings["allowed_repeats"],
        # `db.get_settings` coerces non-list values to int, so the text ceiling
        # is read through the generator's own clamped reader.
        "max_level": stored_max_level(conn),
        "active_restrictions": list(settings["active_restrictions"]),
    }

    return {
        "period_days": days,
        "date_from": from_iso,
        "date_to": to_iso,
        "session_count": session_count,
        "completed_sessions_count": completed_sessions_count,
        "sessions_per_week": sessions_per_week,
        "avg_gap_days": avg_gap_days,
        "weekly_cadence": weekly_cadence,
        "workout_breakdown": workout_breakdown,
        "total_exercises": total_exercises,
        "completed_exercises": completed_exercises,
        "completion_rate": completion_rate,
        "muscle_balance": muscle_balance,
        "muscle_group_coverage": muscle_group_coverage,
        "most_skipped_groups": most_skipped_groups,
        "most_skipped_exercises": most_skipped_exercises,
        "sets": {
            "logged_sessions_count": logged_sessions_count,
            "total_sets": total_sets,
            "completed_sets": completed_sets,
            "total_reps": total_reps,
            "total_volume_kg": total_volume_kg,
            "total_hold_seconds": total_hold_seconds,
            "volume_points": volume_points,
        },
        "top_weight_progress": top_weight_progress,
        "avg_duration_minutes": avg_duration_minutes,
        "duration_sessions_count": len(durations),
        "avg_calories": avg_calories,
        "calories_sessions_count": len(calories),
        "body_weight": body_weight,
        "feedback": feedback,
        "restrictions_sessions": restrictions_sessions,
        "unique_exercises_count": unique_exercises_count,
        "compound_share_pct": compound_share_pct,
        "avg_same_template_repeats": avg_same_template_repeats,
        "settings": settings_snapshot,
    }
