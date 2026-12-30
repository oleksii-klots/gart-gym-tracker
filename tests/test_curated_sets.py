"""Curated import: the two declared sets, the expert gate, the group override.

§3 of 2026-12-13-exercise-library-expansion. Every rule the importer applies to a
manifest row is keyed on the `curated_set` the row declares, so these tests pin the
consequences by name: the three curated expert rows land and the snapshot's other
ten do not, a mobility row without `measure: seconds` aborts, an unmapped
stretching muscle imports into `warmup`, and a strength row can neither override
its group nor relabel itself as mobility.
"""

from __future__ import annotations

import copy

import pytest

from backend import db
from scripts.import_exercises import (
    ImportAborted,
    _app_muscle_group,
    import_exercises,
    load_instruction_translations,
    load_sources,
    validate_manifest,
)

# The three expert rows `design.md` D6 keeps, and the ten other snapshot rows that
# pass the strength filters (category, level, equipment and a single mapped
# primary muscle) but stay out because the manifest is the curator's final word.
EXPERT_IDS = {
    "Front_Barbell_Squat",
    "Hanging_Leg_Raise",
    "Barbell_Ab_Rollout_-_On_Knees",
}
EXPERT_NAMES = {
    "Фронтальні присідання зі штангою",
    "Підйом ніг у висі",
    "Рол-аут зі штангою з колін",
}
REJECTED_EXPERT_IDS = {
    "Barbell_Squat_To_A_Bench",
    "Box_Squat_with_Chains",
    "Front_Barbell_Squat_To_A_Bench",
    "One-Arm_Side_Deadlift",
    "One_Leg_Barbell_Squat",
    "Press_Sit-Up",
    "Speed_Squats",
    "Squat_Jerk",
    "Weighted_Sissy_Squat",
    "Zercher_Squats",
}
MOBILITY_ID = "Hip_Circles_prone"  # primary muscle `abductors`: not in the app's map


@pytest.fixture(scope="module")
def sources():
    """The checked-in manifest, snapshot and Ukrainian names."""
    return load_sources()


@pytest.fixture(scope="module")
def instructions_uk():
    return load_instruction_translations()


@pytest.fixture()
def library(tmp_path):
    conn = db.connect(tmp_path / "library.db")
    db.init_db(conn)
    yield conn
    conn.close()


def _import(conn, sources, instructions_uk, **overrides):
    manifest, dataset, ua_names = sources
    return import_exercises(
        conn,
        manifest=overrides.get("manifest", manifest),
        dataset=overrides.get("dataset", dataset),
        ua_names=overrides.get("ua_names", ua_names),
        instructions_uk=instructions_uk,
    )


def _item(manifest, source_id):
    return next(item for item in manifest if item["source_id"] == source_id)


def test_the_import_lands_exactly_the_three_curated_expert_rows(library, sources, instructions_uk):
    _import(library, sources, instructions_uk)
    library.commit()

    rows = library.execute(
        "SELECT name, source_id FROM exercises WHERE level = 'expert' ORDER BY name"
    ).fetchall()
    assert {row["source_id"] for row in rows} == EXPERT_IDS
    assert {row["name"] for row in rows} == EXPERT_NAMES
    assert len(rows) == 3


def test_the_other_ten_expert_candidates_stay_out_of_the_library(
    library, sources, instructions_uk
):
    _, dataset, _ = sources
    snapshot = {row["id"]: row for row in dataset}
    # Not vacuous: each of the ten really is an expert strength row the filters
    # would admit, so only the manifest keeps them out.
    for source_id in REJECTED_EXPERT_IDS:
        assert snapshot[source_id]["level"] == "expert", source_id
        assert snapshot[source_id]["category"] == "strength", source_id

    _import(library, sources, instructions_uk)
    library.commit()

    found = library.execute(
        f"SELECT source_id FROM exercises WHERE source_id IN ({','.join('?' * len(REJECTED_EXPERT_IDS))})",
        tuple(sorted(REJECTED_EXPERT_IDS)),
    ).fetchall()
    assert found == []
    assert library.execute(
        "SELECT COUNT(*) FROM exercises WHERE level = 'expert'"
    ).fetchone()[0] == len(EXPERT_IDS)


def test_a_mobility_row_without_the_seconds_measure_aborts(sources):
    manifest, dataset, _ = sources
    drifted = copy.deepcopy(manifest)
    del _item(drifted, MOBILITY_ID)["measure"]

    with pytest.raises(ImportAborted) as error:
        validate_manifest(drifted, dataset)
    message = str(error.value)
    assert _item(manifest, MOBILITY_ID)["name_en"] in message
    assert "seconds" in message


def test_an_unmapped_stretching_muscle_imports_into_warmup(
    library, sources, instructions_uk
):
    manifest, dataset, ua_names = sources
    snapshot = {row["id"]: row for row in dataset}
    # `abductors` has no training group, so the strength path cannot place the row.
    with pytest.raises(ImportAborted) as error:
        _app_muscle_group(["abductors"], "Hip Circles (prone)")
    assert "Hip Circles (prone)" in str(error.value)

    report = _import(
        library,
        sources,
        instructions_uk,
        manifest=[_item(manifest, MOBILITY_ID)],
        ua_names={MOBILITY_ID: ua_names[MOBILITY_ID]},
    )
    library.commit()

    assert report.added == 1
    row = library.execute(
        "SELECT muscle_group_id, measure, type FROM exercises WHERE source_id = ?",
        (MOBILITY_ID,),
    ).fetchone()
    assert row["muscle_group_id"] == "warmup"
    assert row["measure"] == "seconds"
    assert row["type"] == (snapshot[MOBILITY_ID]["mechanic"] or "isolation")


def test_a_strength_row_cannot_override_its_primary_muscle_group(sources):
    manifest, dataset, _ = sources
    drifted = copy.deepcopy(manifest)
    target = next(item for item in drifted if item.get("curated_set", "strength") == "strength")
    original = target["muscle_group_id"]
    target["muscle_group_id"] = "warmup" if original != "warmup" else "abs"

    with pytest.raises(ImportAborted) as error:
        validate_manifest(drifted, dataset)
    message = str(error.value)
    assert target["name_en"] in message
    assert "primary-muscle mapping" in message


def test_a_strength_row_cannot_relabel_itself_as_mobility(sources):
    manifest, dataset, _ = sources
    drifted = copy.deepcopy(manifest)
    target = next(item for item in drifted if item.get("curated_set", "strength") == "strength")
    target["curated_set"] = "mobility"

    with pytest.raises(ImportAborted) as error:
        validate_manifest(drifted, dataset)
    message = str(error.value)
    assert target["name_en"] in message
    assert "stretching" in message
