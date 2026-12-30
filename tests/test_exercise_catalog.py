"""exercise-catalog: browsing metadata, combined filters, detail screen, add-to-workout.

Every rule that can be stated without a browser is pinned here (database, API,
served markup); the pure draft helpers behind the catalog are exercised under
node, so a failure names the broken rule rather than "some JS".
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from backend import db
from backend.seed import EXERCISES
from scripts.import_exercises import (
    ImportAborted,
    import_exercises,
    load_sources,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
I18N_JS = (PROJECT_ROOT / "static" / "i18n.js").read_text(encoding="utf-8")
DRAFT_JS = (PROJECT_ROOT / "static" / "draft.js").read_text(encoding="utf-8")
INDEX_HTML = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
STYLES_CSS = (PROJECT_ROOT / "static" / "styles.css").read_text(encoding="utf-8")
SW_JS = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")
DRAFT_CASE_SCRIPT = PROJECT_ROOT / "tests" / "draft_logic.test.js"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

# Catalog code lives in one labelled block: nothing in it may reach the generator.
CATALOG_BLOCK_START = "/* ---------------------------------------------------------------- catalog */"

# The schema as shipped before this change: `exercises` has neither `level` nor
# `secondary_muscles`.
LEGACY_SCHEMA = """
CREATE TABLE muscle_groups (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    day         INTEGER NOT NULL CHECK (day IN (0, 1, 2)),
    optional    INTEGER NOT NULL DEFAULT 0 CHECK (optional IN (0, 1)),
    sort_order  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE exercises (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL UNIQUE,
    name_en         TEXT,
    muscle_group_id TEXT NOT NULL REFERENCES muscle_groups(id),
    type            TEXT NOT NULL CHECK (type IN ('compound', 'isolation')),
    equipment       TEXT NOT NULL CHECK (equipment IN ('barbell', 'dumbbell', 'machine', 'cable', 'bodyweight')),
    rep_range       TEXT NOT NULL,
    rest_seconds    INTEGER NOT NULL CHECK (rest_seconds > 0),
    shoulder_safe   INTEGER NOT NULL DEFAULT 1 CHECK (shoulder_safe IN (0, 1)),
    active          INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    notes           TEXT,
    source_id       TEXT UNIQUE,
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
"""


def _run_draft_case(case: str) -> dict:
    result = subprocess.run(
        ["node", str(DRAFT_CASE_SCRIPT), case], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "{}")


@pytest.fixture(scope="module")
def sources():
    """The checked-in manifest, snapshot and Ukrainian names."""
    return load_sources()


@pytest.fixture()
def library(tmp_path):
    """A freshly seeded database, independent of the API test client."""
    conn = db.connect(tmp_path / "catalog.db")
    db.init_db(conn)
    yield conn
    conn.close()


def _import(conn, sources, **overrides):
    manifest, dataset, ua_names = sources
    return import_exercises(
        conn,
        manifest=overrides.get("manifest", manifest),
        dataset=overrides.get("dataset", dataset),
        ua_names=overrides.get("ua_names", ua_names),
    )


def _import_into_client_db(sources):
    """Fill the API fixture's database with the curated library."""
    conn = db.connect()
    try:
        _import(conn, sources)
        conn.commit()
    finally:
        conn.close()


def _expected_names(sources, **filters) -> set[str]:
    """Independent oracle: the manifest rows a combined filter may return.

    Rows without snapshot provenance carry no `level`, so a level filter makes
    the expectation exact — the seeded library cannot slip into the result.
    """
    manifest, _, ua_names = sources
    needle = (filters.get("q") or "").casefold()
    names = set()
    for item in manifest:
        if filters.get("group") and item["muscle_group_id"] != filters["group"]:
            continue
        if filters.get("equipment") and item["equipment"] != filters["equipment"]:
            continue
        if filters.get("level") and item["level"] != filters["level"]:
            continue
        if needle:
            haystack = f"{ua_names[item['source_id']]} {item['name_en']}".casefold()
            if needle not in haystack:
                continue
        names.add(ua_names[item["source_id"]])
    return names


# ----------------------------------------------------------------------- data
def test_migration_adds_level_and_secondary_muscles_columns(tmp_path):
    conn = db.connect(tmp_path / "legacy.db")
    conn.executescript(LEGACY_SCHEMA)
    conn.execute(
        "INSERT INTO muscle_groups (id, name, day, optional, sort_order)"
        " VALUES ('back', 'Спина', 1, 0, 1)"
    )
    conn.execute(
        "INSERT INTO exercises (name, muscle_group_id, type, equipment, rep_range, rest_seconds)"
        " VALUES ('Тяга верхнього блока', 'back', 'compound', 'cable', '8-12', 90)"
    )
    conn.commit()

    db.init_db(conn)

    columns = {row["name"]: row for row in conn.execute("PRAGMA table_info(exercises)")}
    assert columns["level"]["type"] == "TEXT"
    assert columns["secondary_muscles"]["type"] == "TEXT"
    assert columns["level"]["notnull"] == 0  # nullable: a non-seed row may stay unlevelled

    preserved = conn.execute(
        "SELECT name, level, secondary_muscles FROM exercises WHERE name = 'Тяга верхнього блока'"
    ).fetchone()
    assert preserved["name"] == "Тяга верхнього блока"
    # `level` is not invented from the legacy rows: the seed definition supplies
    # it (level-backfill), while the absent browsing metadata stays NULL.
    assert preserved["level"] == "beginner"
    assert preserved["secondary_muscles"] is None
    assert db.migrate_schema(conn) == (False, False)
    conn.close()


def test_import_stores_level_and_secondary_muscles_for_every_curated_row(library, sources):
    manifest, dataset, _ = sources
    dataset_by_id = {row["id"]: row for row in dataset}

    _import(library, sources)
    library.commit()

    rows = library.execute(
        "SELECT source_id, level, secondary_muscles FROM exercises WHERE source_id IS NOT NULL"
    ).fetchall()
    assert len(rows) == len(manifest) == 296
    for row in rows:
        source = dataset_by_id[row["source_id"]]
        assert row["level"] == source["level"], row["source_id"]
        assert json.loads(row["secondary_muscles"]) == source["secondaryMuscles"], row["source_id"]


def test_seed_rows_without_snapshot_provenance_keep_no_browsing_metadata(library, sources):
    _import(library, sources)
    library.commit()

    # Seed rows now carry a difficulty level (§2.1), so the browsing metadata
    # they never had is `secondary_muscles`, not the level.
    bare = library.execute(
        "SELECT COUNT(*) FROM exercises WHERE source_id IS NULL AND secondary_muscles IS NULL"
    ).fetchone()[0]
    assert bare == len(EXERCISES) - 18  # the 18 curated seed rows are enriched instead
    assert bare > 0


def test_second_import_run_leaves_the_stored_browsing_metadata_untouched(library, sources):
    _import(library, sources)
    library.commit()
    before = [
        dict(row)
        for row in library.execute("SELECT id, level, secondary_muscles FROM exercises ORDER BY id")
    ]

    report = _import(library, sources)
    library.commit()
    after = [
        dict(row)
        for row in library.execute("SELECT id, level, secondary_muscles FROM exercises ORDER BY id")
    ]

    assert report.added == 0
    assert report.seed_rows_enriched == 0
    assert after == before


def _production_shaped_library(library, sources):
    """A database in production's state: 296 curated rows, browsing metadata NULL.

    Production imported the curated library before `level` / `secondary_muscles`
    existed; the migration added both columns as NULL. Re-running the documented
    release backfill is what has to fill them.
    """
    _import(library, sources)
    library.commit()
    assert library.execute(
        "SELECT COUNT(*) FROM exercises WHERE source_id IS NOT NULL"
    ).fetchone()[0] == 296
    library.execute("UPDATE exercises SET level = NULL, secondary_muscles = NULL")
    library.commit()
    assert library.execute(
        "SELECT COUNT(*) FROM exercises WHERE level IS NOT NULL OR secondary_muscles IS NOT NULL"
    ).fetchone()[0] == 0


def test_reimport_enriches_all_277_curated_rows_on_a_production_shaped_database(library, sources):
    manifest, dataset, _ = sources
    dataset_by_id = {row["id"]: row for row in dataset}
    _production_shaped_library(library, sources)

    report = _import(library, sources)
    library.commit()

    assert report.added == 0
    assert report.skipped_existing == 296
    assert report.existing_rows_enriched == 296
    assert report.seed_rows_enriched == 18

    rows = library.execute(
        "SELECT source_id, level, secondary_muscles FROM exercises WHERE source_id IS NOT NULL"
    ).fetchall()
    assert len(rows) == 296
    for row in rows:
        source = dataset_by_id[row["source_id"]]
        assert row["level"] == source["level"], row["source_id"]
        assert json.loads(row["secondary_muscles"]) == source["secondaryMuscles"], row["source_id"]

    # The 18 curated seed rows (source_id NULL) are backfilled the same way.
    assert library.execute(
        "SELECT COUNT(*) FROM exercises WHERE source_id IS NULL AND level IS NOT NULL"
    ).fetchone()[0] == 18


def test_reimport_fills_null_metadata_without_overwriting_stored_values(library, sources):
    manifest, dataset, _ = sources
    dataset_by_id = {row["id"]: row for row in dataset}
    _production_shaped_library(library, sources)

    # One fully populated row must keep its stored values; one half-populated row
    # must keep the stored half and gain the missing one.
    untouched_id = manifest[0]["source_id"]
    partial_id = manifest[1]["source_id"]
    library.execute(
        "UPDATE exercises SET level = 'expert', secondary_muscles = ? WHERE source_id = ?",
        (json.dumps(["stored"]), untouched_id),
    )
    library.execute(
        "UPDATE exercises SET level = 'beginner', secondary_muscles = NULL WHERE source_id = ?",
        (partial_id,),
    )
    library.commit()

    report = _import(library, sources)
    library.commit()
    assert report.existing_rows_enriched == 295  # every curated row but the stored one

    stored = library.execute(
        "SELECT level, secondary_muscles FROM exercises WHERE source_id = ?", (untouched_id,)
    ).fetchone()
    assert stored["level"] == "expert"
    assert json.loads(stored["secondary_muscles"]) == ["stored"]

    partial = library.execute(
        "SELECT level, secondary_muscles FROM exercises WHERE source_id = ?", (partial_id,)
    ).fetchone()
    assert partial["level"] == "beginner"  # stored half kept
    assert json.loads(partial["secondary_muscles"]) == dataset_by_id[partial_id]["secondaryMuscles"]


def test_second_reimport_on_a_production_shaped_database_changes_no_rows(library, sources):
    _production_shaped_library(library, sources)
    _import(library, sources)
    library.commit()
    before = [dict(row) for row in library.execute("SELECT * FROM exercises ORDER BY id")]

    report = _import(library, sources)
    library.commit()
    after = [dict(row) for row in library.execute("SELECT * FROM exercises ORDER BY id")]

    assert report.added == 0
    assert report.existing_rows_enriched == 0
    assert report.seed_rows_enriched == 0
    assert after == before


def test_import_aborts_when_the_manifest_level_drifts_from_the_snapshot(library, sources):
    manifest, _, _ = sources
    drifted = [dict(item) for item in manifest]
    drifted[0]["level"] = "intermediate" if drifted[0]["level"] != "intermediate" else "beginner"

    with pytest.raises(ImportAborted) as error:
        _import(library, sources, manifest=drifted)

    assert drifted[0]["name_en"] in str(error.value)
    assert library.execute("SELECT COUNT(*) FROM exercises").fetchone()[0] == len(EXERCISES)


def test_import_aborts_when_the_snapshot_secondary_muscles_are_not_a_slug_list(library, sources):
    manifest, dataset, _ = sources
    drifted = [dict(row) for row in dataset]
    target = next(row for row in drifted if row["id"] == manifest[0]["source_id"])
    target["secondaryMuscles"] = "glutes"

    with pytest.raises(ImportAborted) as error:
        _import(library, sources, dataset=drifted)

    assert manifest[0]["name_en"] in str(error.value)
    assert library.execute("SELECT COUNT(*) FROM exercises").fetchone()[0] == len(EXERCISES)


# ------------------------------------------------------------------------ API
def test_catalog_filters_combine_group_search_equipment_and_level(client, sources):
    _import_into_client_db(sources)
    params = {
        "group": "back",
        "q": "row",
        "equipment": "cable",
        "level": "intermediate",
    }

    response = client.get("/api/exercises", params=params)

    assert response.status_code == 200
    rows = response.json()
    assert rows, "the combined filters must still match imported back exercises"
    assert {row["name"] for row in rows} == _expected_names(sources, **params)
    for row in rows:
        assert row["muscle_group_id"] == "back"
        assert row["equipment"] == "cable"
        assert row["level"] == "intermediate"
        assert "row" in row["name"].casefold() or "row" in (row["name_en"] or "").casefold()


def test_catalog_search_matches_ukrainian_and_english_names_case_insensitively(client, sources):
    _import_into_client_db(sources)

    upper = client.get("/api/exercises", params={"q": "ТЯГА"}).json()
    lower = client.get("/api/exercises", params={"q": "тяга"}).json()
    english = client.get("/api/exercises", params={"q": "DEADLIFT"}).json()

    assert {row["id"] for row in upper} == {row["id"] for row in lower}
    assert any("Тяга" in row["name"] for row in upper)  # uppercase input found a capitalised name
    assert any(row["name_en"] == "Barbell Deadlift" for row in english)


def test_clearing_the_muscle_filter_keeps_the_other_filters_applied(client):
    response = client.get(
        "/api/exercises", params={"group": "", "q": "", "equipment": "barbell"}
    )

    assert response.status_code == 200
    rows = response.json()
    assert rows
    assert {row["equipment"] for row in rows} == {"barbell"}
    # «Усі» only drops the group: the pool spans several muscle groups again.
    assert len({row["muscle_group_id"] for row in rows}) > 1


def test_level_filter_never_invents_a_level_for_an_unlevelled_row(client, sources):
    """The exact-match filter returns stored levels only; a NULL row never matches."""
    _import_into_client_db(sources)
    library = client.get("/api/exercises").json()
    target = next(row for row in library if row["level"] == "beginner")
    conn = db.connect()
    try:
        conn.execute("UPDATE exercises SET level = NULL WHERE id = ?", (target["id"],))
        conn.commit()
    finally:
        conn.close()

    rows = client.get("/api/exercises", params={"level": "beginner"}).json()

    assert rows
    assert {row["level"] for row in rows} == {"beginner"}
    assert target["id"] not in {row["id"] for row in rows}


def test_catalog_payload_carries_the_detail_fields_and_the_photo_pair_source(client, sources):
    _import_into_client_db(sources)
    library = client.get("/api/exercises").json()

    curated = next(row for row in library if row["source_id"] == "Barbell_Deadlift")
    assert curated["level"] == "intermediate"
    assert curated["secondary_muscles"] == [
        "calves", "forearms", "glutes", "hamstrings",
        "lats", "middle back", "quadriceps", "traps",
    ]
    assert curated["muscle_group_name"] == "Спина"  # the group the add flow pre-selects

    # A hand-written seed row now carries a level but still has no snapshot
    # browsing metadata (no secondary muscles).
    seeded = next(row for row in library if row["source_id"] is None and row["level"] is not None)
    assert seeded["level"] in {"beginner", "intermediate", "expert"}
    assert seeded["secondary_muscles"] is None


# ------------------------------------------------------------------------- UI
def test_bottom_navigation_keeps_its_four_tabs_and_adds_templates(client):
    html = client.get("/").text
    assert re.findall(r'data-view="([a-z]+)"', html) == [
        "workout", "session", "history", "catalog", "templates",
    ]
    for label in ("Тренування", "Заняття", "Історія", "Каталог", "Шаблони"):
        assert re.search(rf'<span(?: data-i18n="[^"]+")?>{re.escape(label)}</span>', html), label
    assert re.search(
        r"\.tabbar\s*\{[^}]*grid-template-columns:\s*repeat\(5, 1fr\);", STYLES_CSS, re.DOTALL
    )


def test_catalog_cards_reuse_the_name_caption_risk_and_photo_conventions():
    assert "function catalogCard(exercise)" in APP_JS
    assert "const title = displayName(exercise);" in APP_JS
    assert '<span class="exercise__name">${catalogRiskMarker(exercise)}${esc(title)}</span>' in APP_JS
    assert "${nameEnLine(exercise)}" in APP_JS
    assert 'T("catalog.openAria", { name: title })' in APP_JS
    assert '"catalog.openAria": "Open exercise: {name}"' in I18N_JS
    assert '"catalog.openAria": "Відкрити вправу: {name}"' in I18N_JS
    # The photo control is the shared one: no photos means no controls row at all.
    assert "function photoControls(exercise, panelId)" in APP_JS
    assert "photoControls(exercise, `photos-catalog-${exercise.id}`)" in APP_JS
    assert 'if (!frames) return "";' in APP_JS
    # A card opens the detail screen instead of expanding in place.
    assert 'data-open-exercise="${exercise.id}"' in APP_JS
    assert "function openCatalogDetail(exerciseId)" in APP_JS


def test_catalog_filters_are_chips_a_search_box_and_two_labelled_selects(client):
    html = client.get("/").text
    assert 'id="catalog-groups" class="chips"' in html
    assert 'id="catalog-search"' in html
    assert '<select id="catalog-equipment">' in html
    assert '<select id="catalog-level">' in html
    for level, label in (
        ("beginner", "Початківець"),
        ("intermediate", "Середній"),
        ("expert", "Досвідчений"),
    ):
        assert re.search(rf'<option value="{level}"[^>]*>{label}</option>', html), level
    assert len(re.findall(r'<option value=""[^>]*>Усі</option>', html)) == 2  # equipment + level
    # «Усі» is the first chip and only clears the muscle filter.
    assert 'const chips = [{ id: "", name: T("catalog.all") }].concat(state.catalog.groups);' in APP_JS
    assert '"catalog.all": "All"' in I18N_JS
    assert '"catalog.all": "Усі"' in I18N_JS
    assert "function applyCatalogFilters(patch)" in APP_JS


def test_catalog_detail_is_a_separate_view_with_a_back_control(client):
    html = client.get("/").text
    assert '<section id="view-catalog-detail" class="view" hidden' in html
    assert '<button id="btn-catalog-back"' in html
    assert 'data-view="catalog-detail"' not in html  # a screen, not a fifth tab
    assert "function closeCatalogDetail()" in APP_JS
    assert "function renderCatalogDetail()" in APP_JS
    for key in ("catalog.meta.group", "catalog.form.type", "catalog.form.equipment", "catalog.meta.level"):
        assert f'T("{key}")' in APP_JS, key
        assert I18N_JS.count(f'"{key}":') == 2, key


def test_detail_omits_missing_metadata_and_renders_no_instructions_without_steps():
    # A missing level or secondary-muscle list produces no line at all.
    assert ".filter((row) => row[1])" in APP_JS
    assert (
        "const slugs = Array.isArray(exercise.secondary_muscles) ? exercise.secondary_muscles : [];"
        in APP_JS
    )
    assert 'if (!slugs.length) return "";' in APP_JS
    # The «Як виконувати» section itself is owned by the exercise-instructions
    # change and pinned there; here only the no-steps path matters.
    assert "function instructionsSection(exercise)" in APP_JS
    section = re.search(r"function instructionsSection\(exercise\)\s*\{(.*?)\n\}", APP_JS, re.DOTALL)
    assert section, "the instructions section is missing"
    assert "const lists = instructionStepLists(exercise);" in section.group(1)
    assert "if (!lists.uk.length && !lists.en.length)" in section.group(1)


def test_add_to_workout_offers_one_explicit_commit_and_never_generates():
    # One unambiguous commit control replaces the old day chips (issue #24).
    assert "data-add-to-workout" in APP_JS
    assert "function commitCatalogAdd()" in APP_JS
    assert 'data-catalog-add="draft"' in APP_JS
    assert 'data-catalog-add="session"' in APP_JS
    # The day chips are read-only hints now: no chip is a commit action.
    assert "data-catalog-day" not in APP_JS
    # The draft case reuses the editor's any-group append path, no cap.
    assert "Draft.addToDraft(state.workout, exercise);" in APP_JS
    assert "state.manualIds.add(exercise.id);" in APP_JS
    # No draft and no session: guidance to the Тренування screen, never a workout.
    assert "data-goto-workout" in APP_JS
    assert 'if (event.target.closest("[data-goto-workout]")) deferAfterTap(() => showView("workout"));' in APP_JS
    catalog_block = APP_JS[APP_JS.index(CATALOG_BLOCK_START):]
    assert "/api/workouts/generate" not in catalog_block


@needs_node
def test_catalog_query_sends_only_the_filters_the_user_set():
    case = _run_draft_case("catalogQueryCombinesFilters")
    assert case["query"] == "?group=chest&q=%D0%B6%D0%B8%D0%BC"


@needs_node
def test_add_to_workout_accepts_any_group_and_appends_a_missing_block():
    case = _run_draft_case("catalogAppendsAForeignGroupAsATrailingBlock")
    assert case["order"] == ["back", "chest", "calves"]
    assert case["ids"] == [1, 2, 3, 10, 30]
    assert "function addToDraft(workout, exercise)" in DRAFT_JS
    assert "addToDraft," in DRAFT_JS
    # No training-day containment survives anywhere in the draft helpers.
    assert "function targetDays(groupDay)" not in DRAFT_JS
    assert "targetDays(" not in APP_JS


@needs_node
def test_add_to_workout_appends_into_the_drafts_own_group_or_reports_it_missing():
    case = _run_draft_case("catalogAppendToDraft")
    assert case["ids"] == [1, 2, 3, 30, 10]
    assert case["missing"] is None
    assert "findGroup," in DRAFT_JS


# ------------------------------------------------------------------------ PWA
def test_catalog_bumps_the_shell_cache_and_never_precaches_photos():
    assert 'const CACHE_NAME = "gym-tracker-v78";' in SW_JS
    shell = re.search(r"const SHELL = \[(.*?)\];", SW_JS, re.DOTALL).group(1)
    assert "/static/exercises" not in shell
    assert 'url.pathname.startsWith("/static/exercises/")' in SW_JS
