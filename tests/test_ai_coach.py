"""ai-technique-coach: status, grounded coaching, explicit failure, UI gating.

The contracts named here are the ones the user experiences: the coach is either
fully configured or visibly absent, an answer is grounded in the exercise's own
catalog data plus the shoulder-injury baseline, model-returned exercise ids are
never trusted, every provider failure is an explicit 503 instead of an invented
answer, and the catalog/session screens only grow coach controls when the
status endpoint reports enabled.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import httpx
import pytest

from backend import ai, db

PROJECT_ROOT = Path(__file__).resolve().parent.parent
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
I18N_JS = (PROJECT_ROOT / "static" / "i18n.js").read_text(encoding="utf-8")
STYLES_CSS = (PROJECT_ROOT / "static" / "styles.css").read_text(encoding="utf-8")
CASE_SCRIPT = PROJECT_ROOT / "tests" / "session_card_sections.test.js"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def _run_case(case: str, lang: str = "uk") -> dict:
    result = subprocess.run(
        ["node", str(CASE_SCRIPT), case, lang],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "{}")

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


def _steps(exercise_id: int, steps: list[str]) -> None:
    conn = db.connect()
    try:
        conn.execute(
            "UPDATE exercises SET instructions = ? WHERE id = ?",
            (json.dumps(steps, ensure_ascii=False), exercise_id),
        )
        conn.commit()
    finally:
        conn.close()


# --------------------------------------------------------------------- status
def test_ai_status_reports_disabled_when_no_variable_is_set(client):
    response = client.get("/api/ai/status")
    assert response.status_code == 200
    assert response.json() == {"enabled": False, "provider": None, "detail": None}


def test_ai_status_reports_enabled_provider_and_never_echoes_secrets(client, monkeypatch):
    values = configure(monkeypatch)
    response = client.get("/api/ai/status")
    body = response.json()
    assert body == {"enabled": True, "provider": "ollama", "detail": None}
    text = response.text
    for secret in (values[ai.API_KEY_VAR], values[ai.BASE_URL_VAR], "11434"):
        assert secret not in text, secret


def test_ai_status_names_missing_variables_for_partial_configuration(client, monkeypatch):
    monkeypatch.setenv(ai.PROVIDER_VAR, "azure")
    monkeypatch.setenv(ai.BASE_URL_VAR, "http://ai.internal:11434/v1")
    body = client.get("/api/ai/status").json()
    assert body["enabled"] is False
    assert body["provider"] == "azure"
    assert ai.MODEL_VAR in body["detail"]
    assert ai.API_KEY_VAR in body["detail"]
    assert "http://" not in body["detail"]


def test_ai_status_surfaces_an_invalid_timeout_instead_of_defaulting(client, monkeypatch):
    configure(monkeypatch, **{ai.TIMEOUT_VAR: "soon"})
    body = client.get("/api/ai/status").json()
    assert body["enabled"] is False
    assert ai.TIMEOUT_VAR in body["detail"]


def test_health_and_existing_routes_keep_working_with_ai_unconfigured(client):
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert client.get("/api/version").status_code == 200
    assert client.get("/api/exercises").status_code == 200
    status = client.get("/api/ai/status")
    assert status.status_code == 200
    assert status.json()["enabled"] is False


# --------------------------------------------------------------------- client
def test_chat_completion_posts_the_openai_compatible_payload():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["authorization"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=_completion('{"answer": "ok", "suggested_exercise_ids": []}'))

    messages = [{"role": "user", "content": "тест"}]
    content = ai.chat_completion(_config(), messages, transport=httpx.MockTransport(handler))
    assert "ok" in content
    assert seen["url"] == "http://ai.test/v1/chat/completions"
    assert seen["authorization"] == "Bearer test-key"
    assert seen["body"]["model"] == "test-model"
    assert seen["body"]["messages"] == messages


def test_chat_completion_maps_a_timeout_to_the_configured_seconds():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    with pytest.raises(ai.AiProviderError) as excinfo:
        ai.chat_completion(_config(), [], transport=httpx.MockTransport(handler))
    assert "30" in str(excinfo.value)


def test_chat_completion_maps_an_http_error_status_to_an_explicit_error():
    transport = httpx.MockTransport(lambda request: httpx.Response(500, json={"error": "boom"}))
    with pytest.raises(ai.AiProviderError) as excinfo:
        ai.chat_completion(_config(), [], transport=transport)
    assert "500" in str(excinfo.value)


def test_chat_completion_treats_an_unusable_envelope_as_malformed_output():
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"choices": []}))
    with pytest.raises(ai.AiOutputError):
        ai.chat_completion(_config(), [], transport=transport)


def test_parse_coach_output_rejects_non_json_and_missing_fields():
    with pytest.raises(ai.AiOutputError):
        ai.parse_coach_output("не json")
    with pytest.raises(ai.AiOutputError):
        ai.parse_coach_output('{"answer": "без списку"}')
    with pytest.raises(ai.AiOutputError):
        ai.parse_coach_output('{"answer": "", "suggested_exercise_ids": []}')
    with pytest.raises(ai.AiOutputError):
        ai.parse_coach_output('{"answer": "ок", "suggested_exercise_ids": ["1"]}')


def test_coach_answer_retries_once_on_malformed_output_then_succeeds(monkeypatch):
    outputs = ["не json", '```json\n{"answer": "Гарна техніка", "suggested_exercise_ids": [3]}\n```']
    calls = []

    def fake_chat_completion(config, messages, *, transport=None):
        calls.append(messages)
        return outputs.pop(0)

    monkeypatch.setattr(ai, "chat_completion", fake_chat_completion)
    result = ai.coach_answer(_config(), [{"role": "user", "content": "тест"}])
    assert result == {"answer": "Гарна техніка", "suggested_exercise_ids": [3]}
    assert len(calls) == 2


def test_coach_answer_gives_up_after_one_retry_on_malformed_output(monkeypatch):
    calls = []

    def fake_chat_completion(config, messages, *, transport=None):
        calls.append(messages)
        return "не json"

    monkeypatch.setattr(ai, "chat_completion", fake_chat_completion)
    with pytest.raises(ai.AiProviderError):
        ai.coach_answer(_config(), [{"role": "user", "content": "тест"}])
    assert len(calls) == 2


# --------------------------------------------------------------------- routes
def test_coach_answers_with_a_grounded_prompt_and_only_valid_suggestions(
    client, exercises, monkeypatch
):
    configure(monkeypatch)
    exercise = exercises[("shoulders", "Жим гантелей сидячи")]
    safe = exercises[("shoulders", "Розведення гантелей у сторони")]
    risky = exercises[("shoulders", "Тяга штанги до підборіддя")]
    other_group = exercises[("back", "Тяга верхнього блока")]
    captured = {}

    def fake_coach_answer(config, messages, *, transport=None):
        captured["messages"] = messages
        captured["config"] = config
        return {
            "answer": "Тримайте лікті під кутом 45°.",
            "suggested_exercise_ids": [
                safe["id"],
                risky["id"],
                other_group["id"],
                999_999,
                safe["id"],
            ],
        }

    monkeypatch.setattr(ai, "coach_answer", fake_coach_answer)
    response = client.post(
        "/api/ai/exercise-coach",
        json={"exercise_id": exercise["id"], "mode": "alternatives"},
    )
    assert response.status_code == 200
    assert response.json() == {
        "answer": "Тримайте лікті під кутом 45°.",
        "suggested_exercise_ids": [safe["id"]],
    }

    prompt = "\n".join(message["content"] for message in captured["messages"])
    assert exercise["name_en"] in prompt
    assert "shoulder_safe = 1" in prompt
    # The prompt states the real zones of this exercise and the active set; the
    # hardcoded rotator-cuff sentence is gone.
    assert "Risk zones: none" in prompt
    assert "The user has active restrictions: Shoulder" in prompt
    assert "rotator-cuff" not in prompt
    assert f"id={safe['id']}: {safe['name_en']}" in prompt
    assert risky["name_en"] not in prompt
    assert other_group["name_en"] not in prompt
    assert captured["config"].model == "llama3.1:8b"


@pytest.mark.parametrize(
    ("mode", "intent"),
    [
        ("cues", "3–5 specific technique cues"),
        ("safety", "how to perform this exercise safely"),
        ("shoulder_safety", "how to perform this exercise safely"),
        ("alternatives", "EXCLUSIVELY from the allowed exercise list"),
    ],
)
def test_coach_preset_modes_send_their_intent(client, exercises, monkeypatch, mode, intent):
    configure(monkeypatch)
    exercise = exercises[("shoulders", "Жим гантелей сидячи")]
    captured = {}

    def fake_coach_answer(config, messages, *, transport=None):
        captured["messages"] = messages
        return {"answer": "Ок", "suggested_exercise_ids": []}

    monkeypatch.setattr(ai, "coach_answer", fake_coach_answer)
    response = client.post(
        "/api/ai/exercise-coach", json={"exercise_id": exercise["id"], "mode": mode}
    )
    assert response.status_code == 200
    prompt = "\n".join(message["content"] for message in captured["messages"])
    assert intent in prompt


def test_coach_free_text_question_reaches_the_prompt(client, exercises, monkeypatch):
    configure(monkeypatch)
    exercise = exercises[("back", "Тяга верхнього блока")]
    captured = {}

    def fake_coach_answer(config, messages, *, transport=None):
        captured["messages"] = messages
        return {"answer": "Ок", "suggested_exercise_ids": []}

    monkeypatch.setattr(ai, "coach_answer", fake_coach_answer)
    question = "Чи можна тягнути до грудей, а не за голову?"
    response = client.post(
        "/api/ai/exercise-coach",
        json={"exercise_id": exercise["id"], "question": question},
    )
    assert response.status_code == 200
    prompt = "\n".join(message["content"] for message in captured["messages"])
    assert f"User question: {question}" in prompt


def test_coach_unknown_exercise_returns_404_before_any_provider_call(client, monkeypatch):
    configure(monkeypatch)

    def exploding_provider(config, messages, *, transport=None):
        raise AssertionError("the provider must not be called for an unknown exercise")

    monkeypatch.setattr(ai, "coach_answer", exploding_provider)
    response = client.post(
        "/api/ai/exercise-coach", json={"exercise_id": 999_999, "mode": "cues"}
    )
    assert response.status_code == 404


def test_coach_requires_exactly_one_of_question_or_mode(client, exercises, monkeypatch):
    configure(monkeypatch)

    def exploding_provider(config, messages, *, transport=None):
        raise AssertionError("the provider must not be called for an invalid request")

    monkeypatch.setattr(ai, "coach_answer", exploding_provider)
    exercise_id = exercises[("back", "Тяга верхнього блока")]["id"]
    both = client.post(
        "/api/ai/exercise-coach",
        json={"exercise_id": exercise_id, "mode": "cues", "question": "Щось"},
    )
    neither = client.post("/api/ai/exercise-coach", json={"exercise_id": exercise_id})
    assert both.status_code == 400
    assert neither.status_code == 400


def test_coach_returns_503_naming_configuration_when_unconfigured(client, exercises):
    exercise_id = exercises[("back", "Тяга верхнього блока")]["id"]
    response = client.post(
        "/api/ai/exercise-coach", json={"exercise_id": exercise_id, "mode": "cues"}
    )
    assert response.status_code == 503
    detail = response.json()["detail"]
    assert "GYM_AI" in detail
    assert "http://" not in detail


def test_coach_returns_503_with_detail_when_the_provider_times_out(
    client, exercises, monkeypatch
):
    configure(monkeypatch)
    exercise_id = exercises[("back", "Тяга верхнього блока")]["id"]

    def timing_out(config, messages, *, transport=None):
        raise ai.AiProviderError("AI-провайдер не відповів за 30 с")

    monkeypatch.setattr(ai, "coach_answer", timing_out)
    response = client.post(
        "/api/ai/exercise-coach", json={"exercise_id": exercise_id, "mode": "cues"}
    )
    assert response.status_code == 503
    assert "30" in response.json()["detail"]


def test_coach_returns_503_after_one_retry_of_malformed_output(
    client, exercises, monkeypatch
):
    configure(monkeypatch)
    exercise_id = exercises[("back", "Тяга верхнього блока")]["id"]
    calls = []

    def fake_chat_completion(config, messages, *, transport=None):
        calls.append(messages)
        return "не json"

    monkeypatch.setattr(ai, "chat_completion", fake_chat_completion)
    response = client.post(
        "/api/ai/exercise-coach", json={"exercise_id": exercise_id, "mode": "cues"}
    )
    assert response.status_code == 503
    assert "формат" in response.json()["detail"]
    assert len(calls) == 2


def test_coach_retries_then_answers_when_the_second_output_is_valid(
    client, exercises, monkeypatch
):
    configure(monkeypatch)
    exercise_id = exercises[("back", "Тяга верхнього блока")]["id"]
    outputs = ["не json", '{"answer": "Тримайте спину рівно", "suggested_exercise_ids": []}']
    calls = []

    def fake_chat_completion(config, messages, *, transport=None):
        calls.append(messages)
        return outputs.pop(0)

    monkeypatch.setattr(ai, "chat_completion", fake_chat_completion)
    response = client.post(
        "/api/ai/exercise-coach", json={"exercise_id": exercise_id, "mode": "cues"}
    )
    assert response.status_code == 200
    assert response.json() == {
        "answer": "Тримайте спину рівно",
        "suggested_exercise_ids": [],
    }
    assert len(calls) == 2


def test_coach_all_invalid_suggestions_become_an_empty_list_not_an_error(
    client, exercises, monkeypatch
):
    configure(monkeypatch)
    exercise = exercises[("shoulders", "Жим гантелей сидячи")]
    risky = exercises[("shoulders", "Тяга штанги до підборіддя")]
    other_group = exercises[("back", "Тяга верхнього блока")]

    def fake_coach_answer(config, messages, *, transport=None):
        return {
            "answer": "Безпечніше змінити кут.",
            "suggested_exercise_ids": [risky["id"], other_group["id"], 424_242],
        }

    monkeypatch.setattr(ai, "coach_answer", fake_coach_answer)
    response = client.post(
        "/api/ai/exercise-coach",
        json={"exercise_id": exercise["id"], "mode": "alternatives"},
    )
    assert response.status_code == 200
    assert response.json()["suggested_exercise_ids"] == []
    assert response.json()["answer"] == "Безпечніше змінити кут."


# -------------------------------------------------------------------- session
def test_session_payload_carries_stored_steps_only_when_the_exercise_has_them(client, exercises):
    with_steps = exercises[("back", "Тяга верхнього блока")]
    without_steps = exercises[("back", "Тяга нижнього блока сидячи")]
    steps = ["Візьміть рукоятку хватом зверху.", "Тягніть до грудей, не за голову."]
    _steps(with_steps["id"], steps)

    created = client.post(
        "/api/sessions",
        json={
            "exercises": [
                {"exercise_id": with_steps["id"]},
                {"exercise_id": without_steps["id"]},
            ],
        },
    )
    assert created.status_code == 201
    session = client.get(f"/api/sessions/{created.json()['id']}").json()
    rows = {row["exercise_id"]: row for row in session["exercises"]}
    assert rows[with_steps["id"]]["instructions"] == steps
    assert rows[without_steps["id"]]["instructions"] is None


# ------------------------------------------------------------------------- UI
def test_catalog_detail_renders_the_ukrainian_coach_section_only_when_ai_is_enabled():
    assert 'T("coach.title")' in APP_JS
    for key in ("btn.coachCues", "coach.safetyWithZones", "btn.coachAlternatives", "btn.coachAsk"):
        assert f'T("{key}"' in APP_JS, key
    for key in ("coach.title", "btn.coachCues", "btn.coachSafetyBase", "btn.coachAlternatives", "btn.coachAsk"):
        assert I18N_JS.count(f'"{key}":') == 2, key
    assert '"coach.title": "Technique tips"' in I18N_JS
    assert '"coach.title": "Поради щодо техніки"' in I18N_JS
    for mode in ("cues", "safety", "alternatives"):
        assert f'data-coach-mode="{mode}"' in APP_JS, mode
    assert 'data-coach-mode="shoulder_safety"' not in APP_JS
    assert 'if (!state.ai.enabled) return "";' in APP_JS
    assert 'await loadAiStatus();' in APP_JS
    assert "state.ai.enabled = Boolean(status && status.enabled === true);" in APP_JS
    assert "state.ai.enabled = false;" in APP_JS  # failed status check counts as disabled


def test_coach_failures_surface_via_an_error_toast_and_answers_render_inline():
    assert 'T("toast.coachFailed", { error: err.message })' in APP_JS
    assert '"toast.coachFailed": "Failed to get advice: {error}"' in I18N_JS
    assert '"toast.coachFailed": "Не вдалося отримати пораду: {error}"' in I18N_JS
    assert "coachAnswerHtml" in APP_JS
    assert "data-coach-answer" in APP_JS
    assert 'T("coach.loading")' in APP_JS
    assert '"coach.loading": "Asking the coach…"' in I18N_JS
    assert '"coach.loading": "Запитую тренера…"' in I18N_JS
    assert 'data-open-exercise="${item.id}"' in APP_JS


@needs_node
def test_session_chip_and_panel_gate_on_ai_or_steps_while_the_draft_stays_ai_only():
    for lang in ("en", "uk"):
        matrix = _run_case("chipGatingMatrix", lang)
        # AI on: chip + panel with presets, ask and answer either way.
        assert matrix["on_steps"]["chip"] is True and matrix["on_steps"]["panel"] is True, lang
        assert matrix["on_noSteps"]["chip"] is True and matrix["on_noSteps"]["panel"] is True, lang
        assert matrix["on_steps"]["panelHasModes"] == 3, lang
        assert matrix["on_noSteps"]["panelHasModes"] == 3, lang
        assert matrix["on_steps"]["panelHasAsk"] is True, lang
        # AI off + steps: chip + steps-only panel.
        assert matrix["off_steps"]["chip"] is True and matrix["off_steps"]["panel"] is True, lang
        assert matrix["off_steps"]["panelHasStepsToggle"] is True, lang
        assert matrix["off_steps"]["panelHasStepsList"] is True, lang
        assert matrix["off_steps"]["panelHasModes"] == 0, lang
        assert matrix["off_steps"]["panelHasAsk"] is False, lang
        assert matrix["off_steps"]["panelHasAnswer"] is False, lang
        # AI off + no steps: no chip, no panel.
        assert matrix["off_noSteps"]["chip"] is False, lang
        assert matrix["off_noSteps"]["panel"] is False, lang
        # The draft row follows the same gate: AI on renders presets + ask with
        # or without steps, steps chip only when the exercise has steps; AI off
        # keeps a steps-only panel for a row with steps and nothing otherwise.
        assert matrix["draftOn_steps"]["chip"] is True and matrix["draftOn_steps"]["panel"] is True, lang
        assert matrix["draftOn_steps"]["panelHasStepsChip"] is True, lang
        assert matrix["draftOn_steps"]["panelHasModes"] == 3, lang
        assert matrix["draftOn_steps"]["panelHasAsk"] is True, lang
        assert matrix["draftOn_steps"]["panelHasAnswer"] is True, lang
        assert matrix["draftOn_noSteps"]["chip"] is True and matrix["draftOn_noSteps"]["panel"] is True, lang
        assert matrix["draftOn_noSteps"]["panelHasStepsChip"] is False, lang
        assert matrix["draftOn_noSteps"]["panelHasModes"] == 3, lang
        assert matrix["draftOff_steps"]["chip"] is True and matrix["draftOff_steps"]["panel"] is True, lang
        assert matrix["draftOff_steps"]["panelHasStepsChip"] is True, lang
        assert matrix["draftOff_steps"]["panelHasModes"] == 0, lang
        assert matrix["draftOff_steps"]["panelHasAsk"] is False, lang
        assert matrix["draftOff_steps"]["panelHasAnswer"] is False, lang
        assert matrix["draftOff_noSteps"]["chip"] is False, lang
        assert matrix["draftOff_noSteps"]["panel"] is False, lang


@needs_node
def test_ai_disabled_session_panel_has_no_presets_and_no_ask_field():
    for lang in ("en", "uk"):
        case = _run_case("aiDisabledPanelOnlySteps", lang)
        assert case["panelPresent"] is True, lang
        assert case["hasModes"] is False, lang
        assert case["hasAsk"] is False, lang
        assert case["hasAnswer"] is False, lang
        assert case["hasInput"] is False, lang
        assert case["buttonCount"] == 1, lang
        assert len(case["chipLabels"]) == 1, lang


@needs_node
def test_session_steps_are_a_local_chip_in_the_tips_panel_and_keep_their_disclosure_elsewhere():
    assert 'T("btn.steps")' in APP_JS
    assert "data-session-steps-toggle" in APP_JS
    assert "I18n.exerciseSteps(LANG, item)" in APP_JS
    assert "instructions__steps--compact" in APP_JS
    assert 'T("btn.coach")' in APP_JS
    assert "data-coach-toggle" in APP_JS
    assert "coachPanel(item.exercise_id, `session-${item.id}`, {" in APP_JS
    # The draft, catalog detail and History detail keep data-steps-toggle.
    assert "data-steps-toggle" in APP_JS
    assert "function sessionSteps(" not in APP_JS

    case = _run_case("stepsChipLeadsWithAi", "uk")
    assert case["labels"][0] == "📋 Як виконувати"
    assert case["stepsChipIsChip"] is True
    toggle = _run_case("stepsToggleNoRequest", "uk")
    assert toggle["calls"] == 0


def test_coach_and_steps_styles_are_defined():
    for selector in (
        ".coach--detail",
        ".coach__title",
        ".coach__chips",
        ".coach__input",
        ".coach__answer-text",
        ".coach__suggestions",
        ".exercise__coach",
        ".exercise__steps",
        ".instructions__steps--compact",
    ):
        assert selector in STYLES_CSS, selector


def test_httpx_is_a_runtime_requirement_not_a_dev_only_one():
    runtime = (PROJECT_ROOT / "requirements.txt").read_text(encoding="utf-8")
    dev = (PROJECT_ROOT / "requirements-dev.txt").read_text(encoding="utf-8")
    assert "httpx==0.29.0" in runtime
    assert "httpx" not in dev
