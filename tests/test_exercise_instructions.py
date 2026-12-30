"""exercise-instructions: stored steps, validated translation, detail payload, UI.

The contracts named here are the ones the user sees: curated exercises carry the
snapshot's ordered steps and their validated Ukrainian translation, the detail
payload is the only place instruction text travels, and the «Як виконувати»
section with its «Оригінал» toggle swaps languages without a refetch.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from backend import db
from backend.seed import EXERCISES
from conftest import starter_selection
from scripts.import_exercises import (
    ImportAborted,
    import_exercises,
    load_instruction_translations,
    load_sources,
    validate_instruction_steps,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
I18N_JS = (PROJECT_ROOT / "static" / "i18n.js").read_text(encoding="utf-8")
STYLES_CSS = (PROJECT_ROOT / "static" / "styles.css").read_text(encoding="utf-8")

SEED_COUNT = len(EXERCISES)

# The schema as shipped before this change: `exercises` has no
# `instructions` / `instructions_en` (and predates the catalog metadata too).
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


@pytest.fixture(scope="module")
def sources():
    """The checked-in manifest, snapshot and Ukrainian names."""
    return load_sources()


@pytest.fixture(scope="module")
def instructions_uk():
    """The checked-in Ukrainian execution steps (`source_id` -> ordered steps)."""
    return load_instruction_translations()


@pytest.fixture()
def library(tmp_path):
    conn = db.connect(tmp_path / "instructions.db")
    db.init_db(conn)
    yield conn
    conn.close()


def _import(conn, sources, steps=None, **overrides):
    manifest, dataset, ua_names = sources
    return import_exercises(
        conn,
        manifest=overrides.get("manifest", manifest),
        dataset=overrides.get("dataset", dataset),
        ua_names=overrides.get("ua_names", ua_names),
        instructions_uk=steps if steps is not None else load_instruction_translations(),
    )


def _import_into_client_db(sources):
    conn = db.connect()
    try:
        _import(conn, sources)
        conn.commit()
    finally:
        conn.close()


def _expected_english(source: dict) -> list[str]:
    """The snapshot's English steps without the two source-side debris cases.

    `Close-Grip_Front_Lat_Pulldown` step 6 carries its own list number and
    `Barbell_Lunge` step 3 ends with a leaked `li>` fragment; the import strips
    both so the numbered list and the «Оригінал» text read cleanly. Step counts
    are never changed.
    """
    steps = []
    for step in source["instructions"]:
        step = re.sub(r"^\d+[.)]\s+", "", step.strip())
        step = re.sub(r"\s+li>$", "", step)
        steps.append(step.strip())
    return steps


def _rows(conn):
    return conn.execute(
        "SELECT id, name, source_id, level, secondary_muscles, instructions, instructions_en"
        " FROM exercises WHERE source_id IS NOT NULL"
    ).fetchall()


# ----------------------------------------------------------------------- data
def test_migration_adds_instruction_columns_to_exercises(tmp_path):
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
    assert columns["instructions"]["type"] == "TEXT"
    assert columns["instructions_en"]["type"] == "TEXT"
    assert columns["instructions"]["notnull"] == 0  # no snapshot provenance stays NULL
    assert columns["instructions_en"]["notnull"] == 0

    preserved = conn.execute(
        "SELECT instructions, instructions_en FROM exercises WHERE name = 'Тяга верхнього блока'"
    ).fetchone()
    assert preserved["instructions"] is None
    assert preserved["instructions_en"] is None
    assert db.migrate_schema(conn) == (False, False)
    conn.close()


def test_import_stores_english_and_ukrainian_steps_for_every_curated_row(
    library, sources, instructions_uk
):
    manifest, dataset, _ = sources
    dataset_by_id = {row["id"]: row for row in dataset}

    report = _import(library, sources)
    library.commit()

    assert report.added == len(manifest) == 296
    rows = _rows(library)
    assert len(rows) == 296
    for row in rows:
        source = dataset_by_id[row["source_id"]]
        assert json.loads(row["instructions_en"]) == _expected_english(source), row["source_id"]
        assert json.loads(row["instructions"]) == instructions_uk[row["source_id"]], row["source_id"]
        # Every Ukrainian step is really Ukrainian.
        assert all(re.search(r"[А-Яа-яІіЇїЄєҐґ]", step) for step in json.loads(row["instructions"]))


def test_imported_steps_are_free_of_source_numbering_and_html_debris(library, sources):
    _import(library, sources)
    library.commit()

    for row in _rows(library):
        for list_name in ("instructions", "instructions_en"):
            for step in json.loads(row[list_name]):
                assert not re.match(r"^\d+[.)]\s", step), (row["source_id"], list_name, step)
                assert not step.endswith("li>"), (row["source_id"], list_name, step)


def test_seed_rows_without_snapshot_provenance_keep_no_instructions(library, sources):
    _import(library, sources)
    library.commit()

    # Every seed row now carries a level (§2.1); snapshot provenance is still
    # what decides whether the import wrote steps, so key on the browsing
    # metadata the enrichment leaves behind instead.
    seeded = library.execute(
        "SELECT instructions, instructions_en FROM exercises"
        " WHERE source_id IS NULL AND secondary_muscles IS NULL"
    ).fetchall()
    assert len(seeded) == SEED_COUNT - 18  # the 18 curated seed rows are enriched instead
    assert all(row["instructions"] is None for row in seeded)
    assert all(row["instructions_en"] is None for row in seeded)


def _production_shaped_library(library, sources):
    """Production's state: 296 curated rows, browsing metadata and steps NULL.

    Production imported the curated library before these columns existed; the
    migration added them as NULL. Re-running the release backfill is what has to
    fill them.
    """
    _import(library, sources)
    library.commit()
    library.execute(
        "UPDATE exercises SET level = NULL, secondary_muscles = NULL,"
        " instructions = NULL, instructions_en = NULL"
    )
    library.commit()
    assert library.execute(
        "SELECT COUNT(*) FROM exercises WHERE source_id IS NOT NULL"
    ).fetchone()[0] == 296


def test_reimport_enriches_all_296_curated_rows_with_instructions_on_a_production_shaped_database(
    library, sources, instructions_uk
):
    manifest, dataset, _ = sources
    dataset_by_id = {row["id"]: row for row in dataset}
    _production_shaped_library(library, sources)

    report = _import(library, sources)
    library.commit()

    assert report.added == 0
    assert report.skipped_existing == 296
    assert report.existing_rows_enriched == 296

    for row in _rows(library):
        source = dataset_by_id[row["source_id"]]
        assert json.loads(row["instructions_en"]) == _expected_english(source), row["source_id"]
        assert json.loads(row["instructions"]) == instructions_uk[row["source_id"]], row["source_id"]


def test_reimport_fills_null_instructions_without_overwriting_stored_steps(
    library, sources, instructions_uk
):
    manifest, dataset, _ = sources
    dataset_by_id = {row["id"]: row for row in dataset}
    _production_shaped_library(library, sources)

    stored_id = manifest[0]["source_id"]
    partial_id = manifest[1]["source_id"]
    library.execute(
        "UPDATE exercises SET level = 'expert', secondary_muscles = '[\"stored\"]',"
        " instructions = ?, instructions_en = ? WHERE source_id = ?",
        (json.dumps(["Збережений крок"]), json.dumps(["Stored step"]), stored_id),
    )
    library.execute(
        "UPDATE exercises SET instructions = NULL WHERE source_id = ?", (partial_id,)
    )
    library.commit()

    report = _import(library, sources)
    library.commit()

    stored = library.execute(
        "SELECT instructions, instructions_en FROM exercises WHERE source_id = ?", (stored_id,)
    ).fetchone()
    assert json.loads(stored["instructions"]) == ["Збережений крок"]  # never overwritten
    assert json.loads(stored["instructions_en"]) == ["Stored step"]

    partial = library.execute(
        "SELECT instructions, instructions_en FROM exercises WHERE source_id = ?", (partial_id,)
    ).fetchone()
    # Filled from the checked-in translation, not invented.
    assert json.loads(partial["instructions"]) == instructions_uk[partial_id]
    assert json.loads(partial["instructions_en"]) == _expected_english(
        dataset_by_id[partial_id]
    )
    assert report.existing_rows_enriched == 295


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


def test_checked_in_translation_preserves_every_snapshot_step_count(
    sources, instructions_uk
):
    manifest, dataset, _ = sources
    dataset_by_id = {row["id"]: row for row in dataset}

    validate_instruction_steps(manifest, dataset, instructions_uk)  # does not raise

    assert len(instructions_uk) == 348
    assert sum(len(steps) for steps in instructions_uk.values()) == 1725
    for item in manifest:
        assert len(instructions_uk[item["source_id"]]) == len(
            dataset_by_id[item["source_id"]]["instructions"]
        )


# ------------------------------------------------------------- drift aborts
def test_import_aborts_when_a_curated_exercise_has_no_ukrainian_instruction_steps(
    library, sources, instructions_uk
):
    manifest, _, _ = sources
    missing = manifest[0]
    partial = {key: value for key, value in instructions_uk.items() if key != missing["source_id"]}

    with pytest.raises(ImportAborted) as error:
        _import(library, sources, steps=partial)

    assert missing["name_en"] in str(error.value)
    assert library.execute("SELECT COUNT(*) FROM exercises").fetchone()[0] == SEED_COUNT


def test_import_aborts_when_ukrainian_steps_do_not_preserve_the_snapshot_step_count(
    library, sources, instructions_uk
):
    manifest, _, _ = sources
    target = manifest[0]
    broken = dict(instructions_uk)
    broken[target["source_id"]] = broken[target["source_id"]][:-1]  # one step dropped

    with pytest.raises(ImportAborted) as error:
        _import(library, sources, steps=broken)

    assert target["name_en"] in str(error.value)
    assert "do not match" in str(error.value)


def test_import_aborts_when_a_ukrainian_step_is_empty(library, sources, instructions_uk):
    manifest, _, _ = sources
    target = manifest[0]
    broken = {key: list(value) for key, value in instructions_uk.items()}
    broken[target["source_id"]][1] = "   "

    with pytest.raises(ImportAborted) as error:
        _import(library, sources, steps=broken)

    assert target["name_en"] in str(error.value)
    assert "is empty" in str(error.value)


def test_import_aborts_when_a_ukrainian_step_has_no_cyrillic(library, sources, instructions_uk):
    manifest, _, _ = sources
    target = manifest[0]
    broken = {key: list(value) for key, value in instructions_uk.items()}
    broken[target["source_id"]][0] = "Grab the bar and stand up."

    with pytest.raises(ImportAborted) as error:
        _import(library, sources, steps=broken)

    assert target["name_en"] in str(error.value)
    assert "no Cyrillic" in str(error.value)


def test_import_aborts_when_the_snapshot_instructions_are_not_a_step_list(library, sources):
    manifest, dataset, _ = sources
    drifted = [dict(row) for row in dataset]
    target = next(row for row in drifted if row["id"] == manifest[0]["source_id"])
    target["instructions"] = "Just one long paragraph."

    with pytest.raises(ImportAborted) as error:
        _import(library, sources, dataset=drifted)

    assert manifest[0]["name_en"] in str(error.value)
    assert library.execute("SELECT COUNT(*) FROM exercises").fetchone()[0] == SEED_COUNT


def test_checked_in_translation_covers_exactly_the_curated_selection(
    sources, instructions_uk
):
    """The file describes the imported library plus the seed-provenance links (data check)."""
    manifest, _, _ = sources
    provenance = json.loads(
        (PROJECT_ROOT / "scripts" / "fedb" / "seed_provenance.json").read_text(
            encoding="utf-8"
        )
    )
    linked = {entry["source_id"] for entry in provenance["entries"] if entry["source_id"]}
    assert {item["source_id"] for item in manifest} | linked == set(instructions_uk)


# ------------------------------------------------------------------------ API
def test_detail_payload_returns_ukrainian_and_english_instruction_steps(
    client, sources, instructions_uk
):
    _import_into_client_db(sources)

    library = client.get("/api/exercises").json()
    listed = next(row for row in library if row["source_id"] == "Barbell_Deadlift")
    # The list feeds the picker and the draft: no instruction text travels with it.
    assert "instructions" not in listed
    assert "instructions_en" not in listed

    detail = client.get(f"/api/exercises/{listed['id']}").json()
    assert detail["instructions"] == instructions_uk["Barbell_Deadlift"]
    assert len(detail["instructions_en"]) == len(detail["instructions"])
    assert detail["instructions_en"][0] == "Stand in front of a loaded barbell."
    assert detail["muscle_group_name"] == "Спина"
    assert detail["name_en"] == "Barbell Deadlift"


def test_detail_payload_leaves_instructions_null_for_an_exercise_without_steps(client):
    library = client.get("/api/exercises").json()
    seeded = next(row for row in library if row["source_id"] is None)

    detail = client.get(f"/api/exercises/{seeded['id']}").json()
    assert detail["instructions"] is None
    assert detail["instructions_en"] is None


def test_detail_payload_is_404_for_an_unknown_exercise(client):
    response = client.get("/api/exercises/999999")
    assert response.status_code == 404


def test_library_list_and_generated_workout_payloads_carry_no_instruction_text(
    client, sources
):
    _import_into_client_db(sources)

    for row in client.get("/api/exercises").json():
        assert "instructions" not in row, row["name"]
    workout = client.get(
        "/api/workouts/generate", params=starter_selection(client, 1)
    ).json()
    for group in workout["groups"]:
        for exercise in group["exercises"]:
            assert "instructions" not in exercise, exercise["name"]


# ------------------------------------------------------------------------- UI
def _function_body(name: str) -> str:
    match = re.search(rf"function {name}\([^)]*\) \{{(.*?)\n\}}", APP_JS, re.DOTALL)
    assert match, f"function {name} is missing"
    return match.group(1)


def test_detail_renders_numbered_ukrainian_steps_under_a_how_to_heading():
    assert 'T("instructions.title")' in APP_JS
    assert '"instructions.title": "How to perform"' in I18N_JS
    assert '"instructions.title": "Як виконувати"' in I18N_JS
    assert '<ol id="instructions-steps"' in APP_JS
    # The two-option switch replaced the single toggle chip and its old key.
    assert 'data-instructions-lang' in APP_JS
    assert 'data-catalog-steps-toggle' in APP_JS
    assert "data-instructions-toggle" not in APP_JS
    assert "btn.showUkrainian" not in APP_JS
    assert "btn.showUkrainian" not in I18N_JS
    assert '"instructions.langOriginal": "Original"' in I18N_JS
    assert '"instructions.langOriginal": "Оригінал"' in I18N_JS
    assert '"instructions.langUkrainian": "Українською"' in I18N_JS
    # Default is the active language: the option matching the displayed list
    # carries aria-pressed=true; the other is false.
    option = _function_body("instructionLangOption")
    assert 'const active = instructionStepsLang(exercise, state.catalog.original) === langCode;' in option
    assert 'aria-pressed="${active ? "true" : "false"}"' in option
    assert "is-active" in option
    section = _function_body("instructionsSection")
    assert "instructionsLangSwitch(exercise)" in section
    assert "state.catalog.original = false;" in _function_body("openCatalogDetail")
    assert "state.catalog.stepsOpen = false;" in _function_body("openCatalogDetail")
    assert "state.catalog.stepsOpen = false;" in _function_body("closeCatalogDetail")
    assert "stepsOpen: false" in APP_JS
    # The section head is the disclosure button, carrying the localized title.
    head = section[section.index("instructions__head"):section.index("</div>", section.index("instructions__head"))]
    assert 'class="disclosure"' in head
    assert 'data-catalog-steps-toggle' in head
    assert 'aria-controls="instructions-steps"' in head
    assert 'aria-expanded="${open ? "true" : "false"}"' in head
    assert 'T("instructions.title")' in head
    # The language switch stays in the same head row beside the disclosure.
    assert "${toggle}" in head
    # Closed by default, so the ordered list is hidden until expanded.
    assert '${open ? "" : " hidden"}' in section
    # Steps are list items, so the browser numbers them.
    assert 'class="instructions__step"' in APP_JS


def test_instructions_section_is_completely_absent_without_steps():
    section = _function_body("instructionsSection")
    assert "const lists = instructionStepLists(exercise);" in section
    guard_start = section.index("if (!lists.uk.length && !lists.en.length)")
    guard_end = section.index("const toggle =")
    heading = section.index('T("instructions.title")')
    assert guard_start < guard_end < heading  # the empty path returns before any heading exists
    guard = section[guard_start:guard_end]
    assert ': "";' in guard  # no steps and no error: not even a heading


def test_language_switch_swaps_the_step_text_without_a_refetch():
    handler = _function_body("wireEvents")
    toggle = handler[handler.index('data-instructions-lang') :]
    block = toggle[: toggle.index('if (event.target.closest("#btn-catalog-back"))')]
    assert "const target = langButton.dataset.instructionsLang;" in block
    assert "if (target && target !== current) {" in block  # active option is a no-op
    assert "state.catalog.original = target !== LANG;" in block
    assert "renderInstructionsSteps(state.catalog.detail);" in block
    assert "syncInstructionsLangSwitch(state.catalog.detail);" in block
    assert "api(" not in block  # both languages came with the detail payload
    assert "function renderInstructionsSteps(exercise)" in APP_JS


def test_both_language_lists_share_one_step_typography():
    assert ".instructions__steps--original" not in STYLES_CSS
    assert ".instructions__steps--original" not in APP_JS
    steps = STYLES_CSS.split(".instructions__steps {", 1)[1].split("}", 1)[0]
    assert re.search(r"font-size:\s*0\.85rem;", steps)
    assert "line-height: 1.45;" in steps
    assert "color:" not in steps  # no secondary muted colour exists for the other list
    section = _function_body("instructionsSection")
    assert '"instructions__steps instructions__steps--original"' not in section
    assert 'class="instructions__steps"' in section
    assert 'data-lang="${stepsLang}"' in section  # semantic marker stays
    assert "classList.toggle" not in _function_body("renderInstructionsSteps")


def test_instruction_text_never_reaches_the_picker_draft_session_or_history():
    for name in (
        "exerciseRow",
        "renderWorkout",
        "renderPicker",
        "applyPick",
        "sessionExerciseRow",
        "renderSession",
        "catalogCard",
    ):
        assert "instructions" not in _function_body(name).lower(), name


def test_detail_fetch_keeps_the_list_light_and_names_its_own_failure():
    body = _function_body("loadInstructions")
    assert "await api(`/api/exercises/${exercise.id}`)" in body
    assert "exercise.instructions = Array.isArray(detail.instructions)" in body
    assert "exercise.instructions_en = Array.isArray(detail.instructions_en)" in body
    section = _function_body("instructionsSection")
    assert 'T("toast.stepsLoadFailed", { error: exercise.instructionsError })' in section
    assert '"toast.stepsLoadFailed": "Failed to load steps: {error}"' in I18N_JS
    assert '"toast.stepsLoadFailed": "Не вдалося завантажити кроки: {error}"' in I18N_JS
