"""Seed provenance link: mapping coverage, fail-fast, idempotency, history.

The mapping (`scripts/fedb/seed_provenance.json`) is the frozen trainer review of
the 65 hand-seeded rows: 47 exact counterparts, 5 variants and 13 rows with no
counterpart. The link script fills provenance on the mapped rows of an existing
database without touching ids, prescriptions, risk flags or logged sessions.
These tests pin that contract by name; the production-shaped fixture already
carries the 296 curated imports and a session with logged exercises.
"""

from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path

import pytest

from backend import db
from backend.seed import EXERCISES
from scripts.import_exercises import (
    import_exercises,
    load_instruction_translations,
    load_sources,
)
from scripts.link_seed_provenance import (
    LinkAborted,
    link_seed_provenance,
    load_dataset,
    load_mapping,
    main as link_main,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PHOTO_ROOT = PROJECT_ROOT / "static" / "exercises"
WEBP_RIFF = b"RIFF"
WEBP_TAG = b"WEBP"

SEED_COUNT = len(EXERCISES)
IMPORTED_COUNT = 296
LINKED_COUNT = 52
MAPPED_SOURCE_IDS = "linked source ids"


@pytest.fixture(scope="module")
def data():
    """The checked-in snapshot, mapping and Ukrainian steps."""
    manifest, dataset, ua_names = load_sources()
    return {
        "manifest": manifest,
        "dataset": dataset,
        "ua_names": ua_names,
        "mapping": load_mapping(),
        "instructions_uk": load_instruction_translations(),
    }


@pytest.fixture(scope="module")
def production_shape(tmp_path_factory, data):
    """A database shaped like production: 65 seed rows + 296 imports + one session.

    The session logs one seed row and one imported row, so linking has real
    history to preserve. The file is checkpointed and closed, making it safe to
    copy per test.
    """
    path = tmp_path_factory.mktemp("production") / "gym.db"
    conn = db.connect(path)
    try:
        db.init_db(conn)
        import_exercises(
            conn,
            manifest=data["manifest"],
            dataset=data["dataset"],
            ua_names=data["ua_names"],
            instructions_uk=data["instructions_uk"],
        )
        seed_row = conn.execute(
            "SELECT id, name FROM exercises WHERE name = ?",
            (_seed_name("Flat dumbbell press"),),
        ).fetchone()
        imported_row = conn.execute(
            "SELECT id, name FROM exercises WHERE source_id = 'Barbell_Deadlift'"
        ).fetchone()
        cursor = conn.execute(
            "INSERT INTO sessions (day, date, duration_minutes) VALUES (1, '2026-12-11', 55)"
        )
        for position, (row, group) in enumerate(
            ((seed_row, "chest"), (imported_row, "back"))
        ):
            conn.execute(
                "INSERT INTO session_exercises"
                " (session_id, exercise_id, muscle_group_id, position, completed)"
                " VALUES (?, ?, ?, ?, 1)",
                (cursor.lastrowid, row["id"], group, position),
            )
        conn.commit()
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        conn.close()
    return path


@pytest.fixture()
def library_path(production_shape, tmp_path):
    path = tmp_path / "gym.db"
    shutil.copyfile(production_shape, path)
    return path


@pytest.fixture()
def library(library_path):
    conn = db.connect(library_path)
    yield conn
    conn.close()


def _seed_name(legacy_name: str) -> str:
    return next(ex["name"] for ex in EXERCISES if ex["legacy_name"] == legacy_name)


def _mapped(data) -> list[dict]:
    return [entry for entry in data["mapping"] if entry["source_id"]]


def _link(conn, data, *, mapping=None, dataset=None, instructions_uk=None, **kwargs):
    return link_seed_provenance(
        conn,
        mapping=data["mapping"] if mapping is None else mapping,
        dataset=data["dataset"] if dataset is None else dataset,
        instructions_uk=(
            data["instructions_uk"] if instructions_uk is None else instructions_uk
        ),
        **kwargs,
    )


def _exercises(conn) -> list[dict]:
    return [dict(row) for row in conn.execute("SELECT * FROM exercises ORDER BY id")]


def _unchanged_columns(row: dict) -> dict:
    """Every column the link script must never write."""
    writable = {"source_id", "level", "secondary_muscles", "instructions", "instructions_en"}
    return {key: value for key, value in row.items() if key not in writable}


def _source_id_count(conn) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM exercises WHERE source_id IS NOT NULL"
    ).fetchone()[0]


# --------------------------------------------------------------- the mapping
def test_mapping_covers_exactly_the_65_seed_rows_by_legacy_name(data):
    entries = data["mapping"]
    # The mapping is the frozen trainer review of the hand-seeded rows. The four
    # grip rows of 2026-12-13-exercise-library-expansion were added afterwards
    # and deliberately carry no snapshot counterpart (`source_id` stays NULL), so
    # they are outside this frozen mapping rather than `match: "none"` entries.
    outside = {
        ex["legacy_name"] for ex in EXERCISES if ex["muscle_group_id"] == "forearms"
    }
    assert len(outside) == 4
    assert len(entries) == len(EXERCISES) - len(outside) == 65
    assert {entry["seed"] for entry in entries} == {
        ex["legacy_name"] for ex in EXERCISES
    } - outside
    assert sum(1 for entry in entries if entry["source_id"]) == LINKED_COUNT
    assert sum(1 for entry in entries if entry["match"] == "none") == 13
    assert {entry["match"] for entry in entries} == {"exact", "variant", "none"}
    # A trainer note is mandatory where the row is not an exact counterpart.
    assert [
        entry["seed"]
        for entry in entries
        if entry["match"] in {"variant", "none"} and not (entry["note"] or "").strip()
    ] == []


def test_every_mapped_source_id_exists_in_the_snapshot(data):
    snapshot_ids = {row["id"] for row in load_dataset()}
    assert [
        entry["source_id"] for entry in _mapped(data) if entry["source_id"] not in snapshot_ids
    ] == []


def test_no_source_id_is_mapped_twice(data):
    source_ids = [entry["source_id"] for entry in _mapped(data)]
    duplicates = sorted({sid for sid in source_ids if source_ids.count(sid) > 1})
    assert duplicates == []


def test_no_mapped_source_id_belongs_to_the_curated_import(data):
    imported = {item["source_id"] for item in data["manifest"]}
    assert [entry["source_id"] for entry in _mapped(data) if entry["source_id"] in imported] == []


def test_both_photo_frames_exist_for_every_linked_source_id(data):
    for entry in _mapped(data):
        for frame in ("0.webp", "1.webp"):
            path = PHOTO_ROOT / entry["source_id"] / frame
            assert path.is_file(), f"missing {path.relative_to(PROJECT_ROOT)}"
            assert path.stat().st_size > 1024, path
            payload = path.read_bytes()
            assert payload[:4] == WEBP_RIFF and payload[8:12] == WEBP_TAG, path
            assert not (PHOTO_ROOT / entry["source_id"] / frame.replace(".webp", ".jpg")).exists()


def test_linked_translations_keep_the_snapshot_step_count_and_style(data):
    snapshot = {row["id"]: row for row in data["dataset"]}
    for entry in _mapped(data):
        steps = data["instructions_uk"][entry["source_id"]]
        assert len(steps) == len(snapshot[entry["source_id"]]["instructions"]), entry["source_id"]
        assert all(step.strip() for step in steps), entry["source_id"]
        assert max(len(step) for step in steps) <= 500, entry["source_id"]


# ------------------------------------------------------------ the link run
def test_link_fills_the_52_mapped_rows_without_creating_or_deleting_a_row(library, data):
    before = _exercises(library)
    assert len(before) == SEED_COUNT + IMPORTED_COUNT
    assert _source_id_count(library) == IMPORTED_COUNT
    before_by_name = {row["name"]: row for row in before}

    report = _link(library, data)
    library.commit()

    assert report.mapped == 65
    assert report.linked == LINKED_COUNT
    assert report.skipped_existing == 0
    assert report.linkable == LINKED_COUNT
    assert len(_exercises(library)) == len(before)
    assert _source_id_count(library) == IMPORTED_COUNT + LINKED_COUNT

    snapshot = {row["id"]: row for row in data["dataset"]}
    for entry in _mapped(data):
        row = library.execute(
            "SELECT * FROM exercises WHERE source_id = ?", (entry["source_id"],)
        ).fetchone()
        assert row is not None, entry["source_id"]
        source = snapshot[entry["source_id"]]
        # The import's exact-name enrichment may already have filled level /
        # secondary_muscles from a near-identical snapshot row; the link fills
        # the NULL ones and never overwrites a stored value.
        original = before_by_name[row["name"]]
        expected_secondary = (
            json.loads(original["secondary_muscles"])
            if original["secondary_muscles"] is not None
            else source["secondaryMuscles"]
        )
        expected_level = (
            original["level"] if original["level"] is not None else source["level"]
        )
        assert json.loads(row["secondary_muscles"]) == expected_secondary
        assert row["level"] == expected_level
        assert json.loads(row["instructions_en"]) == source["instructions"]
        assert json.loads(row["instructions"]) == data["instructions_uk"][entry["source_id"]]


def test_link_leaves_id_name_prescription_notes_flags_and_active_untouched(library, data):
    before = _exercises(library)
    _link(library, data)
    library.commit()
    after = _exercises(library)

    assert [_unchanged_columns(row) for row in after] == [
        _unchanged_columns(row) for row in before
    ]
    changed = [
        row["source_id"]
        for row, original in zip(after, before, strict=True)
        if (row["source_id"], row["level"], row["secondary_muscles"],
            row["instructions"], row["instructions_en"])
        != (original["source_id"], original["level"], original["secondary_muscles"],
            original["instructions"], original["instructions_en"])
    ]
    assert len(changed) == LINKED_COUNT
    assert set(changed) == {entry["source_id"] for entry in _mapped(data)}


def test_second_run_reports_zero_linked_and_changes_no_byte(library, data):
    _link(library, data)
    library.commit()
    library.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    first_image = library.serialize()
    first_rows = _exercises(library)

    report = _link(library, data)
    library.commit()
    library.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    assert report.linked == 0
    assert report.skipped_existing == LINKED_COUNT
    assert report.linkable == 0
    assert library.serialize() == first_image
    assert _exercises(library) == first_rows


def test_dry_run_reports_the_pending_links_and_writes_nothing(library, data):
    before_image = library.serialize()
    report = _link(library, data, dry_run=True)

    assert report.mapped == 65
    assert report.linkable == LINKED_COUNT
    assert report.linked == 0
    assert report.skipped_existing == 0
    assert library.serialize() == before_image
    assert _source_id_count(library) == IMPORTED_COUNT


def test_link_aborts_when_a_source_id_is_already_owned_by_another_row(library, data):
    entry = next(e for e in _mapped(data) if e["seed"] == "Flat dumbbell press")
    owner = library.execute(
        "SELECT id FROM exercises WHERE source_id = 'Barbell_Deadlift'"
    ).fetchone()
    library.execute(
        "UPDATE exercises SET source_id = ? WHERE id = ?", (entry["source_id"], owner["id"])
    )
    library.commit()
    occupied = _exercises(library)

    with pytest.raises(LinkAborted) as error:
        _link(library, data)

    message = str(error.value)
    assert entry["seed"] in message
    assert entry["source_id"] in message
    assert _exercises(library) == occupied


def test_a_user_edited_instruction_list_is_not_overwritten(library, data):
    entry = next(e for e in _mapped(data) if e["seed"] == "Flat dumbbell press")
    row = library.execute(
        "SELECT id FROM exercises WHERE name = ?", (_seed_name(entry["seed"]),)
    ).fetchone()
    edited = ["Мій власний крок один.", "Мій власний крок два."]
    library.execute(
        "UPDATE exercises SET instructions = ? WHERE id = ?",
        (json.dumps(edited, ensure_ascii=False), row["id"]),
    )
    library.commit()

    report = _link(library, data)
    library.commit()

    kept = library.execute(
        "SELECT * FROM exercises WHERE id = ?", (row["id"],)
    ).fetchone()
    assert json.loads(kept["instructions"]) == edited
    # The other four fields were still NULL, so the row is linked, not skipped.
    assert kept["source_id"] == entry["source_id"]
    assert kept["instructions_en"] is not None
    assert report.linked == LINKED_COUNT


def test_none_rows_keep_source_id_null_and_gain_no_steps(library, data):
    _link(library, data)
    library.commit()

    none_entries = [entry for entry in data["mapping"] if entry["match"] == "none"]
    assert len(none_entries) == 13
    for entry in none_entries:
        row = library.execute(
            "SELECT * FROM exercises WHERE name = ?", (_seed_name(entry["seed"]),)
        ).fetchone()
        assert row["source_id"] is None, entry["seed"]
        assert row["instructions"] is None, entry["seed"]
        assert row["instructions_en"] is None, entry["seed"]
        assert not (PHOTO_ROOT / entry["seed"]).exists()


def test_session_exercises_keep_their_rows_and_exercise_ids(library, data):
    query = (
        "SELECT id, session_id, exercise_id, muscle_group_id, position, completed"
        " FROM session_exercises ORDER BY id"
    )
    before = [tuple(row) for row in library.execute(query)]
    assert len(before) == 2
    library.commit()

    _link(library, data)
    library.commit()

    after = [tuple(row) for row in library.execute(query)]
    assert after == before
    assert library.execute("SELECT COUNT(*) FROM session_exercises").fetchone()[0] == 2
    # The logged seed row still points at the same id and gained its photo source.
    seed_row = library.execute(
        "SELECT id, source_id FROM exercises WHERE name = ?",
        (_seed_name("Flat dumbbell press"),),
    ).fetchone()
    assert seed_row["id"] in {row[2] for row in after}
    assert seed_row["source_id"] == "Dumbbell_Bench_Press"


# ------------------------------------------------------------- fail fast
def test_link_aborts_when_a_seed_row_is_missing_by_name(library, data):
    library.execute("DELETE FROM exercises WHERE name = ?", (_seed_name("Lat pulldown"),))
    library.commit()
    snapshot = _exercises(library)

    with pytest.raises(LinkAborted) as error:
        _link(library, data)

    assert "Lat pulldown" in str(error.value)
    assert _exercises(library) == snapshot


def test_link_aborts_when_a_snapshot_row_is_missing(library, data):
    entry = next(e for e in _mapped(data) if e["seed"] == "Flat dumbbell press")
    dataset = [row for row in data["dataset"] if row["id"] != entry["source_id"]]
    before = _exercises(library)

    with pytest.raises(LinkAborted) as error:
        _link(library, data, dataset=dataset)

    assert entry["seed"] in str(error.value)
    assert entry["source_id"] in str(error.value)
    assert _exercises(library) == before


def test_link_aborts_when_two_entries_share_a_source_id(library, data):
    mapping = copy.deepcopy(data["mapping"])
    first = next(entry for entry in mapping if entry["source_id"])
    second = next(
        entry for entry in mapping if entry["source_id"] and entry["seed"] != first["seed"]
    )
    second["source_id"] = first["source_id"]
    before = _exercises(library)

    with pytest.raises(LinkAborted) as error:
        _link(library, data, mapping=mapping)

    assert first["source_id"] in str(error.value)
    assert _exercises(library) == before


def test_link_aborts_when_the_snapshot_group_does_not_match_the_seed_row(library, data):
    used = {entry["source_id"] for entry in _mapped(data)} | {
        item["source_id"] for item in data["manifest"]
    }
    from scripts import link_seed_provenance as module

    back_source = next(
        row["id"]
        for row in data["dataset"]
        if row["id"] not in used
        and {module.MUSCLE_MAP[m] for m in row["primaryMuscles"] if m in module.MUSCLE_MAP}
        == {"back"}
    )
    mapping = [
        {
            "seed": "Flat dumbbell press",
            "group": "chest",
            "source_id": back_source,
            "match": "exact",
            "name_en": None,
            "note": None,
        }
    ]
    before = _exercises(library)

    with pytest.raises(LinkAborted) as error:
        _link(library, data, mapping=mapping)

    assert "Flat dumbbell press" in str(error.value)
    assert _exercises(library) == before


def test_link_aborts_when_ukrainian_steps_are_missing(library, data):
    entry = next(e for e in _mapped(data) if e["seed"] == "Flat dumbbell press")
    translations = dict(data["instructions_uk"])
    del translations[entry["source_id"]]
    before = _exercises(library)

    with pytest.raises(LinkAborted) as error:
        _link(library, data, instructions_uk=translations)

    assert entry["seed"] in str(error.value)
    assert _exercises(library) == before


def test_link_aborts_when_the_ukrainian_step_count_differs(library, data):
    entry = next(e for e in _mapped(data) if e["seed"] == "Flat dumbbell press")
    translations = {
        key: list(value) for key, value in data["instructions_uk"].items()
    }
    translations[entry["source_id"]].append("Зайвий крок.")
    before = _exercises(library)

    with pytest.raises(LinkAborted) as error:
        _link(library, data, instructions_uk=translations)

    assert entry["seed"] in str(error.value)
    assert str(len(translations[entry["source_id"]])) in str(error.value)
    assert _exercises(library) == before


# ------------------------------------------------------------------ the CLI
def test_cli_defaults_to_gym_db_path_and_dry_run_writes_nothing(
    library_path, monkeypatch, capsys, data
):
    monkeypatch.setenv("GYM_DB_PATH", str(library_path))
    assert link_main(["--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "mapped=65" in out
    assert f"linkable={LINKED_COUNT}" in out
    assert "linked=0" in out
    assert "dry-run" in out

    conn = db.connect(library_path)
    try:
        assert _source_id_count(conn) == IMPORTED_COUNT
    finally:
        conn.close()


def test_cli_links_once_then_reports_zero_linked(library_path, capsys, data):
    assert link_main(["--db", str(library_path)]) == 0
    first = capsys.readouterr().out
    assert f"linked={LINKED_COUNT}" in first

    assert link_main(["--db", str(library_path)]) == 0
    second = capsys.readouterr().out
    assert "linked=0" in second
    assert f"skipped_existing={LINKED_COUNT}" in second


# ------------------------------------------------------------------ the API
def test_api_detail_reports_steps_and_photo_source_for_a_linked_seed_row(
    library_path, monkeypatch, data
):
    """§5.4: a linked seed row becomes a full catalog row, an unlinked one does not."""
    assert link_main(["--db", str(library_path)]) == 0
    monkeypatch.setenv("GYM_DB_PATH", str(library_path))

    from fastapi.testclient import TestClient

    from backend.main import app

    with TestClient(app) as client:
        library = client.get("/api/exercises").json()
        linked = next(
            row for row in library if row["name"] == _seed_name("Flat dumbbell press")
        )
        unlinked = next(row for row in library if row["name"] == _seed_name("Wall sit"))

        assert linked["source_id"] == "Dumbbell_Bench_Press"
        assert unlinked["source_id"] is None

        detail = client.get(f"/api/exercises/{linked['id']}").json()
        assert detail["has_steps"] is True
        assert detail["source_id"] == "Dumbbell_Bench_Press"
        assert detail["instructions"] == data["instructions_uk"]["Dumbbell_Bench_Press"]
        assert len(detail["instructions_en"]) == len(detail["instructions"])

        untouched = client.get(f"/api/exercises/{unlinked['id']}").json()
        assert untouched["has_steps"] is False
        assert untouched["source_id"] is None
        assert untouched["instructions"] is None
        assert untouched["instructions_en"] is None
