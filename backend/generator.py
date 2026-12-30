"""Workout generation: selection, per-group rotation, compound minimum, swap.

A workout is built from a *selection* — an ordered list of
``{"muscle_group_id", "exercise_count"}`` entries that the API resolves from a
stored template or from an ad-hoc «Свій день» request. There is no training day
anywhere in this module: rotation history is read per muscle group, so a mixed
template and an ad-hoc day rotate exactly like the two shipped lineups.

Selection priority, highest first:

1. the difficulty ceiling (`settings.max_level`, or `overrides.max_level` for one
   run): a row passes when its tier rank is at or below the ceiling's, and a row
   with no level passes; a shallow pool is reported, never filled past it
2. the active restriction set (`active = 1` and every active zone's `*_safe`
   column = 1 — a hard filter, never relaxed; an empty set means no filter)
3. per-group exercise count (an explicit 1–4, else the request/global count)
4. compound minimum (`abs`, `calves`, `forearms` and `warmup` are exempt)
5. rotation window (exercises used for the same group inside its last N sessions
   are deprioritised; relaxation is reported as a warning)
6. allowed repeats versus the previous session that trained the same group (one
   workout-wide budget; relaxed only when needed, with a warning)

Exercises that are outside the rotation window and were never used rank first;
inside a tier the least-recently-used exercise wins, with a random tiebreak so
two consecutive generations are not identical.

`abs` is an ordinary group with one special rule: its first slot is the fixed
default «Скручування» — but only while that default passes every active
restriction. Otherwise the first safe `abs` exercise in rotation order takes the
slot, and when no safe `abs` exercise exists the group is dropped with a
warning. Omitting `abs` from a selection yields a workout without a core
exercise.
"""

from __future__ import annotations

import json
import random
import sqlite3

from . import i18n
from .seed import (
    DEFAULT_LANGUAGE,
    DEFAULT_MAX_LEVEL,
    LEVELS,
    MAX_PER_GROUP_COUNT,
    MIN_PER_GROUP_COUNT,
    MUSCLE_GROUPS,
    RESTRICTION_ZONE_SAFE_COLUMNS,
)
from .zones import risk_zones

AGE_LOOKBACK = 12  # sessions scanned per group for least-recently-used ordering

# Rank of every difficulty tier, easiest first. A candidate passes the ceiling
# when its rank is at or below the ceiling's rank, so the order of `LEVELS` is
# the whole rule. A row with no level passes: an unknown tier must never drop a
# row out of a plan (defensive only — every seed row carries a level).
LEVEL_RANK = {level: rank for rank, level in enumerate(LEVELS)}

# The settings key holding the stored ceiling.
MAX_LEVEL_KEY = "max_level"

# The only equipment values an override may exclude; mirrors the API enum.
EQUIPMENT_VALUES = ("barbell", "dumbbell", "machine", "cable", "bodyweight")

# The complete set of override keys the generator understands. Anything else in
# a steering payload is a model invention and is dropped with a note.
OVERRIDE_KEYS = (
    "per_group_count",
    "exclude_equipment",
    "focus_groups",
    "skip_groups",
    "extra_shoulder_caution",
    "max_level",
)

# The fixed default core exercise: the first `abs` slot of any selection that
# includes the group. It is identified by its curated provenance (`source_id`),
# because the abs pool arrives with the curated import. A missing default is a
# data problem the generator must report, never paper over with another
# exercise.
CORE_GROUP_ID = "abs"
CORE_DEFAULT_SOURCE_ID = "Crunches"
CORE_DEFAULT_NAME = "Скручування"

# Groups with no compound movements: they opt out of the compound minimum.
# `abs` (the fixed core slot), `calves` and the two optional day-agnostic pools
# added by `2026-12-13-exercise-library-expansion` — grip holds and mobility
# work cannot satisfy a compound minimum, and the carry that *is* compound
# (`Фермерська ходьба`) must not be forced into a one-slot selection.
NO_COMPOUND_GROUPS = frozenset({CORE_GROUP_ID, "calves", "forearms", "warmup"})


class CoreExerciseMissing(RuntimeError):
    """The library has no fixed default core exercise, so generation must stop."""


def core_slot(conn: sqlite3.Connection) -> tuple[dict, dict]:
    """Return ``(muscle_group, exercise)`` rows backing the fixed core default."""
    group = conn.execute(
        "SELECT * FROM muscle_groups WHERE id = ?", (CORE_GROUP_ID,)
    ).fetchone()
    if group is None:
        raise CoreExerciseMissing(
            f"Core slot: muscle group «{CORE_GROUP_ID}» is missing from the library"
        )
    row = conn.execute(
        "SELECT e.*, (SELECT MAX(p.updated_at) FROM exercise_photos p"
        " WHERE p.exercise_id = e.id) AS photo_updated_at"
        " FROM exercises e"
        " WHERE e.muscle_group_id = ? AND e.source_id = ? AND e.active = 1",
        (CORE_GROUP_ID, CORE_DEFAULT_SOURCE_ID),
    ).fetchone()
    if row is None:
        raise CoreExerciseMissing(
            f"Core slot: the default core exercise «{CORE_DEFAULT_NAME}»"
            f" ({CORE_DEFAULT_SOURCE_ID}) is missing from the exercise library"
            f" (group «{CORE_GROUP_ID}»); import the curated exercise library first"
        )
    return dict(group), dict(row)


def selection_group_ids(selection: list[dict]) -> list[str]:
    """The ordered muscle-group ids of a resolved selection."""
    ids: list[str] = []
    for group in selection:
        group_id = group["muscle_group_id"]
        if group_id not in ids:
            ids.append(group_id)
    return ids


def _group_name_map() -> dict[str, str]:
    """Ukrainian names of every group, keyed by slug (seed taxonomy)."""
    return {row["id"]: row["name"] for row in MUSCLE_GROUPS}


def validate_overrides(
    selection: list[dict],
    raw: object,
    lang: str | None = None,
) -> tuple[dict, list[str]]:
    """Clamp a raw override object to what the generator can honour.

    Pure: no database access. ``selection`` is the resolved ordered group list
    (at minimum ``muscle_group_id`` per entry). Returns
    ``(clean_overrides, rejected_notes)`` where the notes explain, in ``lang``
    (``DEFAULT_LANGUAGE`` when omitted), every value that was dropped, clamped
    or refused.

    Focus and skip are bounded by the selection: a group outside it is dropped
    with a note, and a skip list that would leave no group at all is refused.
    The invariants are not part of this contract: the active restriction set,
    the rotation window, allowed repeats and the compound minimum are enforced
    by the generator exactly as in an unassisted run, so nothing here can relax
    them.
    """
    lang = i18n.resolve_language(lang)
    if raw is None:
        return {}, []
    if not isinstance(raw, dict):
        return {}, [i18n.t(lang, "overrides_not_object")]

    names = i18n.MUSCLE_GROUP_NAMES_BY_LANG[lang]
    selected_ids = selection_group_ids(selection)
    selection_id_set = set(selected_ids)
    notes: list[str] = []
    clean: dict = {}

    unknown_keys = [str(key) for key in raw if key not in OVERRIDE_KEYS]
    if unknown_keys:
        notes.append(
            i18n.t(lang, "unknown_overrides", keys=", ".join(sorted(unknown_keys)))
        )

    if "per_group_count" in raw:
        value = raw["per_group_count"]
        # bool is an int subclass in Python; a JSON boolean is not a count.
        if type(value) is int:
            clamped = max(MIN_PER_GROUP_COUNT, min(MAX_PER_GROUP_COUNT, value))
            clean["per_group_count"] = clamped
            if clamped != value:
                notes.append(
                    i18n.t(
                        lang,
                        "per_group_clamped",
                        clamped=clamped,
                        min=MIN_PER_GROUP_COUNT,
                        max=MAX_PER_GROUP_COUNT,
                    )
                )
        else:
            notes.append(i18n.t(lang, "per_group_not_int"))

    if "exclude_equipment" in raw:
        values = raw["exclude_equipment"]
        if isinstance(values, list):
            kept: list[str] = []
            dropped: list[str] = []
            for value in values:
                if isinstance(value, str) and value in EQUIPMENT_VALUES:
                    if value not in kept:
                        kept.append(value)
                else:
                    dropped.append(str(value))
            if kept:
                clean["exclude_equipment"] = kept
            if dropped:
                notes.append(
                    i18n.t(lang, "unknown_equipment", values=", ".join(dropped))
                )
        else:
            notes.append(i18n.t(lang, "equipment_not_list"))

    for field in ("focus_groups", "skip_groups"):
        if field not in raw:
            continue
        values = raw[field]
        if not isinstance(values, list):
            notes.append(i18n.t(lang, "groups_not_list"))
            continue
        kept: list[str] = []
        for value in values:
            if not isinstance(value, str):
                notes.append(i18n.t(lang, "group_name_invalid", value=value))
                continue
            if value not in selection_id_set:
                notes.append(
                    i18n.t(
                        lang,
                        "group_not_in_selection",
                        name=names.get(value, value),
                    )
                )
                continue
            if value not in kept:
                kept.append(value)
        if kept:
            clean[field] = kept

    focus = clean.get("focus_groups", [])
    skip = clean.get("skip_groups", [])
    contradictory = [group_id for group_id in focus if group_id in skip]
    if contradictory:
        for group_id in contradictory:
            notes.append(
                i18n.t(
                    lang,
                    "group_focus_and_skip",
                    name=names.get(group_id, group_id),
                )
            )
        clean["focus_groups"] = [
            group_id for group_id in focus if group_id not in contradictory
        ]
        clean["skip_groups"] = [
            group_id for group_id in skip if group_id not in contradictory
        ]
        if not clean["focus_groups"]:
            del clean["focus_groups"]
        if not clean["skip_groups"]:
            del clean["skip_groups"]

    skip = clean.get("skip_groups", [])
    if skip and set(skip) >= selection_id_set:
        # A workout cannot be empty: the skip list is refused as a whole, so the
        # produced groups stay exactly the selection.
        del clean["skip_groups"]
        notes.append(i18n.t(lang, "skip_all_groups"))

    if "extra_shoulder_caution" in raw:
        value = raw["extra_shoulder_caution"]
        if type(value) is bool:
            if value:
                clean["extra_shoulder_caution"] = True
        else:
            notes.append(i18n.t(lang, "shoulder_caution_not_bool"))

    if "max_level" in raw:
        value = raw["max_level"]
        level = clamp_level(value)
        if level is not None:
            clean["max_level"] = level
        else:
            notes.append(
                i18n.t(
                    lang,
                    "unknown_level",
                    value=value,
                    levels=", ".join(LEVELS),
                )
            )

    return clean, notes


def _safe_columns(restrictions) -> list[str]:
    """The `*_safe` columns one active restriction set filters on.

    An unknown slug is a hard error: silently ignoring it would generate a
    workout the user believes is protected. Zone slugs come from the fixed
    taxonomy, so the column names never reach SQL from user input.
    """
    columns: list[str] = []
    for zone in restrictions:
        try:
            columns.append(RESTRICTION_ZONE_SAFE_COLUMNS[zone])
        except KeyError:
            raise ValueError(
                f"unknown restriction zone: {zone!r}"
                f" (allowed: {list(RESTRICTION_ZONE_SAFE_COLUMNS)})"
            ) from None
    return columns


def passes_restrictions(row: dict, restrictions) -> bool:
    """True when the exercise is not flagged for any active restriction zone."""
    return all(row[column] == 1 for column in _safe_columns(restrictions))


def clamp_level(value) -> str | None:
    """The difficulty slug `value` names, or ``None`` when it names no tier.

    The three slugs are the only values the generator, the API model and the
    seed agree on; everything else is clamped away instead of trusted.
    """
    if isinstance(value, str) and value in LEVEL_RANK:
        return value
    return None


def resolve_max_level(
    settings: dict,
    overrides: dict | None = None,
    max_level: str | None = None,
) -> str:
    """The ceiling one run uses: the override, else the explicit argument, else stored.

    The request override wins over everything else — that is what "override for
    one generation" means. ``overrides`` must already have passed
    :func:`validate_overrides`, so its value is one of the three slugs; a stored
    or explicit value that names no tier falls back to the default ceiling
    instead of widening the pool.
    """
    override = (overrides or {}).get(MAX_LEVEL_KEY)
    if override is not None:
        return clamp_level(override) or DEFAULT_MAX_LEVEL
    if max_level is not None:
        return clamp_level(max_level) or DEFAULT_MAX_LEVEL
    return clamp_level(settings.get(MAX_LEVEL_KEY)) or DEFAULT_MAX_LEVEL


def stored_max_level(conn: sqlite3.Connection) -> str:
    """The ceiling stored in `settings`, clamped to the three tiers.

    Read straight from the row: `db.get_settings` coerces every non-list setting
    to an int, so a text setting cannot travel through it. A missing, empty or
    unknown stored value is the default ceiling, never trusted.
    """
    row = conn.execute(
        "SELECT value FROM settings WHERE key = ?", (MAX_LEVEL_KEY,)
    ).fetchone()
    if row is None:
        return DEFAULT_MAX_LEVEL
    return clamp_level(str(row["value"]).strip()) or DEFAULT_MAX_LEVEL


def passes_level_ceiling(row: dict, max_level: str) -> bool:
    """True when the exercise's tier rank is at or below the ceiling's rank.

    A row with no stored level passes: the tier is unknown, not hard, and hiding
    it would drop a row nobody classified out of every plan.
    """
    rank = LEVEL_RANK.get(row["level"]) if isinstance(row["level"], str) else None
    if rank is None:
        return True
    return rank <= LEVEL_RANK[max_level]


def admitted_levels(max_level: str) -> list[str]:
    """The tier slugs a ceiling admits, easiest first (the SQL `IN` list)."""
    ceiling = LEVEL_RANK[max_level]
    return [level for level, rank in LEVEL_RANK.items() if rank <= ceiling]


def candidate_exercises(
    conn: sqlite3.Connection, group_id: str, restrictions, max_level: str
) -> list[dict]:
    """Active exercises of a group that pass the restrictions and the ceiling."""
    sql = (
        "SELECT e.*, (SELECT MAX(p.updated_at) FROM exercise_photos p"
        " WHERE p.exercise_id = e.id) AS photo_updated_at"
        " FROM exercises e WHERE e.muscle_group_id = ? AND e.active = 1"
    )
    params: list = [group_id]
    for column in _safe_columns(restrictions):
        sql += f" AND {column} = 1"
    admitted = admitted_levels(max_level)
    placeholders = ",".join("?" for _ in admitted)
    # A NULL level passes the ceiling (see `passes_level_ceiling`).
    sql += f" AND (level IS NULL OR level IN ({placeholders}))"
    params.extend(admitted)
    sql += " ORDER BY id"
    rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def history_usage(conn: sqlite3.Connection, group_ids: list[str], window: int) -> dict:
    """Per-group usage derived from the sessions that actually trained each group.

    For every group, the last ``max(window, AGE_LOOKBACK)`` sessions holding at
    least one ``session_exercises`` row of that group are scanned, newest first.
    Returns ``{"window": {group: set(ids)}, "previous": {group: set(ids)},
    "age": {exercise_id: rank}, "previous_session": {group: {"id", "date"}}}``.
    ``age`` is 0 for never-used exercises and grows with recency distance within
    the exercise's own group. A day-scoped query over a classic alternating
    Day 1 / Day 2 history yields the same window, previous and age per group.
    """
    lookback = max(window, AGE_LOOKBACK)
    usage: dict = {"window": {}, "previous": {}, "age": {}, "previous_session": {}}
    seen_groups: set[str] = set()
    for group_id in group_ids:
        if group_id in seen_groups:
            continue
        seen_groups.add(group_id)
        sessions = conn.execute(
            "SELECT s.id, s.date FROM sessions s"
            " WHERE EXISTS (SELECT 1 FROM session_exercises e"
            "   WHERE e.session_id = s.id AND e.muscle_group_id = ?)"
            " ORDER BY s.date DESC, s.id DESC LIMIT ?",
            (group_id, lookback),
        ).fetchall()
        if not sessions:
            continue
        session_ids = [session["id"] for session in sessions]
        index = {session_id: pos for pos, session_id in enumerate(session_ids)}
        placeholders = ",".join("?" for _ in session_ids)
        rows = conn.execute(
            "SELECT session_id, exercise_id FROM session_exercises"
            f" WHERE session_id IN ({placeholders}) AND muscle_group_id = ?",
            [*session_ids, group_id],
        ).fetchall()

        window_ids: set[int] = set()
        age: dict[int, int] = {}
        for row in rows:
            rank = index[row["session_id"]] + 1
            age[row["exercise_id"]] = min(age.get(row["exercise_id"], rank), rank)
            if index[row["session_id"]] < window:
                window_ids.add(row["exercise_id"])

        latest_id = session_ids[0]
        usage["window"][group_id] = window_ids
        usage["previous"][group_id] = {
            row["exercise_id"] for row in rows if row["session_id"] == latest_id
        }
        usage["previous_session"][group_id] = dict(sessions[0])
        usage["age"].update(age)
    return usage


def _order_key(
    ex: dict,
    window_ids: set,
    previous_ids: set,
    age: dict,
    rng: random.Random,
    *,
    prefer_compound: bool = True,
):
    rotation = (
        1 if ex["id"] in window_ids else 0,      # fresh before recently-used
        1 if ex["id"] in previous_ids else 0,    # avoid repeating last session
    )
    tail = (
        age.get(ex["id"], 0),                    # least recently used first
        rng.random(),                            # variety between runs
    )
    if not prefer_compound:
        # Swap path: the whole group pool competes on rotation alone, so
        # isolation rows are reachable (the compound minimum is generation-only).
        return rotation + tail
    return (
        rotation + (0 if ex["type"] == "compound" else 1,) + tail
    )


def _exercises_plural(count: int, lang: str = DEFAULT_LANGUAGE) -> str:
    """Localized plural form of «active exercise» for a count."""
    return i18n.exercises_plural(lang, count)


def _zone_labels(restriction_zones, lang: str = DEFAULT_LANGUAGE) -> str:
    """The localized zone names of an active set, in canonical order."""
    names = i18n.RESTRICTION_ZONE_NAMES_BY_LANG[lang]
    return ", ".join(names[zone] for zone in restriction_zones)


def _ceiling_note(max_level: str, lang: str = DEFAULT_LANGUAGE) -> str:
    """The localized «level ≤ …» clause of a shallow-pool warning.

    Empty for the default ceiling, so an untouched installation's warning text
    stays exactly what `v0.1.39` produced.
    """
    if max_level == DEFAULT_MAX_LEVEL:
        return ""
    level = i18n.LEVEL_NAMES_BY_LANG[lang][max_level]
    return i18n.t(lang, "ceiling_note", level=level)


def select_for_group(
    candidates: list[dict],
    group_id: str,
    group_name: str,
    count: int,
    compound_min: int,
    window_ids: set,
    previous_ids: set,
    age: dict,
    repeats_used: int,
    allowed_repeats: int,
    rng: random.Random,
    restriction_zones=(),
    max_level: str = DEFAULT_MAX_LEVEL,
    lang: str = DEFAULT_LANGUAGE,
) -> tuple[list[dict], int, list[str]]:
    """Pick one group's exercises. Returns (selected, repeats_used, warnings)."""
    lang = i18n.resolve_language(lang)
    ordered = sorted(
        candidates, key=lambda ex: _order_key(ex, window_ids, previous_ids, age, rng)
    )
    picked: list[dict] = []
    warnings: list[str] = []
    picked_ids: set[int] = set()

    def compound_count() -> int:
        return sum(1 for ex in picked if ex["type"] == "compound")

    def take(ex: dict, enforce_repeat_cap: bool) -> bool:
        nonlocal repeats_used
        if ex["id"] in picked_ids or len(picked) >= count:
            return False
        if enforce_repeat_cap and ex["id"] in previous_ids and repeats_used >= allowed_repeats:
            return False
        picked.append(ex)
        picked_ids.add(ex["id"])
        if ex["id"] in previous_ids:
            repeats_used += 1
        return True

    # Phase 1 — reserve compound slots.
    for ex in ordered:
        if compound_count() >= compound_min or len(picked) >= count:
            break
        if ex["type"] == "compound":
            take(ex, enforce_repeat_cap=True)

    # Phase 2 — fill remaining slots in priority order.
    for ex in ordered:
        if len(picked) >= count:
            break
        take(ex, enforce_repeat_cap=True)

    # Phase 3 — only if the pool is too shallow: relax the repeat cap.
    for ex in ordered:
        if len(picked) >= count:
            break
        take(ex, enforce_repeat_cap=False)

    if compound_count() < compound_min:
        warnings.append(
            i18n.t(
                lang,
                "compound_shortfall",
                group=group_name,
                available=compound_count(),
                requested=compound_min,
            )
        )
    if len(picked) < count:
        # The one relaxation this change allows: name the group, what is left
        # after the active zones and the ceiling, and what was asked for. Never
        # fill the slot with an exercise the user restricted or is above the
        # ceiling.
        zone_note = (
            i18n.t(
                lang,
                "zone_note",
                zones=_zone_labels(restriction_zones, lang),
            )
            if restriction_zones
            else ""
        )
        warnings.append(
            i18n.t(
                lang,
                "shallow_pool",
                group=group_name,
                available=len(picked),
                exercises=_exercises_plural(len(picked), lang),
                zone_note=zone_note,
                ceiling_note=_ceiling_note(max_level, lang),
                requested=count,
            )
        )
    return picked, repeats_used, warnings


def _core_group_dropped_warning(
    group_name: str,
    restriction_zones,
    max_level: str = DEFAULT_MAX_LEVEL,
    lang: str = DEFAULT_LANGUAGE,
) -> str:
    lang = i18n.resolve_language(lang)
    return i18n.t(
        lang,
        "core_group_dropped",
        group=group_name,
        zones=_zone_labels(restriction_zones, lang),
        ceiling_note=_ceiling_note(max_level, lang),
    )


def _select_core_group(
    conn: sqlite3.Connection,
    group_name: str,
    count: int,
    window_ids: set,
    previous_ids: set,
    age: dict,
    repeats_used: int,
    allowed_repeats: int,
    exclude_equipment: set[str],
    rng: random.Random,
    restriction_zones=(),
    max_level: str = DEFAULT_MAX_LEVEL,
    lang: str = DEFAULT_LANGUAGE,
) -> tuple[list[dict], int, list[str]]:
    """Select an `abs` group, honouring the active restrictions and the ceiling.

    «Скручування» is pinned whenever it passes every active zone; it is not part
    of any repeat budget, and any further slots rotate. When the default is
    flagged for an active zone the first slot goes to the first safe `abs`
    exercise in the normal rotation order instead, and when no safe `abs`
    exercise exists the group is returned empty with a warning — the default is
    never forced. A missing default raises :class:`CoreExerciseMissing`, because
    that is a broken library rather than a restriction.
    """
    lang = i18n.resolve_language(lang)
    if count <= 0:
        return [], repeats_used, []
    _group, core = core_slot(conn)
    if passes_restrictions(core, restriction_zones):
        selected = [core]
        if count == 1:
            return selected, repeats_used, []
        candidates = [
            ex
            for ex in candidate_exercises(conn, CORE_GROUP_ID, restriction_zones, max_level)
            if ex["id"] != core["id"] and ex["equipment"] not in exclude_equipment
        ]
        extra, repeats_used, warnings = select_for_group(
            candidates,
            group_id=CORE_GROUP_ID,
            group_name=group_name,
            count=count - 1,
            compound_min=0,
            window_ids=window_ids,
            previous_ids=previous_ids,
            age=age,
            repeats_used=repeats_used,
            allowed_repeats=allowed_repeats,
            rng=rng,
            restriction_zones=restriction_zones,
            max_level=max_level,
            lang=lang,
        )
        selected.extend(extra)
        return selected, repeats_used, warnings

    # The fixed default is restricted today: the group keeps its slot through
    # the normal rotation over the safe pool, never through the flagged row.
    candidates = [
        ex
        for ex in candidate_exercises(conn, CORE_GROUP_ID, restriction_zones, max_level)
        if ex["equipment"] not in exclude_equipment
    ]
    selected, repeats_used, warnings = select_for_group(
        candidates,
        group_id=CORE_GROUP_ID,
        group_name=group_name,
        count=count,
        compound_min=0,
        window_ids=window_ids,
        previous_ids=previous_ids,
        age=age,
        repeats_used=repeats_used,
        allowed_repeats=allowed_repeats,
        rng=rng,
        restriction_zones=restriction_zones,
        max_level=max_level,
        lang=lang,
    )
    if not selected:
        return [], repeats_used, [
            _core_group_dropped_warning(group_name, restriction_zones, max_level, lang)
        ]
    return selected, repeats_used, warnings


def _resolve_restrictions(settings: dict, restrictions) -> list[str]:
    """The active set for this run: explicit when given, else the stored one.

    There is no third source of truth and no fallback to "shoulder": the stored
    settings value is validated by `db.get_settings`, and an explicit argument
    is validated by `_safe_columns` on first use.
    """
    if restrictions is not None:
        return list(restrictions)
    stored = settings.get("active_restrictions")
    if stored is None:
        raise ValueError(
            "settings has no 'active_restrictions' key; pass the restriction set"
            " explicitly or load it with db.get_settings"
        )
    return list(stored)


def generate_workout(
    conn: sqlite3.Connection,
    selection: list[dict],
    settings: dict,
    per_group_count: int | None = None,
    seed: int | None = None,
    overrides: dict | None = None,
    restrictions: list[str] | None = None,
    max_level: str | None = None,
    lang: str | None = None,
) -> dict:
    """Build a workout from a resolved selection.

    ``selection`` is the ordered list of ``{muscle_group_id, muscle_group_name,
    optional, exercise_count}`` entries produced by the API from a template or
    an ad-hoc request; the order is the rendered group order. ``overrides`` must
    already have passed :func:`validate_overrides`; the route runs the validator
    even when the caller skipped the steer endpoint.

    ``restrictions`` is the active restriction set; when omitted the stored
    ``settings["active_restrictions"]`` is used. Every active zone is a hard
    filter: a shallow pool returns the safe exercises it has plus a warning, and
    a restriction is never relaxed to fill a slot. An empty set means "no
    restrictions" and changes nothing else.

    ``max_level`` is the difficulty ceiling; when omitted the override's, then
    the stored ``settings["max_level"]``, then the default applies — never
    wider than the ceiling to fill a slot.

    ``lang`` is the warning language; when omitted the stored
    ``settings["language"]`` is used, then ``DEFAULT_LANGUAGE`` — never a silent
    Ukrainian fallback.
    """
    if lang is None:
        lang = settings.get("language")
    lang = i18n.resolve_language(lang)
    overrides = overrides or {}
    if overrides.get("per_group_count") is not None:
        base_count = overrides["per_group_count"]
    else:
        base_count = per_group_count if per_group_count is not None else settings["per_group_count"]
    compound_min = settings["compound_min"]
    window = settings["rotation_window"]
    allowed_repeats = settings["allowed_repeats"]
    restriction_zones = _resolve_restrictions(settings, restrictions)
    ceiling = resolve_max_level(settings, overrides, max_level)

    skip_groups = set(overrides.get("skip_groups") or ())
    focus_groups = set(overrides.get("focus_groups") or ())
    exclude_equipment: set[str] = set(overrides.get("exclude_equipment") or ())

    rng = random.Random(seed)
    usage = history_usage(conn, selection_group_ids(selection), window)
    repeats_used = 0
    warnings: list[str] = []
    groups_out: list[dict] = []
    group_names = i18n.MUSCLE_GROUP_NAMES_BY_LANG[lang]

    for group in selection:
        group_id = group["muscle_group_id"]
        if group_id in skip_groups:
            continue
        group_name = group_names.get(
            group_id, group.get("muscle_group_name") or group_id
        )
        explicit_count = group.get("exercise_count")
        group_count = explicit_count if explicit_count is not None else base_count
        if group_id in focus_groups:
            # Focus means one extra exercise where the bounds allow it.
            group_count = min(group_count + 1, MAX_PER_GROUP_COUNT)
        group_compound_min = 0 if group_id in NO_COMPOUND_GROUPS else compound_min
        candidates = [
            ex
            for ex in candidate_exercises(conn, group_id, restriction_zones, ceiling)
            if ex["equipment"] not in exclude_equipment
        ]
        if group_id == CORE_GROUP_ID:
            selected, repeats_used, group_warnings = _select_core_group(
                conn,
                group_name=group_name,
                count=group_count,
                window_ids=usage["window"].get(group_id, set()),
                previous_ids=usage["previous"].get(group_id, set()),
                age=usage["age"],
                repeats_used=repeats_used,
                allowed_repeats=allowed_repeats,
                exclude_equipment=exclude_equipment,
                rng=rng,
                restriction_zones=restriction_zones,
                max_level=ceiling,
                lang=lang,
            )
            if not selected:
                # No safe core exercise at all: the group is dropped with its
                # warning instead of forcing «Скручування» past a restriction.
                warnings.extend(group_warnings)
                continue
        else:
            selected, repeats_used, group_warnings = select_for_group(
                candidates,
                group_id=group_id,
                group_name=group_name,
                count=group_count,
                compound_min=group_compound_min,
                window_ids=usage["window"].get(group_id, set()),
                previous_ids=usage["previous"].get(group_id, set()),
                age=usage["age"],
                repeats_used=repeats_used,
                allowed_repeats=allowed_repeats,
                rng=rng,
                restriction_zones=restriction_zones,
                max_level=ceiling,
                lang=lang,
            )
        warnings.extend(group_warnings)
        groups_out.append(
            {
                "muscle_group_id": group_id,
                "muscle_group_name": group["muscle_group_name"],
                "optional": bool(group["optional"]),
                "exercise_ids": [ex["id"] for ex in selected],
                "exercises": [serialize_exercise(ex) for ex in selected],
            }
        )

    total = sum(len(g["exercises"]) for g in groups_out)
    if repeats_used > allowed_repeats:
        warnings.append(
            i18n.t(
                lang,
                "repeats_exceeded",
                repeats=repeats_used,
                allowed=allowed_repeats,
            )
        )
    if overrides.get("extra_shoulder_caution"):
        warnings.append(i18n.t(lang, "shoulder_caution_warning"))

    payload = {
        "per_group_count": base_count,
        "settings": {
            "per_group_count": settings["per_group_count"],
            "compound_min": compound_min,
            "rotation_window": window,
            "allowed_repeats": allowed_repeats,
        },
        "total_exercises": total,
        "repeats_vs_previous": repeats_used,
        "warnings": warnings,
        "groups": groups_out,
    }
    return payload


def rotation_context(
    conn: sqlite3.Connection, selection: list[dict], settings: dict
) -> dict:
    """Per-group rotation data the pre-save editor needs to warn about picks.

    The picker lets the user override the generator's rotation window and repeat
    budget. The editor must be able to *name* the conflict per muscle group, so
    this exposes the same history the generator used: which exercises each group
    used inside its window, and which were used in its previous session. The
    ``groups`` map is keyed by group id, in selection order; the two top-level
    maps repeat the same values for the draft's convenience. Read-only; no draft
    is stored server-side.
    """
    group_ids = selection_group_ids(selection)
    usage = history_usage(conn, group_ids, settings["rotation_window"])
    groups: dict[str, dict] = {}
    for group in selection:
        group_id = group["muscle_group_id"]
        groups[group_id] = {
            "muscle_group_id": group_id,
            "muscle_group_name": group.get("muscle_group_name")
            or _group_name_map().get(group_id, group_id),
            "exercise_count": group.get("exercise_count"),
            "window_exercise_ids": sorted(usage["window"].get(group_id, set())),
            "previous_exercise_ids": sorted(usage["previous"].get(group_id, set())),
            "previous_session": usage["previous_session"].get(group_id),
        }
    return {
        "rotation_window": settings["rotation_window"],
        "allowed_repeats": settings["allowed_repeats"],
        "groups": groups,
        "window_exercise_ids": {
            group_id: sorted(ids) for group_id, ids in usage["window"].items()
        },
        "previous_exercise_ids": {
            group_id: sorted(ids) for group_id, ids in usage["previous"].items()
        },
    }


def swap_exercise(
    conn: sqlite3.Connection,
    group_id: str,
    replace_id: int,
    keep_ids: list[int],
    settings: dict,
    seed: int | None = None,
    restrictions: list[str] | None = None,
    max_level: str | None = None,
) -> dict | None:
    """Return a valid replacement for one selected exercise, or None.

    Rotation is read for the exercise's own muscle group, so a swap respects the
    history of ad-hoc and mixed-template sessions exactly like generation. The
    replacement passes the same active restriction filter and the same
    difficulty ceiling as generation — a swap never offers an exercise the user
    restricted today or one above the stored level.
    """
    restriction_zones = _resolve_restrictions(settings, restrictions)
    ceiling = resolve_max_level(settings, None, max_level)
    rng = random.Random(seed)
    usage = history_usage(conn, [group_id], settings["rotation_window"])
    excluded = set(keep_ids) | {replace_id}
    pool = [
        ex
        for ex in candidate_exercises(conn, group_id, restriction_zones, ceiling)
        if ex["id"] not in excluded
    ]
    if not pool:
        return None

    ordered = sorted(
        pool,
        key=lambda ex: _order_key(
            ex,
            usage["window"].get(group_id, set()),
            usage["previous"].get(group_id, set()),
            usage["age"],
            rng,
            prefer_compound=False,
        ),
    )
    return serialize_exercise(ordered[0])


def serialize_exercise(row: dict) -> dict:
    """Convert a DB row into the API representation.

    `level` and `secondary_muscles` are the browsing metadata the catalog needs;
    both are NULL for hand-seeded rows that never came from the snapshot, and the
    detail screen then omits those lines instead of inventing values.
    """
    return {
        "id": row["id"],
        "name": row["name"],
        "name_en": row["name_en"],
        "source_id": row["source_id"],
        # Custom photo metadata only — the BLOB never leaves `exercise_photos`
        # except through the frame endpoint. `photo_updated_at` is the
        # `MAX(updated_at)` of the pair's rows (NULL when there is no pair).
        "has_custom_photos": row.get("photo_updated_at") is not None,
        "photo_updated_at": row.get("photo_updated_at"),
        "muscle_group_id": row["muscle_group_id"],
        "type": row["type"],
        "equipment": row["equipment"],
        "rep_range": row["rep_range"],
        "measure": row["measure"],
        "rest_seconds": row["rest_seconds"],
        "shoulder_safe": bool(row["shoulder_safe"]),
        "risk_zones": risk_zones(row),
        "active": bool(row["active"]),
        "notes": row["notes"],
        "notes_en": row.get("notes_en"),
        "level": row["level"],
        "secondary_muscles": _secondary_muscles(row["secondary_muscles"]),
        "has_steps": _has_steps(row["instructions"]),
    }


def _has_steps(value: str | None) -> bool:
    """True only when the stored `instructions` column holds a non-empty JSON array.

    The column is TEXT, so `'[]'` is truthy as a raw string; parse it first or
    the draft row would offer a control that loads nothing.
    """
    if value is None:
        return False
    return bool(json.loads(value))


def _secondary_muscles(value: str | None) -> list[str] | None:
    """Decode the snapshot's secondary muscle slugs stored as a JSON array."""
    if value is None:
        return None
    return json.loads(value)
