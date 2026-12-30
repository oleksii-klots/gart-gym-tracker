"""Pass A: curated risk-zone rules over the exercise text.

One ordered rule list per new zone (`knee`, `lower_back`, `elbow_wrist`). A rule is
a regex over the row's combined text — Ukrainian name, legacy English name, English
original name, `type`, `equipment`, and `notes` — plus a short Ukrainian reason.
The first matching rule in a zone's list wins, so the report names one reason per
flagged exercise instead of a pile of overlapping matches.

`shoulder` is not re-derived here: it keeps its existing curated truth
(`shoulder_safe` in `backend/seed.py`, `shoulder_risk` in the import manifest).

The lists follow the movement families named in issue #53. They deliberately err
toward flagging: a false "risky" only costs an auto-selection, a false "safe" puts
a loaded movement into the session on the day the joint hurts. The pool-depth
matrix in `report.py` bounds the cost of that choice instead of the rules hiding it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    """One ordered rule: `pattern`, optional `unless` escape hatch, Ukrainian reason."""

    id: str
    pattern: str
    reason: str
    unless: str | None = None


# --- Коліно: глибоке/важке згинання коліна та зсув -------------------------
# Priority: the most specific family first (`split squat` before `squat`).
KNEE_RULES: tuple[Rule, ...] = (
    Rule(
        "knee-split-squat",
        r"\bsplit[- ]squat",
        "Спліт-присід: глибоке згинання коліна під навантаженням",
    ),
    Rule(
        "knee-lunge",
        r"\blunge",
        "Випад: глибоке згинання коліна під навантаженням",
    ),
    Rule(
        "knee-step-up",
        r"\bstep[- ]?ups?\b",
        "Зашагування на платформу: навантаження на коліно",
    ),
    Rule(
        "knee-leg-extension",
        r"\bleg extension",
        "Розгинання ніг: ізольоване навантаження на коліно",
    ),
    Rule(
        "knee-squat",
        r"\bsquats?\b",
        "Присідання: глибоке згинання коліна під осьовим навантаженням",
    ),
)

# --- Поперек: осьове згинання та зсув --------------------------------------
LOWER_BACK_RULES: tuple[Rule, ...] = (
    Rule(
        "lb-deadlift",
        r"\bdeadlift",
        "Тяга (станова / румунська / на прямих ногах): осьове згинання поперека",
    ),
    Rule(
        "lb-good-morning",
        r"good morning",
        "Нахили зі штангою (good morning): осьове згинання поперека",
    ),
    Rule(
        "lb-bent-over-row",
        r"bent[- ]over.*\brows?\b|long bar row",
        "Тяга в нахилі без опори: статичне навантаження на поперек",
    ),
    Rule(
        "lb-t-bar",
        r"\bt[- ]bar\b",
        "Тяга T-грифа без опори: осьове згинання поперека",
        unless=r"lying|bench|supported",
    ),
    Rule(
        "lb-back-squat",
        r"(barbell|back)[- ]squats?|stance squats?",
        "Присідання зі штангою: осьове навантаження на поперек",
    ),
    Rule(
        "lb-hyperextension",
        r"hyperextension",
        "Гіперекстензія: розгинання поперека під навантаженням",
    ),
    Rule(
        "lb-sit-up-leg-raise",
        r"sit[- ]?ups?|\bleg raise",
        "Повне згинання корпуса або підйом ніг: навантаження на поперек",
    ),
)

# --- Лікоть / зап'ястя: обертальний момент на розгинання -------------------
ELBOW_WRIST_RULES: tuple[Rule, ...] = (
    Rule(
        "ew-skull-french",
        r"skull crush|french press"
        r"|lying (close-grip )?(barbell |dumbbell )?(triceps|tricep) (extension|press)"
        r"|lying triceps press",
        "Розгинання рук лежачи (французький жим): навантаження на лікоть",
    ),
    Rule(
        "ew-dip",
        r"\bdips?\b",
        "Віджимання на брусах або від лави: глибоке згинання ліктя під вагою тіла",
    ),
    Rule(
        "ew-upright-row",
        r"\bupright row|row to neck",
        "Тяга до підборіддя: навантаження на лікоть і зап'ясток",
    ),
    Rule(
        "ew-overhead-extension",
        r"(overhead|over head).*extension|extension.*(overhead|over head)",
        "Розгинання рук над головою: навантаження на лікоть у розтягнутій позиції",
    ),
    Rule(
        "ew-straight-bar-curl",
        r"curl.*\bbarbell\b|\bbarbell\b.*curl",
        "Згинання рук зі штангою (прямий гриф): навантаження на зап'ясток і лікоть",
        unless=r"\bez\b|e-z",
    ),
    Rule(
        "ew-push-up",
        r"\bpush[- ]?ups?\b",
        "Віджимання: розгинання зап'ястка під вагою тіла",
    ),
)

RULES: dict[str, tuple[Rule, ...]] = {
    "knee": KNEE_RULES,
    "lower_back": LOWER_BACK_RULES,
    "elbow_wrist": ELBOW_WRIST_RULES,
}

ZONES: tuple[str, ...] = tuple(RULES)

# Compiled once at import: a broken pattern fails the import, not a later run.
_COMPILED: dict[str, tuple[tuple[Rule, re.Pattern[str], re.Pattern[str] | None], ...]] = {
    zone: tuple(
        (
            rule,
            re.compile(rule.pattern, re.IGNORECASE),
            re.compile(rule.unless, re.IGNORECASE) if rule.unless else None,
        )
        for rule in rules
    )
    for zone, rules in RULES.items()
}


def build_text(row: dict) -> str:
    """The searchable text of one exercise row (all pattern inputs, lower-cased)."""
    parts = (
        row.get("name"),
        row.get("legacy_name"),
        row.get("name_en"),
        row.get("type"),
        row.get("equipment"),
        row.get("notes"),
    )
    return " ".join(str(part) for part in parts if part).casefold()


def match(zone: str, row: dict) -> Rule | None:
    """The first rule of `zone` that matches `row`, or None."""
    if zone not in _COMPILED:
        raise KeyError(f"unknown risk zone: {zone!r}")
    text = build_text(row)
    for rule, pattern, unless in _COMPILED[zone]:
        if pattern.search(text) and not (unless and unless.search(text)):
            return rule
    return None


def zones_for(row: dict) -> dict[str, Rule | None]:
    """Pass A verdict for every rule-backed zone, in the canonical order."""
    return {zone: match(zone, row) for zone in ZONES}
