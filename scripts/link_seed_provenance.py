"""Link the hand-seeded exercises to their reviewed free-exercise-db sources.

The 65 seed rows are the only rows the curated import never created, so they are
the only rows without provenance. `scripts/fedb/seed_provenance.json` is the
frozen trainer mapping for them (47 exact, 5 variant, 13 with no counterpart).
This script applies that mapping to an existing database:

- It reads only checked-in files — the vendored snapshot
  (`scripts/fedb/exercises.json`), the frozen mapping
  (`scripts/fedb/seed_provenance.json`) and the checked-in Ukrainian steps
  (`scripts/fedb/instructions_uk.json`). Nothing is fetched from the network.
- It writes only into `source_id`, `level`, `secondary_muscles`, `instructions`
  and `instructions_en`, and only where the current value is NULL
  (`COALESCE`), so a step list the user edited in the app is never overwritten.
- It never inserts, deletes, renames, re-prescribes or re-flags a row: `id`,
  `name`, `rep_range`, `rest_seconds`, `notes`, the four `*_safe` flags and
  `active` are untouched, so logged sessions keep their rows.
- It fails fast, naming the offending row, when the mapping and the database or
  the snapshot disagree: a seed row missing by name, a snapshot row missing, a
  primary-muscle mapping that is not exactly the seed row's group, a `source_id`
  owned by another row, a duplicated `source_id`, missing Ukrainian steps or a
  step-count mismatch. A failed run writes nothing.
- Idempotent: a second run reports `linked=0` and changes no byte.

Usage:
    python scripts/link_seed_provenance.py                    # link GYM_DB_PATH
    python scripts/link_seed_provenance.py --db /tmp/gym.db   # link a given file
    python scripts/link_seed_provenance.py --dry-run          # report, write nothing
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:  # allow `python scripts/link_seed_provenance.py`
    sys.path.insert(0, str(PROJECT_ROOT))

from backend import db  # noqa: E402
from backend.seed import EXERCISES  # noqa: E402

# Same source-of-truth map and step normalisation the curated import uses, so a
# linked row stores exactly what the importer would have stored.
from scripts.import_exercises import MUSCLE_MAP, _clean_step  # noqa: E402

DATA_DIR = PROJECT_ROOT / "scripts" / "fedb"
DATASET_FILE = "exercises.json"
MAPPING_FILE = "seed_provenance.json"
INSTRUCTIONS_UK_FILE = "instructions_uk.json"

# The only columns this script may write. Order matters only for the report.
LINKED_FIELDS = ("source_id", "level", "secondary_muscles", "instructions", "instructions_en")

CYRILLIC = re.compile(r"[А-Яа-яІіЇїЄєҐґ]")

# The snapshot's taxonomy does not agree with the app's group for two reviewed
# rows: `Hyperextensions (Back Extensions)` and `Stiff Leg Barbell Good Morning`
# list `lower back` as their primary muscle (the import's MUSCLE_MAP sends that
# to "back"), while the trainer keeps both movements in "hamstrings_glutes".
# They are pinned here by (legacy_name, source_id) — the exception cannot follow
# a different source — and every other mismatch still aborts the run. Surfaced
# as a deviation of 2026-12-11-seed-provenance-link §4.
GROUP_EXCEPTIONS: dict[str, str] = {
    "Hyperextension": "Hyperextensions_Back_Extensions",
    "Good morning": "Stiff_Leg_Barbell_Good_Morning",
}


class LinkAborted(RuntimeError):
    """The link refused to run: the mapping, the snapshot or the database drifted."""


@dataclass
class LinkReport:
    """What one link run did.

    ``mapped`` counts the mapping entries read (65), ``linkable`` the mapped rows
    that still had a NULL field to fill, ``linked`` the rows this run actually
    updated (0 on a dry run and on a second run) and ``skipped_existing`` the
    mapped rows whose five fields were already populated.
    """

    mapped: int = 0
    linked: int = 0
    skipped_existing: int = 0
    linkable: int = 0

    def summary(self) -> str:
        return (
            f"mapped={self.mapped} linked={self.linked}"
            f" skipped_existing={self.skipped_existing} linkable={self.linkable}"
        )


@dataclass
class _Plan:
    """One validated row: what to write, and where."""

    seed: str
    row_id: int
    source_id: str
    level: str
    secondary_muscles: str
    instructions: str
    instructions_en: str
    needs_fill: bool

    def values(self) -> tuple[str, str, str, str, str, int]:
        return (
            self.source_id,
            self.level,
            self.secondary_muscles,
            self.instructions,
            self.instructions_en,
            self.row_id,
        )


def load_mapping(data_dir: Path = DATA_DIR) -> list[dict]:
    """Read the frozen trainer mapping (`entries` list)."""
    document = json.loads((data_dir / MAPPING_FILE).read_text(encoding="utf-8"))
    entries = document.get("entries")
    if not isinstance(entries, list) or not entries:
        raise LinkAborted(f"{MAPPING_FILE}: no `entries` list")
    return entries


def load_dataset(data_dir: Path = DATA_DIR) -> list[dict]:
    """Read the vendored free-exercise-db snapshot."""
    return json.loads((data_dir / DATASET_FILE).read_text(encoding="utf-8"))


def load_instruction_translations(data_dir: Path = DATA_DIR) -> dict[str, list[str]]:
    """Read the checked-in Ukrainian execution steps (`source_id` -> steps)."""
    return json.loads((data_dir / INSTRUCTIONS_UK_FILE).read_text(encoding="utf-8"))


def _seed_name(label: str, seed_by_legacy: dict[str, dict]) -> str:
    """Return the Ukrainian `exercises.name` a seed row is stored under."""
    seed = seed_by_legacy.get(label)
    if seed is None:
        raise LinkAborted(
            f"{label}: mapping entry names no seed exercise (legacy_name drift)"
        )
    return seed["name"]


def _seed_group(label: str, seed_by_legacy: dict[str, dict]) -> str:
    return seed_by_legacy[label]["muscle_group_id"]


def _snapshot_group(source: dict, label: str) -> str:
    """Map the snapshot's primary muscles to exactly one app group."""
    primary = source.get("primaryMuscles")
    groups = {
        MUSCLE_MAP[muscle]
        for muscle in (primary or [])
        if muscle in MUSCLE_MAP
    }
    if len(groups) != 1:
        raise LinkAborted(
            f"{label}: snapshot primary muscles {primary!r} do not map to exactly one"
            f" app muscle group (got {sorted(groups)})"
        )
    return groups.pop()


def _secondary_muscles(source: dict, label: str) -> str:
    """Validate the snapshot's secondary muscles and return the stored JSON."""
    value = source.get("secondaryMuscles")
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item.strip() for item in value
    ):
        raise LinkAborted(
            f"{label}: snapshot secondaryMuscles {value!r} is not a list of muscle slugs"
        )
    return json.dumps([item.strip() for item in value], ensure_ascii=False)


def _english_steps(source: dict, label: str) -> list[str]:
    """Return the snapshot's ordered English steps; abort when they are unusable."""
    steps = source.get("instructions")
    if (
        not isinstance(steps, list)
        or not steps
        or any(not isinstance(step, str) or not step.strip() for step in steps)
    ):
        raise LinkAborted(
            f"{label}: snapshot instructions {steps!r} is not a non-empty list of steps"
        )
    return [_clean_step(step) for step in steps]


def _ukrainian_steps(
    source_id: str, label: str, english: list[str], instructions_uk: dict[str, list[str]]
) -> list[str]:
    """Validate the checked-in Ukrainian steps; abort naming the row on drift."""
    steps = instructions_uk.get(source_id)
    if not isinstance(steps, list) or not steps:
        raise LinkAborted(
            f"{label}: no Ukrainian instruction steps in {INSTRUCTIONS_UK_FILE}"
        )
    if len(steps) != len(english):
        raise LinkAborted(
            f"{label}: {len(steps)} Ukrainian step(s) do not match the snapshot's"
            f" {len(english)}"
        )
    cleaned = [_clean_step(step) for step in steps]
    for number, step in enumerate(cleaned, start=1):
        if not step:
            raise LinkAborted(f"{label}: Ukrainian step {number} is empty")
        if not CYRILLIC.search(step):
            raise LinkAborted(
                f"{label}: Ukrainian step {number} contains no Cyrillic text"
                f" (untranslated?): {step!r}"
            )
    return cleaned


def _duplicate_source_ids(mapping: list[dict]) -> list[str]:
    """Return every `source_id` the mapping lists more than once."""
    seen: set[str] = set()
    duplicates: list[str] = []
    for entry in mapping:
        source_id = entry.get("source_id")
        if not source_id:
            continue
        if source_id in seen:
            duplicates.append(source_id)
        seen.add(source_id)
    return duplicates


def link_seed_provenance(
    conn: sqlite3.Connection,
    *,
    mapping: list[dict],
    dataset: list[dict],
    instructions_uk: dict[str, list[str]],
    seed_exercises: list[dict] | None = None,
    dry_run: bool = False,
) -> LinkReport:
    """Apply the mapping to an existing database. Leaves the caller to commit.

    Every entry is validated and resolved before the first UPDATE, so an aborted
    run has written nothing. Only NULL fields are filled: the report separates
    rows this run updated (`linked`) from rows already carrying all five values
    (`skipped_existing`).
    """
    seed_exercises = EXERCISES if seed_exercises is None else seed_exercises
    seed_by_legacy = {ex["legacy_name"]: ex for ex in seed_exercises}
    dataset_by_id = {row["id"]: row for row in dataset}

    duplicates = _duplicate_source_ids(mapping)
    if duplicates:
        raise LinkAborted(
            f"{MAPPING_FILE}: duplicate source_id(s) in the mapping:"
            f" {', '.join(sorted(set(duplicates)))}"
        )

    plans: list[_Plan] = []
    report = LinkReport(mapped=len(mapping))
    for entry in mapping:
        label = entry.get("seed") or "<unnamed entry>"
        source_id = entry.get("source_id")
        name = _seed_name(label, seed_by_legacy)
        group = _seed_group(label, seed_by_legacy)

        # Every mapping entry must resolve to its seed row, including the
        # unmatched ones: a missing row means the mapping and the database
        # drifted, and silently ignoring it would hide that.
        row = conn.execute(
            "SELECT * FROM exercises WHERE name = ?", (name,)
        ).fetchone()
        if row is None:
            raise LinkAborted(
                f"{label}: seed row {name!r} is not in the database"
                f" (legacy_name {label!r})"
            )

        if entry.get("match") == "none":
            if source_id:
                raise LinkAborted(
                    f"{label}: match 'none' must not carry source_id {source_id!r}"
                )
            continue
        if not source_id:
            raise LinkAborted(f"{label}: mapping entry has no source_id but match"
                              f" {entry.get('match')!r}")

        source = dataset_by_id.get(source_id)
        if source is None:
            raise LinkAborted(
                f"{label}: source id {source_id!r} is not in the snapshot"
                f" ({DATASET_FILE})"
            )
        snapshot_group = _snapshot_group(source, label)
        exception = GROUP_EXCEPTIONS.get(label)
        if snapshot_group != group and exception != source_id:
            raise LinkAborted(
                f"{label}: snapshot primary muscles map to group {snapshot_group!r},"
                f" but the seed row is {group!r}"
            )
        if entry.get("group") and entry["group"] != group:
            raise LinkAborted(
                f"{label}: mapping group {entry['group']!r} does not match the seed"
                f" row's {group!r}"
            )

        secondary_muscles = _secondary_muscles(source, label)
        english = _english_steps(source, label)
        ukrainian = _ukrainian_steps(source_id, label, english, instructions_uk)

        if row["source_id"] is not None and row["source_id"] != source_id:
            raise LinkAborted(
                f"{label}: row {name!r} already carries source_id"
                f" {row['source_id']!r}, not {source_id!r}"
            )
        owner = conn.execute(
            "SELECT id, name FROM exercises WHERE source_id = ? AND id != ?",
            (source_id, row["id"]),
        ).fetchone()
        if owner is not None:
            raise LinkAborted(
                f"{label}: source id {source_id!r} is already owned by row"
                f" {owner['name']!r} (id {owner['id']})"
            )

        needs_fill = any(row[column] is None for column in LINKED_FIELDS)
        if needs_fill:
            report.linkable += 1
        else:
            report.skipped_existing += 1
        plans.append(
            _Plan(
                seed=label,
                row_id=row["id"],
                source_id=source_id,
                level=source["level"],
                secondary_muscles=secondary_muscles,
                instructions=json.dumps(ukrainian, ensure_ascii=False),
                instructions_en=json.dumps(english, ensure_ascii=False),
                needs_fill=needs_fill,
            )
        )

    if dry_run:
        return report

    for plan in plans:
        if not plan.needs_fill:
            continue
        cursor = conn.execute(
            "UPDATE exercises SET source_id = COALESCE(source_id, ?),"
            " level = COALESCE(level, ?),"
            " secondary_muscles = COALESCE(secondary_muscles, ?),"
            " instructions = COALESCE(instructions, ?),"
            " instructions_en = COALESCE(instructions_en, ?)"
            " WHERE id = ? AND (source_id IS NULL OR level IS NULL"
            " OR secondary_muscles IS NULL OR instructions IS NULL"
            " OR instructions_en IS NULL)",
            plan.values(),
        )
        report.linked += cursor.rowcount
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Link seeded exercises to their reviewed free-exercise-db sources"
    )
    parser.add_argument("--db", default=None, help="database path (default: GYM_DB_PATH)")
    parser.add_argument(
        "--dry-run", action="store_true", help="print the report without writing"
    )
    parser.add_argument("--data-dir", default=str(DATA_DIR), help="directory with the vendored data")
    args = parser.parse_args(argv)

    data_dir = Path(args.data_dir)
    path = db.resolve_db_path(args.db)
    try:
        if not path.is_file():
            raise LinkAborted(f"database {str(path)!r} does not exist")
        mapping = load_mapping(data_dir)
        dataset = load_dataset(data_dir)
        instructions_uk = load_instruction_translations(data_dir)
        conn = db.connect(path)
        try:
            table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'exercises'"
            ).fetchone()
            if table is None:
                raise LinkAborted(
                    f"database {str(path)!r} has no exercises table (seed it first)"
                )
            report = link_seed_provenance(
                conn,
                mapping=mapping,
                dataset=dataset,
                instructions_uk=instructions_uk,
                dry_run=args.dry_run,
            )
            if args.dry_run:
                conn.rollback()
            else:
                conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()
    except (LinkAborted, sqlite3.Error) as error:
        print(f"link aborted: {error}", file=sys.stderr)
        return 1

    suffix = " (dry-run, nothing written)" if args.dry_run else ""
    print(f"link: {report.summary()}{suffix}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
