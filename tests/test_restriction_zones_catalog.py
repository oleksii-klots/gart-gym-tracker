"""2026-12-11-restriction-zones §4: risk_zones on every exercise payload, and the
catalog's four-checkbox risk editor.

The contract under test: the four `*_safe` columns are the stored truth;
`risk_zones` is their derived inverse in the fixed order
``shoulder, knee, lower_back, elbow_wrist`` and appears on every payload path
(catalog list, detail, catalog search, generated draft rows, session rows);
`shoulder_safe` stays and never disagrees with it. A write may speak either
language, but an unknown slug or two contradicting answers are a 422.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from contextlib import closing
from pathlib import Path

import pytest

from conftest import exercises_in, set_language, starter_selection

from backend import catalog_search, db

PROJECT_ROOT = Path(__file__).resolve().parent.parent
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
STYLES_CSS = (PROJECT_ROOT / "static" / "styles.css").read_text(encoding="utf-8")
TEST_JS = PROJECT_ROOT / "tests" / "restriction_zones_catalog.test.js"

ZONES = ["shoulder", "knee", "lower_back", "elbow_wrist"]

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


# ------------------------------------------------------------------ helpers
def _exercise(client, group: str = "quads", index: int = 0) -> dict:
    return exercises_in(client, group)[index]


def _set_zones(client, exercise_id: int, zones: list[str]) -> dict:
    response = client.patch(f"/api/exercises/{exercise_id}", json={"risk_zones": zones})
    assert response.status_code == 200, response.text
    return response.json()


def _create_payload(**overrides) -> dict:
    payload = {
        "name": "Тестова вправа зон",
        "muscle_group_id": "back",
        "type": "isolation",
        "equipment": "cable",
        "rep_range": "10-12",
        "rest_seconds": 60,
    }
    payload.update(overrides)
    return payload


def _case(name: str) -> dict:
    result = subprocess.run(
        ["node", str(TEST_JS), name], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "{}")


# ----------------------------------------------------- payload derivation
def test_risk_zones_are_derived_in_the_fixed_order_from_the_four_flags(client):
    target = _exercise(client)
    listed = _set_zones(client, target["id"], ["elbow_wrist", "shoulder"])
    assert listed["risk_zones"] == ["shoulder", "elbow_wrist"]
    assert listed["shoulder_safe"] is False

    in_list = next(ex for ex in client.get("/api/exercises").json() if ex["id"] == target["id"])
    assert in_list["risk_zones"] == ["shoulder", "elbow_wrist"]

    detail = client.get(f"/api/exercises/{target['id']}").json()
    assert detail["risk_zones"] == ["shoulder", "elbow_wrist"]


@pytest.mark.parametrize("zones", [["shoulder"], ["knee"], ["lower_back"], ["elbow_wrist"], ZONES])
def test_each_zone_subset_round_trips_in_canonical_order(client, zones):
    target = _exercise(client)
    body = _set_zones(client, target["id"], list(reversed(zones)))
    assert body["risk_zones"] == [zone for zone in ZONES if zone in zones]
    assert body["shoulder_safe"] == ("shoulder" not in zones)


def test_a_clean_exercise_carries_an_empty_list_and_a_safe_shoulder(client):
    target = _exercise(client)
    body = _set_zones(client, target["id"], [])
    assert body["risk_zones"] == []
    assert body["shoulder_safe"] is True


def test_shoulder_safe_always_equals_the_shoulder_zone_claim(client):
    for exercise in client.get("/api/exercises").json():
        assert isinstance(exercise["risk_zones"], list), exercise["name"]
        assert exercise["risk_zones"] == [
            zone for zone in ZONES if zone in exercise["risk_zones"]
        ], exercise["name"]
        assert exercise["shoulder_safe"] == ("shoulder" not in exercise["risk_zones"])


def test_catalog_search_results_carry_risk_zones(client):
    target = _exercise(client)
    _set_zones(client, target["id"], ["knee", "lower_back"])
    with closing(db.connect()) as conn:
        rows = catalog_search.query_exercises(conn, {"muscle_group_ids": ["quads"]})
    row = next(item for item in rows if item["id"] == target["id"])
    assert row["risk_zones"] == ["knee", "lower_back"]


def test_generated_draft_rows_carry_risk_zones(client):
    workout = client.post(
        "/api/workouts/generate", json={**starter_selection(client, 1), "seed": 3}
    ).json()
    rows = [ex for group in workout["groups"] for ex in group["exercises"]]
    assert rows, "the generation returned no exercises"
    for row in rows:
        assert isinstance(row["risk_zones"], list), row["name"]
        assert row["shoulder_safe"] == ("shoulder" not in row["risk_zones"])


def test_session_rows_carry_risk_zones(client):
    target = _exercise(client)
    _set_zones(client, target["id"], ["knee", "elbow_wrist"])
    created = client.post(
        "/api/sessions",
        json={"date": "2026-12-11", "exercises": [{"exercise_id": target["id"]}]},
    )
    assert created.status_code == 201, created.text
    row = created.json()["exercises"][0]
    assert row["risk_zones"] == ["knee", "elbow_wrist"]
    assert row["shoulder_safe"] is True

    reread = client.get(f"/api/sessions/{created.json()['id']}").json()
    assert reread["exercises"][0]["risk_zones"] == ["knee", "elbow_wrist"]


# ------------------------------------------------------------- write rules
def test_create_with_two_zones_returns_exactly_them_and_a_safe_shoulder(client):
    created = client.post(
        "/api/exercises", json=_create_payload(risk_zones=["knee", "lower_back"])
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["risk_zones"] == ["knee", "lower_back"]
    assert body["shoulder_safe"] is True

    detail = client.get(f"/api/exercises/{body['id']}").json()
    assert detail["risk_zones"] == ["knee", "lower_back"]


def test_create_with_the_shoulder_zone_makes_shoulder_safe_false(client):
    created = client.post("/api/exercises", json=_create_payload(risk_zones=["shoulder"]))
    assert created.status_code == 201, created.text
    assert created.json()["risk_zones"] == ["shoulder"]
    assert created.json()["shoulder_safe"] is False


def test_the_legacy_shoulder_flag_alone_still_creates_an_exercise(client):
    created = client.post("/api/exercises", json=_create_payload(shoulder_safe=False))
    assert created.status_code == 201, created.text
    assert created.json()["risk_zones"] == ["shoulder"]
    assert created.json()["shoulder_safe"] is False


def test_editing_the_zones_round_trips_and_moves_shoulder_safe(client):
    created = client.post(
        "/api/exercises", json=_create_payload(risk_zones=["knee"])
    ).json()
    body = _set_zones(client, created["id"], ["shoulder", "elbow_wrist"])
    assert body["risk_zones"] == ["shoulder", "elbow_wrist"]
    assert body["shoulder_safe"] is False

    cleared = _set_zones(client, created["id"], [])
    assert cleared["risk_zones"] == []
    assert cleared["shoulder_safe"] is True


def test_a_legacy_shoulder_only_patch_leaves_the_other_zones_alone(client):
    created = client.post(
        "/api/exercises", json=_create_payload(risk_zones=["knee", "lower_back"])
    ).json()
    patched = client.patch(
        f"/api/exercises/{created['id']}", json={"shoulder_safe": False}
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["risk_zones"] == ["shoulder", "knee", "lower_back"]
    assert patched.json()["shoulder_safe"] is False


def test_an_unknown_zone_is_refused_with_422_on_create(client):
    before = len(client.get("/api/exercises", params={"include_inactive": True}).json())
    response = client.post("/api/exercises", json=_create_payload(risk_zones=["neck"]))
    assert response.status_code == 422
    after = len(client.get("/api/exercises", params={"include_inactive": True}).json())
    assert after == before


def test_an_unknown_zone_is_refused_with_422_on_patch_and_writes_nothing(client):
    target = _exercise(client)
    before = _set_zones(client, target["id"], ["knee"])
    response = client.patch(
        f"/api/exercises/{target['id']}", json={"risk_zones": ["knee", "neck"]}
    )
    assert response.status_code == 422
    after = client.get(f"/api/exercises/{target['id']}").json()
    assert after["risk_zones"] == before["risk_zones"] == ["knee"]


def test_a_contradicting_create_is_refused_with_422(client):
    before = len(client.get("/api/exercises", params={"include_inactive": True}).json())
    response = client.post(
        "/api/exercises",
        json=_create_payload(risk_zones=["knee"], shoulder_safe=False),
    )
    assert response.status_code == 422
    assert "Risk flags contradict" in response.text
    after = len(client.get("/api/exercises", params={"include_inactive": True}).json())
    assert after == before

    set_language(client, "uk")
    ukrainian = client.post(
        "/api/exercises",
        json=_create_payload(risk_zones=["knee"], shoulder_safe=False),
    )
    assert ukrainian.status_code == 422
    assert "суперечать" in ukrainian.text


def test_a_contradicting_patch_is_refused_with_422_and_writes_nothing(client):
    created = client.post("/api/exercises", json=_create_payload(risk_zones=["knee"])).json()
    response = client.patch(
        f"/api/exercises/{created['id']}",
        json={"risk_zones": ["shoulder", "knee"], "shoulder_safe": True},
    )
    assert response.status_code == 422
    after = client.get(f"/api/exercises/{created['id']}").json()
    assert after["risk_zones"] == ["knee"]
    assert after["shoulder_safe"] is True


def test_agreeing_representations_are_accepted(client):
    created = client.post(
        "/api/exercises",
        json=_create_payload(risk_zones=["shoulder"], shoulder_safe=False),
    )
    assert created.status_code == 201, created.text
    assert created.json()["risk_zones"] == ["shoulder"]
    assert created.json()["shoulder_safe"] is False


# ---------------------------------------------------------------- frontend
def test_the_catalog_marker_zone_labels_are_the_four_ukrainian_names():
    i18n_js = (PROJECT_ROOT / "static" / "i18n.js").read_text(encoding="utf-8")
    for key, label in (
        ("zone.shoulder", "Плече"),
        ("zone.knee", "Коліно"),
        ("zone.lower_back", "Поперек"),
        ("zone.elbow_wrist", "Лікоть / зап'ястя"),
    ):
        assert f'"{key}": "{label}"' in i18n_js, label
    assert 'ZONE_ORDER = ["shoulder", "knee", "lower_back", "elbow_wrist"]' in APP_JS
    # The marker is informational: a span, never a control with a handler. One
    # builder renders it (#63): the catalog delegates to `riskMarker()`.
    marker = re.search(r"function riskMarker\(exercise, limit = null, className = \"exercise__risk\"\) \{(.*?)\n\}", APP_JS, re.DOTALL)
    assert marker, "riskMarker() is missing"
    assert "<span" in marker.group(1)
    assert "addEventListener" not in marker.group(1)
    assert "disabled" not in marker.group(1)
    assert "function catalogRiskMarker(exercise) {\n  return riskMarker(exercise, null);\n}" in APP_JS


def test_the_catalog_forms_use_the_shared_zone_group_css():
    block = re.search(r"\.catalog-form__zones-grid \{(.*?)\}", STYLES_CSS, re.DOTALL)
    assert block, "the zone group grid is missing"
    assert "grid-template-columns: 1fr 1fr" in block.group(1)


@needs_node
def test_a_catalog_card_names_every_risky_zone():
    case = _case("cardMarker")
    assert "⚠ Коліно, Поперек" in case["name"]
    assert "Ризик для зон: Коліно, Поперек" in case["name"]


@needs_node
def test_the_detail_screen_names_every_risky_zone():
    case = _case("detailMarker")
    assert "⚠ Коліно, Поперек" in case["head"]
    assert "Ризик для зон: Коліно, Поперек" in case["head"]


@needs_node
def test_a_clean_exercise_renders_no_marker_on_the_card_or_the_detail_screen():
    case = _case("cleanExerciseHasNoMarker")
    assert case["card"] is True
    assert case["detail"] is True


@needs_node
def test_the_create_form_renders_the_four_zone_checkboxes_in_order():
    case = _case("createFormZoneGroup")
    assert case["ids"] == [True, True, True, True]
    assert case["labels"] == [True, True, True, True]
    assert case["order"] == sorted(case["order"])
    assert case["checked"] is False  # nothing ticked means safe everywhere


@needs_node
def test_the_settings_panel_mirrors_the_stored_zones_without_a_shoulder_only_box():
    case = _case("configPanelZoneGroup")
    assert case["title"] is True
    assert case["zones"] == [True, True, True, True]
    assert case["kneeChecked"] is True
    assert case["shoulderChecked"] is False
    assert case["shoulderOnlyControl"] is False
    assert case["noOldId"] is True
