"""Default exercise count for the optional groups (`2026-12-13-exercise-library-expansion`).

The spec scenario «Adding an optional group starts at one» is behavioural here:
``tests/default_count.test.js`` boots ``static/app.js`` in a bare node context
with a registry DOM and a recording ``fetch``, then taps the real add paths —
``toggleAdHocGroup()`` for «Свій день» and ``toggleEditorGroup()`` for the
template editor. The generated-row half replays the request the UI really sent
against the real ``POST /api/workouts/generate``, so the count the user sees and
the rows they get are one chain.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CASE_SCRIPT = PROJECT_ROOT / "tests" / "default_count.test.js"

from backend import db  # noqa: E402

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

# The four groups whose count starts at 1 instead of «Авто».
ONE = ("abs", "calves", "forearms", "warmup")
AUTO = ("chest",)

WARMUP_ROW = {
    "name": "Колові обертання руками",
    "name_en": "Arm circles",
    "muscle_group_id": "warmup",
    "type": "isolation",
    "equipment": "bodyweight",
    "rep_range": "30-45",
    "rest_seconds": 30,
}


def _case(name: str) -> dict:
    result = subprocess.run(["node", str(CASE_SCRIPT), name], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "{}")["value"]


def _counts(rows: list[dict]) -> dict[str, object]:
    return {row["group"]: row["count"] for row in rows}


def _add_warmup_row() -> None:
    """One warmup exercise in the temp library.

    The seed ships the group but no row for it: the curated mobility rows arrive
    from the importer, which an API test does not run. The generator needs a pool
    to draw the requested row from, exactly as production has one.
    """
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO exercises (name, name_en, source_id, muscle_group_id, type,"
            " equipment, rep_range, rest_seconds, measure, shoulder_safe, active)"
            " SELECT ?, ?, NULL, ?, ?, ?, ?, ?, 'seconds', 1, 1"
            " WHERE NOT EXISTS (SELECT 1 FROM exercises WHERE name = ?)",
            (
                WARMUP_ROW["name"],
                WARMUP_ROW["name_en"],
                WARMUP_ROW["muscle_group_id"],
                WARMUP_ROW["type"],
                WARMUP_ROW["equipment"],
                WARMUP_ROW["rep_range"],
                WARMUP_ROW["rest_seconds"],
                WARMUP_ROW["name"],
            ),
        )
        conn.commit()
    finally:
        conn.close()


# ------------------------------------------------------------ «Свій день»
@needs_node
def test_adding_forearms_or_warmup_in_own_day_stores_one_exercise():
    case = _case("ownDayCounts")
    counts = _counts(case["stored"])
    assert counts["warmup"] == 1
    assert counts["forearms"] == 1
    # The control's face follows the stored number: «1», never «Авто».
    assert case["selected"]["warmup"] == "1"
    assert case["selected"]["forearms"] == "1"


@needs_node
def test_the_groups_that_already_started_at_one_keep_it_and_chest_stays_auto():
    case = _case("ownDayCounts")
    counts = _counts(case["stored"])
    assert counts["abs"] == 1
    assert counts["calves"] == 1
    assert counts["chest"] is None
    assert case["selected"]["abs"] == "1"
    assert case["selected"]["calves"] == "1"
    assert case["selected"]["chest"] == ""


# -------------------------------------------------------- template editor
@needs_node
def test_adding_forearms_or_warmup_in_the_template_editor_stores_one_exercise():
    case = _case("editorCounts")
    counts = _counts(case["stored"])
    for group in ONE:
        assert counts[group] == 1, group
    for group in AUTO:
        assert counts[group] is None, group
    for group in ONE:
        assert case["selected"][group] == "1", group
    assert case["selected"]["chest"] == ""


# -------------------------------------------------------- generated rows
@needs_node
def test_a_warmup_selection_at_count_one_asks_for_and_gets_exactly_one_row(client):
    case = _case("wireBodies")
    # The real builder's request carries the stored count.
    assert case["warmup"] == {"groups": [{"muscle_group_id": "warmup", "exercise_count": 1}]}
    _add_warmup_row()
    response = client.post("/api/workouts/generate", json=case["warmup"])
    assert response.status_code == 200, response.text
    groups = response.json()["groups"]
    assert [group["muscle_group_id"] for group in groups] == ["warmup"]
    assert len(groups[0]["exercises"]) == 1
    assert [row["muscle_group_id"] for row in groups[0]["exercises"]] == ["warmup"]


@needs_node
def test_a_chest_selection_still_sends_auto_and_the_generator_chooses_the_pool(client):
    case = _case("wireBodies")
    assert case["chest"] == {"groups": [{"muscle_group_id": "chest", "exercise_count": None}]}
    response = client.post("/api/workouts/generate", json=case["chest"])
    assert response.status_code == 200, response.text
    groups = response.json()["groups"]
    assert [group["muscle_group_id"] for group in groups] == ["chest"]
    # «Авто» is a real pool, not a single row.
    assert len(groups[0]["exercises"]) > 1
    assert {row["muscle_group_id"] for row in groups[0]["exercises"]} == {"chest"}
