"""ai-active-zones (§1–§6): the AI reads the stored active restriction set.

The contracts named here are the ones the user experiences:

* one helper reads `settings.active_restrictions` per request and drops any
  stored value that is not one of the four real zone ids;
* alternatives are the same muscle group, active, and safe for **every** active
  zone — and with no zone active there is no risk predicate at all;
* the prompt states the exercise's real `risk_zones` and builds its injury
  sentence from the active set, so the hardcoded rotator-cuff sentence is gone
  and a user with no restriction carries no injury sentence;
* `shoulder_safety` is an alias of `safety`, normalized in one place, and an
  unknown mode is still a 422;
* catalog intent search filters on `safe_zones` (the model's zones unioned with
  the stored set) and reports the effective list;
* the coach chip names the active zones and sends `safety`.

The DOM-free chip cases live in `tests/ai_active_zones.test.js`; each pytest
test below is named after the rule it proves.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from contextlib import closing
from pathlib import Path

import pytest

from backend import ai, db, main
from backend.seed import RESTRICTION_ZONE_NAMES, RESTRICTION_ZONES

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TEST_JS = PROJECT_ROOT / "tests" / "ai_active_zones.test.js"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

AI_VARS = (
    ai.PROVIDER_VAR,
    ai.BASE_URL_VAR,
    ai.MODEL_VAR,
    ai.API_KEY_VAR,
    ai.TIMEOUT_VAR,
    ai.TEMPERATURE_VAR,
)


@pytest.fixture(autouse=True)
def isolated_ai_environment(monkeypatch):
    """Every test starts unconfigured; each one configures what it needs."""
    for name in AI_VARS:
        monkeypatch.delenv(name, raising=False)


def configure(monkeypatch, **overrides):
    values = {
        ai.PROVIDER_VAR: "ollama",
        ai.BASE_URL_VAR: "http://ai.internal:11434/v1",
        ai.MODEL_VAR: "llama3.1:8b",
        ai.API_KEY_VAR: "super-secret-key",
    }
    values.update(overrides)
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    return values


def _set_restrictions(client, zones: list[str]) -> list[str]:
    response = client.put("/api/restrictions", json={"restrictions": zones})
    assert response.status_code == 200, response.text
    return response.json()["restrictions"]


def _catalog(client) -> dict[int, dict]:
    return {row["id"]: row for row in client.get("/api/exercises").json()}


def _group_ids(client, group: str) -> list[int]:
    response = client.get("/api/exercises", params={"group": group})
    assert response.status_code == 200, response.text
    return [row["id"] for row in response.json()]


def _flag_zone(client, group: str, zone: str) -> None:
    """Mark every active exercise of one group risky for `zone`."""
    column = {
        "shoulder": "shoulder_safe",
        "knee": "knee_safe",
        "lower_back": "lower_back_safe",
        "elbow_wrist": "elbow_wrist_safe",
    }[zone]
    with closing(db.connect()) as conn:
        conn.execute(
            f"UPDATE exercises SET {column} = 0 WHERE muscle_group_id = ? AND active = 1",
            (group,),
        )
        conn.commit()


def _coach(client, monkeypatch, exercise_id: int, **payload):
    """One coaching request with the provider replaced by a capture stub."""
    configure(monkeypatch)
    captured = {}

    def fake_coach_answer(config, messages, *, transport=None):
        captured["messages"] = messages
        return {
            "answer": "Ок",
            "suggested_exercise_ids": payload.pop("suggested", []),
        }

    monkeypatch.setattr(ai, "coach_answer", fake_coach_answer)
    response = client.post(
        "/api/ai/exercise-coach", json={"exercise_id": exercise_id, **payload}
    )
    prompt = ""
    if "messages" in captured:
        prompt = "\n".join(message["content"] for message in captured["messages"])
    return response, prompt


def _catalog_search(client, monkeypatch, criteria: dict, query: str = "щось безпечне"):
    """One intent search with the model replaced by a fixed criteria object."""
    configure(monkeypatch)

    def fake_answer(config, messages, *, transport=None):
        return {"criteria": criteria, "explanation": "Шукаю за запитом."}

    monkeypatch.setattr(ai, "catalog_search_answer", fake_answer)
    return client.post("/api/ai/catalog-search", json={"query": query})


def _case(name: str) -> dict:
    result = subprocess.run([str("node"), str(TEST_JS), name], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "{}")


# ------------------------------------------------------------------ §1 the set
def test_the_active_set_helper_drops_stored_values_that_are_not_real_zone_ids(
    client, monkeypatch
):
    monkeypatch.setattr(
        db,
        "get_settings",
        lambda _conn: {"active_restrictions": ["lower_back", "neck", "knee", "knee", 7]},
    )
    with closing(db.connect()) as conn:
        assert main._active_zones(conn) == ["knee", "lower_back"]


def test_the_active_set_helper_reads_the_stored_set_in_the_canonical_order(client):
    # Stored order is not the payload order; the helper always answers canonical.
    _set_restrictions(client, ["lower_back", "shoulder"])
    with closing(db.connect()) as conn:
        assert main._active_zones(conn) == ["shoulder", "lower_back"]


# -------------------------------------------------------- §2 alternatives
def test_alternatives_exclude_every_id_risky_for_a_stored_zone(
    client, exercises, monkeypatch
):
    _set_restrictions(client, ["knee"])
    target = exercises[("quads", "Жим ногами")]
    catalog = _catalog(client)
    quad_ids = _group_ids(client, "quads")
    knee_risky = {
        exercise_id
        for exercise_id, row in catalog.items()
        if "knee" in row["risk_zones"]
    }
    assert knee_risky, "the seeded catalog carries knee-risky rows"

    response, prompt = _coach(
        client, monkeypatch, target["id"], mode="alternatives", suggested=quad_ids
    )
    assert response.status_code == 200
    suggested = response.json()["suggested_exercise_ids"]
    assert suggested, "the quads pool keeps safe alternatives with «Коліно» active"
    assert not knee_risky & set(suggested)
    for exercise_id in suggested:
        assert catalog[exercise_id]["muscle_group_id"] == "quads"
        assert "knee" not in catalog[exercise_id]["risk_zones"]
    # The prompt's allowed list is the same set: the model cannot name a row the
    # endpoint would drop.
    for exercise_id in knee_risky & set(quad_ids):
        assert f"id={exercise_id}:" not in prompt


def test_alternatives_allow_knee_risky_ids_back_when_no_zone_is_stored(
    client, exercises, monkeypatch
):
    _set_restrictions(client, [])
    target = exercises[("quads", "Жим ногами")]
    catalog = _catalog(client)
    quad_ids = _group_ids(client, "quads")
    knee_risky = {
        exercise_id
        for exercise_id, row in catalog.items()
        if exercise_id in quad_ids and "knee" in row["risk_zones"]
    }
    assert knee_risky

    response, _prompt = _coach(
        client, monkeypatch, target["id"], mode="alternatives", suggested=quad_ids
    )
    assert response.status_code == 200
    # No active zone means no risk predicate at all: the previously excluded ids
    # are allowed again.
    assert knee_risky <= set(response.json()["suggested_exercise_ids"])


def test_a_group_where_every_member_is_risky_answers_200_with_an_empty_list(
    client, exercises, monkeypatch
):
    _set_restrictions(client, ["knee"])
    _flag_zone(client, "calves", "knee")
    target = exercises[("calves", "Підйом на носки стоячи")]
    calf_ids = _group_ids(client, "calves")
    assert calf_ids

    response, prompt = _coach(
        client, monkeypatch, target["id"], mode="alternatives", suggested=calf_ids
    )
    assert response.status_code == 200
    assert response.json()["suggested_exercise_ids"] == []
    assert response.json()["answer"] == "Ок"
    assert "no allowed exercise is available" in prompt


# ------------------------------------------------------------- §3 the prompt
def test_the_prompt_names_the_active_zones_and_drops_the_shoulder_only_sentence(
    client, exercises, monkeypatch
):
    _set_restrictions(client, ["knee"])
    target = exercises[("quads", "Присідання зі штангою")]

    response, prompt = _coach(client, monkeypatch, target["id"], mode="safety")
    assert response.status_code == 200
    assert "The user has active restrictions: Knee" in prompt
    assert "Shoulder" not in prompt
    assert "rotator-cuff" not in prompt
    assert "обертальної манжети" not in prompt
    # The exercise's real zones, both of them, in the canonical order.
    assert "Risk zones: Knee, Lower back" in prompt


def test_a_zone_free_exercise_states_that_it_has_no_risk_zones(
    client, exercises, monkeypatch
):
    _set_restrictions(client, [])
    target = exercises[("quads", "Жим ногами")]

    _response, prompt = _coach(client, monkeypatch, target["id"], mode="cues")
    assert "Risk zones: none" in prompt


def test_no_active_zone_means_no_injury_sentence_in_the_prompt(
    client, exercises, monkeypatch
):
    _set_restrictions(client, [])
    target = exercises[("quads", "Жим ногами")]

    _response, prompt = _coach(client, monkeypatch, target["id"], mode="safety")
    assert "активні обмеження" not in prompt
    assert "active restrictions" not in prompt
    assert "rotator-cuff" not in prompt


def test_the_legacy_mode_name_builds_the_same_prompt_as_safety(
    client, exercises, monkeypatch
):
    _set_restrictions(client, ["knee", "lower_back"])
    target = exercises[("quads", "Жим ногами")]

    _first, safety_prompt = _coach(client, monkeypatch, target["id"], mode="safety")
    _second, legacy_prompt = _coach(
        client, monkeypatch, target["id"], mode="shoulder_safety"
    )
    assert safety_prompt
    assert legacy_prompt == safety_prompt


def test_the_legacy_mode_name_is_normalized_to_safety(monkeypatch):
    assert ai.normalize_mode("shoulder_safety") == "safety"
    assert ai.normalize_mode("safety") == "safety"
    assert ai.normalize_mode("cues") == "cues"
    assert ai.normalize_mode(None) is None
    assert ai.MODES == ("cues", "safety", "alternatives")


def test_an_unknown_mode_is_still_a_422(client, exercises, monkeypatch):
    configure(monkeypatch)
    target = exercises[("quads", "Жим ногами")]
    response = client.post(
        "/api/ai/exercise-coach",
        json={"exercise_id": target["id"], "mode": "shoulder_safety_plus"},
    )
    assert response.status_code == 422


# ------------------------------------------------- §4 catalog intent search
def test_a_knee_intent_search_returns_no_knee_risky_row_and_reports_the_zone(
    client, monkeypatch
):
    _set_restrictions(client, ["knee"])
    response = _catalog_search(
        client, monkeypatch, {"safe_zones": ["knee"]}, query="безпечні для коліна"
    )
    assert response.status_code == 200
    body = response.json()
    assert "knee" in body["criteria"]["safe_zones"]
    assert body["exercises"]
    for exercise in body["exercises"]:
        assert "knee" not in exercise["risk_zones"], exercise["name"]


def test_a_stored_back_restriction_filters_a_neutral_catalog_query(
    client, monkeypatch
):
    _set_restrictions(client, ["lower_back"])
    response = _catalog_search(client, monkeypatch, {}, query="тяга на спину")
    assert response.status_code == 200
    body = response.json()
    assert body["criteria"]["safe_zones"] == ["lower_back"]
    assert body["exercises"]
    for exercise in body["exercises"]:
        assert "lower_back" not in exercise["risk_zones"], exercise["name"]


def test_no_stored_zone_and_no_safety_intent_keep_risky_rows_in_the_result(
    client, monkeypatch
):
    _set_restrictions(client, [])
    response = _catalog_search(
        client, monkeypatch, {"muscle_group_ids": ["quads"]}, query="присідання"
    )
    assert response.status_code == 200
    body = response.json()
    assert body["criteria"]["safe_zones"] == []
    risky = [row for row in body["exercises"] if row["risk_zones"]]
    assert risky, "with nothing active the risky rows stay in the result set"


def test_the_effective_zone_list_unions_the_model_and_the_stored_set(
    client, monkeypatch
):
    _set_restrictions(client, ["lower_back"])
    response = _catalog_search(
        client, monkeypatch, {"safe_zones": ["knee", "lower_back"]}, query="безпечні"
    )
    assert response.status_code == 200
    assert response.json()["criteria"]["safe_zones"] == ["knee", "lower_back"]


def test_a_fully_filtered_catalog_query_answers_200_with_an_empty_list(
    client, monkeypatch
):
    # The only barbell quads row is «Присідання зі штангою», which is knee-risky:
    # the effective set excludes every match and the answer is still a 200.
    _set_restrictions(client, ["knee"])
    response = _catalog_search(
        client,
        monkeypatch,
        {"muscle_group_ids": ["quads"], "include_equipment": ["barbell"]},
        query="присідання зі штангою",
    )
    assert response.status_code == 200
    body = response.json()
    assert body["exercises"] == []
    assert body["explanation"] == "Шукаю за запитом."
    assert body["criteria"]["safe_zones"] == ["knee"]


# ------------------------------------------------------------- §6 boundaries
def test_a_stored_zone_never_reaches_the_steering_prompt(client, monkeypatch):
    configure(monkeypatch)
    _set_restrictions(client, ["knee"])
    captured = {}

    def fake_steer_answer(config, messages, *, transport=None):
        captured["messages"] = messages
        return {"overrides": {}, "unachievable": []}

    monkeypatch.setattr(ai, "steer_answer", fake_steer_answer)
    response = client.post(
        "/api/ai/workout-steer",
        json={"groups": [{"muscle_group_id": "chest"}], "request": "без штанги"},
    )
    assert response.status_code == 200
    prompt = "\n".join(message["content"] for message in captured["messages"])
    assert "Коліно" not in prompt
    assert "Knee" not in prompt
    assert "активні обмеження" not in prompt
    assert "active restrictions" not in prompt


# ---------------------------------------------------------------- §5 the chip
@needs_node
def test_the_safety_chip_names_the_active_zones_in_the_canonical_order():
    case = _case("safetyChipNamesTheActiveZonesInTheFixedOrder")
    assert case["kneeAndBack"]["label"] == "🛡️ Безпека: Коліно, Поперек"
    assert case["everything"]["label"].startswith(
        "🛡️ Безпека: Плече, Коліно, Поперек, "
    )
    assert "зап" in case["everything"]["label"]
    for variant in (case["kneeAndBack"], case["everything"]):
        assert variant["modes"] == ["cues", "safety", "alternatives"]
        assert variant["glyphs"] == 2  # the single shield glyph (plus its VS16)


@needs_node
def test_the_safety_chip_reads_neutral_when_no_zone_is_active():
    case = _case("safetyChipIsNeutralWithoutAnActiveZone")
    assert case["empty"]["label"] == "🛡️ Безпека"
    assert case["unknown"]["label"] == "🛡️ Безпека"
    assert case["shoulderOnly"]["label"] == "🛡️ Безпека: Плече"
    for variant in case.values():
        assert variant["glyphs"] == 2


@needs_node
def test_the_safety_chip_sends_the_safety_mode():
    case = _case("safetyChipSendsTheSafetyMode")
    assert case == {"handled": True, "mode": "safety", "exerciseId": 3, "posts": 1}


# --------------------------------------------------------------- §3 the text
def test_the_rotator_cuff_sentence_survives_nowhere_in_the_coach():
    source = (PROJECT_ROOT / "backend" / "ai.py").read_text(encoding="utf-8")
    assert "rotator-cuff" not in source
    assert "обертальної манжети" not in source


def test_every_zone_has_a_label_the_prompt_can_print():
    assert tuple(RESTRICTION_ZONE_NAMES) == RESTRICTION_ZONES
