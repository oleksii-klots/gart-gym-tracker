"""The four restriction zones as an exercise payload spells them.

The stored truth is the four ``*_safe`` columns; every payload exposes their
inverse, ``risk_zones``, in the fixed order the API contract publishes
(``shoulder, knee, lower_back, elbow_wrist``). One derivation for every surface
that ships an exercise — the catalog list and detail, catalog search, generated
draft rows, swap results and session rows — so the order and the meaning can
never drift between them.

`shoulder_safe` stays in every payload for compatibility; it is the same
`shoulder` flag seen from the other side, driven by this list.
"""

from __future__ import annotations

from .seed import RESTRICTION_ZONES, RESTRICTION_ZONE_SAFE_COLUMNS


def risk_zones(row) -> list[str]:
    """The zones an exercise row is flagged for, in the canonical order.

    A row that is safe everywhere yields an empty list. A row missing one of the
    four flag columns raises `KeyError`: a payload must never silently pretend
    an exercise is safe for a zone the query did not select.
    """
    return [
        zone
        for zone in RESTRICTION_ZONES
        if row[RESTRICTION_ZONE_SAFE_COLUMNS[zone]] == 0
    ]
