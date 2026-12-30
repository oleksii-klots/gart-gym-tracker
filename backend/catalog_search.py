"""Deterministic execution of an AI catalog-intent search (issue #35).

The model never picks exercises. It only translates a plain Ukrainian sentence
into a criteria object, and this module owns everything that follows: every
value is clamped against the real vocabularies, and one parameterised SQLite
query runs over active rows only.

The split mirrors `generator.validate_overrides`: `validate_criteria` is a pure
validator that owns the bounds, `query_exercises` turns the clamped object into
SQL. Nothing from the model reaches SQL as an identifier — only as a bind
parameter, and only after it matched a known enum value.
"""

from __future__ import annotations

import json
import sqlite3

from .generator import EQUIPMENT_VALUES, serialize_exercise
from .seed import RESTRICTION_ZONE_SAFE_COLUMNS, RESTRICTION_ZONES

# The snapshot vocabulary already stored in `exercises.secondary_muscles`.
SECONDARY_MUSCLE_SLUGS = (
    "abdominals",
    "abductors",
    "adductors",
    "biceps",
    "calves",
    "chest",
    "forearms",
    "glutes",
    "hamstrings",
    "lats",
    "lower back",
    "middle back",
    "neck",
    "quadriceps",
    "shoulders",
    "traps",
    "triceps",
)

LEVEL_VALUES = ("beginner", "intermediate", "expert")
TYPE_VALUES = ("compound", "isolation")

# Every returned criteria object carries exactly these keys, always.
CRITERIA_KEYS = (
    "muscle_group_ids",
    "include_equipment",
    "exclude_equipment",
    "levels",
    "exercise_type",
    "safe_zones",
    "secondary_muscles",
    "keywords",
)

MAX_KEYWORDS = 8
MAX_KEYWORD_LENGTH = 60


def _slug_list(values: object, allowed: tuple[str, ...] | None = None) -> list[str]:
    """Keep the string entries that are in `allowed`, deduplicated, in order.

    A non-list, a non-string entry or an unknown value is dropped — never
    coerced into a different type and never guessed into the nearest match.
    """
    if not isinstance(values, list):
        return []
    kept: list[str] = []
    for value in values:
        if not isinstance(value, str):
            continue
        slug = value.strip()
        if not slug or (allowed is not None and slug not in allowed):
            continue
        if slug not in kept:
            kept.append(slug)
    return kept


def _keyword_list(values: object) -> list[str]:
    """Trimmed, non-empty keywords: at most eight, each at most 60 characters.

    Deduplication is case-insensitive so «Задн» and «задн» cannot both survive
    and double the weight of one idea.
    """
    if not isinstance(values, list):
        return []
    kept: list[str] = []
    seen: set[str] = set()
    for value in values:
        if not isinstance(value, str):
            continue
        text = value.strip()[:MAX_KEYWORD_LENGTH]
        if not text:
            continue
        folded = text.casefold()
        if folded in seen:
            continue
        seen.add(folded)
        kept.append(text)
        if len(kept) == MAX_KEYWORDS:
            break
    return kept


def safe_zone_list(values: object) -> list[str]:
    """Clamp a zone list to the four real ids, deduplicated, in canonical order.

    An unknown slug, a non-string entry or a non-list is dropped — never guessed
    into the nearest zone. Order is the fixed `shoulder, knee, lower_back,
    elbow_wrist`, whatever order the model named them in.
    """
    chosen = set(_slug_list(values, RESTRICTION_ZONES))
    return [zone for zone in RESTRICTION_ZONES if zone in chosen]


def validate_criteria(raw: object, groups: list[dict]) -> dict:
    """Clamp model output into the complete criteria object.

    `groups` are the rows of the `muscle_groups` table: an id that is not in
    that table is a model invention and is dropped. An include/exclude conflict
    resolves in favour of exclusion, and `safe_zones` carries only real zone
    ids — the safe default is an empty list, so risky rows stay visible.
    """
    valid_groups = tuple(
        row["id"] for row in groups if isinstance(row, dict) and isinstance(row.get("id"), str)
    )
    if not isinstance(raw, dict):
        return {
            "muscle_group_ids": [],
            "include_equipment": [],
            "exclude_equipment": [],
            "levels": [],
            "exercise_type": None,
            "safe_zones": [],
            "secondary_muscles": [],
            "keywords": [],
        }

    include = _slug_list(raw.get("include_equipment"), EQUIPMENT_VALUES)
    exclude = _slug_list(raw.get("exclude_equipment"), EQUIPMENT_VALUES)

    raw_type = raw.get("exercise_type")
    exercise_type: str | None = (
        raw_type if isinstance(raw_type, str) and raw_type in TYPE_VALUES else None
    )
    safe_zones = safe_zone_list(raw.get("safe_zones"))
    # The pre-`ai-active-zones` boolean stays an accepted alias: true means
    # "shoulder-safe only". A non-boolean is ignored, never coerced.
    if raw.get("shoulder_safe_only") is True and "shoulder" not in safe_zones:
        safe_zones = safe_zone_list([*safe_zones, "shoulder"])

    return {
        "muscle_group_ids": _slug_list(raw.get("muscle_group_ids"), valid_groups),
        "include_equipment": [value for value in include if value not in exclude],
        "exclude_equipment": exclude,
        "levels": _slug_list(raw.get("levels"), LEVEL_VALUES),
        "exercise_type": exercise_type,
        "safe_zones": safe_zones,
        "secondary_muscles": _slug_list(
            raw.get("secondary_muscles"), SECONDARY_MUSCLE_SLUGS
        ),
        "keywords": _keyword_list(raw.get("keywords")),
    }


def _text_list(value: object) -> list[str]:
    """Decode a JSON-array TEXT column; a malformed value contributes nothing."""
    if not isinstance(value, str) or not value.strip():
        return []
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return []
    if not isinstance(parsed, list):
        return []
    return [item for item in parsed if isinstance(item, str)]


def _haystack(row: sqlite3.Row) -> str:
    """The five searchable text fields as one casefolded string.

    Instruction columns are JSON arrays and are joined first; a malformed
    column contributes an empty string instead of failing the request.
    """
    parts: list[str] = [row["name"], row["name_en"], row["notes"]]
    parts.extend(_text_list(row["instructions"]))
    parts.extend(_text_list(row["instructions_en"]))
    return " ".join(part for part in parts if isinstance(part, str) and part).casefold()


def query_exercises(conn: sqlite3.Connection, criteria: dict) -> list[dict]:
    """Run one deterministic query over the active catalog.

    Enum criteria become SQL clauses with bound parameters; `active = 1` is
    always applied. `secondary_muscles` and `keywords` are matched in Python
    because the column is JSON and because SQLite's `LIKE`/`lower()` fold ASCII
    only — the same documented reason `GET /api/exercises` searches in Python.

    Rows are serialised exactly like a `GET /api/exercises` item, so the client
    renders them with the existing card pipeline unchanged.
    """
    sql = (
        "SELECT e.*, g.name AS muscle_group_name,"
        " (SELECT MAX(p.updated_at) FROM exercise_photos p"
        "  WHERE p.exercise_id = e.id) AS photo_updated_at"
        " FROM exercises e"
        " JOIN muscle_groups g ON g.id = e.muscle_group_id"
    )
    clauses = ["e.active = 1"]
    params: list[str] = []

    def _in(column: str, values: list[str], negate: bool = False) -> None:
        placeholders = ", ".join("?" for _ in values)
        clauses.append(f"{column} {'NOT IN' if negate else 'IN'} ({placeholders})")
        params.extend(values)

    groups = criteria.get("muscle_group_ids") or []
    if groups:
        _in("e.muscle_group_id", groups)
    include_equipment = criteria.get("include_equipment") or []
    if include_equipment:
        _in("e.equipment", include_equipment)
    exclude_equipment = criteria.get("exclude_equipment") or []
    if exclude_equipment:
        _in("e.equipment", exclude_equipment, negate=True)
    levels = criteria.get("levels") or []
    if levels:
        _in("e.level", levels)
    if criteria.get("exercise_type"):
        clauses.append("e.type = ?")
        params.append(criteria["exercise_type"])
    # One `*_safe = 1` clause per effective zone, no clause when the set is
    # empty: an unfiltered search keeps risky rows visible.
    for zone in criteria.get("safe_zones") or []:
        clauses.append(f"e.{RESTRICTION_ZONE_SAFE_COLUMNS[zone]} = 1")

    sql += " WHERE " + " AND ".join(clauses) + " ORDER BY g.sort_order, e.id"
    rows = conn.execute(sql, params).fetchall()

    secondary = {slug.casefold() for slug in criteria.get("secondary_muscles") or []}
    keywords = [keyword.casefold() for keyword in criteria.get("keywords") or []]

    matched: list[dict] = []
    for row in rows:
        if secondary:
            stored = {slug.casefold() for slug in _text_list(row["secondary_muscles"])}
            if not secondary & stored:
                continue
        if keywords:
            haystack = _haystack(row)
            if not any(keyword in haystack for keyword in keywords):
                continue
        matched.append(
            {
                **serialize_exercise(dict(row)),
                "muscle_group_name": row["muscle_group_name"],
            }
        )
    return matched
