"""Risk-zone rules and the §1 tagging report: patterns, independence, pool depth."""

from __future__ import annotations

import ast
import json
import re
import sqlite3
from pathlib import Path

import pytest

from scripts.risk_zones import report, rules, second_pass

RISK_ZONE_DIR = Path(report.__file__).resolve().parent
FOUR_SLUGS = {"shoulder", "knee", "lower_back", "elbow_wrist"}


@pytest.fixture(scope="module")
def built_report():
    """One report run shared by the read-only assertions (no DB, no writes)."""
    return report.build_report()


def test_every_rule_pattern_compiles():
    for zone, zone_rules in rules.RULES.items():
        assert zone_rules, f"{zone} has no rules"
        for rule in zone_rules:
            re.compile(rule.pattern, re.IGNORECASE)
            if rule.unless:
                re.compile(rule.unless, re.IGNORECASE)
    for zone, signatures in second_pass.SECOND_PASS.items():
        assert signatures, f"{zone} has no signatures"
        for signature in signatures:
            re.compile(signature.keywords, re.IGNORECASE)


def test_only_the_four_zone_slugs_can_be_produced(built_report):
    assert set(rules.ZONES) == {"knee", "lower_back", "elbow_wrist"}
    assert set(second_pass.ZONES) == set(rules.ZONES)
    assert set(report.ZONE_ORDER) == FOUR_SLUGS
    for row in built_report["rows"]:
        assert set(row["zones"]) <= FOUR_SLUGS
        assert set(row["settled_zones"]) <= FOUR_SLUGS
        assert set(row["conflict_zones"]) <= set(rules.ZONES)


def test_second_pass_does_not_import_the_rule_list():
    tree = ast.parse((RISK_ZONE_DIR / "second_pass.py").read_text(encoding="utf-8"))
    imported: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.append(node.module or "")
    assert not any("rules" in name for name in imported)


def test_risk_zone_modules_never_open_a_database(monkeypatch):
    # The report module must not even mention sqlite3; the generator helpers it
    # imports are pure. Prove the whole run works with connect() booby-trapped.
    for path in sorted(RISK_ZONE_DIR.glob("*.py")):
        assert "sqlite3" not in path.read_text(encoding="utf-8"), path.name

    def _forbidden_connect(*args, **kwargs):
        raise AssertionError("report must not open a database")

    monkeypatch.setattr(sqlite3, "connect", _forbidden_connect)
    data = report.build_report()
    assert data["library"]["total_rows"] == 365


def test_report_library_matches_the_curated_import(built_report):
    library = built_report["library"]
    assert library["manifest_rows"] == 296
    assert library["seed_rows"] == 69
    assert library["total_rows"] == 365
    per_group = built_report["per_group"]
    assert per_group["quads"]["manifest"] == 23
    assert per_group["hamstrings_glutes"]["manifest"] == 7
    assert per_group["calves"]["manifest"] == 6
    assert per_group["warmup"]["manifest"] == 13


def test_pool_matrix_has_no_blocking_cell_after_the_three_safe_quads_rows(built_report):
    """§2/§3 acceptance: no training-group cell blocks the change.

    The optional `forearms` pool is one-slot (four seeded grip rows) and sits below
    `REQUIRED_DEPTH` by design; `warmup` left the shallow set once the sixteen
    mobility rows landed. The shallow group is named exactly instead of filtered
    away, so a third shallow group cannot hide behind it.
    """
    findings = built_report["blocking_pool_findings"]
    assert {finding["group"] for finding in findings} == {"forearms"}
    assert [
        finding
        for finding in findings
        if finding["group"] not in {"forearms"}
    ] == []
    matrix = built_report["pool_matrix"]
    assert matrix["Коліно"]["quads"] == report.REQUIRED_DEPTH == 6
    assert matrix["Усі чотири"]["quads"] == 6
    assert matrix["Плече + Коліно"]["quads"] == 6


def test_pool_depth_check_fails_loudly_when_a_group_is_too_shallow():
    matrix = {
        combination: {group: 10 for group in report.GROUP_ORDER}
        for combination in report.COMBINATIONS
    }
    matrix[("knee",)]["quads"] = 2  # one synthetic shallow cell

    findings = report.pool_findings(matrix)
    assert [(f["group"], f["available"], f["required"]) for f in findings] == [
        ("quads", 2, report.REQUIRED_DEPTH)
    ]
    with pytest.raises(report.PoolDepthError) as error:
        report.assert_pool_depth(matrix)
    message = str(error.value)
    assert "quads" in message
    assert "2 < 6" in message


def test_review_set_holds_every_conflict_and_shallow_group_row(built_report):
    rows = built_report["rows"]
    review_keys = {item["key"] for item in built_report["review_set"]}
    assert built_report["totals"]["review_rows"] <= report.REVIEW_LIMIT

    for row in rows:
        if row["conflict"]:
            assert row["key"] in review_keys, row["name"]
        if row["origin"] == "manifest" and row["group"] in report.THIN_GROUPS:
            assert row["key"] in review_keys, row["name"]

    top_keys = {item["key"] for item in built_report["top_generator_picks"]}
    assert len(top_keys) == report.TOP_PICK_COUNT

    # The review set is the mandatory rows (conflicts + every row of the thin
    # groups) followed by the generator picks, capped at REVIEW_LIMIT. On the
    # 365-row library the mandatory rows already fill most of the cap, so the
    # tail of the picks falls out — the exact surviving set is named here.
    mandatory = [
        row["key"]
        for row in rows
        if row["conflict_zones"]
        or (row["origin"] == "manifest" and row["group"] in report.THIN_GROUPS)
    ]
    assert len(mandatory) <= report.REVIEW_LIMIT
    optional = [
        item["key"]
        for item in built_report["top_generator_picks"]
        if item["key"] not in set(mandatory)
    ]
    room = report.REVIEW_LIMIT - len(mandatory)
    assert review_keys == set(mandatory) | set(optional[:room])


def test_report_json_is_deterministic_apart_from_generated_at(built_report):
    first = dict(built_report)
    second = report.build_report()
    first.pop("generated_at")
    second.pop("generated_at")
    assert json.dumps(first, sort_keys=True, ensure_ascii=False) == json.dumps(
        second, sort_keys=True, ensure_ascii=False
    )
