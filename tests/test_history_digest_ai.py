"""AI periodic digest overview (`2026-12-28-history-periodic-digest`, #36).

The provider is always stubbed: no network, no real key. The contracts are
the ones the user feels: an empty window answers 400 with a localized detail
and zero provider calls; the prompt carries only non-null stats plus the
read-only settings snapshot; the summary follows `settings.language`; a
malformed reply is retried at most once; provider failures are explicit 503s;
the response is `{stats, summary}`; and nothing in the database is mutated.
"""

from __future__ import annotations

import json
from datetime import date

import pytest

from backend import ai, db, digest, i18n
from conftest import exercises_in, set_language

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


def _completion(content: str) -> str:
    """The assistant content `chat_completion` returns after envelope parsing."""
    return content


def _create_session(client, completed: bool = True, **extra) -> dict:
    exercise = exercises_in(client, "back")[0]
    body = {
        "date": date.today().isoformat(),
        "exercises": [{"exercise_id": exercise["id"], "completed": completed}],
        **extra,
    }
    response = client.post("/api/sessions", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _table_counts() -> dict[str, int]:
    conn = db.connect()
    try:
        tables = [
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
                " AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
        ]
        return {
            table: conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]
            for table in tables
        }
    finally:
        conn.close()


# ------------------------------------------------------------ empty window
def test_empty_window_returns_400_without_provider_call_in_both_languages(
    client, monkeypatch
):
    def explode(*_args, **_kwargs):
        raise AssertionError("provider must not be called for an empty window")

    monkeypatch.setattr(ai, "get_config", explode)
    monkeypatch.setattr(ai, "chat_completion", explode)

    english = client.post("/api/ai/history-digest", json={"days": 30})
    assert english.status_code == 400
    assert english.json() == {"detail": i18n.t("en", "digest_empty")}

    set_language(client, "uk")
    ukrainian = client.post("/api/ai/history-digest", json={})
    assert ukrainian.status_code == 400
    assert ukrainian.json() == {"detail": i18n.t("uk", "digest_empty")}


def test_invalid_days_body_answers_422_before_any_provider_call(
    client, monkeypatch
):
    def explode(*_args, **_kwargs):
        raise AssertionError("provider must not be called for invalid days")

    monkeypatch.setattr(ai, "get_config", explode)
    _create_session(client)
    for value in (6, 366, 0, "abc", 7.5):
        response = client.post("/api/ai/history-digest", json={"days": value})
        assert response.status_code == 422, (value, response.text)


# -------------------------------------------------- grounded prompt & answer
def test_overview_recomputes_stats_and_returns_summary_shape(client, monkeypatch):
    _create_session(client)
    configure(monkeypatch)
    captured: list[list[dict]] = []

    def fake_chat_completion(config, messages, *, transport=None):
        captured.append(list(messages))
        return _completion(json.dumps({"summary": "Solid month."}))

    monkeypatch.setattr(ai, "chat_completion", fake_chat_completion)

    response = client.post(
        "/api/ai/history-digest",
        # A client cannot inject stats: only `days` is accepted and the server
        # recomputes the digest itself.
        json={"days": 30, "stats": {"session_count": 999}},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"stats", "summary"}
    assert body["summary"] == "Solid month."
    expected_stats = client.get("/api/history/digest?days=30").json()
    assert body["stats"] == expected_stats
    assert body["stats"]["session_count"] == 1

    assert len(captured) == 1
    messages = captured[0]
    assert [message["role"] for message in messages] == ["system", "user"]
    system = messages[0]["content"]
    user = messages[1]["content"]
    assert "Answer ONLY in English" in system
    assert "invent" in system.lower()
    assert "diagnos" in system.lower()
    assert "read-only context" in system.lower()
    assert "never claim" in system.lower()
    assert "unsafe" in system.lower()
    assert "status snapshot" not in system.lower()
    assert "Sessions: 1 (1 completed)" in user
    assert "100.0%" in user
    assert "read-only context" in user
    assert "active_restrictions=shoulder" in user
    assert "null" not in user.lower()
    assert "None" not in user
    # Absent metrics are omitted from the prompt entirely.
    assert "Body weight" not in user
    assert "Average duration" not in user
    assert "Average calories" not in user
    assert "Strength progress" not in user
    assert "Most skipped" not in user
    assert "Sets:" not in user


def test_prompt_omits_null_metrics_and_empty_sections_in_sparse_digest(
    client, monkeypatch
):
    _create_session(client)
    configure(monkeypatch)
    captured: list[list[dict]] = []

    def fake_chat_completion(config, messages, *, transport=None):
        captured.append(list(messages))
        return _completion(json.dumps({"summary": "ok"}))

    monkeypatch.setattr(ai, "chat_completion", fake_chat_completion)
    response = client.post("/api/ai/history-digest", json={"days": 30})
    assert response.status_code == 200, response.text
    user = captured[0][1]["content"]
    for forbidden in (
        "None",
        "null",
        "Body weight",
        "Average duration",
        "Average calories",
        "Volume by session",
        "Strength progress",
        "Most skipped groups",
        "Most skipped exercises",
        "Ratings 1..4",
        "Feedback:",
    ):
        assert forbidden not in user, forbidden

    # The empty-window digest rendered directly also has no None/null tokens.
    conn = db.connect()
    try:
        empty = digest.build_digest(conn, 30, today=date(2020, 1, 1))
    finally:
        conn.close()
    for lang in ("en", "uk"):
        content = ai.build_history_digest_messages(empty, lang=lang)[1]["content"]
        assert "None" not in content
        assert "null" not in content
        assert "Body weight" not in content
        assert "Muscle balance" not in content
        assert "Strength progress" not in content
        assert "active_restrictions=" in content


def test_summary_follows_settings_language_for_en_and_uk(client, monkeypatch):
    _create_session(client)
    configure(monkeypatch)
    captured: list[list[dict]] = []

    def make_stub(summary_text: str):
        def fake_chat_completion(config, messages, *, transport=None):
            captured.append(list(messages))
            return _completion(json.dumps({"summary": summary_text}))

        return fake_chat_completion

    set_language(client, "en")
    monkeypatch.setattr(ai, "chat_completion", make_stub("English summary"))
    english = client.post("/api/ai/history-digest", json={"days": 30})
    assert english.status_code == 200, english.text
    assert english.json()["summary"] == "English summary"
    assert "Answer ONLY in English" in captured[-1][0]["content"]
    assert "Aggregated training statistics" in captured[-1][1]["content"]

    set_language(client, "uk")
    monkeypatch.setattr(ai, "chat_completion", make_stub("Український підсумок"))
    ukrainian = client.post("/api/ai/history-digest", json={"days": 30})
    assert ukrainian.status_code == 200, ukrainian.text
    assert ukrainian.json()["summary"] == "Український підсумок"
    assert "Відповідай ВИКЛЮЧНО українською" in captured[-1][0]["content"]
    assert "Агреговані показники тренувань" in captured[-1][1]["content"]


def test_build_history_digest_messages_defaults_to_english_and_localizes_uk(
    client,
):
    _create_session(client)
    conn = db.connect()
    try:
        stats = digest.build_digest(conn, 30, today=date.today())
    finally:
        conn.close()
    default = ai.build_history_digest_messages(stats)
    assert "Answer ONLY in English" in default[0]["content"]
    ukrainian = ai.build_history_digest_messages(stats, lang="uk")
    assert "Відповідай ВИКЛЮЧНО українською" in ukrainian[0]["content"]
    assert "Тренування:" in ukrainian[1]["content"]


# ------------------------------------------------------------ provider errors
def test_provider_failure_returns_explicit_503(client, monkeypatch):
    _create_session(client)
    configure(monkeypatch)

    def failing(config, messages, *, transport=None):
        raise ai.AiProviderError("upstream exploded")

    monkeypatch.setattr(ai, "chat_completion", failing)
    response = client.post("/api/ai/history-digest", json={"days": 30})
    assert response.status_code == 503
    assert response.json() == {"detail": "upstream exploded"}


def test_unconfigured_provider_returns_503_without_fabricating_summary(
    client, monkeypatch
):
    _create_session(client)

    def explode(*_args, **_kwargs):
        raise AssertionError("provider must not be called while unconfigured")

    monkeypatch.setattr(ai, "chat_completion", explode)
    response = client.post("/api/ai/history-digest", json={"days": 30})
    assert response.status_code == 503
    assert "summary" not in response.json()


# ------------------------------------------------------------ retry contract
def test_malformed_output_retried_once_then_succeeds(client, monkeypatch):
    _create_session(client)
    configure(monkeypatch)
    calls: list[int] = []
    replies = ["not json at all", json.dumps({"summary": "Recovered"})]

    def fake_chat_completion(config, messages, *, transport=None):
        index = len(calls)
        calls.append(index)
        return _completion(replies[index])

    monkeypatch.setattr(ai, "chat_completion", fake_chat_completion)
    response = client.post("/api/ai/history-digest", json={"days": 30})
    assert response.status_code == 200, response.text
    assert response.json()["summary"] == "Recovered"
    assert len(calls) == 2


def test_two_malformed_outputs_return_503_and_stop_at_one_retry(
    client, monkeypatch
):
    _create_session(client)
    configure(monkeypatch)
    calls: list[int] = []

    def fake_chat_completion(config, messages, *, transport=None):
        calls.append(len(calls))
        return _completion(json.dumps({"summary": "   "}))

    monkeypatch.setattr(ai, "chat_completion", fake_chat_completion)
    response = client.post("/api/ai/history-digest", json={"days": 30})
    assert response.status_code == 503
    assert len(calls) == 2


def test_parse_history_digest_output_is_strict():
    assert ai.parse_history_digest_output('{"summary": "  hi  "}') == {
        "summary": "hi"
    }
    fenced = '```json\n{"summary": "fenced"}\n```'
    assert ai.parse_history_digest_output(fenced) == {"summary": "fenced"}
    for bad in (
        "not json",
        "[]",
        "{}",
        '{"summary": ""}',
        '{"summary": "   "}',
        '{"summary": 5}',
        '{"summary": null}',
    ):
        with pytest.raises(ai.AiOutputError):
            ai.parse_history_digest_output(bad)


def test_history_digest_answer_wrapper_retries_once_and_then_raises(monkeypatch):
    replies = iter(["broken", json.dumps({"summary": "ok"})])

    def fake_chat_completion(config, messages, *, transport=None):
        return _completion(next(replies))

    monkeypatch.setattr(ai, "chat_completion", fake_chat_completion)
    result = ai.history_digest_answer(_config(), [])
    assert result == {"summary": "ok"}

    def always_broken(config, messages, *, transport=None):
        return _completion("still broken")

    monkeypatch.setattr(ai, "chat_completion", always_broken)
    with pytest.raises(ai.AiProviderError):
        ai.history_digest_answer(_config(), [])


# ------------------------------------------------------------------ read-only
def test_overview_is_read_only_and_never_mutates_any_table(client, monkeypatch):
    _create_session(client, body_weight=82.5, duration=45, calories=300)
    configure(monkeypatch)
    monkeypatch.setattr(
        ai,
        "chat_completion",
        lambda config, messages, *, transport=None: _completion(
            json.dumps(
                {
                    "summary": "Lower per_group_count to 2 and add a knee restriction."
                }
            )
        ),
    )
    before_counts = _table_counts()
    before_settings = client.get("/api/settings").json()

    response = client.post("/api/ai/history-digest", json={"days": 30})
    assert response.status_code == 200, response.text
    assert response.json()["summary"].startswith("Lower per_group_count")

    assert _table_counts() == before_counts
    assert client.get("/api/settings").json() == before_settings
