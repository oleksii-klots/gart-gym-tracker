"""Level visibility where training happens (§1–§5 of `2026-12-12-level-visibility`).

Two layers, one contract each:

* the session payload carries the stored `exercises.level` on every row,
  `null` included, and gains **only** that key;
* `draftRowMeta()` and `sessionRowMeta()` close their meta line with the level's
  Ukrainian label from the catalogue's own `LEVEL_LABELS` map, and render no tag
  at all when the level is missing (no empty pill, no «undefined»).

The JS contracts are asserted on the source (the app is not a module), the same
way the rest of the row-shape suite does.
"""

from __future__ import annotations

import re
from pathlib import Path

from backend import db
from backend.main import _stored_steps
from backend.zones import risk_zones

PROJECT_ROOT = Path(__file__).resolve().parent.parent
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
I18N_JS = (PROJECT_ROOT / "static" / "i18n.js").read_text(encoding="utf-8")
SW_JS = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")

# The pre-change payload shape, pinned: the new key is additive, so every other
# top-level key keeps its name and order.
PRE_CHANGE_SESSION_KEYS = [
    "id",
    "day",
    "day_name",
    "template_id",
    "template_name",
    "restrictions",
    "date",
    "duration_minutes",
    "calories",
    "body_weight",
    "feel_rating",
    "discomfort",
    "user_notes",
    "created_at",
    "exercise_count",
    "completed_count",
    "complete",
    "exercises",
]


def _function(source: str, name: str) -> str:
    match = re.search(rf"(?:async )?function {name}\(([^)]*)\) \{{(.*?)\n\}}", source, re.DOTALL)
    assert match, f"missing function {name}()"
    return match.group(1) + "\n" + match.group(2)


def _exercise_with_level(client, level: str) -> dict:
    library = client.get("/api/exercises").json()
    match = next((ex for ex in library if ex["level"] == level), None)
    assert match is not None, f"the library has no {level} exercise"
    return match


def _unlevelled_exercise(client) -> dict:
    """A hand-made exercise: it never came from the snapshot, so `level` is NULL."""
    created = client.post(
        "/api/exercises",
        json={
            "name": "Ручна вправа без рівня",
            "muscle_group_id": "back",
            "type": "isolation",
            "equipment": "dumbbell",
            "rep_range": "10-12",
            "rest_seconds": 60,
        },
    )
    assert created.status_code == 201, created.text
    exercise = created.json()
    assert exercise["level"] is None
    return exercise


def _log_session(client, exercise_ids: list[int]) -> dict:
    created = client.post(
        "/api/sessions",
        json={
            "date": "2026-12-13",
            "exercises": [{"exercise_id": exercise_id} for exercise_id in exercise_ids],
        },
    )
    assert created.status_code == 201, created.text
    return created.json()


# ------------------------------------------------------- §1 session payload
def test_a_levelled_session_exercise_reports_its_level(client):
    intermediate = _exercise_with_level(client, "intermediate")
    session = _log_session(client, [intermediate["id"]])

    reloaded = client.get(f"/api/sessions/{session['id']}")
    assert reloaded.status_code == 200, reloaded.text
    row = reloaded.json()["exercises"][0]
    assert row["exercise_id"] == intermediate["id"]
    assert row["level"] == "intermediate"


def test_an_unlevelled_session_exercise_reports_null_and_still_answers_200(client):
    bare = _unlevelled_exercise(client)
    session = _log_session(client, [bare["id"]])

    reloaded = client.get(f"/api/sessions/{session['id']}")
    assert reloaded.status_code == 200, reloaded.text
    row = reloaded.json()["exercises"][0]
    assert "level" in row
    assert row["level"] is None


def test_the_session_payload_gains_only_the_level_and_measure_keys(client):
    """Re-run the pre-change SELECT and dict build: every other field is identical.

    `measure` arrived with `2026-12-13-exercise-library-expansion`, the second
    additive key on the same row; it is stripped here too and named in the extras.
    `instructions_en` arrived later with `2026-12-16-session-instructions-en`; it
    is also stripped here and pinned immediately after `instructions`, so this
    test keeps proving that the additions renamed, reordered or dropped no
    pre-existing field.
    """
    levelled = _exercise_with_level(client, "intermediate")
    bare = _unlevelled_exercise(client)
    session = _log_session(client, [levelled["id"], bare["id"]])

    payload = client.get(f"/api/sessions/{session['id']}").json()
    assert list(payload) == PRE_CHANGE_SESSION_KEYS

    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT se.id, se.exercise_id, se.muscle_group_id, se.position, se.completed,"
            " se.completed_at, e.name, e.name_en, e.source_id, e.type, e.equipment, e.rep_range,"
            " e.rest_seconds,"
            " e.shoulder_safe, e.knee_safe, e.lower_back_safe, e.elbow_wrist_safe,"
            " e.notes, e.notes_en, g.name AS muscle_group_name, e.instructions"
            " FROM session_exercises se"
            " JOIN exercises e ON e.id = se.exercise_id"
            " JOIN muscle_groups g ON g.id = se.muscle_group_id"
            " WHERE se.session_id = ? ORDER BY se.position, se.id",
            (session["id"],),
        ).fetchall()
    finally:
        conn.close()

    before = [
        {
            "id": row["id"],
            "exercise_id": row["exercise_id"],
            "name": row["name"],
            "name_en": row["name_en"],
            "source_id": row["source_id"],
            "muscle_group_id": row["muscle_group_id"],
            "muscle_group_name": row["muscle_group_name"],
            "type": row["type"],
            "equipment": row["equipment"],
            "rep_range": row["rep_range"],
            "rest_seconds": row["rest_seconds"],
            "shoulder_safe": bool(row["shoulder_safe"]),
            "risk_zones": risk_zones(row),
            "notes": row["notes"],
            "notes_en": row["notes_en"],
            "instructions": _stored_steps(row["instructions"]),
            "position": row["position"],
            "completed": bool(row["completed"]),
            "completed_at": row["completed_at"],
        }
        for row in rows
    ]

    after = [
        {
            key: value
            for key, value in row.items()
            if key
            not in {
                "level",
                "measure",
                "instructions_en",
                "has_custom_photos",
                "photo_updated_at",
                "sets",
                "last_sets",
            }
        }
        for row in payload["exercises"]
    ]
    assert after == before
    # Not merely equal — the same keys in the same order, with `level`, `measure`,
    # `instructions_en` and the later additive `sets` / `last_sets` the only
    # additions (so no field was renamed, reordered or dropped on the way).
    assert [list(row) for row in after] == [list(row) for row in before]
    for row in payload["exercises"]:
        assert list(row).index("instructions_en") == list(row).index("instructions") + 1
        assert list(row)[-2:] == ["sets", "last_sets"]
    assert [set(row) - set(expected) for row, expected in zip(payload["exercises"], before)] == [
        {
            "level",
            "measure",
            "instructions_en",
            "has_custom_photos",
            "photo_updated_at",
            "sets",
            "last_sets",
        }
    ] * len(before)
    # The order of the rows themselves is the stored position, untouched.
    assert [row["position"] for row in payload["exercises"]] == [row["position"] for row in before]


# -------------------------------------------------------------- §2 draft row
def test_the_draft_row_meta_orders_type_equipment_range_level_and_rest():
    body = _function(APP_JS, "draftRowMeta")
    assert body.index("typeLabel") < body.index("equipmentLabel")
    assert body.index("equipmentLabel") < body.index("rangeBadgeLabel(exercise)")
    assert body.index("rangeBadgeLabel(exercise)") < body.index("levelTag")
    assert body.index("levelTag") < body.index('T("label.meta.rest"')
    # The rest badge is last, after the level.
    tail = body.split('T("label.meta.rest"', 1)[1]
    assert "].filter(Boolean).join(\"\");" in tail
    assert "levelTag" not in tail


def test_the_draft_level_badge_uses_the_catalogue_vocabulary():
    body = _function(APP_JS, "levelTag")
    assert 'metaBadge("level"' in body
    assert "levelLabel(level)" in body
    assert "const levelLabel = (value) => I18n.levelLabel(LANG, value);" in APP_JS
    for word in ("Початківець", "Середній", "Досвідчений"):
        assert f'"{word}"' in I18N_JS, word


# ------------------------------------------------------------ §3 session row
def test_the_session_row_meta_orders_type_equipment_range_and_level():
    body = _function(APP_JS, "sessionRowMeta")
    assert body.index("typeLabel") < body.index("equipmentLabel")
    assert body.index("equipmentLabel") < body.index("rangeBadgeLabel(item)")
    assert body.index("rangeBadgeLabel(item)") < body.index("levelTag")
    assert 'metaBadge("range", rangeBadgeLabel(item))' in body
    assert 'metaBadge("group"' not in body
    tail = body.split("levelTag(item.level)", 1)[1].strip(",\n ")
    assert tail == '].filter(Boolean).join("");'


def test_a_missing_level_renders_no_tag():
    """`levelTag` is the only gate: no empty pill, no «undefined», no fallback word."""
    body = _function(APP_JS, "levelTag")
    assert 'return level ?' in body
    assert ': "";' in body
    for builder, argument in (
        ("draftRowMeta", "exercise.level"),
        ("sessionRowMeta", "item.level"),
    ):
        source = _function(APP_JS, builder)
        assert f"levelTag({argument})" in source
        # No unguarded label render sneaks in alongside the tag.
        assert "levelLabel(" not in source


# ------------------------------------------------------------------- §4 cache
def test_the_shell_cache_is_v41_and_no_test_still_pins_v40():
    assert 'const CACHE_NAME = "gym-tracker-v78";' in SW_JS
    # Assembled so this guard cannot match its own source line.
    stale = ("gym-tracker-v4" + "0")
    hits = [
        path.name
        for path in (PROJECT_ROOT / "tests").glob("*.py")
        if path.resolve() != Path(__file__).resolve()
        and stale in path.read_text(encoding="utf-8")
    ]
    assert hits == []
