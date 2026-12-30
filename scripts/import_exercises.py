"""Import the curated free-exercise-db selection into the exercise library.

The import is offline and reproducible: it reads only the vendored snapshot
(`scripts/fedb/exercises.json`, Unlicense), the frozen trainer selection
(`scripts/fedb/import_manifest.json`) and the checked-in Ukrainian name map
(`scripts/fedb/ua_names.json`). Nothing is fetched from the network.

Rules this script enforces (see `openspec/changes/2026-12-06-exercise-library-import`):

- Every manifest row is re-validated against the snapshot (category, level,
  equipment mapping, primary-muscle mapping, type). Drift aborts the run instead
  of importing a row that no longer matches the curated selection.
- A manifest row declares its `curated_set` — `strength` when absent. A strength
  row is validated against the strength rules (category `strength`, curated
  equipment map, bodyweight whitelist, group equal to the primary-muscle
  mapping, type equal to the snapshot mechanic). A `mobility` row is validated
  against the mobility rules instead (category `stretching`, equipment
  `body only`, the manifest's declared group standing in for the primary-muscle
  mapping, `measure: seconds` required, type from the mechanic else
  `isolation`). The declared set decides which rules apply, so a strength row
  cannot claim the mobility exemption to dodge the group check and a mobility row
  cannot smuggle a repetition exercise in.
- A selected exercise without a Ukrainian name aborts the run and names the
  exercise: there is no placeholder and no English fallback.
- Exercises whose English name matches a seeded exercise exactly are not
  imported; the existing row gains its English original name instead.
- Browsing metadata (`level`, `secondaryMuscles`) comes from the snapshot and is
  re-validated against the manifest entry, so a curated row always carries its
  difficulty and secondary muscles; seed rows without snapshot provenance keep
  both NULL.
- Rep range and rest time come from the seed pool's per-type templates
  (`backend.seed.IMPORT_TEMPLATES`) for strength rows; a mobility row carries its
  pinned duration range and rest in the manifest, because the templates describe
  repetitions and a stretch has a hold time.
- Execution steps come from the snapshot's ordered `instructions` list, with the
  validated Ukrainian translation from `scripts/fedb/instructions_uk.json`
  (`source_id` -> ordered UA steps). A translation that drops/adds a step,
  leaves one empty, or leaves one untranslated aborts the run and names the
  exercise: there is no machine translation at import time and no English
  fallback in the Ukrainian field. Only rows with snapshot provenance get
  steps; hand-seeded rows keep both columns NULL.
- A curated row that is already present by `source_id` is COALESCE-enriched from
  the snapshot: a NULL `level` / `secondary_muscles` (a database imported before
  the columns existed) is filled, a stored value is never overwritten. The same
  NULL-only treatment fills `instructions` / `instructions_en`. This is what
  makes the documented release backfill work on production, which already holds
  all 296 curated rows.
- Idempotent: rows are keyed by `source_id`, so a second run inserts nothing,
  overwrites no data, and enriches nothing.

Usage:
    python scripts/import_exercises.py                     # import into GYM_DB_PATH
    python scripts/import_exercises.py --db /tmp/gym.db    # import into a given file
    python scripts/import_exercises.py --review-dir <dir>   # write the review checklists
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:  # allow `python scripts/import_exercises.py`
    sys.path.insert(0, str(PROJECT_ROOT))

from backend import db  # noqa: E402
from backend.seed import EXERCISES, IMPORT_TEMPLATES, MUSCLE_GROUPS  # noqa: E402

DATA_DIR = PROJECT_ROOT / "scripts" / "fedb"
DATASET_FILE = "exercises.json"
MANIFEST_FILE = "import_manifest.json"
UA_NAMES_FILE = "ua_names.json"
INSTRUCTIONS_UK_FILE = "instructions_uk.json"

# Every Ukrainian step must contain Cyrillic. An English sentence left in the
# file (a missed translation) would otherwise be stored as if it were Ukrainian.
CYRILLIC = re.compile(r"[А-Яа-яІіЇїЄєҐґ]")
# A source step occasionally carries the list number itself ("6. Repeat …") or a
# leaked HTML fragment ("… joint. li>"); both would render oddly inside the
# numbered list, so they are stripped when the step is stored.
STEP_NUMBER_PREFIX = re.compile(r"^\d+[.)]\s+")
TRAILING_HTML_FRAGMENT = re.compile(r"\s+li>\s*$")

# Selection filters, transcribed from `design.md` D3. The two curated sets share
# the level gate; the set a manifest row declares decides every other rule.
KEPT_CATEGORIES = {"strength", "stretching"}
KEPT_LEVELS = {"beginner", "intermediate", "expert"}
CURATED_SETS = {"strength", "mobility"}
# The snapshot category each set draws from. A strength row cannot relabel itself
# as mobility to dodge the primary-muscle group check.
CATEGORY_FOR_SET = {"strength": "strength", "mobility": "stretching"}
EQUIPMENT_MAP = {
    "barbell": "barbell",
    "dumbbell": "dumbbell",
    "machine": "machine",
    "cable": "cable",
    "body only": "bodyweight",
    # The schema allows barbell/dumbbell/machine/cable/bodyweight only; an EZ bar
    # is loaded like a barbell, so it maps there.
    "e-z curl bar": "barbell",
}
# A mobility row is bodyweight by construction and takes no other equipment.
MOBILITY_EQUIPMENT = {"body only": "bodyweight"}
MUSCLE_MAP = {
    "lats": "back",
    "middle back": "back",
    "lower back": "back",
    "chest": "chest",
    "biceps": "biceps",
    "triceps": "triceps",
    "shoulders": "shoulders",
    "traps": "shoulders",
    "quadriceps": "quads",
    "hamstrings": "hamstrings_glutes",
    "glutes": "hamstrings_glutes",
    "calves": "calves",
    "abdominals": "abs",
}
# Bodyweight movements the user performs; every other bodyweight-only row is dropped.
# Applies to the strength set only: a mobility row is bodyweight by definition.
BODYWEIGHT_WHITELIST = re.compile(
    r"(pull-up|chin-up|plank|crunch|sit-up|leg raise|step-up with knee raise)", re.IGNORECASE
)
# The muscle groups the app actually carries; a mobility row's declared group must
# be one of them (its primary muscle often is not — `hip flexors`, `abductors`).
APP_GROUP_IDS = {group["id"] for group in MUSCLE_GROUPS}
# A mobility row's pinned prescription (`design.md` D6): a seconds range and a
# positive rest, the shape `rep_range` / `rest_seconds` already hold.
DURATION_RANGE = re.compile(r"^\d+-\d+$")
# Strong shoulder-risk markers: overhead pressing and raising, behind-the-neck /
# behind-the-back work, upright rows, dips, rotations. A selected row that matches
# one of these must be flagged in the manifest, otherwise the run aborts: the
# manifest is the curator's final word and may flag extra rows, never fewer.
SHOULDER_RISK_PATTERN = re.compile(
    r"(behind[- ]the[- ](neck|head|back)"
    r"|overhead|over head|above head|military|bradford"
    r"|upright row|dip\b|dips|guillotine|around the worlds|see-saw)",
    re.IGNORECASE,
)
# Pullovers load the shoulder in a stretched position. The curator kept them
# unflagged, so they are listed for the user's review instead of being enforced.
SHOULDER_RISK_BORDERLINE = re.compile(r"pullover", re.IGNORECASE)

# Strong markers for the three joint zones added by 2026-12-11-restriction-zones.
# Same contract as the shoulder pattern: a selected row that matches one of these
# must carry the matching `*_risk` flag in the manifest, otherwise the run aborts.
# They are deliberately narrower than the tagging rules in
# `scripts/risk_zones/rules.py` — this check enforces the curator's final word, it
# does not re-derive the tagging (a row the curator left unflagged is not flagged
# here, and a row the curator flagged for a family this pattern does not name is
# carried by the manifest alone).
KNEE_RISK_PATTERN = re.compile(
    r"(\bsplit[- ]squat|\blunge\b|\bstep[- ]?ups?\b|\bleg extension\b|\bsquats?\b)",
    re.IGNORECASE,
)
LOWER_BACK_RISK_PATTERN = re.compile(
    r"(\bdeadlift|good morning|bent[- ]over.*\brows?\b|long bar row"
    r"|(barbell|back)[- ]squats?|stance squats?|hyperextension)",
    re.IGNORECASE,
)
ELBOW_WRIST_RISK_PATTERN = re.compile(
    r"(skull crush|french press|lying .*triceps (extension|press)|\bdips?\b|upright row|row to neck"
    r"|(overhead|over head).*extension|extension.*(overhead|over head)"
    r"|curl.*\bbarbell\b|\bbarbell\b.*curl)",
    re.IGNORECASE,
)
ZONE_RISK_PATTERNS = {
    "knee": KNEE_RISK_PATTERN,
    "lower_back": LOWER_BACK_RISK_PATTERN,
    "elbow_wrist": ELBOW_WRIST_RISK_PATTERN,
}


class ImportAborted(RuntimeError):
    """The import refused to run: the vendored data or translations drifted."""


@dataclass
class ImportReport:
    """What one import run did. All counters are zero on a second run."""

    selected: int = 0
    added: int = 0
    skipped_existing: int = 0
    duplicates_reconciled: int = 0
    seed_rows_enriched: int = 0
    existing_rows_enriched: int = 0
    flagged: list[str] = field(default_factory=list)
    borderline: list[str] = field(default_factory=list)

    def summary(self) -> str:
        return (
            f"selected={self.selected} added={self.added}"
            f" skipped_existing={self.skipped_existing}"
            f" duplicates_reconciled={self.duplicates_reconciled}"
            f" seed_rows_enriched={self.seed_rows_enriched}"
            f" existing_rows_enriched={self.existing_rows_enriched}"
            f" shoulder_flagged={len(self.flagged)}"
            f" borderline={len(self.borderline)}"
        )


def load_sources(data_dir: Path = DATA_DIR) -> tuple[list[dict], list[dict], dict[str, str]]:
    """Read the manifest, the snapshot, and the Ukrainian name map from disk."""
    manifest = json.loads((data_dir / MANIFEST_FILE).read_text(encoding="utf-8"))
    dataset = json.loads((data_dir / DATASET_FILE).read_text(encoding="utf-8"))
    ua_names = json.loads((data_dir / UA_NAMES_FILE).read_text(encoding="utf-8"))
    return manifest, dataset, ua_names


def load_instruction_translations(data_dir: Path = DATA_DIR) -> dict[str, list[str]]:
    """Read the checked-in Ukrainian execution steps (`source_id` -> steps)."""
    return json.loads((data_dir / INSTRUCTIONS_UK_FILE).read_text(encoding="utf-8"))


def _app_muscle_group(primary_muscles: list[str], name_en: str) -> str:
    groups = {MUSCLE_MAP[muscle] for muscle in primary_muscles if muscle in MUSCLE_MAP}
    if len(groups) != 1:
        raise ImportAborted(
            f"{name_en}: primary muscles {primary_muscles!r} do not map to exactly one"
            f" app muscle group (got {sorted(groups)})"
        )
    return groups.pop()


def looks_shoulder_risky(name_en: str, muscle_group_id: str | None = None) -> str | None:
    """Return the marker that makes an English name strongly shoulder-risky.

    Core work is exempt: "hands overhead" in a crunch describes hand placement,
    not a shoulder load.
    """
    if muscle_group_id == "abs":
        return None
    match = SHOULDER_RISK_PATTERN.search(name_en)
    return match.group(0) if match else None


def looks_shoulder_borderline(name_en: str) -> str | None:
    """Return the marker for movements the curator left unflagged but that load
    the shoulder in a stretched position (pullovers)."""
    match = SHOULDER_RISK_BORDERLINE.search(name_en)
    return match.group(0) if match else None


def validate_manifest(manifest: list[dict], dataset: list[dict]) -> None:
    """Re-validate the frozen selection against the snapshot; abort on drift."""
    dataset_by_id = {row["id"]: row for row in dataset}
    for item in manifest:
        source = dataset_by_id.get(item["source_id"])
        if source is None:
            raise ImportAborted(
                f"{item['name_en']}: source id {item['source_id']!r} is not in the snapshot"
            )
        name_en = item["name_en"]
        # The declared set gates the rules: absent means `strength`.
        curated_set = item.get("curated_set", "strength")
        if curated_set not in CURATED_SETS:
            raise ImportAborted(
                f"{name_en}: curated_set {curated_set!r} is not one of {sorted(CURATED_SETS)}"
            )
        if source["category"] not in KEPT_CATEGORIES:
            raise ImportAborted(
                f"{name_en}: category {source['category']!r} is outside the curated set"
                f" {sorted(KEPT_CATEGORIES)}"
            )
        if source["category"] != CATEGORY_FOR_SET[curated_set]:
            raise ImportAborted(
                f"{name_en}: {curated_set} row draws from category"
                f" {source['category']!r}, not {CATEGORY_FOR_SET[curated_set]!r}"
            )
        if source["level"] not in KEPT_LEVELS:
            raise ImportAborted(
                f"{name_en}: level {source['level']!r} is outside the curated set"
                f" {sorted(KEPT_LEVELS)}"
            )
        if item.get("level") != source["level"]:
            raise ImportAborted(
                f"{name_en}: manifest level {item.get('level')!r} does not match the"
                f" snapshot level {source['level']!r}"
            )
        _validate_secondary_muscles(source.get("secondaryMuscles"), name_en)
        if curated_set == "mobility":
            equipment = MOBILITY_EQUIPMENT.get(source["equipment"])
            if equipment is None:
                raise ImportAborted(
                    f"{name_en}: mobility row must be 'body only' in the snapshot, got"
                    f" {source['equipment']!r}"
                )
        else:
            equipment = EQUIPMENT_MAP.get(source["equipment"])
            if equipment is None:
                raise ImportAborted(
                    f"{name_en}: equipment {source['equipment']!r} is outside the curated set"
                    f" {sorted(EQUIPMENT_MAP)}"
                )
        if equipment != item["equipment"]:
            raise ImportAborted(
                f"{name_en}: manifest equipment {item['equipment']!r} does not match the"
                f" snapshot mapping {equipment!r}"
            )
        if (
            curated_set == "strength"
            and equipment == "bodyweight"
            and not BODYWEIGHT_WHITELIST.search(name_en)
        ):
            raise ImportAborted(
                f"{name_en}: bodyweight exercise is outside the curated whitelist"
            )
        if curated_set == "mobility":
            # A stretch of the hip flexors is not "quads work": the manifest's group
            # is authoritative, and it must be a group the app carries.
            declared = item["muscle_group_id"]
            if declared not in APP_GROUP_IDS:
                raise ImportAborted(
                    f"{name_en}: declared group {declared!r} is not a seeded muscle group"
                    f" {sorted(APP_GROUP_IDS)}"
                )
        else:
            group = _app_muscle_group(source["primaryMuscles"], name_en)
            if group != item["muscle_group_id"]:
                raise ImportAborted(
                    f"{name_en}: manifest group {item['muscle_group_id']!r} does not match the"
                    f" primary-muscle mapping {group!r}"
                )
        if curated_set == "mobility":
            expected_type = source["mechanic"] or "isolation"
            if item["type"] != expected_type:
                raise ImportAborted(
                    f"{name_en}: mobility type {item['type']!r} does not match the snapshot"
                    f" mechanic {source['mechanic']!r} (isolation when absent)"
                )
            if item.get("measure") != "seconds":
                raise ImportAborted(
                    f"{name_en}: mobility row must declare measure 'seconds', got"
                    f" {item.get('measure')!r}"
                )
            _validate_mobility_prescription(item, name_en)
        elif source["mechanic"] and source["mechanic"] != item["type"]:
            raise ImportAborted(
                f"{name_en}: manifest type {item['type']!r} does not match the snapshot"
                f" mechanic {source['mechanic']!r}"
            )
        if item.get("measure") not in (None, "reps") and curated_set == "strength":
            raise ImportAborted(
                f"{name_en}: strength row measure {item.get('measure')!r} is not 'reps'"
            )
        marker = looks_shoulder_risky(name_en, item["muscle_group_id"])
        if marker and not item["shoulder_risk"]:
            raise ImportAborted(
                f"{name_en}: looks shoulder-risky ({marker!r}) but the manifest does not"
                " flag it"
            )
        for zone, pattern in ZONE_RISK_PATTERNS.items():
            match = pattern.search(name_en)
            if match and not item.get(f"{zone}_risk"):
                raise ImportAborted(
                    f"{name_en}: looks {zone}-risky ({match.group(0)!r}) but the manifest"
                    f" does not flag {zone}_risk"
                )


def _validate_mobility_prescription(item: dict, name_en: str) -> None:
    """Re-validate a mobility row's pinned duration range and rest; abort on drift.

    The strength templates describe repetitions, so a stretch carries its own
    prescription in the manifest (`design.md` D6). A missing or malformed value is
    data drift: there is no default that would render it honestly.
    """
    rep_range = item.get("rep_range")
    if not isinstance(rep_range, str) or not DURATION_RANGE.match(rep_range):
        raise ImportAborted(
            f"{name_en}: mobility range {rep_range!r} is not a seconds range like '30-45'"
        )
    rest = item.get("rest_seconds")
    if not isinstance(rest, int) or isinstance(rest, bool) or rest <= 0:
        raise ImportAborted(
            f"{name_en}: mobility rest {rest!r} is not a positive integer"
        )


def _validate_secondary_muscles(value: object, name_en: str) -> list[str]:
    """Re-validate the snapshot's secondary muscle list; abort on drift.

    The detail screen prints these slugs, so a curated row must carry a list of
    non-empty strings: a scalar, a blank entry or a missing list is snapshot
    drift, and there is no fallback that could render it honestly.
    """
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item.strip() for item in value
    ):
        raise ImportAborted(
            f"{name_en}: snapshot secondaryMuscles {value!r} is not a list of muscle slugs"
        )
    return [item.strip() for item in value]


def _require_translations(manifest: list[dict], ua_names: dict[str, str]) -> None:
    """Fail fast (naming the exercise) when a selected name has no translation."""
    missing = [item for item in manifest if not (ua_names.get(item["source_id"]) or "").strip()]
    if missing:
        names = ", ".join(f"{item['name_en']} ({item['source_id']})" for item in missing)
        raise ImportAborted(
            f"{len(missing)} selected exercise(s) have no Ukrainian name in"
            f" {UA_NAMES_FILE}: {names}"
        )


def _clean_step(step: str) -> str:
    """Strip source-side list numbering and leaked HTML from one step.

    The detail screen numbers the list itself, so a `6. ` prefix would render
    twice; a trailing `li>` is a fragment of the source HTML. Step counts are
    never changed — only the text of an existing step.
    """
    cleaned = STEP_NUMBER_PREFIX.sub("", step.strip())
    cleaned = TRAILING_HTML_FRAGMENT.sub("", cleaned)
    return cleaned.strip()


def _snapshot_steps(source: dict, name_en: str) -> list[str]:
    """Return the snapshot's ordered English steps; abort when they are unusable."""
    steps = source.get("instructions")
    if (
        not isinstance(steps, list)
        or not steps
        or any(not isinstance(step, str) or not step.strip() for step in steps)
    ):
        raise ImportAborted(
            f"{name_en}: snapshot instructions {steps!r} is not a non-empty list of steps"
        )
    return [_clean_step(step) for step in steps]


def validate_instruction_steps(
    manifest: list[dict],
    dataset: list[dict],
    instructions_uk: dict[str, list[str]],
    seed_exercises: list[dict] | None = None,
) -> None:
    """Re-validate the checked-in Ukrainian steps against the snapshot; abort on drift.

    The rules come from the localization spec: every curated exercise keeps the
    snapshot's step count, no step is empty, and every Ukrainian step carries
    Cyrillic text (a missed translation aborts instead of being stored).

    A manifest row whose English name matches a seeded exercise is reconciled into
    that seed row instead of being imported; seeded rows carry no steps by design
    (the detail screen renders no section for them), so it needs no translation.
    """
    seed_exercises = EXERCISES if seed_exercises is None else seed_exercises
    seed_names = {ex["legacy_name"].casefold() for ex in seed_exercises}
    dataset_by_id = {row["id"]: row for row in dataset}
    for item in manifest:
        name_en = item["name_en"]
        if name_en.casefold() in seed_names:
            continue
        english = _snapshot_steps(dataset_by_id[item["source_id"]], name_en)
        ukrainian = instructions_uk.get(item["source_id"])
        if not isinstance(ukrainian, list) or not ukrainian:
            raise ImportAborted(
                f"{name_en}: no Ukrainian instruction steps in {INSTRUCTIONS_UK_FILE}"
            )
        if len(ukrainian) != len(english):
            raise ImportAborted(
                f"{name_en}: {len(ukrainian)} Ukrainian step(s) do not match the"
                f" snapshot's {len(english)}"
            )
        for number, step in enumerate(ukrainian, start=1):
            if not isinstance(step, str) or not step.strip():
                raise ImportAborted(f"{name_en}: Ukrainian step {number} is empty")
            if not CYRILLIC.search(step):
                raise ImportAborted(
                    f"{name_en}: Ukrainian step {number} contains no Cyrillic text"
                    f" (untranslated?): {step!r}"
                )


def import_exercises(
    conn: sqlite3.Connection,
    *,
    manifest: list[dict],
    dataset: list[dict],
    ua_names: dict[str, str],
    instructions_uk: dict[str, list[str]] | None = None,
    seed_exercises: list[dict] | None = None,
) -> ImportReport:
    """Insert the curated selection. Idempotent; leaves the caller to commit."""
    seed_exercises = EXERCISES if seed_exercises is None else seed_exercises
    # The checked-in translation file is canonical data, not a fallback: a
    # caller that does not supply its own dict gets exactly what ships, and a
    # missing file raises instead of importing English as Ukrainian.
    if instructions_uk is None:
        instructions_uk = load_instruction_translations()
    validate_manifest(manifest, dataset)
    _require_translations(manifest, ua_names)
    validate_instruction_steps(manifest, dataset, instructions_uk, seed_exercises)

    report = ImportReport(selected=len(manifest))
    report.borderline = [
        item["source_id"]
        for item in manifest
        if looks_shoulder_borderline(item["name_en"])
    ]
    dataset_by_id = {row["id"]: row for row in dataset}
    seed_by_english = {ex["legacy_name"].casefold(): ex for ex in seed_exercises}
    existing = {
        row["source_id"]
        for row in conn.execute("SELECT source_id FROM exercises WHERE source_id IS NOT NULL")
    }

    for item in manifest:
        source = dataset_by_id[item["source_id"]]
        secondary = _validate_secondary_muscles(source.get("secondaryMuscles"), item["name_en"])

        if item["source_id"] in existing:
            report.skipped_existing += 1
            english_steps = _snapshot_steps(source, item["name_en"])
            ukrainian_steps = [_clean_step(step) for step in instructions_uk[item["source_id"]]]
            # Same COALESCE treatment as `_enrich_seed_rows`: a row imported before
            # the browsing-metadata or instruction columns existed gains them, a
            # stored value is never overwritten. Without this, re-running the
            # import against a production database (which already holds all 277
            # curated rows) would leave every one of them with NULL level /
            # secondary_muscles / instructions.
            cursor = conn.execute(
                "UPDATE exercises SET level = COALESCE(level, ?),"
                " secondary_muscles = COALESCE(secondary_muscles, ?),"
                " instructions = COALESCE(instructions, ?),"
                " instructions_en = COALESCE(instructions_en, ?)"
                " WHERE source_id = ? AND (level IS NULL OR secondary_muscles IS NULL"
                " OR instructions IS NULL OR instructions_en IS NULL)",
                (
                    source["level"],
                    json.dumps(secondary, ensure_ascii=False),
                    json.dumps(ukrainian_steps, ensure_ascii=False),
                    json.dumps(english_steps, ensure_ascii=False),
                    item["source_id"],
                ),
            )
            report.existing_rows_enriched += cursor.rowcount
            continue

        duplicate = seed_by_english.get(item["name_en"].casefold())
        if duplicate is not None:
            row = conn.execute(
                "SELECT id, name_en FROM exercises WHERE name = ?", (duplicate["name"],)
            ).fetchone()
            if row is not None:
                # Same exercise, different provenance: no second row; the seed row
                # gains the snapshot's English original and browsing metadata and
                # keeps source_id NULL. Execution steps are attached to curated
                # rows only, so a seeded row keeps both instruction columns NULL
                # and the detail screen shows no «Як виконувати» section for it.
                conn.execute(
                    "UPDATE exercises SET name_en = COALESCE(name_en, ?),"
                    " level = COALESCE(level, ?), secondary_muscles = COALESCE(secondary_muscles, ?)"
                    " WHERE id = ?",
                    (
                        item["name_en"],
                        source["level"],
                        json.dumps(secondary, ensure_ascii=False),
                        row["id"],
                    ),
                )
                report.duplicates_reconciled += 1
                continue

        if item.get("curated_set", "strength") == "mobility":
            # D6 pins each stretch's duration range and rest; the strength
            # templates describe repetitions.
            rep_range = item["rep_range"]
            rest_seconds = item["rest_seconds"]
        else:
            template = IMPORT_TEMPLATES[item["type"]]
            rep_range = template["rep_range"]
            rest_seconds = template["rest_seconds"]
        measure = item.get("measure") or "reps"
        english_steps = _snapshot_steps(source, item["name_en"])
        ukrainian_steps = [_clean_step(step) for step in instructions_uk[item["source_id"]]]
        conn.execute(
            "INSERT INTO exercises"
            " (name, name_en, source_id, muscle_group_id, type, equipment,"
            "  rep_range, rest_seconds, shoulder_safe, knee_safe, lower_back_safe,"
            "  elbow_wrist_safe, measure, active, level, secondary_muscles,"
            "  instructions, instructions_en)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?)",
            (
                ua_names[item["source_id"]].strip(),
                item["name_en"],
                item["source_id"],
                item["muscle_group_id"],
                item["type"],
                item["equipment"],
                rep_range,
                rest_seconds,
                0 if item["shoulder_risk"] else 1,
                0 if item.get("knee_risk") else 1,
                0 if item.get("lower_back_risk") else 1,
                0 if item.get("elbow_wrist_risk") else 1,
                measure,
                source["level"],
                json.dumps(secondary, ensure_ascii=False),
                json.dumps(ukrainian_steps, ensure_ascii=False),
                json.dumps(english_steps, ensure_ascii=False),
            ),
        )
        report.added += 1
        if item["shoulder_risk"]:
            report.flagged.append(item["source_id"])

    report.seed_rows_enriched = _enrich_seed_rows(conn, dataset, seed_exercises)
    return report


def _enrich_seed_rows(
    conn: sqlite3.Connection, dataset: list[dict], seed_exercises: list[dict]
) -> int:
    """Give seeded exercises their snapshot identity and browsing metadata.

    Exact name match only. The curator already removed seeded exercises from the
    import selection, so this is where those rows pick up `name_en`, `level` and
    `secondary_muscles`. Idempotent: only NULL values are filled, so a second run
    updates nothing.
    """
    seed_by_english = {ex["legacy_name"].casefold(): ex for ex in seed_exercises}
    enriched = 0
    for row in dataset:
        seed_row = seed_by_english.get(row["name"].casefold())
        if seed_row is None:
            continue
        secondary = _validate_secondary_muscles(row.get("secondaryMuscles"), row["name"])
        cursor = conn.execute(
            "UPDATE exercises SET name_en = COALESCE(name_en, ?),"
            " level = COALESCE(level, ?), secondary_muscles = COALESCE(secondary_muscles, ?)"
            " WHERE name = ? AND (name_en IS NULL OR level IS NULL OR secondary_muscles IS NULL)",
            (
                row["name"],
                row["level"],
                json.dumps(secondary, ensure_ascii=False),
                seed_row["name"],
            ),
        )
        enriched += cursor.rowcount
    return enriched


def render_review(
    review_dir: Path,
    manifest: list[dict],
    ua_names: dict[str, str],
    group_order: list[str] | None = None,
) -> list[Path]:
    """Write the two checked-in review checklists and return their paths."""
    review_dir.mkdir(parents=True, exist_ok=True)
    groups = group_order or [group["id"] for group in MUSCLE_GROUPS]

    names_doc = [
        "# Імпортовані вправи: перевірка українських назв",
        "",
        f"Усього імпортованих вправ: **{len(manifest)}**. "
        "Англійська назва зберігається в полі `name_en`.",
        "",
    ]
    flagged_doc = [
        "# Вправи, потенційно небезпечні для плеча",
        "",
        "Позначені `shoulder_safe = 0`: автоматично у тренування не потрапляють, "
        "але залишаються у бібліотеці й доступні для ручного вибору.",
        "",
    ]
    flagged_rows: list[tuple[str, str, str, str]] = []

    for group in groups:
        rows = sorted(
            (item for item in manifest if item["muscle_group_id"] == group),
            key=lambda item: ua_names[item["source_id"]],
        )
        if not rows:
            continue
        names_doc += [f"## {group} ({len(rows)})", "",
                      "| # | Українська назва | English original | Тип | Обладнання | Плече |",
                      "|---|---|---|---|---|---|"]
        for number, item in enumerate(rows, start=1):
            risk = "ризик" if item["shoulder_risk"] else "ок"
            names_doc.append(
                f"| {number} | {ua_names[item['source_id']]} | {item['name_en']}"
                f" | {item['type']} | {item['equipment']} | {risk} |"
            )
        names_doc.append("")

        for item in rows:
            if item["shoulder_risk"]:
                marker = looks_shoulder_risky(item["name_en"]) or "curated"
                flagged_rows.append(
                    (ua_names[item["source_id"]], item["name_en"], group, marker)
                )

    flagged_doc += [f"Усього позначено: **{len(flagged_rows)}**.", "",
                    "| # | Українська назва | English original | Група | Ознака |",
                    "|---|---|---|---|---|"]
    for number, (name, name_en, group, marker) in enumerate(flagged_rows, start=1):
        flagged_doc.append(f"| {number} | {name} | {name_en} | {group} | {marker} |")
    flagged_doc.append("")

    borderline = [
        item for item in manifest
        if looks_shoulder_borderline(item["name_en"]) and not item["shoulder_risk"]
    ]
    flagged_doc += [
        f"## Спірні: куратор не позначив ({len(borderline)})",
        "",
        "Ці вправи навантажують плече в розтягнутій позиції, але в маніфесті не "
        "позначені. Підтвердіть або позначте їх під час перевірки.",
        "",
        "| # | Українська назва | English original | Група | Ознака |",
        "|---|---|---|---|---|",
    ]
    for number, item in enumerate(borderline, start=1):
        marker = looks_shoulder_borderline(item["name_en"]) or ""
        flagged_doc.append(
            f"| {number} | {ua_names[item['source_id']]} | {item['name_en']}"
            f" | {item['muscle_group_id']} | {marker} |"
        )
    flagged_doc.append("")

    names_path = review_dir / "ua-names.md"
    flagged_path = review_dir / "shoulder-flagged.md"
    names_path.write_text("\n".join(names_doc), encoding="utf-8")
    flagged_path.write_text("\n".join(flagged_doc), encoding="utf-8")
    return [names_path, flagged_path]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import the curated free-exercise-db selection")
    parser.add_argument("--db", default=None, help="database path (default: GYM_DB_PATH)")
    parser.add_argument("--data-dir", default=str(DATA_DIR), help="directory with the vendored data")
    parser.add_argument(
        "--review-dir",
        default=None,
        help="write the Ukrainian-name and shoulder-flagged checklists here, then exit",
    )
    args = parser.parse_args(argv)

    manifest, dataset, ua_names = load_sources(Path(args.data_dir))
    if args.review_dir:
        paths = render_review(Path(args.review_dir), manifest, ua_names)
        print("review written: " + ", ".join(str(path) for path in paths))
        return 0

    instructions_uk = load_instruction_translations(Path(args.data_dir))
    conn = db.connect(args.db)
    try:
        db.init_db(conn)
        report = import_exercises(
            conn,
            manifest=manifest,
            dataset=dataset,
            ua_names=ua_names,
            instructions_uk=instructions_uk,
        )
        conn.commit()
    except (ImportAborted, sqlite3.Error):
        conn.rollback()
        raise
    finally:
        conn.close()
    print(f"import: {report.summary()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
