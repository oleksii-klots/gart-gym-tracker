"""ai-workout-steering: bounded overrides, steering, rationale, UI gating.

The contracts named here are the ones the user experiences: a plain-Ukrainian
request can only become the handful of constraints the generator owns, every
value is clamped or dropped server-side even on a direct generate call, the
fixed slots and the safety floor never move, a malformed model reply is retried
once and then fails explicitly, the rationale is grounded in the payload it was
given, and none of the new UI exists when the AI status check says disabled.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import httpx
import pytest

from backend import ai, generator
from backend.seed import MUSCLE_GROUP_NAMES_EN
from conftest import starter_selection

PROJECT_ROOT = Path(__file__).resolve().parent.parent
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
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
    """Every test starts with no AI configuration: the baseline is disabled."""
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


def _group(workout: dict, group_id: str) -> dict:
    return next(g for g in workout["groups"] if g["muscle_group_id"] == group_id)


# The selection `validate_overrides` sees is the ordered group list, not a day.
DAY1_SELECTION = [
    {"muscle_group_id": group_id}
    for group_id in ("back", "chest", "biceps", "triceps", "abs")
]
DAY2_SELECTION = [
    {"muscle_group_id": group_id}
    for group_id in ("shoulders", "quads", "hamstrings_glutes", "calves", "abs")
]


def _log_session(client, exercise_ids: list[int]) -> None:
    response = client.post(
        "/api/sessions",
        json={
            "date": date.today().isoformat(),
            "exercises": [{"exercise_id": ex_id} for ex_id in exercise_ids],
        },
    )
    assert response.status_code == 201, response.text


def _lineup(workout: dict) -> list[dict]:
    return [
        {
            "muscle_group_id": group["muscle_group_id"],
            "muscle_group_name": group["muscle_group_name"],
            "exercises": [
                {
                    "name": exercise["name"],
                    "name_en": exercise.get("name_en"),
                    "type": exercise["type"],
                    "equipment": exercise["equipment"],
                }
                for exercise in group["exercises"]
            ],
        }
        for group in workout["groups"]
    ]


# ------------------------------------------------------------------ validator
def test_validate_overrides_clamps_per_group_count_to_the_settings_bounds():
    clean, notes = generator.validate_overrides(DAY1_SELECTION, {"per_group_count": 9})
    assert clean["per_group_count"] == 4
    assert any("4" in note and "2–4" in note for note in notes), notes

    clean, notes = generator.validate_overrides(DAY2_SELECTION, {"per_group_count": 1})
    assert clean["per_group_count"] == 2
    assert any("2" in note for note in notes), notes


def test_validate_overrides_returns_nothing_for_absent_or_empty_input():
    assert generator.validate_overrides(DAY1_SELECTION, None) == ({}, [])
    assert generator.validate_overrides(DAY2_SELECTION, {}) == ({}, [])


def test_validate_overrides_drops_unknown_equipment_and_notes_it():
    clean, notes = generator.validate_overrides(
        DAY1_SELECTION, {"exclude_equipment": ["barbell", "kettlebell", "bench"]}
    )
    assert clean == {"exclude_equipment": ["barbell"]}
    assert any("kettlebell" in note for note in notes), notes
    assert any("bench" in note for note in notes), notes


def test_validate_overrides_drops_groups_outside_the_selection_in_the_active_language():
    clean, notes = generator.validate_overrides(
        DAY1_SELECTION, {"focus_groups": ["back", "quads"], "skip_groups": ["chest"]}
    )
    assert clean["focus_groups"] == ["back"]
    assert clean["skip_groups"] == ["chest"]
    assert any("Quads" in note and "not part of this workout" in note for note in notes), notes

    _clean, ukrainian = generator.validate_overrides(
        DAY1_SELECTION,
        {"focus_groups": ["back", "quads"], "skip_groups": ["chest"]},
        lang="uk",
    )
    assert any(
        "Квадрицепс" in note and "не входить у це тренування" in note
        for note in ukrainian
    ), ukrainian


def test_validate_overrides_treats_abs_and_calves_as_ordinary_groups():
    """There is no fixed slot any more: either group can be skipped."""
    clean, notes = generator.validate_overrides(
        DAY2_SELECTION, {"skip_groups": ["calves", "abs", "quads"]}
    )
    assert clean["skip_groups"] == ["calves", "abs", "quads"]
    assert not [note for note in notes if "фіксований слот" in note], notes


def test_validate_overrides_refuses_a_skip_that_would_empty_the_workout():
    clean, notes = generator.validate_overrides(
        [{"muscle_group_id": "back"}, {"muscle_group_id": "chest"}],
        {"skip_groups": ["back", "chest"]},
    )
    assert "skip_groups" not in clean
    assert any("Cannot skip every group" in note for note in notes), notes

    _clean, ukrainian = generator.validate_overrides(
        [{"muscle_group_id": "back"}, {"muscle_group_id": "chest"}],
        {"skip_groups": ["back", "chest"]},
        lang="uk",
    )
    assert any("Не можна пропустити всі групи" in note for note in ukrainian), ukrainian


def test_validate_overrides_cannot_relax_the_shoulder_safety_floor():
    clean, notes = generator.validate_overrides(
        DAY1_SELECTION, {"shoulder_safe": 0, "shots": ["rotate window"]}
    )
    assert clean == {}
    assert any("shoulder_safe" in note for note in notes), notes


def test_validate_overrides_drops_a_non_boolean_caution_flag():
    clean, notes = generator.validate_overrides(
        DAY1_SELECTION, {"extra_shoulder_caution": "так"}
    )
    assert "extra_shoulder_caution" not in clean
    assert any("true" in note for note in notes), notes

    clean, _notes = generator.validate_overrides(
        DAY1_SELECTION, {"extra_shoulder_caution": True}
    )
    assert clean == {"extra_shoulder_caution": True}


def test_validate_overrides_cancels_a_group_that_is_both_focus_and_skip():
    clean, notes = generator.validate_overrides(
        DAY1_SELECTION, {"focus_groups": ["back"], "skip_groups": ["back"]}
    )
    assert "back" not in clean.get("focus_groups", [])
    assert "back" not in clean.get("skip_groups", [])
    assert any("both focused and skipped" in note for note in notes), notes

    _clean, ukrainian = generator.validate_overrides(
        DAY1_SELECTION,
        {"focus_groups": ["back"], "skip_groups": ["back"]},
        lang="uk",
    )
    assert any("одночасно" in note for note in ukrainian), ukrainian


# ---------------------------------------------------------------- steer route
def test_steer_route_returns_clamped_overrides_and_merges_unachievable(
    client, monkeypatch
):
    configure(monkeypatch)

    def fake_steer_answer(config, messages, *, transport=None):
        return {
            "overrides": {
                "per_group_count": 9,
                "exclude_equipment": ["barbell", "kettlebell"],
                "skip_groups": ["abs", "quads"],
            },
            "unachievable": ["Хотів прибрати більше, ніж дозволяє вибірка"],
        }

    monkeypatch.setattr(ai, "steer_answer", fake_steer_answer)
    response = client.post(
        "/api/ai/workout-steer",
        json={
            **starter_selection(client, 1),
            "request": "30 хвилин, без штанги, без преса",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["overrides"]["per_group_count"] == 4
    assert body["overrides"]["exclude_equipment"] == ["barbell"]
    # abs is an ordinary member of this selection, so skipping it is honoured;
    # quads is outside it and is dropped with a note in the active language.
    assert body["overrides"]["skip_groups"] == ["abs"]
    # The model's explanation and the validator's rejected note both survive.
    assert "Хотів прибрати більше, ніж дозволяє вибірка" in body["unachievable"]
    assert any("Quads" in note and "not part of this workout" in note for note in body["unachievable"])


def test_ai_request_models_carry_a_selection_and_never_a_training_day(client):
    """Issue #52: no AI payload may require (or even name) a `day` field."""
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    for name in ("SteerIn", "ExplainIn", "DebriefSessionIn"):
        properties = schemas[name]["properties"]
        assert "day" not in properties, name
        assert "day" not in schemas[name].get("required", []), name
    for name in ("SteerIn", "ExplainIn"):
        assert "template_id" in schemas[name]["properties"], name
        assert "groups" in schemas[name]["properties"], name
        assert "template_name" in schemas[name]["properties"], name
    assert "day_name" in schemas["DebriefSessionIn"]["properties"]
    assert "template_name" in schemas["DebriefSessionIn"]["properties"]


def test_steer_prompt_offers_only_the_selections_groups_and_the_equipment_enum(
    client, monkeypatch
):
    configure(monkeypatch)
    captured = {}

    def fake_steer_answer(config, messages, *, transport=None):
        captured["messages"] = messages
        captured["config"] = config
        return {"overrides": {}, "unachievable": []}

    monkeypatch.setattr(ai, "steer_answer", fake_steer_answer)
    selection = starter_selection(client, 2)
    label = client.get("/api/templates").json()[1]["name"]
    response = client.post(
        "/api/ai/workout-steer", json={**selection, "request": "без гантелей"}
    )
    assert response.status_code == 200

    prompt = "\n".join(message["content"] for message in captured["messages"])
    assert f"Workout: {label}" in prompt
    assert "day =" not in prompt
    assert "- shoulders: Shoulders" in prompt
    assert "- quads: Quads" in prompt
    assert "- hamstrings_glutes: Hamstrings / Glutes" in prompt
    assert "- calves: Calves" in prompt
    assert "- back:" not in prompt
    for equipment in ("barbell", "dumbbell", "machine", "cable", "bodyweight"):
        assert equipment in prompt, equipment
    assert "без гантелей" in prompt
    assert "- abs: Abs" in prompt  # abs is an ordinary member of this selection
    assert captured["config"].model == "llama3.1:8b"


def test_steer_route_accepts_a_custom_template_and_names_it_in_the_prompt(
    client, monkeypatch
):
    configure(monkeypatch)
    created = client.post(
        "/api/templates",
        json={
            "name": "Мій сплит",
            "groups": [
                {"muscle_group_id": "back", "exercise_count": 2},
                {"muscle_group_id": "chest", "exercise_count": 1},
            ],
        },
    )
    assert created.status_code == 201, created.text
    template = created.json()
    captured = {}

    def fake_steer_answer(config, messages, *, transport=None):
        captured["messages"] = messages
        return {"overrides": {}, "unachievable": []}

    monkeypatch.setattr(ai, "steer_answer", fake_steer_answer)
    response = client.post(
        "/api/ai/workout-steer",
        json={"template_id": template["id"], "request": "коротше"},
    )
    assert response.status_code == 200, response.text
    prompt = "\n".join(message["content"] for message in captured["messages"])
    assert "Workout: Мій сплит" in prompt
    assert "- back: Back" in prompt
    assert "- chest: Chest" in prompt
    assert "- quads:" not in prompt


def test_steer_route_accepts_an_ad_hoc_selection_without_a_day(client, monkeypatch):
    configure(monkeypatch)
    captured = {}

    def fake_steer_answer(config, messages, *, transport=None):
        captured["messages"] = messages
        return {"overrides": {}, "unachievable": []}

    monkeypatch.setattr(ai, "steer_answer", fake_steer_answer)
    response = client.post(
        "/api/ai/workout-steer",
        json={"groups": [{"muscle_group_id": "back"}], "request": "лише спина"},
    )
    assert response.status_code == 200, response.text
    prompt = "\n".join(message["content"] for message in captured["messages"])
    assert "Workout: Custom day" in prompt
    assert "- back: Back" in prompt


def test_steer_route_refuses_a_request_without_a_selection(client, monkeypatch):
    configure(monkeypatch)

    def exploding_provider(config, messages, *, transport=None):
        raise AssertionError("the provider must not be called without a selection")

    monkeypatch.setattr(ai, "steer_answer", exploding_provider)
    response = client.post(
        "/api/ai/workout-steer", json={"request": "без штанги"}
    )
    assert response.status_code == 400
    assert "Selection must contain at least one muscle group" in response.json()["detail"]


def test_steer_route_rejects_an_empty_request_without_calling_the_provider(
    client, monkeypatch
):
    configure(monkeypatch)

    def exploding_provider(config, messages, *, transport=None):
        raise AssertionError("the provider must not be called for a blank request")

    monkeypatch.setattr(ai, "steer_answer", exploding_provider)
    for request in ("", "   "):
        response = client.post(
            "/api/ai/workout-steer",
            json={**starter_selection(client, 1), "request": request},
        )
        assert response.status_code in (400, 422), (request, response.text)


def test_steer_route_returns_503_when_the_provider_times_out(client, monkeypatch):
    configure(monkeypatch)

    def timing_out(config, messages, *, transport=None):
        raise ai.AiProviderError("AI-провайдер не відповів за 30 с")

    monkeypatch.setattr(ai, "steer_answer", timing_out)
    response = client.post(
        "/api/ai/workout-steer",
        json={**starter_selection(client, 1), "request": "30 хвилин"},
    )
    assert response.status_code == 503
    assert "30" in response.json()["detail"]


def test_steer_route_retries_once_then_returns_503_on_malformed_output(
    client, monkeypatch
):
    configure(monkeypatch)
    calls = []

    def fake_chat_completion(config, messages, *, transport=None):
        calls.append(messages)
        return "не json"

    monkeypatch.setattr(ai, "chat_completion", fake_chat_completion)
    response = client.post(
        "/api/ai/workout-steer",
        json={**starter_selection(client, 1), "request": "без штанги"},
    )
    assert response.status_code == 503
    assert "формат" in response.json()["detail"]
    assert len(calls) == 2


def test_steer_route_retries_then_answers_when_the_second_output_is_valid(
    client, monkeypatch
):
    configure(monkeypatch)
    outputs = [
        "не json",
        '{"overrides": {"exclude_equipment": ["barbell"]}, "unachievable": []}',
    ]
    calls = []

    def fake_chat_completion(config, messages, *, transport=None):
        calls.append(messages)
        return outputs.pop(0)

    monkeypatch.setattr(ai, "chat_completion", fake_chat_completion)
    response = client.post(
        "/api/ai/workout-steer",
        json={**starter_selection(client, 1), "request": "без штанги"},
    )
    assert response.status_code == 200
    assert response.json() == {
        "overrides": {"exclude_equipment": ["barbell"]},
        "unachievable": [],
    }
    assert len(calls) == 2


def test_steer_route_returns_503_when_ai_is_unconfigured(client):
    response = client.post(
        "/api/ai/workout-steer",
        json={**starter_selection(client, 1), "request": "без штанги"},
    )
    assert response.status_code == 503
    assert "GYM_AI" in response.json()["detail"]


# -------------------------------------------------------------- explain route
def test_explain_route_returns_a_grounded_rationale(client, exercises, monkeypatch):
    configure(monkeypatch)
    workout = client.post(
        "/api/workouts/generate", json={**starter_selection(client, 1), "seed": 4}
    ).json()
    captured = {}

    def fake_explain_answer(config, messages, *, transport=None):
        captured["messages"] = messages
        return {"rationale": "План ротує вправи з попередніх тренувань. Прес завжди один."}

    monkeypatch.setattr(ai, "explain_answer", fake_explain_answer)
    response = client.post(
        "/api/ai/workout-explain",
        json={
            **starter_selection(client, 1),
            "lineup": _lineup(workout),
            "overrides": {"per_group_count": 9},
        },
    )
    assert response.status_code == 200
    assert response.json() == {
        "rationale": "План ротує вправи з попередніх тренувань. Прес завжди один."
    }

    prompt = "\n".join(message["content"] for message in captured["messages"])
    for group in workout["groups"]:
        assert MUSCLE_GROUP_NAMES_EN[group["muscle_group_id"]] in prompt
        for exercise in group["exercises"]:
            assert exercise["name_en"] in prompt
    # An exercise from the other training day is never injected into the prompt.
    other = exercises[("quads", "Присідання зі штангою")]
    assert other["name"] not in prompt
    assert other["name_en"] not in prompt
    # The override is clamped before it is described, not echoed raw.
    assert "per_group_count=4" in prompt
    assert "per_group_count=9" not in prompt


def test_explain_route_returns_503_when_the_provider_fails(client, monkeypatch):
    configure(monkeypatch)
    workout = client.post(
        "/api/workouts/generate", json={**starter_selection(client, 2), "seed": 2}
    ).json()

    def failing(config, messages, *, transport=None):
        raise ai.AiProviderError("Не вдалося з'єднатися з AI-провайдером")

    monkeypatch.setattr(ai, "explain_answer", failing)
    response = client.post(
        "/api/ai/workout-explain",
        json={**starter_selection(client, 2), "lineup": _lineup(workout)},
    )
    assert response.status_code == 503
    assert "AI-провайдер" in response.json()["detail"]


def test_explain_route_retries_once_then_returns_503_on_malformed_output(
    client, monkeypatch
):
    configure(monkeypatch)
    workout = client.post(
        "/api/workouts/generate", json={**starter_selection(client, 1), "seed": 1}
    ).json()
    calls = []

    def fake_chat_completion(config, messages, *, transport=None):
        calls.append(messages)
        return '{"rationale": ""}'

    monkeypatch.setattr(ai, "chat_completion", fake_chat_completion)
    response = client.post(
        "/api/ai/workout-explain",
        json={**starter_selection(client, 1), "lineup": _lineup(workout)},
    )
    assert response.status_code == 503
    assert "формат" in response.json()["detail"]
    assert len(calls) == 2


def test_explain_route_rejects_an_empty_lineup_without_a_provider_call(
    client, monkeypatch
):
    configure(monkeypatch)

    def exploding_provider(config, messages, *, transport=None):
        raise AssertionError("the provider must not be called for an empty lineup")

    monkeypatch.setattr(ai, "explain_answer", exploding_provider)
    response = client.post(
        "/api/ai/workout-explain",
        json={**starter_selection(client, 1), "lineup": []},
    )
    assert response.status_code == 422


# ------------------------------------------------------- generate + overrides
def test_generate_applies_validated_overrides_and_reports_rejected_notes(client):
    workout = client.post(
        "/api/workouts/generate",
        json={
            **starter_selection(client, 1),
            "seed": 3,
            "overrides": {
                "per_group_count": 9,
                "exclude_equipment": ["barbell"],
                "skip_groups": ["triceps"],
            },
        },
    ).json()
    assert workout["per_group_count"] == 4
    assert workout["applied_overrides"]["per_group_count"] == 4
    assert any(
        "Exercises per group clamped to 4" in note
        for note in workout["rejected_overrides"]
    )
    group_ids = [group["muscle_group_id"] for group in workout["groups"]]
    assert "triceps" not in group_ids
    assert "abs" in group_ids
    assert len(_group(workout, "abs")["exercises"]) == 1
    for group in workout["groups"]:
        assert len(group["exercises"]) <= 4, group["muscle_group_id"]
        for exercise in group["exercises"]:
            assert exercise["equipment"] != "barbell", group["muscle_group_id"]


def test_generate_skips_a_group_but_keeps_the_other_selection_members(client):
    workout = client.post(
        "/api/workouts/generate",
        json={
            **starter_selection(client, 2),
            "seed": 4,
            "overrides": {"skip_groups": ["quads"]},
        },
    ).json()
    group_ids = [group["muscle_group_id"] for group in workout["groups"]]
    assert "quads" not in group_ids
    # calves and abs are ordinary selection members here: skipping quads does
    # not touch them, and their template counts stand.
    assert "calves" in group_ids
    assert len(_group(workout, "calves")["exercises"]) == 1
    assert "abs" in group_ids


def test_generate_skipping_every_group_is_refused_and_the_workout_kept(client):
    workout = client.post(
        "/api/workouts/generate",
        json={
            "groups": [
                {"muscle_group_id": "back", "exercise_count": 2},
                {"muscle_group_id": "chest", "exercise_count": 2},
            ],
            "seed": 9,
            "overrides": {"skip_groups": ["back", "chest"]},
        },
    ).json()
    assert [group["muscle_group_id"] for group in workout["groups"]] == ["back", "chest"]
    assert any(
        "Cannot skip every group" in note
        for note in workout["rejected_overrides"]
    )


def test_generate_without_overrides_is_unchanged(client):
    selection = starter_selection(client, 1)
    first = client.post(
        "/api/workouts/generate", json={**selection, "seed": 9}
    ).json()
    second = client.post(
        "/api/workouts/generate", json={**selection, "seed": 9}
    ).json()
    assert first == second
    assert "applied_overrides" not in first
    assert "rejected_overrides" not in first
    assert first["per_group_count"] == 3
    assert first["warnings"] == []


def test_focus_group_adds_one_exercise_without_exceeding_the_maximum(client):
    workout = client.post(
        "/api/workouts/generate",
        json={
            **starter_selection(client, 1),
            "seed": 5,
            "overrides": {"per_group_count": 2, "focus_groups": ["back"]},
        },
    ).json()
    assert len(_group(workout, "back")["exercises"]) == 3
    assert len(_group(workout, "chest")["exercises"]) == 2

    capped = client.post(
        "/api/workouts/generate",
        json={
            **starter_selection(client, 1),
            "seed": 5,
            "overrides": {"per_group_count": 4, "focus_groups": ["back"]},
        },
    ).json()
    assert len(_group(capped, "back")["exercises"]) == 4


def test_overrides_can_never_pick_a_shoulder_unsafe_exercise(client):
    workout = client.post(
        "/api/workouts/generate",
        json={
            **starter_selection(client, 2),
            "seed": 7,
            "overrides": {
                "per_group_count": 4,
                "focus_groups": ["shoulders"],
                "extra_shoulder_caution": True,
            },
        },
    ).json()
    for group in workout["groups"]:
        for exercise in group["exercises"]:
            assert exercise["shoulder_safe"] is True, group["muscle_group_id"]
    assert any("Shoulder: extra caution today" in warning for warning in workout["warnings"])


def test_overrides_keep_the_rotation_window_and_repeat_budget(client):
    first = client.post(
        "/api/workouts/generate", json={**starter_selection(client, 1), "seed": 11}
    ).json()
    used = {exercise["id"] for group in first["groups"] for exercise in group["exercises"]}
    _log_session(client, sorted(used))

    allowed = client.get("/api/settings").json()["allowed_repeats"]
    for seed in range(3):
        workout = client.post(
            "/api/workouts/generate",
            json={
                **starter_selection(client, 1),
                "seed": seed,
                "overrides": {"per_group_count": 3},
            },
        ).json()
        selected = [
            exercise["id"]
            for group in workout["groups"]
            if group["muscle_group_id"] != "abs"
            for exercise in group["exercises"]
        ]
        repeats = sum(1 for exercise_id in selected if exercise_id in used)
        assert repeats <= allowed, seed
        assert workout["repeats_vs_previous"] == repeats, seed
        assert len(selected) == 12, seed


def test_overrides_keep_the_compound_minimum(client):
    workout = client.post(
        "/api/workouts/generate",
        json={
            **starter_selection(client, 1),
            "seed": 6,
            "overrides": {"per_group_count": 3},
        },
    ).json()
    for group in workout["groups"]:
        if group["muscle_group_id"] == "abs":
            continue
        assert any(
            exercise["type"] == "compound" for exercise in group["exercises"]
        ), group["muscle_group_id"]


# ------------------------------------------------------------------------ UI
def _css_declarations(css: str) -> dict[str, str]:
    """Flatten a stylesheet into selector -> declarations for its simple rules."""
    without_comments = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
    declarations: dict[str, str] = {}
    for match in re.finditer(r"([^{}]+)\{([^{}]*)\}", without_comments):
        selector = " ".join(match.group(1).split())
        declarations[selector] = declarations.get(selector, "") + match.group(2)
    return declarations


def _hidden_attribute_hides(selector: str, declarations: dict[str, str]) -> bool:
    """`hidden` works unless an author rule sets another display for the element."""
    rule = declarations.get(selector)
    assert rule is not None, f"no base CSS rule for {selector}"
    display = re.search(r"(?:^|;)\s*display\s*:\s*([^;]+)", rule)
    if display is None or display.group(1).strip() == "none":
        return True
    companion = declarations.get(f"{selector}[hidden]", "")
    return bool(re.search(r"display\s*:\s*none", companion))


def test_steering_bar_and_rationale_are_ukrainian_and_hidden_until_ai_is_enabled():
    assert 'id="steering"' in INDEX_HTML
    assert 'id="steer-request"' in INDEX_HTML
    assert 'id="btn-steer"' in INDEX_HTML
    assert "Застосувати" in INDEX_HTML
    assert 'id="steer-notes"' in INDEX_HTML
    assert "Чому це сьогодні" in INDEX_HTML
    assert 'id="rationale"' in INDEX_HTML

    for selector in (
        ".steering",
        ".steering__input",
        ".steer-notes",
        ".rationale",
        ".rationale__text",
    ):
        assert selector in STYLES_CSS, selector

    # A string-only check missed the shipped bug: `.steering { display: grid }`
    # outranked the UA [hidden] rule, so the bar stayed on screen with AI off.
    # Every AI-gated block toggled through the `hidden` attribute must actually
    # disappear, i.e. either set no display or carry a `[hidden]` companion rule.
    declarations = _css_declarations(STYLES_CSS)
    for selector in (".steering", ".rationale", ".exercise__coach"):
        assert _hidden_attribute_hides(selector, declarations), (
            f"{selector} sets a display value but has no "
            f"'{selector}[hidden] {{ display: none; }}' companion rule, so the "
            "hidden attribute cannot hide it when AI is disabled"
        )
    assert ".steering[hidden] { display: none; }" in STYLES_CSS

    assert "function renderSteering()" in APP_JS
    assert 'bar.hidden = !state.ai.enabled;' in APP_JS
    assert "if (!state.ai.enabled || !state.steering.rationale) {" in APP_JS


def test_steering_calls_the_new_endpoints_and_shows_unachievable_notes():
    assert '"/api/ai/workout-steer"' in APP_JS
    assert '"/api/ai/workout-explain"' in APP_JS
    assert 'T("steering.unachievableTitle")' in APP_JS
    assert "state.steering.unachievable" in APP_JS
    # «Застосувати» regenerates exactly like «Згенерувати», overrides included,
    # for the active template / «Свій день» selection — there is no training day.
    assert "body: JSON.stringify({ ...selectionBody(), overrides: steering.overrides })" in APP_JS
    assert "day: state.day" not in APP_JS
    assert "template_name: selectionLabel()" in APP_JS
    # The rationale also follows a plain generation.
    assert "explainWorkout();" in APP_JS


def test_steering_failures_use_error_toasts_and_leave_the_rest_working():
    assert 'T("toast.steerFailed", { error: err.message })' in APP_JS
    assert 'T("toast.planExplainFailed", { error: err.message })' in APP_JS
    assert 'on("#btn-generate", "click", generateWorkout)' in APP_JS
    assert 'on("#btn-save-settings", "click", saveSettings)' in APP_JS
    assert 'on("#btn-steer", "click", applySteering)' in APP_JS
    assert "state.ai.enabled = Boolean(status && status.enabled === true);" in APP_JS
    assert "state.ai.enabled = false;" in APP_JS


# ---------------------------------------------------- provider payload compat
def test_chat_payload_omits_temperature_by_default(monkeypatch):
    """gpt-5.5 answers 400 to any explicit temperature but the provider default."""
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=_completion('{"answer": "ok"}'))

    configure(monkeypatch)
    config = ai.get_config()
    assert config.temperature is None
    messages = [{"role": "user", "content": "тест"}]
    ai.chat_completion(config, messages, transport=httpx.MockTransport(handler))
    assert "temperature" not in seen["body"]
    assert seen["body"] == {"model": "llama3.1:8b", "messages": messages}


def test_chat_payload_sends_temperature_only_when_gym_ai_temperature_is_set(
    monkeypatch,
):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=_completion('{"answer": "ok"}'))

    configure(monkeypatch, **{ai.TEMPERATURE_VAR: "0.7"})
    config = ai.get_config()
    assert config.temperature == 0.7
    messages = [{"role": "user", "content": "тест"}]
    ai.chat_completion(config, messages, transport=httpx.MockTransport(handler))
    assert seen["body"]["temperature"] == 0.7
    assert isinstance(seen["body"]["temperature"], float)
    assert seen["body"]["model"] == "llama3.1:8b"
    assert seen["body"]["messages"] == messages


def test_invalid_gym_ai_temperature_fails_fast_instead_of_being_ignored(
    client, monkeypatch
):
    configure(monkeypatch, **{ai.TEMPERATURE_VAR: "тепло"})
    body = client.get("/api/ai/status").json()
    assert body["enabled"] is False
    assert ai.TEMPERATURE_VAR in body["detail"]
    with pytest.raises(ai.AiUnconfigured) as excinfo:
        ai.get_config()
    assert ai.TEMPERATURE_VAR in str(excinfo.value)
    response = client.post(
        "/api/ai/workout-steer",
        json={**starter_selection(client, 1), "request": "без штанги"},
    )
    assert response.status_code == 503
    assert ai.TEMPERATURE_VAR in response.json()["detail"]
