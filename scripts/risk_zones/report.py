"""Risk-zone tagging report (OpenSpec `2026-12-11-restriction-zones` §1).

Reads the curated import manifest and the seeded rows, applies two independent
derivations per exercise, computes the numbers and writes:

- ``openspec/changes/2026-12-11-restriction-zones/tagging-report.md``
- ``openspec/changes/2026-12-11-restriction-zones/tagging-report.json``

No database is opened, no schema is touched, nothing under ``data/`` is read. The
only backend modules imported are ``backend.seed`` (the library data) and the pure
selection helpers of ``backend.generator`` (``select_for_group`` and constants) —
neither opens a connection.

Usage:
    python scripts/risk_zones/report.py
    python scripts/risk_zones/report.py --out-dir /tmp/report
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:  # allow `python scripts/risk_zones/report.py`
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.generator import (  # noqa: E402
    CORE_DEFAULT_SOURCE_ID,
    NO_COMPOUND_GROUPS,
    select_for_group,
)
from backend.seed import (  # noqa: E402
    DEFAULT_SETTINGS,
    EXERCISES,
    MUSCLE_GROUPS,
    STARTER_TEMPLATES,
)
from scripts.risk_zones import rules as pass_a  # noqa: E402
from scripts.risk_zones import second_pass as pass_b  # noqa: E402

CHANGE_DIR = PROJECT_ROOT / "openspec" / "changes" / "2026-12-11-restriction-zones"
MANIFEST_PATH = PROJECT_ROOT / "scripts" / "fedb" / "import_manifest.json"
UA_NAMES_PATH = PROJECT_ROOT / "scripts" / "fedb" / "ua_names.json"

ZONE_ORDER = ("shoulder", "knee", "lower_back", "elbow_wrist")
RULE_ZONES = ("knee", "lower_back", "elbow_wrist")
ZONE_NAMES_UK = {
    "shoulder": "Плече",
    "knee": "Коліно",
    "lower_back": "Поперек",
    "elbow_wrist": "Лікоть / зап'ястя",
}
GROUP_NAMES = {group["id"]: group["name"] for group in MUSCLE_GROUPS}
GROUP_ORDER = tuple(group["id"] for group in MUSCLE_GROUPS)

# Every realistic active combination the matrix must cover.
COMBINATIONS: tuple[tuple[str, ...], ...] = (
    ("shoulder",),
    ("knee",),
    ("lower_back",),
    ("elbow_wrist",),
    ("shoulder", "knee", "lower_back", "elbow_wrist"),
    ("shoulder", "knee"),
)
COMBINATION_LABELS = {
    ("shoulder",): "Плече",
    ("knee",): "Коліно",
    ("lower_back",): "Поперек",
    ("elbow_wrist",): "Лікоть / зап'ястя",
    ("shoulder", "knee", "lower_back", "elbow_wrist"): "Усі чотири",
    ("shoulder", "knee"): "Плече + Коліно",
}

# Review scope: the three thin groups (the counts that make the pool fragile).
THIN_GROUPS = ("hamstrings_glutes", "calves", "quads")
REVIEW_LIMIT = 50
TOP_PICK_COUNT = 10
SEED_RUNS = range(10)

REQUIRED_DEPTH = DEFAULT_SETTINGS["per_group_count"] + DEFAULT_SETTINGS["rotation_window"]


class PoolDepthError(RuntimeError):
    """A muscle group would fall below the required active-safe pool depth."""


# --------------------------------------------------------------------------- data


def _manifest_rows() -> list[dict]:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    ua_names = json.loads(UA_NAMES_PATH.read_text(encoding="utf-8"))
    rows = []
    for item in manifest:
        rows.append(
            {
                "key": f"manifest:{item['source_id']}",
                "origin": "manifest",
                "source_id": item["source_id"],
                "name": ua_names[item["source_id"]].strip(),
                "name_en": item["name_en"],
                "legacy_name": None,
                "muscle_group_id": item["muscle_group_id"],
                "type": item["type"],
                "equipment": item["equipment"],
                "notes": None,
                "active": True,
                "shoulder_risk": bool(item["shoulder_risk"]),
            }
        )
    return rows


def _seed_rows() -> list[dict]:
    rows = []
    for exercise in EXERCISES:
        rows.append(
            {
                "key": f"seed:{exercise['legacy_name']}",
                "origin": "seed",
                "source_id": None,
                "name": exercise["name"],
                "name_en": None,
                "legacy_name": exercise["legacy_name"],
                "muscle_group_id": exercise["muscle_group_id"],
                "type": exercise["type"],
                "equipment": exercise["equipment"],
                "notes": exercise["notes"],
                "active": bool(exercise["active"]),
                "shoulder_risk": not bool(exercise["shoulder_safe"]),
            }
        )
    return rows


def load_rows() -> list[dict]:
    """Every exercise the library holds: the curated import plus the seeded pool."""
    rows = _manifest_rows() + _seed_rows()
    manifest_names = {
        row["name_en"].casefold() for row in rows if row["origin"] == "manifest"
    }
    seed_names = {
        row["legacy_name"].casefold() for row in rows if row["origin"] == "seed"
    }
    overlap = manifest_names & seed_names
    if overlap:
        # The importer reconciles exact-name duplicates, so this is data drift and
        # would double-count the pool. Fail loudly rather than pick a side.
        raise RuntimeError(f"manifest/seed duplicate names: {sorted(overlap)}")
    rows.sort(key=lambda row: (GROUP_ORDER.index(row["muscle_group_id"]), row["name"], row["key"]))
    for number, row in enumerate(rows, start=1):
        row["id"] = number
    return rows


# ----------------------------------------------------------------------- passes


def apply_passes(rows: list[dict]) -> None:
    """Attach both passes' verdicts, the conflict flag and the proposed zone list."""
    for row in rows:
        a = pass_a.zones_for(row)
        b = pass_b.zones_for(row)
        row["pass_a"] = {zone: (rule.id if rule else None) for zone, rule in a.items()}
        row["pass_b"] = {zone: (sig.id if sig else None) for zone, sig in b.items()}
        row["pass_a_reason"] = {zone: (rule.reason if rule else None) for zone, rule in a.items()}
        row["pass_b_reason"] = {zone: (sig.reason if sig else None) for zone, sig in b.items()}
        row["conflict_zones"] = [
            zone for zone in RULE_ZONES if bool(row["pass_a"][zone]) != bool(row["pass_b"][zone])
        ]
        row["settled_zones"] = (["shoulder"] if row["shoulder_risk"] else []) + [
            zone for zone in RULE_ZONES if row["pass_a"][zone] and row["pass_b"][zone]
        ]
        # Proposed tagging is the union ("when in doubt, flag"); the settled part is
        # the intersection, every difference is in the review set.
        row["zones"] = (["shoulder"] if row["shoulder_risk"] else []) + [
            zone for zone in RULE_ZONES if row["pass_a"][zone] or row["pass_b"][zone]
        ]


def _short(row: dict, zone: str) -> str:
    """`ок` / `ризик` for one pass verdict, used in the human-readable tables."""
    return "ризик" if row["pass_a"][zone] else "ок"


def _short_b(row: dict, zone: str) -> str:
    return "ризик" if row["pass_b"][zone] else "ок"


# ----------------------------------------------------------------------- matrix


def pool_matrix(rows: list[dict]) -> dict[tuple[str, ...], dict[str, int]]:
    """Active-safe count per group for every realistic combination."""
    matrix: dict[tuple[str, ...], dict[str, int]] = {}
    for combination in COMBINATIONS:
        active = set(combination)
        counts = {group: 0 for group in GROUP_ORDER}
        for row in rows:
            if not row["active"]:
                continue
            if active & set(row["zones"]):
                continue
            counts[row["muscle_group_id"]] += 1
        matrix[combination] = counts
    return matrix


def pool_findings(
    matrix: dict[tuple[str, ...], dict[str, int]], required: int = REQUIRED_DEPTH
) -> list[dict]:
    """Every cell below `required`, as a blocking finding."""
    findings = []
    for combination in COMBINATIONS:
        for group in GROUP_ORDER:
            available = matrix[combination][group]
            if available < required:
                findings.append(
                    {
                        "combination": list(combination),
                        "combination_label": COMBINATION_LABELS[combination],
                        "group": group,
                        "group_name": GROUP_NAMES[group],
                        "available": available,
                        "required": required,
                    }
                )
    return findings


def assert_pool_depth(
    matrix: dict[tuple[str, ...], dict[str, int]], required: int = REQUIRED_DEPTH
) -> None:
    """Raise :class:`PoolDepthError` when any group × combination is too shallow.

    The live report prints its findings instead of raising (`main` decides), but the
    same check must be able to fail loudly: a shallow pool is a user decision, never
    something a script may silently accept. Tests feed a synthetic shallow group
    through this function.
    """
    findings = pool_findings(matrix, required)
    if findings:
        detail = "; ".join(
            f"{finding['group']} / {finding['combination_label']}:"
            f" {finding['available']} < {finding['required']}"
            for finding in findings
        )
        raise PoolDepthError(
            f"pool depth below {required} active safe exercises: {detail}"
        )


# --------------------------------------------------------------- generator picks


def generator_pick_counts(rows: list[dict]) -> tuple[Counter, int]:
    """How often the real selection helper picks each row over templates × seeds.

    Mirrors ``generate_workout`` for a fresh library (empty rotation history): both
    starter templates, seeds 0–9, the shipped settings, the shoulder-safe filter and
    the fixed `abs` default. Uses the generator's own pure `select_for_group` so the
    counts are the generator's, not a lookalike.
    """
    by_group: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_group[row["muscle_group_id"]].append(row)
    for group_rows in by_group.values():
        group_rows.sort(key=lambda row: row["id"])

    core = next(
        row
        for row in rows
        if row["origin"] == "manifest" and row.get("source_id") == CORE_DEFAULT_SOURCE_ID
    )
    settings = dict(DEFAULT_SETTINGS)
    counts: Counter = Counter()
    runs = 0
    for template in STARTER_TEMPLATES:
        for seed in SEED_RUNS:
            rng = random.Random(seed)
            repeats_used = 0
            picked: list[dict] = []
            for entry in template["groups"]:
                group_id = entry["muscle_group_id"]
                count = (
                    entry["exercise_count"]
                    if entry["exercise_count"] is not None
                    else settings["per_group_count"]
                )
                if group_id == "abs":
                    selected = [core]
                    if count > 1:
                        candidates = [
                            row
                            for row in by_group[group_id]
                            if row["id"] != core["id"] and not row["shoulder_risk"]
                        ]
                        extra, repeats_used, _ = select_for_group(
                            candidates,
                            group_id=group_id,
                            group_name=GROUP_NAMES[group_id],
                            count=count - 1,
                            compound_min=0,
                            window_ids=set(),
                            previous_ids=set(),
                            age={},
                            repeats_used=repeats_used,
                            allowed_repeats=settings["allowed_repeats"],
                            rng=rng,
                        )
                        selected = selected + extra
                else:
                    candidates = [
                        row for row in by_group[group_id] if not row["shoulder_risk"]
                    ]
                    selected, repeats_used, _ = select_for_group(
                        candidates,
                        group_id=group_id,
                        group_name=GROUP_NAMES[group_id],
                        count=count,
                        compound_min=(
                            0 if group_id in NO_COMPOUND_GROUPS else settings["compound_min"]
                        ),
                        window_ids=set(),
                        previous_ids=set(),
                        age={},
                        repeats_used=repeats_used,
                        allowed_repeats=settings["allowed_repeats"],
                        rng=rng,
                    )
                picked.extend(selected)
            for row in picked:
                counts[row["key"]] += 1
            runs += 1
    return counts, runs


# ------------------------------------------------------------------ review set


def build_review_set(
    rows: list[dict], pick_counts: Counter, runs: int, matrix: dict
) -> list[dict]:
    """Conflicts + every row of the thin groups + the top generator picks, ≤ 50."""
    by_key = {row["key"]: row for row in rows}
    reasons: dict[str, list[str]] = defaultdict(list)

    for row in rows:
        if row["conflict_zones"]:
            zones = ", ".join(ZONE_NAMES_UK[zone] for zone in row["conflict_zones"])
            reasons[row["key"]].append(f"суперечність між проходами: {zones}")

    for row in rows:
        if row["origin"] == "manifest" and row["muscle_group_id"] in THIN_GROUPS:
            group = row["muscle_group_id"]
            pool = ", ".join(
                f"{ZONE_NAMES_UK[zone]} {matrix[(zone,)][group]}/{REQUIRED_DEPTH}"
                for zone in RULE_ZONES
            )
            reasons[row["key"]].append(
                f"тонка група {GROUP_NAMES[group]}"
                f" ({sum(1 for r in rows if r['origin'] == 'manifest' and r['muscle_group_id'] == group)}"
                f" вправ в імпорті; пул: {pool})"
            )

    ranked = sorted(
        pick_counts.items(), key=lambda item: (-item[1], by_key[item[0]]["name"], item[0])
    )
    top_keys = [key for key, _count in ranked[:TOP_PICK_COUNT]]
    for key in top_keys:
        reasons[key].append(
            f"генератор вибирає найчастіше ({pick_counts[key]} з {runs} прогонів)"
        )

    mandatory_keys = [
        row["key"]
        for row in rows
        if row["conflict_zones"]
        or (row["origin"] == "manifest" and row["muscle_group_id"] in THIN_GROUPS)
    ]
    optional_keys = [key for key in top_keys if key not in mandatory_keys]
    ordered = list(dict.fromkeys(mandatory_keys + optional_keys))
    if len(mandatory_keys) > REVIEW_LIMIT:
        raise RuntimeError(
            f"{len(mandatory_keys)} mandatory review rows exceed the {REVIEW_LIMIT}-row cap"
        )
    ordered = ordered[:REVIEW_LIMIT]

    review = []
    for key in ordered:
        row = by_key[key]
        review.append(
            {
                "key": key,
                "name": row["name"],
                "name_en": row.get("name_en"),
                "group": row["muscle_group_id"],
                "why": reasons[key],
                "pass_a": {zone: _short(row, zone) for zone in RULE_ZONES},
                "pass_b": {zone: _short_b(row, zone) for zone in RULE_ZONES},
                "conflict": bool(row["conflict_zones"]),
                "zones": row["zones"],
                "recommendation": _recommendation(row, reasons[key]),
            }
        )
    return review


def _recommendation(row: dict, why: list[str]) -> str:
    """A short Ukrainian recommendation for one review row."""
    if row["conflict_zones"]:
        zone = row["conflict_zones"][0]
        proposed = zone in row["zones"]
        verdict = "позначити" if proposed else "не позначати"
        return (
            f"Суперечність у зоні «{ZONE_NAMES_UK[zone]}»: правило каже"
            f" «{_short(row, zone)}», другий прохід — «{_short_b(row, zone)}»."
            f" За правилом «коли сумнів — позначай» рекомендую {verdict},"
            " остаточне рішення — за вами."
        )
    if row["zones"]:
        zones = ", ".join(ZONE_NAMES_UK[zone] for zone in row["zones"])
        return (
            f"Обидва проходи згодні: позначити ({zones}). Перевірте, чи є"
            " безпечна заміна у пулі цієї групи."
        )
    return (
        "Обидва проходи не бачать навантаження: не позначати. Якщо вправа"
        " відчувається ризикованою — позначте вручну."
    )


# -------------------------------------------------------------------- assembly


def build_report() -> dict:
    rows = load_rows()
    apply_passes(rows)

    manifest_count = sum(1 for row in rows if row["origin"] == "manifest")
    seed_count = sum(1 for row in rows if row["origin"] == "seed")

    per_group = {}
    for group in GROUP_ORDER:
        group_rows = [row for row in rows if row["muscle_group_id"] == group]
        per_group[group] = {
            "group_name": GROUP_NAMES[group],
            "manifest": sum(1 for row in group_rows if row["origin"] == "manifest"),
            "seed": sum(1 for row in group_rows if row["origin"] == "seed"),
            "total": len(group_rows),
            "flagged": {
                zone: sum(1 for row in group_rows if zone in row["zones"]) for zone in ZONE_ORDER
            },
        }

    matrix = pool_matrix(rows)
    findings = pool_findings(matrix)
    pick_counts, runs = generator_pick_counts(rows)
    review = build_review_set(rows, pick_counts, runs, matrix)

    rows_tagged = {
        zone: sum(1 for row in rows if zone in row["zones"]) for zone in ZONE_ORDER
    }
    conflict_rows = [row for row in rows if row["conflict_zones"]]

    public_rows = []
    for row in rows:
        public_rows.append(
            {
                "key": row["key"],
                "origin": row["origin"],
                "name": row["name"],
                "name_en": row["name_en"],
                "legacy_name": row["legacy_name"],
                "group": row["muscle_group_id"],
                "type": row["type"],
                "equipment": row["equipment"],
                "active": row["active"],
                "shoulder_risk": row["shoulder_risk"],
                "pass_a": row["pass_a"],
                "pass_b": row["pass_b"],
                "pass_a_reason": row["pass_a_reason"],
                "pass_b_reason": row["pass_b_reason"],
                "conflict": bool(row["conflict_zones"]),
                "conflict_zones": row["conflict_zones"],
                "settled_zones": row["settled_zones"],
                "zones": row["zones"],
                "in_review_set": any(item["key"] == row["key"] for item in review),
            }
        )

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "change": "2026-12-11-restriction-zones",
        "zone_order": list(ZONE_ORDER),
        "settings": dict(DEFAULT_SETTINGS),
        "required_depth": REQUIRED_DEPTH,
        "library": {
            "manifest_rows": manifest_count,
            "seed_rows": seed_count,
            "total_rows": len(rows),
        },
        "totals": {
            "rows_tagged": rows_tagged,
            "conflict_rows": len(conflict_rows),
            "conflict_zone_count": sum(len(row["conflict_zones"]) for row in conflict_rows),
            "review_rows": len(review),
            "generator_runs": runs,
        },
        "per_group": per_group,
        "rule_sets": {
            zone: [
                {"id": rule.id, "pattern": rule.pattern, "unless": rule.unless, "reason": rule.reason}
                for rule in pass_a.RULES[zone]
            ]
            for zone in RULE_ZONES
        },
        "second_pass": {
            zone: [
                {
                    "id": sig.id,
                    "groups": sorted(sig.groups),
                    "equipment": sorted(sig.equipment) if sig.equipment else None,
                    "types": sorted(sig.types) if sig.types else None,
                    "keywords": sig.keywords,
                    "reason": sig.reason,
                }
                for sig in pass_b.SECOND_PASS[zone]
            ]
            for zone in RULE_ZONES
        },
        "pool_matrix": {
            COMBINATION_LABELS[combination]: {
                group: count for group, count in matrix[combination].items()
            }
            for combination in COMBINATIONS
        },
        "blocking_pool_findings": findings,
        "conflicts": [
            {"key": row["key"], "name": row["name"], "group": row["muscle_group_id"],
             "zones": row["conflict_zones"]}
            for row in conflict_rows
        ],
        "top_generator_picks": [
            {"key": key, "name": next(row["name"] for row in rows if row["key"] == key),
             "count": count, "runs": runs}
            for key, count in sorted(
                pick_counts.items(),
                key=lambda item: (-item[1], next(r["name"] for r in rows if r["key"] == item[0]), item[0]),
            )[:TOP_PICK_COUNT]
        ],
        "review_set": review,
        "rows": public_rows,
    }


# ----------------------------------------------------------------------- render


def _cell(value: int) -> str:
    if value < REQUIRED_DEPTH:
        return f"**{value} ❌**"
    return str(value)


def render_markdown(data: dict) -> str:
    lines: list[str] = []
    add = lines.append
    totals = data["totals"]
    tagged = totals["rows_tagged"]

    add("# Ризик-зони: звіт про тегування")
    add("")
    add(
        f"OpenSpec `2026-12-11-restriction-zones`, §1. Згенеровано {data['generated_at']}."
        " Жодного запису в базу, жодної міграції: це доказова база для рішення людини."
    )
    add("")
    add(f"Бібліотека: **{data['library']['total_rows']}** вправ"
        f" ({data['library']['manifest_rows']} з імпорту + {data['library']['seed_rows']} сіяних)."
        f" Потрібна глибина пулу: **{data['required_depth']}**"
        f" ({data['settings']['per_group_count']} запитаних + {data['settings']['rotation_window']} вікно ротації).")
    add("")
    add("## Блокуючі знахідки пулу")
    add("")
    findings = data["blocking_pool_findings"]
    if not findings:
        add("Немає: усі клітинки матриці ≥ потрібної глибини.")
    else:
        add("| Група | Активні обмеження | Доступно | Потрібно |")
        add("|---|---|---|---|")
        for finding in findings:
            add(
                f"| {finding['group_name']} (`{finding['group']}`) | {finding['combination_label']}"
                f" | {finding['available']} | {finding['required']} |"
            )
        add("")
        add("Кожен рядок вище — рішення для користувача: додати безпечні варіації до бібліотеки"
            " або свідомо прийняти попередження генератора. Пул не розширюється мовчки.")
    add("")
    add("## 1. Підсумок")
    add("")
    add(f"- Позначено (об'єднання обох проходів): Коліно **{tagged['knee']}**,"
        f" Поперек **{tagged['lower_back']}**, Лікоть/зап'ясток **{tagged['elbow_wrist']}**,"
        f" Плече (наявні кураторські позначки) **{tagged['shoulder']}**.")
    add(f"- Суперечностей: **{totals['conflict_rows']}** рядків"
        f" ({totals['conflict_zone_count']} пар «рядок × зона»). Усі — в наборі для перевірки.")
    add(f"- Набір для перевірки: **{totals['review_rows']}** рядків (ліміт {REVIEW_LIMIT}).")
    add(f"- Прогонів генератора для рейтингу: {totals['generator_runs']}"
        " (2 стартові шаблони × seed 0–9).")
    add("")
    add("## 2. Рядки та позначки за групами")
    add("")
    add("| Група | Імпорт | Сіяні | Усього | Коліно | Поперек | Лікоть/зап'ясток | Плече |")
    add("|---|---|---|---|---|---|---|---|")
    for group in GROUP_ORDER:
        info = data["per_group"][group]
        add(
            f"| {info['group_name']} (`{group}`) | {info['manifest']} | {info['seed']}"
            f" | {info['total']} | {info['flagged']['knee']} | {info['flagged']['lower_back']}"
            f" | {info['flagged']['elbow_wrist']} | {info['flagged']['shoulder']} |"
        )
    add("")
    add("## 3. Матриця глибини пулу")
    add("")
    header = "| Група | " + " | ".join(COMBINATION_LABELS[c] for c in COMBINATIONS) + " |"
    add(header)
    add("|---|" + "---|" * len(COMBINATIONS))
    for group in GROUP_ORDER:
        cells = []
        for combination in COMBINATIONS:
            cells.append(_cell(data["pool_matrix"][COMBINATION_LABELS[combination]][group]))
        add(f"| {data['per_group'][group]['group_name']} (`{group}`) | " + " | ".join(cells) + " |")
    add("")
    add("Клітинка — кількість активних вправ групи, безпечних для всіх активних зон."
        f" **{REQUIRED_DEPTH}** — поріг; менше — блокуюча знахідка вище.")
    add("")
    add("## 4. Правила (прохід A)")
    add("")
    for zone in RULE_ZONES:
        add(f"### {ZONE_NAMES_UK[zone]} (`{zone}`)")
        add("")
        add("| # | Правило | Шаблон | Причина |")
        add("|---|---|---|---|")
        for number, rule in enumerate(data["rule_sets"][zone], start=1):
            unless = f" (крім `{rule['unless']}`)" if rule["unless"] else ""
            pattern = rule["pattern"].replace("|", "\\|")
            add(f"| {number} | `{rule['id']}` | `{pattern}`{unless} | {rule['reason']} |")
        add("")
    add("## 5. Суперечності між проходами")
    add("")
    conflicts = data["conflicts"]
    if not conflicts:
        add("Немає.")
    else:
        add("| Вправа | Група | Зона | A | B |")
        add("|---|---|---|---|---|")
        by_key = {row["key"]: row for row in data["rows"]}
        for conflict in conflicts:
            row = by_key[conflict["key"]]
            for zone in conflict["zones"]:
                add(
                    f"| {row['name']} | `{row['group']}` | {ZONE_NAMES_UK[zone]}"
                    f" | {_mark(row['pass_a'][zone])} | {_mark(row['pass_b'][zone])} |"
                )
    add("")
    add(f"## 6. Набір для перевірки ({totals['review_rows']} рядків)")
    add("")
    add("| # | Вправа | Група | Чому в наборі | A: Коліно / Поперек / Лікоть | B: Коліно / Поперек / Лікоть | Рекомендація |")
    add("|---|---|---|---|---|---|---|")
    for number, item in enumerate(data["review_set"], start=1):
        a = " / ".join(item["pass_a"][zone] for zone in RULE_ZONES)
        b = " / ".join(item["pass_b"][zone] for zone in RULE_ZONES)
        why = "; ".join(item["why"]).replace("|", "\\|")
        add(
            f"| {number} | {item['name']} | `{item['group']}` | {why} | {a} | {b}"
            f" | {item['recommendation']} |"
        )
    add("")
    add("## 7. Позначені вправи за зонами")
    add("")
    for zone in RULE_ZONES:
        add(f"### {ZONE_NAMES_UK[zone]} (`{zone}`)")
        add("")
        flagged = [row for row in data["rows"] if zone in row["zones"]]
        if not flagged:
            add("Немає.")
            add("")
            continue
        add("| Вправа | Група | Прохід A | Прохід B |")
        add("|---|---|---|---|")
        for row in flagged:
            add(
                f"| {row['name']} | `{row['group']}`"
                f" | {_mark(row['pass_a'][zone])}"
                f" | {_mark(row['pass_b'][zone])} |"
            )
        add("")
    add("## 8. Як перечитати")
    add("")
    add("```\n.venv/bin/python scripts/risk_zones/report.py\n```")
    add("")
    add("Правила живуть у `scripts/risk_zones/rules.py`, незалежний другий прохід —"
        " у `scripts/risk_zones/second_pass.py`. Суперечність означає, що два різні"
        " способи міркування про навантаження розійшлися; її вирішує людина, а не скрипт.")
    add("")
    return "\n".join(lines)


def _mark(verdict: str | None) -> str:
    return "ризик" if verdict else "ок"


def write_report(data: dict, out_dir: Path = CHANGE_DIR) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    markdown_path = out_dir / "tagging-report.md"
    json_path = out_dir / "tagging-report.json"
    markdown_path.write_text(render_markdown(data), encoding="utf-8")
    json_path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return markdown_path, json_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the risk-zone tagging report")
    parser.add_argument("--out-dir", default=str(CHANGE_DIR), help="output directory")
    args = parser.parse_args(argv)

    data = build_report()
    markdown_path, json_path = write_report(data, Path(args.out_dir))

    totals = data["totals"]
    print(
        f"rows={data['library']['total_rows']} tagged="
        f"knee:{totals['rows_tagged']['knee']}"
        f" lower_back:{totals['rows_tagged']['lower_back']}"
        f" elbow_wrist:{totals['rows_tagged']['elbow_wrist']}"
        f" conflicts:{totals['conflict_rows']}"
        f" review:{totals['review_rows']}"
        f" blocking_pool_findings:{len(data['blocking_pool_findings'])}"
    )
    print(f"written: {markdown_path}, {json_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
