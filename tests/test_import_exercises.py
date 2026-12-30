"""Exercise-library import: filters, mapping, idempotency, dedup, fail-fast."""

from __future__ import annotations

import collections

import pytest

from backend import db
from backend.seed import EXERCISES, IMPORT_TEMPLATES, MUSCLE_GROUPS
from scripts.import_exercises import (
    ImportAborted,
    import_exercises,
    load_sources,
    render_review,
    validate_manifest,
)

from conftest import starter_selection

SEED_COUNT = len(EXERCISES)


@pytest.fixture(scope="module")
def sources():
    """The checked-in manifest, snapshot, and Ukrainian names."""
    return load_sources()


@pytest.fixture()
def library(tmp_path):
    """A freshly seeded database, independent of the API test client."""
    conn = db.connect(tmp_path / "library.db")
    db.init_db(conn)
    yield conn
    conn.close()


def _run(conn, sources, **overrides):
    manifest, dataset, ua_names = sources
    return import_exercises(
        conn,
        manifest=overrides.get("manifest", manifest),
        dataset=overrides.get("dataset", dataset),
        ua_names=overrides.get("ua_names", ua_names),
    )


def _imported_rows(conn):
    return [dict(row) for row in conn.execute(
        "SELECT * FROM exercises WHERE source_id IS NOT NULL ORDER BY id"
    )]


def test_import_adds_every_curated_exercise_to_its_muscle_group(library, sources):
    manifest, _, _ = sources
    report = _run(library, sources)
    library.commit()

    assert report.selected == len(manifest) == 296
    assert report.added == 296
    assert library.execute("SELECT COUNT(*) FROM exercises").fetchone()[0] == SEED_COUNT + 296

    per_group = collections.Counter(
        row["muscle_group_id"] for row in _imported_rows(library)
    )
    expected = collections.Counter(item["muscle_group_id"] for item in manifest)
    assert per_group == expected
    # The 296 curated rows cover every group that has a snapshot counterpart.
    # `forearms` is hand-seeded; `warmup` takes the thirteen mobility rows — the
    # three the trainer re-homed (`2026-12-14-warmup-recategorisation`) count
    # under `abs` (+2) and `back` (+1).
    assert set(per_group) == {group["id"] for group in MUSCLE_GROUPS} - {"forearms"}
    assert per_group["abs"] == 39
    assert per_group["back"] == 32
    assert per_group["warmup"] == 13


def test_import_is_idempotent(library, sources):
    _run(library, sources)
    library.commit()
    first = [dict(row) for row in library.execute("SELECT * FROM exercises ORDER BY id")]

    report = _run(library, sources)
    library.commit()
    second = [dict(row) for row in library.execute("SELECT * FROM exercises ORDER BY id")]

    assert report.added == 0
    assert report.skipped_existing == 296
    assert report.seed_rows_enriched == 0
    assert second == first


def test_import_fails_fast_when_a_selected_exercise_has_no_ukrainian_name(library, sources):
    manifest, dataset, ua_names = sources
    untranslated = manifest[0]
    partial = {key: value for key, value in ua_names.items() if key != untranslated["source_id"]}

    with pytest.raises(ImportAborted) as error:
        import_exercises(
            library, manifest=manifest, dataset=dataset, ua_names=partial
        )

    message = str(error.value)
    assert untranslated["name_en"] in message
    assert untranslated["source_id"] in message
    assert library.execute("SELECT COUNT(*) FROM exercises").fetchone()[0] == SEED_COUNT


def test_import_maps_ez_curl_bar_exercises_to_barbell(library, sources):
    manifest, dataset, _ = sources
    ez_bar_names = {
        row["name"] for row in dataset if row["equipment"] == "e-z curl bar"
    }
    selected = [item for item in manifest if item["name_en"] in ez_bar_names]
    assert selected, "the curated selection should still use EZ-bar exercises"

    _run(library, sources)
    library.commit()

    for item in selected:
        row = library.execute(
            "SELECT equipment FROM exercises WHERE source_id = ?", (item["source_id"],)
        ).fetchone()
        assert row["equipment"] == "barbell", item["name_en"]


def test_import_reconciles_a_duplicate_seed_exercise(library, sources):
    """An exact English-name match enriches the seed row instead of duplicating it."""
    manifest, dataset, ua_names = sources
    snapshot_row = next(row for row in dataset if row["name"] == "Leg Press")
    seed_row = next(ex for ex in EXERCISES if ex["legacy_name"].casefold() == "leg press")
    synthetic_manifest = [
        {
            "source_id": snapshot_row["id"],
            "name_en": snapshot_row["name"],
            "muscle_group_id": "quads",
            "type": "compound",
            "equipment": "machine",
            "level": snapshot_row["level"],
            "shoulder_risk": False,
        }
    ]
    report = import_exercises(
        library,
        manifest=synthetic_manifest,
        dataset=dataset,
        ua_names={snapshot_row["id"]: seed_row["name"]},
    )
    library.commit()

    assert report.duplicates_reconciled == 1
    assert report.added == 0
    assert library.execute("SELECT COUNT(*) FROM exercises").fetchone()[0] == SEED_COUNT
    row = library.execute(
        "SELECT name_en, source_id FROM exercises WHERE name = ?", (seed_row["name"],)
    ).fetchone()
    # Seeded rows now arrive with their legacy English name, and the importer's
    # COALESCE never overwrites an existing `name_en` with snapshot casing.
    assert row["name_en"] == seed_row["legacy_name"]
    assert row["source_id"] is None


def test_import_enriches_seeded_exercises_with_their_english_name(library, sources):
    _, dataset, _ = sources
    seed_by_english = {ex["legacy_name"].casefold(): ex for ex in EXERCISES}
    expected = {
        row["name"].casefold()
        for row in dataset
        if row["name"].casefold() in seed_by_english
    }
    assert len(expected) == 18  # the curator removed exactly these from the selection

    report = _run(library, sources)
    library.commit()
    # The 18 snapshot-matched rows still receive their browsing metadata.
    assert report.seed_rows_enriched == 18

    rows = library.execute(
        "SELECT name, name_en, source_id FROM exercises WHERE source_id IS NULL"
    ).fetchall()
    enriched = {row["name_en"].casefold() for row in rows if row["name_en"]}
    # Every seeded row carries English, and the curated snapshot names match the
    # seed legacy names case-insensitively.
    assert enriched == {ex["legacy_name"].casefold() for ex in EXERCISES}
    assert expected <= enriched
    squat = library.execute(
        "SELECT name_en, source_id FROM exercises WHERE name = 'Присідання зі штангою'"
    ).fetchone()
    assert squat["name_en"] == "Barbell squat"
    assert squat["source_id"] is None


def test_import_marks_the_curated_shoulder_risk_exercises(library, sources):
    manifest, _, _ = sources
    expected = {item["source_id"] for item in manifest if item["shoulder_risk"]}
    assert len(expected) == 27

    _run(library, sources)
    library.commit()

    flagged = {
        row["source_id"] for row in _imported_rows(library) if row["shoulder_safe"] == 0
    }
    assert flagged == expected
    military = library.execute(
        "SELECT name, shoulder_safe FROM exercises WHERE name_en = 'Standing Military Press'"
    ).fetchone()
    assert military["name"] == "Армійський жим стоячи"
    assert military["shoulder_safe"] == 0


def test_import_uses_the_seed_pool_type_templates_for_reps_and_rest(library, sources):
    manifest, _, _ = sources
    mobility = {
        item["source_id"]: item for item in manifest if item.get("curated_set") == "mobility"
    }
    for exercise_type, template in IMPORT_TEMPLATES.items():
        modal = collections.Counter(
            (ex["rep_range"], ex["rest_seconds"])
            for ex in EXERCISES
            if ex["type"] == exercise_type
        ).most_common(1)[0][0]
        assert modal == (template["rep_range"], template["rest_seconds"]), exercise_type

    _run(library, sources)
    library.commit()
    for row in _imported_rows(library):
        if row["source_id"] in mobility:
            # A mobility row pins its own seconds range and rest (design.md D6).
            continue
        template = IMPORT_TEMPLATES[row["type"]]
        assert row["rep_range"] == template["rep_range"], row["name_en"]
        assert row["rest_seconds"] == template["rest_seconds"], row["name_en"]


@pytest.mark.parametrize(
    "field, value",
    [
        ("category", "stretching"),
        ("level", "novice"),
        ("equipment", "kettlebells"),
    ],
)
def test_import_rejects_a_manifest_row_outside_the_selection_filters(library, sources, field, value):
    manifest, dataset, ua_names = sources
    drifted = [dict(row) for row in dataset]
    target = next(row for row in drifted if row["id"] == manifest[0]["source_id"])
    target[field] = value

    with pytest.raises(ImportAborted) as error:
        validate_manifest(manifest, drifted)
    assert manifest[0]["name_en"] in str(error.value)


def test_import_rejects_a_manifest_row_missing_from_the_snapshot(library, sources):
    manifest, dataset, _ = sources
    with pytest.raises(ImportAborted):
        validate_manifest(manifest + [{"source_id": "NOPE", "name_en": "Ghost"}], dataset)


def test_import_review_checklists_cover_every_imported_name(tmp_path, sources):
    manifest, _, ua_names = sources
    names_path, flagged_path = render_review(tmp_path / "review", manifest, ua_names)

    names_text = names_path.read_text(encoding="utf-8")
    missing = [name for name in ua_names.values() if name not in names_text]
    assert missing == []
    assert "296" in names_text

    flagged_text = flagged_path.read_text(encoding="utf-8")
    assert "27" in flagged_text
    for item in manifest:
        if item["shoulder_risk"]:
            assert ua_names[item["source_id"]] in flagged_text


def test_imported_exercises_expose_english_name_and_source_id_via_the_api(client, sources):
    conn = db.connect()
    try:
        report = _run(conn, sources)
        conn.commit()
    finally:
        conn.close()
    # The fixture already carries the core default `Crunches`, so the import skips
    # that one row and adds the remaining curated selection.
    assert report.added == 295
    assert report.skipped_existing == 1

    library = client.get("/api/exercises").json()
    imported = [ex for ex in library if ex["source_id"]]
    assert len(imported) == 296
    deadlift = next(ex for ex in library if ex["name_en"] == "Barbell Deadlift")
    assert deadlift["source_id"] == "Barbell_Deadlift"
    assert deadlift["muscle_group_id"] == "back"
    assert deadlift["muscle_group_name"] == "Спина"


def test_imported_flagged_exercises_are_visible_but_never_generated(client, sources):
    conn = db.connect()
    try:
        _run(conn, sources)
        conn.commit()
    finally:
        conn.close()

    library = client.get("/api/exercises").json()
    flagged_ids = {ex["id"] for ex in library if not ex["shoulder_safe"]}
    assert len(flagged_ids) == 30  # 27 imported + 3 seeded

    for day in (1, 2):
        for seed in range(5):
            workout = client.post(
                "/api/workouts/generate",
                json={**starter_selection(client, day), "seed": seed},
            ).json()
            chosen = {
                ex["id"] for group in workout["groups"] for ex in group["exercises"]
            }
            assert chosen.isdisjoint(flagged_ids), (day, seed)
            for group in workout["groups"]:
                assert all(ex["shoulder_safe"] for ex in group["exercises"])


def test_import_leaves_day_one_and_day_two_composition_unchanged(client, sources):
    conn = db.connect()
    try:
        _run(conn, sources)
        conn.commit()
    finally:
        conn.close()

    day_one = client.get(
        "/api/workouts/generate", params={**starter_selection(client, 1), "seed": 3}
    ).json()
    day_two = client.get(
        "/api/workouts/generate", params={**starter_selection(client, 2), "seed": 3}
    ).json()
    assert [g["muscle_group_id"] for g in day_one["groups"]] == [
        "back", "chest", "biceps", "triceps", "abs",
    ]
    assert [g["muscle_group_id"] for g in day_two["groups"]] == [
        "shoulders", "quads", "hamstrings_glutes", "calves", "abs",
    ]
    # The taxonomy is a single list: `/api/muscle-groups` no longer takes a day,
    # so the day-2 filter that used to hide `abs` is gone with the split.
    taxonomy = {group["id"] for group in client.get("/api/muscle-groups").json()}
    assert {"back", "shoulders", "calves", "abs"} <= taxonomy


def test_day_agnostic_groups_are_listed_without_a_training_day(client):
    groups = {group["id"]: group for group in client.get("/api/muscle-groups").json()}
    assert groups["abs"]["name"] == "Прес"
    assert groups["abs"]["day"] == 0
    # `forearms` and `warmup` joined `abs` as day-agnostic optional pools.
    assert {group_id for group_id, group in groups.items() if group["day"] == 0} == {
        "abs",
        "forearms",
        "warmup",
    }
    assert all(
        group["day"] in (1, 2)
        for group_id, group in groups.items()
        if group_id not in {"abs", "forearms", "warmup"}
    )
