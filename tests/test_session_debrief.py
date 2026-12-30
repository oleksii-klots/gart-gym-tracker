"""session-debrief (issue #18): feedback fields and the read-only AI debrief.

The contracts named here are the ones the user feels: a rating of 1–4, a
separate discomfort flag and a capped note are optional and round-trip; anything
else is refused and stores nothing. The debrief is grounded strictly in the
payload it is given (absent metrics are absent from the prompt), retried exactly
once on malformed output, then refused with 503 — and it never writes a byte.
With AI off (or the status check failing) none of the new UI is rendered.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import httpx
import pytest

from conftest import exercises_in, starter_selection

from backend import ai, db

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

UNSET = object()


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


def _exercise_ids(client, group: str = "back", n: int = 2) -> list[int]:
    return [ex["id"] for ex in exercises_in(client, group)[:n]]


def _create(client, *, date: str = "2026-12-01", exercises: bool = True, **feedback):
    payload = {**starter_selection(client, 1), "date": date}
    if exercises:
        payload["exercises"] = [
            {"exercise_id": exercise_id} for exercise_id in _exercise_ids(client)
        ]
    for key, value in feedback.items():
        if value is not UNSET:
            payload[key] = value
    return client.post("/api/sessions", json=payload)


def _session_body(**overrides) -> dict:
    """A minimal valid debrief payload for the target session."""
    body = {
        "date": "2026-12-08",
        "day_name": "Спина / Груди / Руки",
        "duration_minutes": 65,
        "calories": 480,
        "body_weight": 82.5,
        "feel_rating": 3,
        "discomfort": True,
        "user_notes": "боліло переднє плече",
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
                "completed": True,
            },
        ],
    }
    body.update(overrides)
    return body


def _debrief(client, *, session: dict | None = None, previous: list[dict] | None = None):
    return client.post(
        "/api/ai/session-debrief",
        json={
            "session": session if session is not None else _session_body(),
            "previous": previous or [],
        },
    )


def _prompt_of(messages: list[dict]) -> str:
    return "\n".join(message["content"] for message in messages)


# ------------------------------------------------------------------ feedback
def test_session_create_round_trips_rating_discomfort_and_note(client):
    created = _create(client, feel_rating=3, discomfort=True, user_notes="нормально, але плече")
    assert created.status_code == 201, created.text
    session = created.json()
    assert session["feel_rating"] == 3
    assert session["discomfort"] is True
    assert session["user_notes"] == "нормально, але плече"

    detail = client.get(f"/api/sessions/{session['id']}").json()
    assert (detail["feel_rating"], detail["discomfort"], detail["user_notes"]) == (
        3,
        True,
        "нормально, але плече",
    )
    listed = client.get("/api/sessions").json()[0]
    assert (listed["feel_rating"], listed["discomfort"], listed["user_notes"]) == (
        3,
        True,
        "нормально, але плече",
    )


def test_session_patch_records_then_clears_feedback(client):
    session = _create(client).json()
    assert (session["feel_rating"], session["discomfort"], session["user_notes"]) == (
        None,
        None,
        None,
    )

    updated = client.patch(
        f"/api/sessions/{session['id']}",
        json={"feel_rating": 4, "discomfort": False, "user_notes": "дуже важко"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["feel_rating"] == 4
    assert updated.json()["discomfort"] is False
    assert updated.json()["user_notes"] == "дуже важко"

    cleared = client.patch(
        f"/api/sessions/{session['id']}",
        json={"feel_rating": None, "discomfort": None, "user_notes": None},
    )
    assert cleared.status_code == 200, cleared.text
    assert (cleared.json()["feel_rating"], cleared.json()["discomfort"], cleared.json()["user_notes"]) == (
        None,
        None,
        None,
    )


def test_session_feedback_fields_stay_null_when_omitted(client):
    """Old clients that never send feedback keep the session valid and NULL."""
    created = _create(client)
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["feel_rating"] is None
    assert body["discomfort"] is None
    assert body["user_notes"] is None


@pytest.mark.parametrize("bad_rating", [0, 5, 2.5, "3", True])
def test_rating_outside_one_to_four_is_rejected_and_stores_nothing(client, bad_rating):
    response = _create(client, feel_rating=bad_rating)
    assert response.status_code == 422, response.text
    assert "feel_rating" in response.text
    assert client.get("/api/sessions").json() == []


@pytest.mark.parametrize("bad_flag", ["так", 1, 0, "true"])
def test_non_boolean_discomfort_is_rejected_and_stores_nothing(client, bad_flag):
    response = _create(client, discomfort=bad_flag)
    assert response.status_code == 422, response.text
    assert "discomfort" in response.text
    assert client.get("/api/sessions").json() == []


def test_note_longer_than_1000_characters_is_rejected_and_stores_nothing(client):
    response = _create(client, user_notes="я" * 1001)
    assert response.status_code == 422, response.text
    assert "user_notes" in response.text
    assert client.get("/api/sessions").json() == []

    allowed = _create(client, date="2026-12-02", user_notes="я" * 1000)
    assert allowed.status_code == 201, allowed.text
    assert len(allowed.json()["user_notes"]) == 1000


def test_invalid_feedback_on_patch_leaves_the_stored_values_untouched(client):
    session = _create(client, feel_rating=2, discomfort=True, user_notes="ок").json()

    response = client.patch(
        f"/api/sessions/{session['id']}", json={"feel_rating": 9}
    )
    assert response.status_code == 422, response.text

    stored = client.get(f"/api/sessions/{session['id']}").json()
    assert (stored["feel_rating"], stored["discomfort"], stored["user_notes"]) == (
        2,
        True,
        "ок",
    )


# ------------------------------------------------------------------- debrief
def test_debrief_returns_the_ukrainian_summary_from_the_provider(client, monkeypatch):
    configure(monkeypatch)

    def fake_debrief_answer(config, messages, *, transport=None):
        return {"debrief": "Тренування було важким; є дискомфорт у плечі."}

    monkeypatch.setattr(ai, "debrief_answer", fake_debrief_answer)
    response = _debrief(client)
    assert response.status_code == 200, response.text
    assert response.json() == {
        "debrief": "Тренування було важким; є дискомфорт у плечі."
    }


def test_debrief_accepts_an_ad_hoc_session_payload_with_a_null_day(client, monkeypatch):
    """Issue #52: a «Свій день» session has no day; the prompt names its label."""
    configure(monkeypatch)
    captured = {}

    def fake_debrief_answer(config, messages, *, transport=None):
        captured["messages"] = messages
        return {"debrief": "Підсумок."}

    monkeypatch.setattr(ai, "debrief_answer", fake_debrief_answer)
    created = client.post(
        "/api/sessions",
        json={
            "date": "2026-12-08",
            "exercises": [{"exercise_id": i} for i in _exercise_ids(client)],
        },
    )
    assert created.status_code == 201, created.text
    session = created.json()
    assert session["day"] is None
    assert session["day_name"] == "Свій день"

    response = _debrief(client, session=session)
    assert response.status_code == 200, response.text
    prompt = _prompt_of(captured["messages"])
    assert "Workout: Custom day" in prompt
    assert "День:" not in prompt
    assert "Day:" not in prompt


def test_debrief_prompt_omits_missing_metrics_and_carries_previous_sessions(
    client, monkeypatch
):
    """Absent metrics contribute no line at all; supplied ones arrive verbatim."""
    configure(monkeypatch)
    captured = {}

    def fake_debrief_answer(config, messages, *, transport=None):
        captured["messages"] = messages
        return {"debrief": "Підсумок."}

    monkeypatch.setattr(ai, "debrief_answer", fake_debrief_answer)
    sparse_target = _session_body(
        duration_minutes=None,
        calories=None,
        body_weight=None,
        feel_rating=None,
        discomfort=None,
        user_notes=None,
    )
    previous = [
        _session_body(
            date="2026-12-05",
            duration_minutes=70,
            calories=None,
            body_weight=None,
            feel_rating=2,
            discomfort=False,
            user_notes=None,
        )
    ]
    response = _debrief(client, session=sparse_target, previous=previous)
    assert response.status_code == 200, response.text

    prompt = _prompt_of(captured["messages"])
    target_prompt, previous_prompt = prompt.split("Previous workouts", 1)
    # This session recorded no metrics: none of their lines exist in the prompt.
    assert "Duration:" not in target_prompt
    assert "Calories:" not in target_prompt
    assert "Body weight:" not in target_prompt
    assert "Difficulty rating:" not in target_prompt
    assert "Discomfort:" not in target_prompt
    assert "User note:" not in target_prompt
    # The previous session's recorded facts do appear, and nothing is invented.
    assert "Previous workout 1" in previous_prompt
    assert "Date: 2026-12-05" in previous_prompt
    assert "Duration: 70 min" in previous_prompt
    assert "Difficulty rating: 2 of 4 (Normal)" in previous_prompt
    assert "Discomfort: no" in previous_prompt
    # The system prompt tells the model to admit gaps instead of estimating.
    assert "do not state any number for it" in prompt


def test_debrief_prompt_admits_an_empty_history(client, monkeypatch):
    configure(monkeypatch)
    captured = {}

    def fake_debrief_answer(config, messages, *, transport=None):
        captured["messages"] = messages
        return {"debrief": "Історії мало."}

    monkeypatch.setattr(ai, "debrief_answer", fake_debrief_answer)
    response = _debrief(client)
    assert response.status_code == 200
    assert "No previous workouts" in _prompt_of(captured["messages"])


def test_debrief_request_accepts_at_most_five_previous_sessions(client, monkeypatch):
    configure(monkeypatch)
    monkeypatch.setattr(
        ai,
        "debrief_answer",
        lambda config, messages, *, transport=None: {"debrief": "ок"},
    )
    six = [_session_body(date=f"2026-12-0{index}") for index in range(1, 7)]
    response = _debrief(client, previous=six)
    assert response.status_code == 422, response.text
    assert "previous" in response.text

    five = six[:5]
    assert _debrief(client, previous=five).status_code == 200


def test_debrief_retries_exactly_once_then_returns_503(client, monkeypatch):
    configure(monkeypatch)
    calls = []

    def malformed_chat_completion(config, messages, *, transport=None):
        calls.append(messages)
        return "це не JSON"

    monkeypatch.setattr(ai, "chat_completion", malformed_chat_completion)
    response = _debrief(client)
    assert response.status_code == 503, response.text
    assert len(calls) == 2  # one attempt plus exactly one retry


def test_debrief_provider_failure_returns_503(client, monkeypatch):
    configure(monkeypatch)

    def timing_out(config, messages, *, transport=None):
        raise ai.AiProviderError("AI-провайдер не відповів за 30 с")

    monkeypatch.setattr(ai, "chat_completion", timing_out)
    response = _debrief(client)
    assert response.status_code == 503, response.text
    assert "не відповів" in response.json()["detail"]


def test_debrief_without_ai_configuration_returns_503(client):
    response = _debrief(client)
    assert response.status_code == 503, response.text
    assert "GYM_AI" in response.json()["detail"]


def test_debrief_is_read_only_and_mutates_nothing(client, monkeypatch):
    """Every stored table is byte-for-byte identical before and after a debrief."""
    configure(monkeypatch)
    _create(client, feel_rating=3, discomfort=True, user_notes="перше")
    sessions = client.get("/api/sessions").json()
    target = sessions[0]

    def fake_debrief_answer(config, messages, *, transport=None):
        return {"debrief": "Рекомендую звернути увагу на плече."}

    monkeypatch.setattr(ai, "debrief_answer", fake_debrief_answer)

    def dump() -> dict:
        conn = db.connect()
        try:
            return {
                table: [
                    dict(row)
                    for row in conn.execute(f"SELECT * FROM {table} ORDER BY 1")
                ]
                for table in (
                    "sessions",
                    "session_exercises",
                    "exercises",
                    "muscle_groups",
                    "settings",
                )
            }
        finally:
            conn.close()

    before = dump()
    body = _session_body(
        date=target["date"],
        feel_rating=target["feel_rating"],
        discomfort=target["discomfort"],
        user_notes=target["user_notes"],
        exercises=[
            {
                "name": item["name"],
                "muscle_group_name": item["muscle_group_name"],
                "completed": item["completed"],
            }
            for item in target["exercises"]
        ],
    )
    response = _debrief(client, session=body)
    assert response.status_code == 200, response.text
    assert dump() == before

    # The stored session still answers as before: no field was touched. The
    # list endpoint omits `last_sets`, so compare the single-session payload
    # with that key accounted for (it is empty: no earlier session logged sets).
    fetched = client.get(f"/api/sessions/{target['id']}").json()
    for row in fetched["exercises"]:
        assert row["last_sets"] == []
    assert {
        **fetched,
        "exercises": [
            {key: value for key, value in row.items() if key != "last_sets"}
            for row in fetched["exercises"]
        ],
    } == target


def test_parse_debrief_output_is_strict():
    with pytest.raises(ai.AiOutputError):
        ai.parse_debrief_output("не json")
    with pytest.raises(ai.AiOutputError):
        ai.parse_debrief_output(json.dumps({"debrief": "   "}))
    with pytest.raises(ai.AiOutputError):
        ai.parse_debrief_output(json.dumps({"answer": "не те поле"}))
    assert ai.parse_debrief_output(
        '```json\n{"debrief": "  Текст підсумку. "}\n```'
    ) == {"debrief": "Текст підсумку."}


def test_debrief_provider_payload_stays_compatible(monkeypatch):
    """The debrief reuses the one client: no sampling params are smuggled in."""
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200, json={"choices": [{"message": {"content": '{"debrief": "ок"}'}}]}
        )

    configure(monkeypatch)
    config = ai.get_config()
    messages = ai.build_debrief_messages(_session_body(), [])
    ai.debrief_answer(config, messages, transport=httpx.MockTransport(handler))
    assert "temperature" not in seen["body"]
    assert set(seen["body"]) == {"model", "messages"}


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


def test_debrief_and_feedback_ship_hidden_and_cannot_render_when_disabled():
    assert 'id="session-debrief"' in INDEX_HTML
    assert 'class="debrief"' in INDEX_HTML
    assert 'id="session-feedback"' in INDEX_HTML
    assert "Підсумок тренування (AI)" in INDEX_HTML
    assert 'id="btn-debrief"' in INDEX_HTML

    for selector in (".feedback", ".debrief"):
        assert selector in STYLES_CSS, selector

    declarations = _css_declarations(STYLES_CSS)
    for selector in (".feedback", ".debrief"):
        assert _hidden_attribute_hides(selector, declarations), (
            f"{selector} sets a display value but has no "
            f"'{selector}[hidden] {{ display: none; }}' companion rule, so the "
            "hidden attribute cannot hide it when AI is off"
        )
    assert ".feedback[hidden] { display: none; }" in STYLES_CSS
    assert ".debrief[hidden] { display: none; }" in STYLES_CSS

    # Both blocks are hidden in the markup itself, not only by a script.
    assert re.search(r'<div id="session-feedback" class="feedback" hidden>', INDEX_HTML)
    assert re.search(r'<section id="session-debrief"[^>]*hidden>', INDEX_HTML)


def test_feedback_form_is_ukrainian_and_fully_optional():
    assert "Як відчувалося тренування" in INDEX_HTML
    for label in ("😌 Легко", "🙂 Нормально", "😣 Важко", "😫 Дуже важко"):
        assert f">{label}</button>" in INDEX_HTML, label
    assert INDEX_HTML.count("data-feel-rating=") == 4
    assert 'id="session-discomfort"' in INDEX_HTML
    assert "Дискомфорт" in INDEX_HTML
    assert 'id="session-notes"' in INDEX_HTML
    assert 'maxlength="1000"' in INDEX_HTML
    assert "Нотатка до тренування" in INDEX_HTML

    # The chips carry no `required`, and the API keeps all three fields optional.
    assert "required" not in INDEX_HTML.split('id="session-feedback"')[1].split(
        'id="session-debrief"'
    )[0]


def test_debrief_ui_is_gated_on_ai_status_and_reports_failures_by_toast():
    assert '"/api/ai/session-debrief"' in APP_JS
    assert 'on("#btn-debrief", "click", requestDebrief)' in APP_JS
    assert 'const entry = { loading: true, text: "" };' in APP_JS
    assert "state.debrief.set(key, entry)" in APP_JS
    assert 'button.textContent = entry.loading ? T("debrief.loading") : T("btn.debriefGet");' in APP_JS
    assert "const enabled = Boolean(state.ai.enabled && session && session.complete);" in APP_JS
    assert "section.hidden = !enabled;" in APP_JS
    assert "toast(`Не вдалося отримати підсумок: ${err.message}`, true)" not in APP_JS
    assert 'T("toast.debriefFailed", { error: err.message })' in APP_JS

    # Feedback saves through the same session PATCH; unrelated controls stay wired.
    assert 'on("#session-feedback", "click", handleFeedbackClick)' in APP_JS
    assert 'on("#session-notes", "change", saveFeedback)' in APP_JS
    assert 'on("#session-discomfort", "change"' in APP_JS
    assert "feel_rating: selectedFeelRating()" in APP_JS
    assert 'api(`/api/sessions/${session.id}`, {' in APP_JS
    assert 'on("#btn-refresh-history", "click", refreshHistory)' in APP_JS
    assert 'on("#btn-generate", "click", generateWorkout)' in APP_JS


def test_history_shows_recorded_feedback():
    assert 'T("history.feel", { value: feelLabel(session.feel_rating) })' in APP_JS
    assert 'T("history.discomfort")' in APP_JS
    assert "history-item__note" in APP_JS
    assert "feelLabel(session.feel_rating)" in APP_JS
    i18n = (PROJECT_ROOT / "static" / "i18n.js").read_text(encoding="utf-8")
    assert '"history.feel": "Feel: {value}"' in i18n
    assert '"history.feel": "Самопочуття: {value}"' in i18n
    assert '"history.discomfort": "⚠ Discomfort"' in i18n
    assert '"history.discomfort": "⚠ Дискомфорт"' in i18n
