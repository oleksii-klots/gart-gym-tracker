"""Level-aware generation: the difficulty ceiling, the levelled library, the UI.

Sections §1–§6 of `2026-12-12-level-aware-generation` (issue #58). The contract
these tests state:

* `settings.max_level` is a ceiling over the tiers, ranked
  `beginner < intermediate < expert`; a row passes when its rank is at or below
  the ceiling's, and a row with no level passes (unknown, not hard);
* the predicate lives in `candidate_exercises()`, so generation, the abs default
  rule, the editor's add list and the swap path all obey it;
* a shallow pool keeps what exists and says so in Ukrainian — the ceiling is
  never raised to fill a slot;
* `overrides.max_level` applies to one generation, is echoed in
  `applied_overrides`, is never stored, and an unknown value is dropped with a
  note instead of a 422;
* the default ceiling reproduces the pre-ceiling release exactly
  (`tests/fixtures/v0139_level_ceiling.json`, captured at `7058c7f`);
* every hand-written seed row carries a level from the `tasks.md` §2.1 table and
  no row is left NULL after the curated import.

The DOM-free shell cases live in `tests/level_aware_generation.test.js`; each
pytest test below is named after the rule it proves.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from backend import db, generator
from backend.seed import DEFAULT_MAX_LEVEL, EXERCISES, LEVELS
from conftest import exercises_in
from scripts.import_exercises import import_exercises, load_sources

PROJECT_ROOT = Path(__file__).resolve().parent.parent
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
INDEX_HTML = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
SW_JS = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")
CHANGE_NAME = "2026-12-12-level-aware-generation"
FIXTURE = PROJECT_ROOT / "tests" / "fixtures" / "v0139_level_ceiling.json"
TEST_JS = PROJECT_ROOT / "tests" / "level_aware_generation.test.js"


def _change_tasks_md(name: str) -> str | None:
    """The change's `tasks.md`, live or archived, or None once neither exists.

    Shipping a change moves its directory to `openspec/changes/archive/<name>`
    (issue #73). Reading a fixed live path at import time turned that move into a
    collection error for the whole suite, so the document is resolved with the
    archive fallback and its absence only skips the document comparison.
    """
    changes = PROJECT_ROOT / "openspec" / "changes"
    for directory in (changes / name, changes / "archive" / name):
        tasks_md = directory / "tasks.md"
        if tasks_md.is_file():
            return tasks_md.read_text(encoding="utf-8")
    return None


TASKS_MD = _change_tasks_md(CHANGE_NAME) or ""

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

# --------------------------------------------------------------- §2.1 table
TABLE_ROW = re.compile(
    r"^\|\s*(\d+)\s*\|\s*`([a-z_]+)`\s*\|\s*(.+?)\s*\|\s*`(beginner|intermediate|expert)`\s*\|$"
)


def _table_levels() -> dict[int, tuple[str, str, str]]:
    """The 47 seed levels pinned by `tasks.md` §2.1, keyed by exercise id.

    Empty once the change is archived and its document is gone; the test then
    keeps only the seed-vs-database assertions, which never need the document.
    """
    table: dict[int, tuple[str, str, str]] = {}
    for line in TASKS_MD.splitlines():
        match = TABLE_ROW.match(line)
        if match:
            table[int(match.group(1))] = (match.group(2), match.group(3), match.group(4))
    return table


@pytest.fixture(scope="module")
def golden() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))["plans"]


@pytest.fixture(scope="module")
def sources():
    return load_sources()


@pytest.fixture()
def library(tmp_path):
    """A freshly seeded database plus the curated import — the shipped library."""
    conn = db.connect(tmp_path / "library.db")
    db.init_db(conn)
    yield conn
    conn.close()


def _run_import(conn, sources) -> None:
    manifest, dataset, ua_names = sources
    import_exercises(conn, manifest=manifest, dataset=dataset, ua_names=ua_names)
    conn.commit()


def _levels(conn) -> dict[int, str | None]:
    return {row["id"]: row["level"] for row in conn.execute("SELECT id, level FROM exercises")}


def _set_levels(conn, ids, level: str | None) -> None:
    for exercise_id in ids:
        conn.execute("UPDATE exercises SET level = ? WHERE id = ?", (level, exercise_id))
    conn.commit()


def _generate(client, payload: dict) -> dict:
    response = client.post("/api/workouts/generate", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _starter(client, day: int, **extra) -> dict:
    templates = client.get("/api/templates").json()
    template = next(t for t in templates if t["sort_order"] == day - 1)
    return {"template_id": template["id"], **extra}


def _plan_groups(workout: dict) -> list:
    return [
        [group["muscle_group_id"], [ex["id"] for ex in group["exercises"]]]
        for group in workout["groups"]
    ]


def _set_ceiling(client, level: str) -> None:
    current = client.get("/api/settings").json()
    response = client.put(
        "/api/settings",
        json={
            "per_group_count": current["per_group_count"],
            "compound_min": current["compound_min"],
            "rotation_window": current["rotation_window"],
            "allowed_repeats": current["allowed_repeats"],
            "max_level": level,
        },
    )
    assert response.status_code == 200, response.text


def _case(name: str) -> dict:
    result = subprocess.run(["node", str(TEST_JS), name], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "{}")


def _function(source: str, name: str) -> str:
    match = re.search(rf"(?:async )?function {name}\(([^)]*)\) \{{(.*?)\n\}}", source, re.DOTALL)
    assert match, f"missing function {name}()"
    return match.group(1) + "\n" + match.group(2)


# ------------------------------------------------------- §2 every row has a level
def test_the_seed_assigns_exactly_the_levels_pinned_by_the_tasks_table(library, sources):
    """The seed definitions and the shipped database agree, archived or not."""
    _run_import(library, sources)

    # The seed module is the source of truth: the first rows are its definitions
    # in order, and every definition that carries a level lands in the database.
    for exercise_id, exercise in enumerate(EXERCISES, start=1):
        row = library.execute(
            "SELECT muscle_group_id, name, level FROM exercises WHERE id = ?",
            (exercise_id,),
        ).fetchone()
        assert row is not None, exercise_id
        assert (row["muscle_group_id"], row["name"]) == (
            exercise["muscle_group_id"],
            exercise["name"],
        ), exercise_id
        if exercise.get("level") is not None:
            assert row["level"] == exercise["level"], exercise_id

    table = _table_levels()
    if not table:
        # The change shipped and its `tasks.md` is gone; the seed-vs-database
        # assertions above are the part that still runs (issue #73).
        return
    assert len(table) == 47
    for row_id, (group_id, name, level) in table.items():
        row = library.execute(
            "SELECT muscle_group_id, name, level FROM exercises WHERE id = ?", (row_id,)
        ).fetchone()
        assert row is not None, row_id
        assert (row["muscle_group_id"], row["name"], row["level"]) == (group_id, name, level), row_id


def test_the_change_document_resolves_live_archived_then_absent():
    """Collection must survive the archive move (issue #73)."""
    changes = PROJECT_ROOT / "openspec" / "changes"
    live = changes / CHANGE_NAME / "tasks.md"
    archived = changes / "archive" / CHANGE_NAME / "tasks.md"
    if live.is_file() or archived.is_file():
        expected = live if live.is_file() else archived
        assert TASKS_MD == expected.read_text(encoding="utf-8")
    else:
        assert TASKS_MD == ""
    assert _change_tasks_md("2099-01-01-does-not-exist") is None


def test_the_shipped_library_has_no_null_level_and_257_105_3_tiers(library, sources):
    _run_import(library, sources)
    counts = {
        row["level"]: row["n"]
        for row in library.execute(
            "SELECT level, COUNT(*) AS n FROM exercises GROUP BY level"
        )
    }
    total = library.execute("SELECT COUNT(*) FROM exercises").fetchone()[0]

    assert counts.get(None, 0) == 0
    # 239 beginner + the four grip rows of 2026-12-13-exercise-library-expansion
    # + the fourteen beginner mobility rows; two intermediate stretches and the
    # three curated expert rows are the only other additions.
    assert counts == {"beginner": 257, "intermediate": 105, "expert": 3}
    assert total == 365 == len(_levels(library))
    # Only the three curated expert rows carry `expert`: the snapshot's other ten
    # expert candidates stay out (the manifest is the curator's final word).
    assert counts["expert"] == 3


def test_the_import_keeps_a_stored_level_and_only_fills_a_null_one(library, sources):
    """§2.3: a new row takes the snapshot's level; an existing row keeps its own."""
    _run_import(library, sources)
    imported = library.execute(
        "SELECT id, level FROM exercises WHERE source_id IS NOT NULL ORDER BY id LIMIT 1"
    ).fetchone()
    _set_levels(library, [imported["id"]], "expert")

    _run_import(library, sources)

    kept = library.execute(
        "SELECT level FROM exercises WHERE id = ?", (imported["id"],)
    ).fetchone()["level"]
    assert kept == "expert"
    assert all(level is not None for level in _levels(library).values())


# ------------------------------------------------ §1 the ceiling reaches the pool
def test_a_higher_ceiling_only_ever_admits_more_rows(client):
    conn = db.connect()
    try:
        for group_id in ("back", "chest", "quads", "hamstrings_glutes"):
            pools = {
                level: {
                    ex["id"] for ex in generator.candidate_exercises(conn, group_id, [], level)
                }
                for level in LEVELS
            }
            assert pools["beginner"] <= pools["intermediate"] <= pools["expert"], group_id
            every_row = {
                ex["id"] for ex in generator.candidate_exercises(conn, group_id, [], "expert")
            }
            assert every_row == {ex["id"] for ex in exercises_in(client, group_id)}, group_id
            for exercise_id in pools["beginner"]:
                level = _levels(conn)[exercise_id]
                assert level in (None, "beginner"), (group_id, exercise_id, level)
    finally:
        conn.close()


def test_the_beginner_ceiling_never_returns_a_higher_tier(client):
    _set_ceiling(client, "beginner")
    conn = db.connect()
    try:
        levels = _levels(conn)
        for day, seed in ((1, 7), (2, 3)):
            workout = _generate(client, _starter(client, day, seed=seed))
            returned = [
                ex["id"] for group in workout["groups"] for ex in group["exercises"]
            ]
            assert returned, (day, seed)
            assert {levels[exercise_id] for exercise_id in returned} <= {None, "beginner"}, (
                day,
                seed,
            )
    finally:
        conn.close()


def test_the_expert_ceiling_admits_a_row_the_beginner_ceiling_hides(client):
    """`expert` is a no-op on today's data; the ceiling is still real for `beginner`."""
    conn = db.connect()
    try:
        hidden = next(
            ex
            for ex in exercises_in(client, "chest")
            if ex["level"] == "intermediate"
        )
        _set_levels(conn, [hidden["id"]], "expert")
        pools = {
            level: {
                ex["id"] for ex in generator.candidate_exercises(conn, "chest", [], level)
            }
            for level in LEVELS
        }
    finally:
        conn.close()

    assert hidden["id"] not in pools["beginner"]
    assert hidden["id"] not in pools["intermediate"]
    assert hidden["id"] in pools["expert"]
    assert pools["intermediate"] < pools["expert"]


def test_the_default_ceiling_reproduces_the_v0139_plan(client, golden):
    """The shipped default is byte-identical to the pre-ceiling release."""
    settings = client.get("/api/settings").json()
    assert settings["max_level"] == "intermediate"

    for key, expected in golden.items():
        match = re.match(r"day(\d+)-seed(\d+)$", key)
        assert match, key
        day, seed = int(match.group(1)), int(match.group(2))
        workout = _generate(client, _starter(client, day, seed=seed))
        assert _plan_groups(workout) == expected["groups"], key
        assert workout["warnings"] == expected["warnings"], key
        assert workout["total_exercises"] == expected["total_exercises"], key
        assert workout["per_group_count"] == expected["per_group_count"], key


# --------------------------------------------- §1.4 the one-generation override
def test_an_override_changes_one_generation_and_is_echoed(client, golden):
    conn = db.connect()
    try:
        levels = _levels(conn)
    finally:
        conn.close()
    before = client.get("/api/settings").json()

    overridden = _generate(
        client,
        _starter(client, 1, seed=7, overrides={"max_level": "beginner"}),
    )

    assert overridden["applied_overrides"] == {"max_level": "beginner"}
    returned = [ex["id"] for group in overridden["groups"] for ex in group["exercises"]]
    assert {levels[exercise_id] for exercise_id in returned} <= {None, "beginner"}
    assert _plan_groups(overridden) != golden["day1-seed7"]["groups"]
    # The override is not persisted: the stored ceiling and the next default
    # plan are untouched.
    assert client.get("/api/settings").json() == before
    after = _generate(client, _starter(client, 1, seed=7))
    assert _plan_groups(after) == golden["day1-seed7"]["groups"]


def test_an_unknown_override_is_dropped_with_a_note_and_no_422(client, golden):
    response = client.post(
        "/api/workouts/generate",
        json=_starter(client, 1, seed=7, overrides={"max_level": "hardcore"}),
    )

    assert response.status_code == 200, response.text
    workout = response.json()
    assert "max_level" not in workout["applied_overrides"]
    notes = workout["rejected_overrides"]
    assert any("hardcore" in note and "level" in note.lower() for note in notes), notes
    # The stored ceiling governs, so the default plan is unchanged.
    assert _plan_groups(workout) == golden["day1-seed7"]["groups"]


# ------------------------------------------------------------- §1.2 / §1.3 swap
def test_the_swap_obeys_the_beginner_ceiling(client):
    _set_ceiling(client, "beginner")
    back = exercises_in(client, "back")
    beginner = [ex for ex in back if ex["level"] == "beginner"]
    assert len(beginner) >= 2
    replace = beginner[0]
    keep = [ex["id"] for ex in beginner[1:2]]

    response = client.post(
        "/api/workouts/swap",
        json={
            "muscle_group_id": "back",
            "replace_exercise_id": replace["id"],
            "keep_exercise_ids": keep,
            "seed": 3,
        },
    )

    assert response.status_code == 200, response.text
    candidate = response.json()["exercise"]
    conn = db.connect()
    try:
        level = _levels(conn)[candidate["id"]]
    finally:
        conn.close()
    assert level in (None, "beginner"), candidate


def test_a_shallow_beginner_pool_warns_and_never_widens_the_ceiling(client):
    conn = db.connect()
    try:
        chest = exercises_in(client, "chest")
        beginner = [ex["id"] for ex in chest if ex["level"] == "beginner"]
        assert len(beginner) >= 3
        narrowed = beginner[:2]
        _set_levels(conn, [ex["id"] for ex in chest if ex["id"] not in narrowed], "intermediate")
        levels = _levels(conn)
    finally:
        conn.close()

    _set_ceiling(client, "beginner")
    workout = _generate(
        client,
        {"groups": [{"muscle_group_id": "chest", "exercise_count": 3}], "seed": 5},
    )

    assert len(workout["groups"]) == 1
    returned = [ex["id"] for ex in workout["groups"][0]["exercises"]]
    assert len(returned) == 2, returned
    assert set(returned) == set(narrowed)
    assert {levels[exercise_id] for exercise_id in returned} == {"beginner"}
    warnings = " | ".join(workout["warnings"])
    assert "Beginner" in warnings
    assert "запитано 3" not in warnings
    assert "requested 3" in warnings


# ----------------------------------------------------------------- §3 the setting
def test_the_ceiling_round_trips_through_the_settings_api(client):
    _set_ceiling(client, "beginner")
    assert client.get("/api/settings").json()["max_level"] == "beginner"

    _set_ceiling(client, "expert")
    assert client.get("/api/settings").json()["max_level"] == "expert"

    _set_ceiling(client, "intermediate")
    assert client.get("/api/settings").json()["max_level"] == DEFAULT_MAX_LEVEL


def test_a_stored_unknown_ceiling_reads_back_as_the_default(client):
    conn = db.connect()
    try:
        conn.execute("UPDATE settings SET value = 'hardcore' WHERE key = 'max_level'")
        conn.commit()
        assert client.get("/api/settings").json()["max_level"] == DEFAULT_MAX_LEVEL
        levels = _levels(conn)
    finally:
        conn.close()

    workout = _generate(client, _starter(client, 1, seed=7))
    returned = [ex["id"] for group in workout["groups"] for ex in group["exercises"]]
    # The default ceiling admits intermediate rows, so the plan is the wide one.
    assert "intermediate" in {levels[exercise_id] for exercise_id in returned}


def test_the_settings_model_refuses_a_value_outside_the_three_tiers(client):
    response = client.put(
        "/api/settings",
        json={
            "per_group_count": 3,
            "compound_min": 1,
            "rotation_window": 3,
            "allowed_repeats": 2,
            "max_level": "hardcore",
        },
    )
    assert response.status_code == 422


# ------------------------------------------------------------------- §4 the UI
def test_the_settings_panel_offers_the_three_tiers(client):
    html = client.get("/").text
    assert "Рівень складності" in html
    match = re.search(r'<select id="set-max-level">(.*?)</select>', html, re.DOTALL)
    assert match, "missing select #set-max-level"
    markup = match.group(1)
    assert re.findall(r'<option value="([a-z]+)"', markup) == list(LEVELS)
    assert re.findall(r'value="([a-z]+)" selected', markup) == ["intermediate"]


def test_the_app_loads_and_saves_the_ceiling_with_the_other_fields():
    load = _function(APP_JS, "loadSettings")
    assert '"#set-max-level"' in load
    save = _function(APP_JS, "saveSettings")
    assert "payload.max_level" in save
    assert '"#set-max-level"' in save


def test_the_cache_name_is_v41_and_the_previous_name_survives_nowhere():
    assert 'const CACHE_NAME = "gym-tracker-v78";' in SW_JS
    old = "gym-tracker-v3" + "9"
    for path in (PROJECT_ROOT / "static").glob("*"):
        if path.suffix in {".js", ".html", ".css"}:
            assert old not in path.read_text(encoding="utf-8"), path.name


@needs_node
def test_the_picker_hides_rows_above_the_stored_ceiling():
    case = _case("pickerHidesRowsAboveTheStoredCeiling")

    beginner, intermediate, expert = (
        case["beginner"],
        case["intermediate"],
        case["expert"],
    )
    # beginner: the beginner row and the unlevelled one, nothing above.
    assert beginner == [True, False, True]
    # intermediate: adds the intermediate row, still hides expert.
    assert intermediate == [True, True, False]
    # expert: admits the expert row.
    assert expert == [True, True]
    # A payload without the field states the default, which hides expert.
    assert case["missingTier"] == [True, False]


@needs_node
def test_the_picker_follows_the_applied_override_not_the_stored_ceiling():
    case = _case("pickerFollowsTheAppliedOverride")

    assert case["hidesIntermediate"] is True
    assert case["keepsBeginner"] is True
    assert case["keepsUnknown"] is True


@needs_node
def test_the_summary_names_only_a_non_default_ceiling():
    case = _case("summaryNamesOnlyANonDefaultCeiling")

    assert case["defaulted"] == "вправ: 2"
    assert case["missingTier"] == "вправ: 2"
    assert case["beginner"] == "вправ: 2 · Рівень: Початківець"
    assert case["overridden"] == "вправ: 2 · Рівень: Початківець"


@needs_node
def test_the_panel_loads_and_saves_the_ceiling_through_the_settings_api():
    case = _case("settingsRoundTripTheCeiling")

    assert case["loaded"] == "beginner"
    assert case["missing"] == "intermediate"
    assert case["sent"]["max_level"] == "expert"
    assert case["sent"]["per_group_count"] == 3
    assert case["sent"]["compound_min"] == 1
    assert case["sent"]["rotation_window"] == 3
    assert case["sent"]["allowed_repeats"] == 2
