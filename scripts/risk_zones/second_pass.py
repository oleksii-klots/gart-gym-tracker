"""Pass B: an independent second derivation of the same three zones.

This module deliberately does **not** import `rules.py` and does not read the same
text: it models the joint load from `muscle_group_id` × `type` × `equipment` plus a
small English movement-family table. Pass A answers "does the name describe this
movement family?"; pass B answers "does this row's group, mechanics and load type
add up to this joint being under load?" The two can therefore disagree — and that
disagreement is the product of the report, not a bug to smooth over.

B is intentionally the coarser pass. A disagreement means the row needs a human
look: A may have flagged a movement B's model considers low-load (isolation leg
extension), or B may have flagged an equipment/type combination A's family list
does not name (Romanian deadlift under `knee`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Signature:
    """One joint-load signature: group/type/equipment filters plus a family regex."""

    id: str
    groups: frozenset[str]
    equipment: frozenset[str] | None
    types: frozenset[str] | None
    keywords: str
    reason: str


LOADED = frozenset({"barbell", "dumbbell", "machine", "cable"})

SECOND_PASS: dict[str, tuple[Signature, ...]] = {
    "knee": (
        Signature(
            "B-knee-loaded-compound",
            groups=frozenset({"quads", "hamstrings_glutes"}),
            equipment=LOADED,
            types=frozenset({"compound"}),
            keywords=r"squat|lunge|step[- ]?up|split|deadlift",
            reason=(
                "Другий прохід: складна вправа нижньої кінцівки з навантаженням, "
                "де коліно згинається під вагою"
            ),
        ),
    ),
    "lower_back": (
        Signature(
            "B-lb-barbell-axial",
            groups=frozenset({"back", "quads", "hamstrings_glutes", "abs"}),
            equipment=frozenset({"barbell"}),
            types=None,
            keywords=(
                r"deadlift|good morning|bent[- ]over.*row|long bar row"
                r"|(?<!lying )\bt[- ]bar\b|squat|hyperextension"
            ),
            reason=(
                "Другий прохід: штанга на плечах або в руках перетворює нахил "
                "чи присід на важіль для поперека"
            ),
        ),
        Signature(
            "B-lb-loaded-axial",
            groups=frozenset({"back", "quads", "hamstrings_glutes", "abs"}),
            equipment=LOADED,
            types=None,
            keywords=(
                r"deadlift|good morning|bent[- ]over.*row|long bar row"
                r"|(?<!lying )\bt[- ]bar\b|hyperextension"
            ),
            reason=(
                "Другий прохід: зовнішній вантаж у нахилі або розгинанні хребта "
                "тримає поперек під навантаженням"
            ),
        ),
        Signature(
            "B-lb-bodyweight-core",
            groups=frozenset({"abs"}),
            equipment=frozenset({"bodyweight"}),
            types=None,
            keywords=r"sit[- ]?up|\bleg raise",
            reason=(
                "Другий прохід: вага тіла у повній амплітуді згинання корпуса "
                "або підйому ніг навантажує поперек"
            ),
        ),
    ),
    "elbow_wrist": (
        Signature(
            "B-ew-barbell-curl",
            groups=frozenset({"biceps"}),
            equipment=frozenset({"barbell"}),
            types=None,
            keywords=r"curl",
            reason=(
                "Другий прохід: штанга фіксує зап'ясток, важіль навантажує лікоть "
                "у крайній точці згинання"
            ),
        ),
        Signature(
            "B-ew-triceps-end-range",
            groups=frozenset({"triceps"}),
            equipment=None,
            types=None,
            keywords=(
                r"skull|french|lying.*extension|lying triceps press"
                r"|overhead.*extension|extension.*overhead|dip|behind the head"
                r"|press to chin"
            ),
            reason=(
                "Другий прохід: розгинання ліктя у розтягнутій або граничній "
                "позиції передає момент на лікоть"
            ),
        ),
        Signature(
            "B-ew-upright-row",
            groups=frozenset({"shoulders"}),
            equipment=None,
            types=None,
            keywords=r"upright row|row to neck",
            reason=(
                "Другий прохід: вертикальна тяга веде лікоть угору під "
                "навантаженням"
            ),
        ),
        Signature(
            "B-ew-pushup-wrist",
            groups=frozenset({"chest"}),
            equipment=frozenset({"bodyweight"}),
            types=None,
            keywords=r"push[- ]?up",
            reason=(
                "Другий прохід: вага тіла на долоні ставить зап'ясток у розгинання"
            ),
        ),
    ),
}

ZONES: tuple[str, ...] = tuple(SECOND_PASS)

_COMPILED: dict[str, tuple[tuple[Signature, re.Pattern[str]], ...]] = {
    zone: tuple((sig, re.compile(sig.keywords, re.IGNORECASE)) for sig in sigs)
    for zone, sigs in SECOND_PASS.items()
}


def movement_text(row: dict) -> str:
    """The English movement text B is allowed to read (names only, not notes)."""
    parts = (row.get("name_en"), row.get("legacy_name"), row.get("name"))
    return " ".join(str(part) for part in parts if part).casefold()


def match(zone: str, row: dict) -> Signature | None:
    """The first signature of `zone` whose filters and keywords all hold."""
    if zone not in _COMPILED:
        raise KeyError(f"unknown risk zone: {zone!r}")
    group = row.get("muscle_group_id")
    equipment = row.get("equipment")
    type_ = row.get("type")
    text = movement_text(row)
    for sig, pattern in _COMPILED[zone]:
        if group not in sig.groups:
            continue
        if sig.equipment is not None and equipment not in sig.equipment:
            continue
        if sig.types is not None and type_ not in sig.types:
            continue
        if pattern.search(text):
            return sig
    return None


def zones_for(row: dict) -> dict[str, Signature | None]:
    """Pass B verdict for every zone it models, in the canonical order."""
    return {zone: match(zone, row) for zone in ZONES}
