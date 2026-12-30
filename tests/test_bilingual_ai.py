"""§3 of `2026-12-14-bilingual-ui`: all five AI prompts follow `settings.language`.

Contracts covered:
- every builder takes `lang: str | None = None`; `None` resolves to `en`, never
  a hidden Ukrainian fallback, and an unknown language raises;
- every prompt names the target output language (`English` / `Ukrainian`),
  passes localized exercise names (`name_en || name` in `en`), localized
  muscle-group names and localized zone labels from `backend/i18n.py`, and
  tells the model the user's input may be in English or Ukrainian;
- existing prompt contracts survive in both languages: preset intents, active
  zone set, JSON-only shapes, override bounds, `unachievable` notes, grounding;
- each route reads `stored_language(conn)` and the fresh-DB default is English;
- catalog-search 400 details follow the active language and 503 failure paths
  stay explicit.
"""

from __future__ import annotations

import re

import pytest

from backend import ai, i18n
from backend.i18n import (
    DEFAULT_LANGUAGE,
    MUSCLE_GROUP_NAMES_BY_LANG,
    RESTRICTION_ZONE_NAMES_BY_LANG,
)
from backend.seed import MUSCLE_GROUPS, RESTRICTION_ZONES
from conftest import set_language, starter_selection

CYRILLIC = re.compile(r"[А-Яа-яІіЇїЄєҐґ]")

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


def _prompt(messages: list[dict]) -> str:
    return "\n".join(message["content"] for message in messages)


BASE_EXERCISE = {
    "name": "Присідання зі штангою",
    "name_en": "Barbell squat",
    "muscle_group_id": "quads",
    "muscle_group_name": "Квадрицепс",
    "type": "compound",
    "equipment": "barbell",
    "rep_range": "8-12",
    "rest_seconds": 90,
    "level": "intermediate",
    "secondary_muscles": None,
    "risk_zones": ["knee", "lower_back"],
    "shoulder_safe": True,
    "notes": "Тримайте спину рівно",
    "notes_en": "Keep the back straight",
    "instructions": ["Станьте рівно"],
    "instructions_en": ["Stand tall"],
}

BASE_ALTERNATIVES = [
    {
        "id": 7,
        "name": "Жим ногами",
        "name_en": "Leg press",
        "equipment": "machine",
    }
]

BASE_LINEUP = [
    {
        "muscle_group_id": "back",
        "muscle_group_name": "Спина",
        "exercises": [
            {
                "name": "Тяга верхнього блока",
                "name_en": "Lat pulldown",
                "type": "compound",
                "equipment": "cable",
            }
        ],
    },
    {
        "muscle_group_id": "abs",
        "muscle_group_name": "Прес",
        "exercises": [],
    },
]

BASE_SESSION = {
    "date": "2026-12-08",
    "day_name": "Свій день",
    "template_name": None,
    "duration_minutes": 65,
    "calories": 480,
    "body_weight": 82.5,
    "feel_rating": 3,
    "discomfort": True,
    "user_notes": "felt tight shoulder",
    "complete": True,
    "exercises": [
        {
            "name": "Тяга верхнього блока",
            "name_en": "Lat pulldown",
            "muscle_group_id": "back",
            "muscle_group_name": "Спина",
            "completed": True,
        },
        {
            "name": "Жим лежачи",
            "name_en": "Bench press",
            "muscle_group_id": "chest",
            "muscle_group_name": "Груди",
            "completed": False,
        },
    ],
}

BASE_PREVIOUS = {
    **BASE_SESSION,
    "date": "2026-12-05",
    "duration_minutes": 70,
    "calories": None,
    "body_weight": None,
    "feel_rating": 2,
    "discomfort": False,
    "user_notes": None,
    "complete": True,
}

SPARSE_SESSION = {
    "date": "2026-12-08",
    "day_name": "Свій день",
    "template_name": None,
    "duration_minutes": None,
    "calories": None,
    "body_weight": None,
    "feel_rating": None,
    "discomfort": None,
    "user_notes": None,
    "complete": True,
    "exercises": [
        {
            "name": "Тяга верхнього блока",
            "name_en": "Lat pulldown",
            "muscle_group_id": "back",
            "muscle_group_name": "Спина",
            "completed": True,
        }
    ],
}


def _coach_messages(lang, **overrides):
    return ai.build_messages(
        BASE_EXERCISE,
        BASE_ALTERNATIVES,
        mode=overrides.get("mode", "safety"),
        question=overrides.get("question"),
        active_zones=overrides.get("active_zones", ["knee", "lower_back"]),
        lang=lang,
    )


def _steer_messages(lang):
    return ai.build_steer_messages(
        "Day 2",
        [
            {"id": "back", "name": "Спина"},
            {"id": "quads", "name": "Квадрицепс"},
        ],
        "30 minutes, no barbell",
        lang=lang,
    )


def _explain_messages(lang, overrides=None, request=None):
    return ai.build_explain_messages(
        "Day 1",
        BASE_LINEUP,
        overrides,
        request,
        lang=lang,
    )


def _debrief_messages(lang, session=None, previous=None):
    return ai.build_debrief_messages(
        session if session is not None else BASE_SESSION,
        previous if previous is not None else [BASE_PREVIOUS],
        lang=lang,
    )


def _catalog_messages(lang, request="rear delts without barbell"):
    return ai.build_catalog_search_messages(MUSCLE_GROUPS, request, lang=lang)


# --------------------------------------------------------------- language plumbing
def test_all_five_builders_default_to_english_and_reject_unknown_languages():
    builders = {
        "coach": lambda lang=None: _coach_messages(lang, active_zones=[]),
        "steer": lambda lang=None: _steer_messages(lang),
        "explain": lambda lang=None: _explain_messages(lang),
        "debrief": lambda lang=None: _debrief_messages(
            lang, session={"date": "2026-12-01", "exercises": []}, previous=[]
        ),
        "catalog": lambda lang=None: _catalog_messages(lang),
    }
    for name, build in builders.items():
        prompt = _prompt(build())
        assert "Answer ONLY in English" in prompt, name
        assert "English or Ukrainian" in prompt, name
        assert "Відповідай ВИКЛЮЧНО українською" not in prompt, name
        with pytest.raises(ValueError, match="unsupported language"):
            build("de")
    assert DEFAULT_LANGUAGE == "en"
    assert ai.zone_labels(["lower_back", "knee"]) == "Knee, Lower back"
    assert ai.zone_labels(["lower_back", "knee"], "uk") == "Коліно, Поперек"
    assert ai.injury_baseline([], "en") == ""
    assert ai.injury_baseline([], "uk") == ""


# ----------------------------------------------------------------- exercise coach
def test_exercise_coach_prompt_is_bilingual_with_localized_names_groups_and_zones():
    en = _prompt(_coach_messages("en"))
    assert "Answer ONLY in English" in en
    assert "English or Ukrainian" in en
    assert "<text in English>" in en
    assert "suggested_exercise_ids" in en
    assert "Exercise: Barbell squat" in en
    assert "Muscle group: Quads" in en
    assert "Level: Intermediate" in en
    assert "Risk zones: Knee, Lower back" in en
    assert "The user has active restrictions: Knee, Lower back" in en
    assert "Notes: Keep the back straight" in en
    assert "Execution steps: 1. Stand tall" in en
    assert "id=7: Leg press" in en
    assert "safe for zones: Knee, Lower back" in en
    assert "safely with active restrictions (Knee, Lower back)" in en
    # All supplied data is localized, so the English prompt carries no Cyrillic.
    assert not CYRILLIC.search(en)

    uk = _prompt(_coach_messages("uk"))
    assert "Відповідай ВИКЛЮЧНО українською" in uk
    assert "англійською або українською" in uk
    assert "<текст українською>" in uk
    assert "suggested_exercise_ids" in uk
    assert "Вправа: Присідання зі штангою (Barbell squat)" in uk
    assert "Група м'язів: Квадрицепс" in uk
    assert "Рівень: Середній" in uk
    assert "Зони ризику: Коліно, Поперек" in uk
    assert "У користувача активні обмеження: Коліно, Поперек" in uk
    assert "Нотатки: Тримайте спину рівно" in uk
    assert "Кроки виконання: 1. Станьте рівно" in uk
    assert "id=7: Жим ногами" in uk
    assert "безпечні для зон: Коліно, Поперек" in uk
    assert "з активними обмеженнями (Коліно, Поперек)" in uk


@pytest.mark.parametrize(
    ("lang", "expected"),
    [
        ("en", "Give 3–5 specific technique cues"),
        ("uk", "Дай 3–5 конкретних підказок з техніки"),
    ],
)
def test_exercise_coach_cues_mode_contract_survives_in_both_languages(lang, expected):
    prompt = _prompt(_coach_messages(lang, mode="cues", active_zones=[]))
    assert expected in prompt
    assert '{"answer"' in prompt
    assert "suggested_exercise_ids" in prompt


@pytest.mark.parametrize(
    ("lang", "expected", "restriction"),
    [
        (
            "en",
            "EXCLUSIVELY from the allowed exercise list",
            "Return ONLY a JSON object",
        ),
        (
            "uk",
            "ВИКЛЮЧНО зі списку дозволених вправ",
            "Поверни ЛИШЕ JSON",
        ),
    ],
)
def test_exercise_coach_alternatives_mode_contract_survives_in_both_languages(
    lang, expected, restriction
):
    prompt = _prompt(_coach_messages(lang, mode="alternatives", active_zones=[]))
    assert expected in prompt
    assert restriction in prompt
    assert "id=7: " in prompt
    assert "id=999" not in prompt


@pytest.mark.parametrize(
    ("lang", "question", "label", "output_rule"),
    [
        ("en", "Чи безпечно для коліна?", "User question: ", "Answer ONLY in English"),
        ("uk", "Is this safe for my knee?", "Питання користувача: ", "Відповідай ВИКЛЮЧНО українською"),
    ],
)
def test_exercise_coach_free_text_accepts_either_input_language(
    lang, question, label, output_rule
):
    prompt = _prompt(_coach_messages(lang, mode=None, question=question))
    assert f"{label}{question}" in prompt
    assert output_rule in prompt
    if lang == "en":
        assert "English or Ukrainian" in prompt
    else:
        assert "англійською або українською" in prompt


def test_exercise_coach_route_prompt_follows_the_stored_language(client, exercises, monkeypatch):
    configure(monkeypatch)
    captured = {}

    def fake_coach_answer(config, messages, *, transport=None):
        captured["messages"] = messages
        return {"answer": "ok", "suggested_exercise_ids": []}

    monkeypatch.setattr(ai, "coach_answer", fake_coach_answer)
    target = exercises[("quads", "Присідання зі штангою")]
    restrictions = client.put(
        "/api/restrictions", json={"restrictions": ["knee", "lower_back"]}
    )
    assert restrictions.status_code == 200

    response = client.post(
        "/api/ai/exercise-coach",
        json={"exercise_id": target["id"], "question": "Чи безпечно для коліна?"},
    )
    assert response.status_code == 200
    prompt = _prompt(captured["messages"])
    assert "Answer ONLY in English" in prompt
    assert "User question: Чи безпечно для коліна?" in prompt
    assert "The user has active restrictions: Knee, Lower back" in prompt
    assert "Risk zones: Knee, Lower back" in prompt
    assert target["name_en"] in prompt
    assert "Відповідай ВИКЛЮЧНО українською" not in prompt

    set_language(client, "uk")
    response = client.post(
        "/api/ai/exercise-coach",
        json={"exercise_id": target["id"], "question": "Is this safe for my knee?"},
    )
    assert response.status_code == 200
    prompt = _prompt(captured["messages"])
    assert "Відповідай ВИКЛЮЧНО українською" in prompt
    assert "Питання користувача: Is this safe for my knee?" in prompt
    assert "У користувача активні обмеження: Коліно, Поперек" in prompt
    assert "Зони ризику: Коліно, Поперек" in prompt
    assert target["name"] in prompt


# ------------------------------------------------------------------ workout steer
def test_workout_steer_prompt_is_bilingual_and_keeps_every_override_contract():
    en = _prompt(_steer_messages("en"))
    assert "Answer ONLY in English" in en
    assert "English or Ukrainian" in en
    assert "Workout: Day 2" in en
    assert "Workout groups:" in en
    assert "- back: Back" in en
    assert "- quads: Quads" in en
    assert "User request: 30 minutes, no barbell" in en
    assert "not all at once" in en
    assert "cannot be fulfilled" in en
    assert "Return ONLY a JSON object" in en
    assert not CYRILLIC.search(en)

    uk = _prompt(_steer_messages("uk"))
    assert "Відповідай ВИКЛЮЧНО українською" in uk
    assert "англійською або українською" in uk
    assert "Тренування: Day 2" in uk
    assert "Групи тренування:" in uk
    assert "- back: Спина" in uk
    assert "- quads: Квадрицепс" in uk
    assert "Запит користувача: 30 minutes, no barbell" in uk
    assert "не всі одразу" in uk
    assert "неможливо виконати" in uk
    assert "Поверни ЛИШЕ JSON" in uk

    for prompt in (en, uk):
        for token in (
            "per_group_count",
            "2–4",
            "exclude_equipment",
            "focus_groups",
            "skip_groups",
            "extra_shoulder_caution",
            "max_level",
            "barbell",
            "dumbbell",
            "machine",
            "cable",
            "bodyweight",
            "beginner",
            "intermediate",
            "expert",
            '"overrides"',
            '"unachievable"',
        ):
            assert token in prompt, token
        # Steering never receives the stored restriction set.
        for lang_key in ("en", "uk"):
            for label in RESTRICTION_ZONE_NAMES_BY_LANG[lang_key].values():
                assert label not in prompt, label

    custom = _prompt(
        ai.build_steer_messages(
            "Мій сплит",
            [{"id": "back", "name": "Спина"}],
            "shorten",
            lang="en",
        )
    )
    assert "Workout: Мій сплит" in custom
    assert "- back: Back" in custom


def test_workout_steer_route_prompt_follows_the_stored_language_and_localizes_labels(
    client, monkeypatch
):
    configure(monkeypatch)
    captured = {}

    def fake_steer_answer(config, messages, *, transport=None):
        captured["messages"] = messages
        return {
            "overrides": {"per_group_count": 9},
            "unachievable": ["Cannot skip every group of the workout — skip cancelled"],
        }

    monkeypatch.setattr(ai, "steer_answer", fake_steer_answer)
    payload = {"groups": [{"muscle_group_id": "back"}], "request": "30 minutes"}

    response = client.post("/api/ai/workout-steer", json=payload)
    assert response.status_code == 200
    body = response.json()
    assert body["overrides"]["per_group_count"] == 4  # clamping stays intact
    assert any(
        "clamped to 4" in note and "allowed 2–4" in note
        for note in body["unachievable"]
    )
    assert (
        "Cannot skip every group of the workout — skip cancelled"
        in body["unachievable"]
    )
    prompt = _prompt(captured["messages"])
    assert "Answer ONLY in English" in prompt
    assert "Workout: Custom day" in prompt
    assert "- back: Back" in prompt
    assert "User request: 30 minutes" in prompt

    set_language(client, "uk")
    response = client.post("/api/ai/workout-steer", json=payload)
    assert response.status_code == 200
    prompt = _prompt(captured["messages"])
    assert "Відповідай ВИКЛЮЧНО українською" in prompt
    assert "Тренування: Свій день" in prompt
    assert "- back: Спина" in prompt
    assert "Запит користувача: 30 minutes" in prompt

    created = client.post(
        "/api/templates",
        json={
            "name": "Мій сплит",
            "groups": [{"muscle_group_id": "back", "exercise_count": 2}],
        },
    )
    assert created.status_code == 201, created.text
    template = created.json()
    custom_payload = {"template_id": template["id"], "request": "shorten"}
    response = client.post("/api/ai/workout-steer", json=custom_payload)
    assert response.status_code == 200
    assert "Тренування: Мій сплит" in _prompt(captured["messages"])

    set_language(client, "en")
    response = client.post("/api/ai/workout-steer", json=custom_payload)
    assert response.status_code == 200
    prompt = _prompt(captured["messages"])
    assert "Workout: Мій сплит" in prompt
    assert "- back: Back" in prompt


# ----------------------------------------------------------------- workout explain
def test_workout_explain_prompt_is_bilingual_with_localized_lineup_and_contract():
    en = _prompt(_explain_messages("en", {"per_group_count": 4}, "make it shorter"))
    assert "Answer ONLY in English" in en
    assert "English or Ukrainian" in en
    assert "Workout: Day 1" in en
    assert "Generated plan:" in en
    assert "Back: Lat pulldown (compound, cable)" in en
    assert "Abs: (empty)" in en
    assert "Applied constraints: per_group_count=4" in en
    assert "User request: make it shorter" in en
    assert "2–3 sentences in English" in en
    assert '{"rationale"' in en
    assert not CYRILLIC.search(en)

    uk = _prompt(
        _explain_messages("uk", {"per_group_count": 4}, "зробіть коротше")
    )
    assert "Відповідай ВИКЛЮЧНО українською" in uk
    assert "англійською або українською" in uk
    assert "Тренування: Day 1" in uk
    assert "Згенерований план:" in uk
    assert "Спина: Тяга верхнього блока (compound, cable)" in uk
    assert "Прес: (порожньо)" in uk
    assert "Застосовані обмеження: per_group_count=4" in uk
    assert "Запит користувача: зробіть коротше" in uk
    assert "2–3 речення українською" in uk
    assert '{"rationale"' in uk

    en_default = _prompt(_explain_messages("en", None, None))
    assert "Applied constraints: none (default settings)" in en_default
    uk_default = _prompt(_explain_messages("uk", None, None))
    assert "Застосовані обмеження: немає (стандартні налаштування)" in uk_default


def _lineup_payload(workout: dict) -> list[dict]:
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


def test_workout_explain_route_prompt_follows_the_stored_language(client, monkeypatch):
    configure(monkeypatch)
    captured = {}

    def fake_explain_answer(config, messages, *, transport=None):
        captured["messages"] = messages
        return {"rationale": "ok"}

    monkeypatch.setattr(ai, "explain_answer", fake_explain_answer)
    selection = starter_selection(client, 1)
    template = next(
        t for t in client.get("/api/templates").json() if t["sort_order"] == 0
    )
    workout = client.post(
        "/api/workouts/generate", json={**selection, "seed": 4}
    ).json()
    body = {
        **selection,
        "lineup": _lineup_payload(workout),
        "overrides": {"per_group_count": 9},
    }

    response = client.post("/api/ai/workout-explain", json=body)
    assert response.status_code == 200
    prompt = _prompt(captured["messages"])
    assert "Answer ONLY in English" in prompt
    assert f"Workout: {template['name']}" in prompt
    for group in workout["groups"]:
        assert MUSCLE_GROUP_NAMES_BY_LANG["en"][group["muscle_group_id"]] in prompt
        for exercise in group["exercises"]:
            assert exercise["name_en"] in prompt
    assert "Applied constraints: per_group_count=4" in prompt
    assert "per_group_count=9" not in prompt

    set_language(client, "uk")
    response = client.post("/api/ai/workout-explain", json=body)
    assert response.status_code == 200
    prompt = _prompt(captured["messages"])
    assert "Відповідай ВИКЛЮЧНО українською" in prompt
    assert "Тренування: 🏋️ День 1 · Спина / Груди / Руки" in prompt
    for group in workout["groups"]:
        assert MUSCLE_GROUP_NAMES_BY_LANG["uk"][group["muscle_group_id"]] in prompt
        for exercise in group["exercises"]:
            assert exercise["name"] in prompt
    assert "Застосовані обмеження: per_group_count=4" in prompt


# ------------------------------------------------------------------ session debrief
def test_session_debrief_prompt_is_bilingual_with_localized_labels_and_gap_contract():
    en = _prompt(_debrief_messages("en"))
    assert "Answer ONLY in English" in en
    assert "English or Ukrainian" in en
    assert "Workout debrief" in en
    assert "2–5 sentences" in en
    assert "do not state any number for it" in en
    assert '{"debrief"' in en
    assert "This workout:" in en
    assert "Current workout" in en
    assert "Date: 2026-12-08" in en
    assert "Workout: Custom day" in en
    assert "Status: completed" in en
    assert "Duration: 65 min" in en
    assert "Calories: 480 kcal" in en
    assert "Body weight: 82.5 kg" in en
    assert "Difficulty rating: 3 of 4 (Hard)" in en
    assert "Discomfort: yes" in en
    assert "User note: felt tight shoulder" in en
    assert "Exercises: completed 1 of 2" in en
    assert "- Lat pulldown (Back) — completed" in en
    assert "- Bench press (Chest) — not completed" in en
    assert "Previous workouts (newest first):" in en
    assert "Previous workout 1" in en
    assert "Date: 2026-12-05" in en
    assert "Duration: 70 min" in en
    assert "Difficulty rating: 2 of 4 (Normal)" in en
    assert "Discomfort: no" in en
    assert not CYRILLIC.search(en)

    uk = _prompt(_debrief_messages("uk"))
    assert "Відповідай ВИКЛЮЧНО українською" in uk
    assert "англійською або українською" in uk
    assert "Підсумок тренування" in uk
    assert "2–5 речень" in uk
    assert "не називай для нього" in uk
    assert '{"debrief"' in uk
    assert "Це тренування:" in uk
    assert "Поточне тренування" in uk
    assert "Дата: 2026-12-08" in uk
    assert "Тренування: Свій день" in uk
    assert "Статус: завершено" in uk
    assert "Тривалість: 65 хв" in uk
    assert "Калорії: 480 ккал" in uk
    assert "Вага тіла: 82.5 кг" in uk
    assert "Оцінка складності: 3 з 4 (Важко)" in uk
    assert "Дискомфорт: так" in uk
    assert "Нотатка користувача: felt tight shoulder" in uk
    assert "Вправи: виконано 1 з 2" in uk
    assert "- Тяга верхнього блока (Спина) — виконано" in uk
    assert "- Жим лежачи (Груди) — не виконано" in uk
    assert "Попередні тренування (від найновішого):" in uk
    assert "Попереднє тренування 1" in uk
    assert "Тривалість: 70 хв" in uk
    assert "Дискомфорт: ні" in uk


@pytest.mark.parametrize(
    ("lang", "absent", "empty_history"),
    [
        (
            "en",
            (
                "Duration:",
                "Calories:",
                "Body weight:",
                "Difficulty rating:",
                "Discomfort:",
                "User note:",
            ),
            "No previous workouts: history is empty.",
        ),
        (
            "uk",
            (
                "Тривалість:",
                "Калорії:",
                "Вага тіла:",
                "Оцінка складності:",
                "Дискомфорт:",
                "Нотатка користувача:",
            ),
            "Попередніх тренувань немає: історія порожня.",
        ),
    ],
)
def test_debrief_prompt_omits_missing_metrics_in_both_languages(
    lang, absent, empty_history
):
    prompt = _prompt(
        _debrief_messages(lang, session=SPARSE_SESSION, previous=[])
    )
    for label in absent:
        assert label not in prompt, label
    assert empty_history in prompt
    if lang == "en":
        assert "Exercises: completed 1 of 1" in prompt
        assert "- Lat pulldown (Back) — completed" in prompt
    else:
        assert "Вправи: виконано 1 з 1" in prompt
        assert "- Тяга верхнього блока (Спина) — виконано" in prompt


def test_session_debrief_route_prompt_follows_the_stored_language(client, monkeypatch):
    configure(monkeypatch)
    captured = {}

    def fake_debrief_answer(config, messages, *, transport=None):
        captured["messages"] = messages
        return {"debrief": "ok"}

    monkeypatch.setattr(ai, "debrief_answer", fake_debrief_answer)
    body = {"session": BASE_SESSION, "previous": [BASE_PREVIOUS]}

    response = client.post("/api/ai/session-debrief", json=body)
    assert response.status_code == 200
    prompt = _prompt(captured["messages"])
    assert "Answer ONLY in English" in prompt
    assert "Current workout" in prompt
    assert "- Lat pulldown (Back) — completed" in prompt
    assert "Previous workout 1" in prompt

    set_language(client, "uk")
    response = client.post("/api/ai/session-debrief", json=body)
    assert response.status_code == 200
    prompt = _prompt(captured["messages"])
    assert "Відповідай ВИКЛЮЧНО українською" in prompt
    assert "Поточне тренування" in prompt
    assert "- Тяга верхнього блока (Спина) — виконано" in prompt
    assert "Попереднє тренування 1" in prompt


# ----------------------------------------------------------------- catalog search
def test_catalog_search_prompt_is_bilingual_with_localized_groups_and_zones():
    en = _prompt(_catalog_messages("en"))
    assert "Answer ONLY in English" in en
    assert "English or Ukrainian" in en
    assert "one short sentence in English" in en
    assert "Muscle groups (id: name):" in en
    for group_id, label in MUSCLE_GROUP_NAMES_BY_LANG["en"].items():
        assert f"{group_id}: {label}" in en
    assert (
        "Restriction zones (safe_zones): "
        "shoulder (Shoulder), knee (Knee), lower_back (Lower back), "
        "elbow_wrist (Elbow / wrist)"
    ) in en
    assert "User request: rear delts without barbell" in en
    assert '{"criteria"' in en
    assert "exercise_id" not in en
    assert "suggested_exercise_ids" not in en
    assert not CYRILLIC.search(en)

    uk = _prompt(_catalog_messages("uk"))
    assert "Відповідай ВИКЛЮЧНО українською" in uk
    assert "англійською або українською" in uk
    assert "одне коротке речення українською" in uk
    assert "Групи м'язів (id: назва):" in uk
    for group_id, label in MUSCLE_GROUP_NAMES_BY_LANG["uk"].items():
        assert f"{group_id}: {label}" in uk
    for zone in RESTRICTION_ZONES:
        assert f"{zone} ({RESTRICTION_ZONE_NAMES_BY_LANG['uk'][zone]})" in uk
    assert "Запит користувача: rear delts without barbell" in uk
    assert '{"criteria"' in uk
    assert "exercise_id" not in uk
    assert "suggested_exercise_ids" not in uk

    for prompt in (en, uk):
        for equipment in ("barbell", "dumbbell", "machine", "cable", "bodyweight"):
            assert equipment in prompt, equipment
        for level in ("beginner", "intermediate", "expert"):
            assert level in prompt, level
        for exercise_type in ("compound", "isolation"):
            assert exercise_type in prompt, exercise_type
        for zone in RESTRICTION_ZONES:
            assert zone in prompt, zone
        assert "secondary_muscles" in prompt
        assert "keywords" in prompt
        assert "safe_zones" in prompt


def test_catalog_search_route_400_details_localize_and_503_paths_stay_intact(
    client, monkeypatch
):
    # 503 unconfigured on the fresh (English) database.
    unconfigured = client.post("/api/ai/catalog-search", json={"query": "rear delts"})
    assert unconfigured.status_code == 503
    assert unconfigured.json()["detail"]
    assert "exercises" not in unconfigured.json()

    configure(monkeypatch)
    original_answer = ai.catalog_search_answer
    captured = {}

    def fake_answer(config, messages, *, transport=None):
        captured["messages"] = messages
        return {"criteria": {}, "explanation": "ok"}

    monkeypatch.setattr(ai, "catalog_search_answer", fake_answer)
    response = client.post(
        "/api/ai/catalog-search", json={"query": "rear delts without barbell"}
    )
    assert response.status_code == 200
    prompt = _prompt(captured["messages"])
    assert "Answer ONLY in English" in prompt
    assert "chest: Chest" in prompt
    assert "knee (Knee)" in prompt
    assert "User request: rear delts without barbell" in prompt

    def exploding(*args, **kwargs):
        raise AssertionError("provider must not be called for a 400 query")

    monkeypatch.setattr(ai, "catalog_search_answer", exploding)
    for query, key, kwargs in (
        ("   ", "catalog_query_empty", {}),
        ("x" * 301, "catalog_query_too_long", {"max": 300}),
    ):
        bad = client.post("/api/ai/catalog-search", json={"query": query})
        assert bad.status_code == 400, (query[:10], bad.text)
        assert bad.json()["detail"] == i18n.t("en", key, **kwargs)

    set_language(client, "uk")
    monkeypatch.setattr(ai, "catalog_search_answer", fake_answer)
    response = client.post(
        "/api/ai/catalog-search", json={"query": "rear delts without barbell"}
    )
    assert response.status_code == 200
    prompt = _prompt(captured["messages"])
    assert "Відповідай ВИКЛЮЧНО українською" in prompt
    assert "chest: Груди" in prompt
    assert "knee (Коліно)" in prompt
    assert "Запит користувача: rear delts without barbell" in prompt

    monkeypatch.setattr(ai, "catalog_search_answer", exploding)
    for query, key, kwargs in (
        ("   ", "catalog_query_empty", {}),
        ("x" * 301, "catalog_query_too_long", {"max": 300}),
    ):
        bad = client.post("/api/ai/catalog-search", json={"query": query})
        assert bad.status_code == 400, (query[:10], bad.text)
        assert bad.json()["detail"] == i18n.t("uk", key, **kwargs)

    # 503 provider failure and malformed-after-retry stay explicit in both languages.
    for lang in ("en", "uk"):
        set_language(client, lang)

        def timing_out(config, messages, *, transport=None):
            raise ai.AiProviderError("AI-провайдер не відповів за 30 с")

        monkeypatch.setattr(ai, "catalog_search_answer", timing_out)
        failed = client.post("/api/ai/catalog-search", json={"query": "rear delts"})
        assert failed.status_code == 503
        assert failed.json()["detail"]
        assert "exercises" not in failed.json()

        calls = []

        def malformed(config, messages, *, transport=None):
            calls.append(messages)
            return "не json"

        monkeypatch.setattr(ai, "catalog_search_answer", original_answer)
        monkeypatch.setattr(ai, "chat_completion", malformed)
        broken = client.post("/api/ai/catalog-search", json={"query": "rear delts"})
        assert broken.status_code == 503
        assert broken.json()["detail"]
        assert len(calls) == 2


# --------------------------------------------------------------- route wiring sanity
def test_every_ai_route_reads_the_stored_language():
    """Static contract: all five builders are called with an explicit `lang=`."""
    from pathlib import Path

    source = (Path(__file__).resolve().parent.parent / "backend" / "main.py").read_text(
        encoding="utf-8"
    )
    for builder in (
        "ai.build_messages(",
        "ai.build_steer_messages(",
        "ai.build_explain_messages(",
        "ai.build_debrief_messages(",
        "ai.build_catalog_search_messages(",
    ):
        start = source.index(builder)
        segment = source[start : source.index("try:", start)]
        assert "lang=" in segment, builder
        assert "stored_language(" in segment or "lang=lang" in segment, builder
    assert "def stored_language(" in source
    assert "lang=stored_language(conn)" in source  # session-debrief reads the stored language

