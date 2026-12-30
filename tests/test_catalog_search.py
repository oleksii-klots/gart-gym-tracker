"""ai-catalog-search (issue #35): intent criteria, the deterministic query, the route, the UI.

The contracts named here are the ones the user experiences: the model only
translates a sentence into filter criteria, every value is clamped server-side
against the real vocabularies, the query itself always runs over active rows in
catalog order, a provider failure is an explicit 503, and the catalog screen
gains one opt-in trigger that typing never fires.
"""

from __future__ import annotations

import json
import re
from contextlib import closing
from pathlib import Path

import httpx
import pytest

from backend import ai, catalog_search, db
from backend.i18n import MUSCLE_GROUP_NAMES_BY_LANG
from backend.seed import MUSCLE_GROUPS
from conftest import set_language

PROJECT_ROOT = Path(__file__).resolve().parent.parent
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
I18N_JS = (PROJECT_ROOT / "static" / "i18n.js").read_text(encoding="utf-8")
INDEX_HTML = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
STYLES_CSS = (PROJECT_ROOT / "static" / "styles.css").read_text(encoding="utf-8")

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
    """Every test starts unconfigured: the baseline is AI disabled."""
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


def _config(**overrides) -> ai.AiConfig:
    values = {
        "provider": "ollama",
        "base_url": "http://ai.test/v1",
        "model": "test-model",
        "api_key": "test-key",
        "timeout_s": 30.0,
    }
    values.update(overrides)
    return ai.AiConfig(**values)


def _completion(content: str) -> dict:
    return {"choices": [{"message": {"content": content}}]}


def _insert_exercise(**overrides) -> int:
    """One catalog row in the test database, with every column the query reads."""
    row = {
        "name": "Тестова вправа",
        "name_en": None,
        "muscle_group_id": "back",
        "type": "isolation",
        "equipment": "cable",
        "rep_range": "10-12",
        "rest_seconds": 60,
        "shoulder_safe": 1,
        "active": 1,
        "notes": None,
        "level": None,
        "secondary_muscles": None,
        "instructions": None,
        "instructions_en": None,
    }
    row.update(overrides)
    columns = tuple(row)
    with closing(db.connect()) as conn:
        cursor = conn.execute(
            "INSERT INTO exercises (" + ", ".join(columns) + ")"
            " VALUES (" + ", ".join("?" for _ in columns) + ")",
            tuple(row[column] for column in columns),
        )
        conn.commit()
        return int(cursor.lastrowid)


def _query(criteria: dict) -> list[dict]:
    with closing(db.connect()) as conn:
        return catalog_search.query_exercises(conn, criteria)


def _full_criteria(**overrides) -> dict:
    base = {
        "muscle_group_ids": [],
        "include_equipment": [],
        "exclude_equipment": [],
        "levels": [],
        "exercise_type": None,
        "safe_zones": [],
        "secondary_muscles": [],
        "keywords": [],
    }
    base.update(overrides)
    return base


# ------------------------------------------------------------------ validator
def test_validate_criteria_returns_every_key_even_for_a_non_dict_payload():
    clean = catalog_search.validate_criteria("не об'єкт", MUSCLE_GROUPS)
    assert tuple(clean) == catalog_search.CRITERIA_KEYS
    assert clean == _full_criteria()


def test_validate_criteria_drops_every_unknown_value_and_keeps_the_valid_ones():
    clean = catalog_search.validate_criteria(
        {
            "muscle_group_ids": ["back", "rear_delts"],
            "include_equipment": ["barbell", "kettlebell"],
            "levels": ["beginner", "godmode"],
            "exercise_type": "plyometric",
            "secondary_muscles": ["lats", "rear delt"],
        },
        MUSCLE_GROUPS,
    )
    assert clean["muscle_group_ids"] == ["back"]
    assert clean["include_equipment"] == ["barbell"]
    assert clean["levels"] == ["beginner"]
    assert clean["exercise_type"] is None
    assert clean["secondary_muscles"] == ["lats"]


def test_validate_criteria_deduplicates_every_list_and_keeps_input_order():
    clean = catalog_search.validate_criteria(
        {
            "muscle_group_ids": ["chest", "back", "chest"],
            "include_equipment": ["cable", "dumbbell", "cable"],
            "levels": ["expert", "beginner", "expert"],
            "secondary_muscles": ["traps", "lats", "traps"],
            "keywords": ["жим", "Жим", " жим "],
        },
        MUSCLE_GROUPS,
    )
    assert clean["muscle_group_ids"] == ["chest", "back"]
    assert clean["include_equipment"] == ["cable", "dumbbell"]
    assert clean["levels"] == ["expert", "beginner"]
    assert clean["secondary_muscles"] == ["traps", "lats"]
    assert clean["keywords"] == ["жим"]  # case-insensitive dedupe keeps the first spelling


def test_validate_criteria_resolves_an_include_exclude_conflict_in_favour_of_exclusion():
    clean = catalog_search.validate_criteria(
        {
            "include_equipment": ["barbell", "cable"],
            "exclude_equipment": ["barbell"],
        },
        MUSCLE_GROUPS,
    )
    assert clean["include_equipment"] == ["cable"]
    assert clean["exclude_equipment"] == ["barbell"]


@pytest.mark.parametrize("raw_value", [None, "true", 1, 0, [], {}])
def test_validate_criteria_never_infers_a_zone_from_a_non_list(raw_value):
    clean = catalog_search.validate_criteria(
        {"safe_zones": raw_value}, MUSCLE_GROUPS
    )
    assert clean["safe_zones"] == []


def test_validate_criteria_keeps_an_explicit_zone_request_in_the_canonical_order():
    clean = catalog_search.validate_criteria(
        {"safe_zones": ["lower_back", "knee", "knee", "neck"]}, MUSCLE_GROUPS
    )
    assert clean["safe_zones"] == ["knee", "lower_back"]


@pytest.mark.parametrize("raw_value", [None, "true", 1, 0, [], {}])
def test_validate_criteria_ignores_a_non_boolean_legacy_shoulder_flag(raw_value):
    clean = catalog_search.validate_criteria(
        {"shoulder_safe_only": raw_value}, MUSCLE_GROUPS
    )
    assert clean["safe_zones"] == []


def test_validate_criteria_folds_the_legacy_shoulder_boolean_into_the_zone_list():
    clean = catalog_search.validate_criteria(
        {"shoulder_safe_only": True}, MUSCLE_GROUPS
    )
    assert clean["safe_zones"] == ["shoulder"]
    both = catalog_search.validate_criteria(
        {"shoulder_safe_only": True, "safe_zones": ["knee"]}, MUSCLE_GROUPS
    )
    assert both["safe_zones"] == ["shoulder", "knee"]


def test_validate_criteria_bounds_keywords_by_count_length_and_emptiness():
    clean = catalog_search.validate_criteria(
        {
            "keywords": [
                "",
                "   ",
                "задня дельта",
                "x" * 90,
                "k1",
                "k2",
                "k3",
                "k4",
                "k5",
                "k6",
                "k7",
                "k8",
                "k9",
            ]
        },
        MUSCLE_GROUPS,
    )
    keywords = clean["keywords"]
    assert len(keywords) == 8
    assert all(keyword.strip() for keyword in keywords)
    assert len(keywords[1]) == 60  # the overlong entry is truncated, not dropped
    assert keywords[0] == "задня дельта"


def test_validate_criteria_treats_a_non_list_field_as_absent():
    clean = catalog_search.validate_criteria(
        {
            "muscle_group_ids": "back",
            "include_equipment": {"barbell": True},
            "keywords": "жим",
        },
        MUSCLE_GROUPS,
    )
    assert clean == _full_criteria()


# ---------------------------------------------------------------------- query
def test_query_exercises_matches_the_rear_delt_by_keyword_and_drops_the_barbell(client):
    rows = _query(
        _full_criteria(
            muscle_group_ids=["shoulders"],
            keywords=["задню дельту"],
            exclude_equipment=["barbell"],
        )
    )
    assert rows, "the seeded catalog carries a rear-delt fly"
    assert [row["name"] for row in rows] == ["Розведення на задню дельту (reverse pec-deck)"]
    assert {row["equipment"] for row in rows} == {"machine"}


def test_query_exercises_searches_names_notes_and_both_instruction_columns(client):
    _insert_exercise(
        name="Тестова вправа",
        name_en="Test reverse fly",
        secondary_muscles=json.dumps(["lats", "traps"]),
        instructions=json.dumps(["Крок унікальний українською"]),
        instructions_en=json.dumps(["Unique english step"]),
    )
    for keyword in ("reverse fly", "Крок унікальний", "unique ENGLISH"):
        names = [row["name"] for row in _query(_full_criteria(keywords=[keyword]))]
        assert "Тестова вправа" in names, keyword


def test_query_exercises_ignores_a_malformed_instruction_column(client):
    # A malformed JSON column contributes an empty string to the haystack: the
    # notes still match, and the request is not failed.
    _insert_exercise(
        name="Тестова зіпсована", instructions_en="{не масив", notes="нотатка"
    )
    names = [row["name"] for row in _query(_full_criteria(keywords=["нотатка"]))]
    assert "Тестова зіпсована" in names
    assert all(row["has_steps"] is False for row in _query(_full_criteria(keywords=["зіпсована"])))


def test_query_exercises_never_returns_an_inactive_row(client):
    _insert_exercise(name="Тестова вимкнена", active=0)
    names = [row["name"] for row in _query(_full_criteria())]
    assert names
    assert "Тестова вимкнена" not in names


def test_query_exercises_with_empty_criteria_returns_the_active_catalog_in_group_order(client):
    expected = [row["id"] for row in client.get("/api/exercises").json()]
    assert [row["id"] for row in _query(_full_criteria())] == expected


def test_query_exercises_intersects_the_decoded_secondary_muscle_slugs(client):
    _insert_exercise(
        name="Тестова з додатковими", secondary_muscles=json.dumps(["lats", "traps"])
    )
    rows = _query(_full_criteria(secondary_muscles=["traps"]))
    assert [row["name"] for row in rows] == ["Тестова з додатковими"]
    assert rows[0]["secondary_muscles"] == ["lats", "traps"]


def test_query_exercises_applies_level_type_and_zone_safety_clauses(client):
    _insert_exercise(name="Тестова легка", level="beginner", shoulder_safe=1, knee_safe=1)
    _insert_exercise(
        name="Тестова складна", level="expert", shoulder_safe=0, type="compound"
    )
    rows = _query(
        _full_criteria(
            levels=["beginner"],
            exercise_type="isolation",
            safe_zones=["shoulder"],
        )
    )
    names = [row["name"] for row in rows]
    assert "Тестова легка" in names
    assert "Тестова складна" not in names
    assert {row["level"] for row in rows} == {"beginner"}
    assert {row["type"] for row in rows} == {"isolation"}
    assert {row["shoulder_safe"] for row in rows} == {True}


def test_query_exercises_filters_each_named_zone_by_its_own_flag(client):
    _insert_exercise(name="Тестова безпечна для коліна", shoulder_safe=0, knee_safe=1)
    _insert_exercise(name="Тестова ризикова для коліна", shoulder_safe=1, knee_safe=0)
    knee = [row["name"] for row in _query(_full_criteria(safe_zones=["knee"]))]
    assert "Тестова безпечна для коліна" in knee
    assert "Тестова ризикова для коліна" not in knee
    shoulder = [row["name"] for row in _query(_full_criteria(safe_zones=["shoulder"]))]
    assert "Тестова безпечна для коліна" not in shoulder
    assert "Тестова ризикова для коліна" in shoulder


def test_query_exercises_with_no_safe_zone_keeps_risky_rows(client):
    _insert_exercise(name="Тестова ризикова для коліна", knee_safe=0, lower_back_safe=0)
    names = [row["name"] for row in _query(_full_criteria())]
    assert "Тестова ризикова для коліна" in names


def test_query_exercises_items_have_the_same_shape_as_the_exercise_list(client):
    library = {row["id"]: row for row in client.get("/api/exercises").json()}
    for row in _query(_full_criteria(muscle_group_ids=["chest"])):
        assert row == library[row["id"]]


# ------------------------------------------------------------- ai translation
def test_catalog_search_prompt_lists_the_real_vocabularies_and_never_offers_ids():
    for lang, zone_label in (
        ("en", "Knee"),
        ("uk", "Коліно"),
    ):
        messages = ai.build_catalog_search_messages(
            MUSCLE_GROUPS, "щось на задню дельту без штанги", lang=lang
        )
        prompt = "\n".join(message["content"] for message in messages)
        group_names = MUSCLE_GROUP_NAMES_BY_LANG[lang]
        for group in MUSCLE_GROUPS:
            assert f"{group['id']}: {group_names[group['id']]}" in prompt, group["id"]
        for equipment in ("barbell", "dumbbell", "machine", "cable", "bodyweight"):
            assert equipment in prompt, equipment
        for level in ("beginner", "intermediate", "expert"):
            assert level in prompt, level
        for exercise_type in ("compound", "isolation"):
            assert exercise_type in prompt, exercise_type
        for slug in ("lower back", "middle back", "quadriceps"):
            assert slug in prompt, slug
        assert "щось на задню дельту без штанги" in prompt
        # The model is never shown, asked for, or allowed to return a catalog row.
        assert "exercise_id" not in prompt
        assert "suggested_exercise_ids" not in prompt
        assert "safe_zones" in prompt
        for zone in ("shoulder", "knee", "lower_back", "elbow_wrist"):
            assert zone in prompt, zone
        assert zone_label in prompt
        assert "explanation" in prompt


def test_parse_catalog_search_output_rejects_an_empty_explanation():
    with pytest.raises(ai.AiOutputError):
        ai.parse_catalog_search_output('{"criteria": {}, "explanation": "   "}')


def test_parse_catalog_search_output_rejects_missing_or_non_object_criteria():
    for content in ('{"explanation": "ок"}', '{"criteria": [], "explanation": "ок"}'):
        with pytest.raises(ai.AiOutputError):
            ai.parse_catalog_search_output(content)


def test_catalog_search_answer_retries_once_then_accepts_the_second_reply():
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        if len(seen) == 1:
            return httpx.Response(200, json=_completion("не json"))
        return httpx.Response(
            200,
            json=_completion(
                '{"criteria": {"muscle_group_ids": ["shoulders"]}, "explanation": "Плечі."}'
            ),
        )

    result = ai.catalog_search_answer(
        _config(),
        ai.build_catalog_search_messages(MUSCLE_GROUPS, "задня дельта"),
        transport=httpx.MockTransport(handler),
    )
    assert len(seen) == 2
    assert result == {
        "criteria": {"muscle_group_ids": ["shoulders"]},
        "explanation": "Плечі.",
    }


def test_catalog_search_answer_fails_explicitly_after_two_malformed_replies():
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, json=_completion("не json"))

    with pytest.raises(ai.AiProviderError):
        ai.catalog_search_answer(
            _config(),
            ai.build_catalog_search_messages(MUSCLE_GROUPS, "задня дельта"),
            transport=httpx.MockTransport(handler),
        )
    assert len(calls) == 2


# --------------------------------------------------------------------- route
def _set_restrictions(client, zones: list[str]) -> list[str]:
    response = client.put("/api/restrictions", json={"restrictions": zones})
    assert response.status_code == 200, response.text
    return response.json()["restrictions"]


def test_catalog_search_route_returns_clamped_criteria_and_active_rows(client, monkeypatch):
    configure(monkeypatch)
    _set_restrictions(client, [])
    _insert_exercise(
        name="Тестова штанга на спину",
        muscle_group_id="back",
        type="compound",
        equipment="barbell",
        level="beginner",
        notes="Спина зі штангою.",
    )

    def fake_answer(config, messages, *, transport=None):
        return {
            "criteria": {
                "muscle_group_ids": ["back", "rear_delts"],
                "include_equipment": ["barbell", "kettlebell"],
                "levels": ["beginner", "godmode"],
                "exercise_type": "plyometric",
                "safe_zones": [],
                "keywords": ["штанга"],
            },
            "explanation": "Шукаю вправи на спину зі штангою.",
        }

    monkeypatch.setattr(ai, "catalog_search_answer", fake_answer)
    response = client.post(
        "/api/ai/catalog-search", json={"query": "спина зі штангою"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["explanation"] == "Шукаю вправи на спину зі штангою."
    assert body["criteria"] == _full_criteria(
        muscle_group_ids=["back"],
        include_equipment=["barbell"],
        levels=["beginner"],
        keywords=["штанга"],
    )
    assert body["exercises"]
    for exercise in body["exercises"]:
        assert exercise["muscle_group_id"] == "back"
        assert exercise["equipment"] == "barbell"
        assert exercise["active"] is True


def test_catalog_search_route_rejects_a_blank_query_without_a_provider_call(client, monkeypatch):
    configure(monkeypatch)

    def exploding(*args, **kwargs):
        raise AssertionError("the provider must not be called for a blank query")

    monkeypatch.setattr(ai, "catalog_search_answer", exploding)
    for query in ("", "   ", "\n\t "):
        response = client.post("/api/ai/catalog-search", json={"query": query})
        assert response.status_code == 400, (query, response.text)
        detail = response.json()["detail"]
        assert detail == "Enter what you are looking for in the catalogue"

    set_language(client, "uk")
    ukrainian = client.post("/api/ai/catalog-search", json={"query": ""})
    assert ukrainian.status_code == 400
    assert re.search(r"[А-Яа-яІіЇїЄє]", ukrainian.json()["detail"])


def test_catalog_search_route_rejects_a_query_longer_than_300_characters(client, monkeypatch):
    configure(monkeypatch)

    def exploding(*args, **kwargs):
        raise AssertionError("the provider must not be called for an overlong query")

    monkeypatch.setattr(ai, "catalog_search_answer", exploding)
    response = client.post("/api/ai/catalog-search", json={"query": "я" * 301})
    assert response.status_code == 400
    assert "300" in response.json()["detail"]

    monkeypatch.setattr(
        ai,
        "catalog_search_answer",
        lambda config, messages, *, transport=None: {
            "criteria": {},
            "explanation": "Ок.",
        },
    )
    assert client.post("/api/ai/catalog-search", json={"query": "я" * 300}).status_code == 200


def test_catalog_search_route_returns_503_when_ai_is_unconfigured(client):
    response = client.post("/api/ai/catalog-search", json={"query": "задня дельта"})
    assert response.status_code == 503
    assert response.json()["detail"]


def test_catalog_search_route_returns_503_when_the_provider_fails(client, monkeypatch):
    configure(monkeypatch)

    def timing_out(config, messages, *, transport=None):
        raise ai.AiProviderError("AI-провайдер не відповів за 30 с")

    monkeypatch.setattr(ai, "catalog_search_answer", timing_out)
    response = client.post("/api/ai/catalog-search", json={"query": "задня дельта"})
    assert response.status_code == 503
    assert "30" in response.json()["detail"]


def test_catalog_search_route_returns_503_after_two_malformed_replies(client, monkeypatch):
    configure(monkeypatch)
    calls = []

    def fake_chat_completion(config, messages, *, transport=None):
        calls.append(messages)
        return "не json"

    monkeypatch.setattr(ai, "chat_completion", fake_chat_completion)
    response = client.post("/api/ai/catalog-search", json={"query": "задня дельта"})
    assert response.status_code == 503
    assert "формат" in response.json()["detail"]
    assert len(calls) == 2


def test_catalog_search_route_never_returns_an_inactive_exercise(client, monkeypatch):
    configure(monkeypatch)
    _insert_exercise(name="Тестова вимкнена", active=0, muscle_group_id="shoulders")

    monkeypatch.setattr(
        ai,
        "catalog_search_answer",
        lambda config, messages, *, transport=None: {
            "criteria": {"keywords": ["вимкнена"]},
            "explanation": "Шукаю за назвою.",
        },
    )
    body = client.post(
        "/api/ai/catalog-search", json={"query": "вимкнена"}
    ).json()
    assert body["exercises"] == []


def test_catalog_search_route_reports_no_matches_as_an_answer_not_an_error(client, monkeypatch):
    configure(monkeypatch)
    monkeypatch.setattr(
        ai,
        "catalog_search_answer",
        lambda config, messages, *, transport=None: {
            "criteria": {"keywords": ["такого-немає-ніде"]},
            "explanation": "Нічого не знайдено.",
        },
    )
    response = client.post("/api/ai/catalog-search", json={"query": "щось дивне"})
    assert response.status_code == 200
    assert response.json()["exercises"] == []
    assert response.json()["explanation"] == "Нічого не знайдено."


def test_catalog_search_route_prompt_carries_the_users_sentence(client, monkeypatch):
    configure(monkeypatch)
    captured = {}

    def fake_answer(config, messages, *, transport=None):
        captured["messages"] = messages
        captured["model"] = config.model
        return {"criteria": {}, "explanation": "Ок."}

    monkeypatch.setattr(ai, "catalog_search_answer", fake_answer)
    client.post("/api/ai/catalog-search", json={"query": "  безпечні для плечей на груди  "})
    prompt = "\n".join(message["content"] for message in captured["messages"])
    assert "безпечні для плечей на груди" in prompt
    assert "chest: Chest" in prompt
    assert captured["model"] == "llama3.1:8b"


# ------------------------------------------------------------------------ UI
def test_ai_disabled_ships_the_catalog_trigger_and_banner_hidden(client):
    html = client.get("/").text
    trigger = re.search(r"<button id=\"catalog-search-ai\"[^>]*>", html)
    assert trigger and "hidden" in trigger.group(0)
    banner = re.search(r"<div id=\"catalog-intent-banner\"[^>]*>", html)
    assert banner and "hidden" in banner.group(0)
    # Revealed only from state.ai.enabled, which a failed status check leaves false.
    assert "button.hidden = !state.ai.enabled;" in APP_JS
    assert "syncCatalogAiTrigger();" in APP_JS


def test_catalog_intent_banner_keeps_its_hidden_companion_rule():
    assert re.search(r"\.catalog-intent\s*\{[^}]*display:\s*flex;", STYLES_CSS, re.DOTALL)
    assert ".catalog-intent[hidden] { display: none; }" in STYLES_CSS


def test_typing_never_calls_the_ai_route_only_enter_and_the_button_do():
    assert APP_JS.count('"/api/ai/catalog-search"') == 1
    input_handler = re.search(
        r'on\("#catalog-search", "input".*?\n  \}\);', APP_JS, re.DOTALL
    ).group(0)
    assert "/api/ai/" not in input_handler
    assert "submitCatalogIntent" not in input_handler
    keydown = re.search(
        r'on\("#catalog-search", "keydown".*?\n  \}\);', APP_JS, re.DOTALL
    ).group(0)
    assert "submitCatalogIntent()" in keydown
    button = re.search(
        r'on\("#catalog-search-ai", "click".*?\n  \}\);', APP_JS, re.DOTALL
    ).group(0)
    assert "submitCatalogIntent()" in button


def test_enter_cancels_the_pending_name_search_debounce():
    submit = re.search(
        r"async function submitCatalogIntent\(\)\s*\{.*?\n\}", APP_JS, re.DOTALL
    ).group(0)
    assert "clearTimeout(catalogSearchTimer);" in submit
    assert submit.index("clearTimeout(catalogSearchTimer)") < submit.index(
        'api("/api/ai/catalog-search"'
    )


def test_intent_success_resets_the_manual_filters_and_renders_the_banner():
    submit = re.search(
        r"async function submitCatalogIntent\(\)\s*\{.*?\n\}", APP_JS, re.DOTALL
    ).group(0)
    assert "resetCatalogManualFilters();" in submit
    assert "state.catalog.pool = Array.isArray(data.exercises) ? data.exercises : [];" in submit
    assert "renderCatalog();" in submit
    assert "renderCatalogIntent();" in submit
    reset = re.search(
        r"function resetCatalogManualFilters\(\)\s*\{.*?\n\}", APP_JS, re.DOTALL
    ).group(0)
    assert 'group: "", q: "", equipment: "", level: "", only_inactive: false,' in reset
    assert 'equipment.value = "";' in reset or 'equipment.value = "";' in APP_JS
    assert 'level.value = "";' in APP_JS


def test_intent_trigger_shows_the_loading_state_while_a_request_is_in_flight():
    assert 'button.textContent = loading ? T("btn.catalogAiSearchBusy") : T("btn.catalogAiSearch");' in APP_JS
    assert '"btn.catalogAiSearchBusy": "🤖 Searching…"' in I18N_JS
    assert '"btn.catalogAiSearchBusy": "🤖 Шукаю…"' in I18N_JS
    assert "button.disabled = loading;" in APP_JS
    submit = re.search(
        r"async function submitCatalogIntent\(\)\s*\{.*?\n\}", APP_JS, re.DOTALL
    ).group(0)
    # The previous list is never cleared while the request is in flight.
    assert "state.catalog.pool = [];" not in submit


def test_intent_failure_falls_back_to_the_name_search_with_a_ukrainian_toast():
    submit = re.search(
        r"async function submitCatalogIntent\(\)\s*\{.*?\n\}", APP_JS, re.DOTALL
    ).group(0)
    assert 'T("toast.intentSearchUnavailable")' in submit
    assert '"toast.intentSearchUnavailable": "AI search unavailable — showing name search"' in I18N_JS
    assert '"toast.intentSearchUnavailable": "AI-пошук недоступний — показано пошук за назвою"' in I18N_JS
    assert "await applyCatalogFilters({ q: query });" in submit
    assert "state.catalog.intent = { active: false, explanation: \"\", loading: false };" in submit


def test_every_manual_filter_change_exits_intent_mode():
    apply_filters = re.search(
        r"async function applyCatalogFilters\(patch\)\s*\{.*?\n\}", APP_JS, re.DOTALL
    ).group(0)
    assert apply_filters.index("exitCatalogIntent();") < apply_filters.index(
        "await loadCatalog();"
    )
    # Chips, selects and the debounced typing all funnel through that exit point.
    for selector in ('"#catalog-groups"', '"#catalog-equipment"', '"#catalog-level"'):
        assert selector in APP_JS, selector
    assert "applyCatalogFilters({ group: chip.dataset.catalogGroup });" in APP_JS
    assert "applyCatalogFilters({ equipment: event.target.value });" in APP_JS
    assert "applyCatalogFilters({ level: event.target.value });" in APP_JS


def test_an_emptied_search_field_exits_intent_mode_immediately():
    input_handler = re.search(
        r'on\("#catalog-search", "input".*?\n  \}\);', APP_JS, re.DOTALL
    ).group(0)
    assert "if (!value.trim() && state.catalog.intent.active)" in input_handler
    assert 'applyCatalogFilters({ q: "" });' in input_handler
    assert input_handler.index('applyCatalogFilters({ q: "" });') < input_handler.index(
        "catalogSearchTimer = setTimeout"
    )


def test_the_reset_control_clears_the_field_and_reloads_the_ordinary_catalog():
    reset = re.search(r"function resetCatalogIntent\(\)\s*\{.*?\n\}", APP_JS, re.DOTALL).group(0)
    assert 'input.value = "";' in reset
    assert 'applyCatalogFilters({ q: "", only_inactive: false });' in reset
    assert 'on("#btn-catalog-intent-reset", "click", resetCatalogIntent);' in APP_JS


def test_the_detail_round_trip_keeps_the_intent_pool_and_banner():
    close = re.search(r"function closeCatalogDetail\(\)\s*\{.*?\n\}", APP_JS, re.DOTALL).group(0)
    assert "renderCatalog();" in close
    assert "loadCatalog(" not in close
    assert "state.catalog.intent" not in close
    # Every card convention still comes from the one card pipeline.
    assert "pool.map(catalogCard)" in APP_JS
    assert 'T("label.exercisesCount", { count: pool.length })' in APP_JS
    assert '"label.exercisesCount": "exercises: {count}"' in I18N_JS
    assert '"label.exercisesCount": "вправ: {count}"' in I18N_JS


def test_the_search_row_and_banner_never_overflow_the_phone():
    assert re.search(r"\.catalog-search-row\s*\{[^}]*display:\s*flex;", STYLES_CSS, re.DOTALL)
    assert re.search(
        r"\.catalog-search-row \.picker__search\s*\{[^}]*min-width:\s*0;", STYLES_CSS, re.DOTALL
    )
    assert re.search(
        r"\.catalog-search-row__ai\s*\{[^}]*white-space:\s*nowrap;", STYLES_CSS, re.DOTALL
    )
    # The muscle-group strip keeps its intentional horizontal scrolling.
    assert "#catalog-groups" in APP_JS or "catalog-groups" in STYLES_CSS
