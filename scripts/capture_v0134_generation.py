"""Capture the v0.1.34 generator's picks for the restriction-zone tests.

`tests/test_restriction_zones_generation.py` compares the empty active set and
the `["shoulder"]` set against real v0.1.34 behaviour. This script produces that
reference by literally running tag `v0.1.34`'s `backend/generator.py` — no
reimplementation — on a database built exactly like `tests/conftest.py`'s
fixture (fresh `db.init_db` plus the imported core default).

Two worlds are recorded for both starter templates over seeds 0–9:

* ``shoulder_filter_on`` — the database as seeded, so v0.1.34's hard
  ``shoulder_safe = 1`` filter is active (the `["shoulder"]` set today);
* ``shoulder_ignored`` — the same database with every ``shoulder_safe`` set to 1,
  which is what the change means by "v0.1.34 with `shoulder_safe` ignored" (the
  empty active set).

It then cross-checks the current generator against both worlds and writes
``tests/fixtures/v0134_generation.json``. Run from the repo root:

    .venv/bin/python scripts/capture_v0134_generation.py
"""

from __future__ import annotations

import importlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FIXTURE = ROOT / "tests" / "fixtures" / "v0134_generation.json"
STARTERS = (0, 1)
SEEDS = tuple(range(10))

# The identity `tests/conftest.py` gives the imported core default.
CORE_DEFAULT = {
    "name": "Скручування",
    "name_en": "Crunches",
    "source_id": "Crunches",
    "muscle_group_id": "abs",
    "type": "isolation",
    "equipment": "bodyweight",
    "rep_range": "12-15",
    "rest_seconds": 60,
}


def build_base_db(path: Path) -> None:
    """A fresh seeded database plus the core default, as the test fixture builds it."""
    from backend import db

    conn = db.connect(path)
    try:
        db.init_db(conn)
        conn.execute(
            "INSERT INTO exercises (name, name_en, source_id, muscle_group_id, type,"
            " equipment, rep_range, rest_seconds, shoulder_safe, active)"
            " SELECT ?, ?, ?, ?, ?, ?, ?, ?, 1, 1"
            " WHERE NOT EXISTS (SELECT 1 FROM exercises WHERE source_id = ?)",
            (
                CORE_DEFAULT["name"],
                CORE_DEFAULT["name_en"],
                CORE_DEFAULT["source_id"],
                CORE_DEFAULT["muscle_group_id"],
                CORE_DEFAULT["type"],
                CORE_DEFAULT["equipment"],
                CORE_DEFAULT["rep_range"],
                CORE_DEFAULT["rest_seconds"],
                CORE_DEFAULT["source_id"],
            ),
        )
        conn.commit()
    finally:
        conn.close()


def load_v0134_generator(tmp: Path):
    """Import tag v0.1.34's generator as a module of its own package."""
    source = subprocess.run(
        ["git", "show", "v0.1.34:backend/generator.py"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    package = tmp / "v0134gen"
    package.mkdir()
    # The module's only relative import is `from .seed import …`; point that name
    # at today's seed module, whose constants and taxonomy are unchanged.
    (package / "__init__.py").write_text(
        "import sys\n"
        "from backend import seed as _seed\n"
        "sys.modules[__name__ + '.seed'] = _seed\n"
    )
    (package / "generator.py").write_text(source)
    sys.path.insert(0, str(tmp))
    return importlib.import_module("v0134gen.generator")


def selection_for(conn, sort_order: int) -> list[dict]:
    """The resolved selection a starter template yields, as the route builds it."""
    template_id = conn.execute(
        "SELECT id FROM workout_templates WHERE sort_order = ?", (sort_order,)
    ).fetchone()["id"]
    rows = conn.execute(
        "SELECT g.muscle_group_id, g.exercise_count, m.name, m.optional"
        " FROM workout_template_groups g"
        " JOIN muscle_groups m ON m.id = g.muscle_group_id"
        " WHERE g.template_id = ? ORDER BY g.position",
        (template_id,),
    ).fetchall()
    return [
        {
            "muscle_group_id": row["muscle_group_id"],
            "muscle_group_name": row["name"],
            "optional": bool(row["optional"]),
            "exercise_count": row["exercise_count"],
        }
        for row in rows
    ]


def picks(payload: dict) -> dict[str, list[int]]:
    return {g["muscle_group_id"]: g["exercise_ids"] for g in payload["groups"]}


def main() -> None:
    tmp = Path(tempfile.mkdtemp())
    db_path = tmp / "base.db"
    previous = os.environ.get("GYM_DB_PATH")
    os.environ["GYM_DB_PATH"] = str(db_path)
    try:
        from backend import db, generator

        build_base_db(db_path)
        base = load_v0134_generator(tmp)

        worlds: dict[str, dict] = {}
        for world in ("shoulder_filter_on", "shoulder_ignored"):
            path = tmp / f"{world}.db"
            shutil.copy(db_path, path)
            conn = db.connect(path)
            try:
                if world == "shoulder_ignored":
                    conn.execute("UPDATE exercises SET shoulder_safe = 1")
                    conn.commit()
                settings = db.get_settings(conn)
                rows: dict[str, dict] = {}
                for sort_order in STARTERS:
                    selection = selection_for(conn, sort_order)
                    for seed in SEEDS:
                        payload = base.generate_workout(
                            conn, selection, settings, seed=seed
                        )
                        rows[f"{sort_order}:{seed}"] = picks(payload)
            finally:
                conn.close()
            worlds[world] = rows

        # Cross-check: today's generator must reproduce v0.1.34 in both worlds.
        for world, restrictions in (
            ("shoulder_filter_on", ["shoulder"]),
            ("shoulder_ignored", []),
        ):
            conn = db.connect(tmp / f"{world}.db")
            try:
                settings = db.get_settings(conn)
                for key, expected in worlds[world].items():
                    sort_order, seed = (int(part) for part in key.split(":"))
                    got = picks(
                        generator.generate_workout(
                            conn,
                            selection_for(conn, sort_order),
                            settings,
                            seed=seed,
                            restrictions=restrictions,
                        )
                    )
                    if got != expected:
                        raise SystemExit(
                            f"{world} {key}: current generator differs from v0.1.34\n"
                            f"  v0.1.34: {expected}\n  current: {got}"
                        )
            finally:
                conn.close()
        print(
            f"current generator matches v0.1.34 in both worlds"
            f" ({len(worlds['shoulder_filter_on'])} cases each)"
        )

        FIXTURE.parent.mkdir(parents=True, exist_ok=True)
        FIXTURE.write_text(
            json.dumps(
                {
                    "_comment": (
                        "Captured from tag v0.1.34 (backend/generator.py) on a"
                        " database built by tests/conftest.py's seeding."
                        " shoulder_filter_on: the seeded library as-is;"
                        " shoulder_ignored: every shoulder_safe forced to 1."
                        " Keys are '<starter sort_order>:<seed>'."
                    ),
                    "generated_by": "git show v0.1.34:backend/generator.py",
                    "starters": list(STARTERS),
                    "seeds": list(SEEDS),
                    **worlds,
                },
                ensure_ascii=False,
                indent=1,
                sort_keys=True,
            )
            + "\n"
        )
        print(f"wrote {FIXTURE.relative_to(ROOT)}")
    finally:
        if previous is None:
            os.environ.pop("GYM_DB_PATH", None)
        else:
            os.environ["GYM_DB_PATH"] = previous
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
