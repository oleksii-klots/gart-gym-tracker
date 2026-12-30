"""offline-browser-runtime backend contract: Emscripten SQLite + pyfetch transport.

The browser runtime must run the same backend code without changing Docker
behavior. These tests pin the two guards: a single-file `DELETE` journal on
Emscripten (WAL stays on native hosts), and the single AI transport switching
to `pyodide.http.pyfetch` under Emscripten while native Python keeps `httpx`.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
import types

import httpx
import pytest

from backend import ai, db
from conftest import starter_selection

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
    """Every test starts with AI unconfigured; membership is opt-in per test."""
    for name in AI_VARS:
        monkeypatch.delenv(name, raising=False)


def configure(monkeypatch) -> dict[str, str]:
    values = {
        ai.PROVIDER_VAR: "ollama",
        ai.BASE_URL_VAR: "http://ai.test/v1",
        ai.MODEL_VAR: "test-model",
        ai.API_KEY_VAR: "test-secret-key",
    }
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


class _FakePyfetchResponse:
    """The Pyodide `FetchResponse` surface the AI transport consumes."""

    def __init__(self, status: int = 200, payload=None, json_error: Exception | None = None):
        self.status = status
        self._payload = payload
        self._json_error = json_error

    async def json(self):
        if self._json_error is not None:
            raise self._json_error
        return self._payload


def _install_fake_pyodide(monkeypatch, pyfetch) -> None:
    """Register a fake `pyodide.http` (and the `ffi.run_sync` bridge)."""
    package = types.ModuleType("pyodide")
    package.__path__ = []
    http_module = types.ModuleType("pyodide.http")
    http_module.pyfetch = pyfetch
    ffi_module = types.ModuleType("pyodide.ffi")

    def run_sync(awaitable):
        return asyncio.run(awaitable)

    ffi_module.run_sync = run_sync
    package.http = http_module
    package.ffi = ffi_module
    monkeypatch.setitem(sys.modules, "pyodide", package)
    monkeypatch.setitem(sys.modules, "pyodide.http", http_module)
    monkeypatch.setitem(sys.modules, "pyodide.ffi", ffi_module)


# ------------------------------------------------------------ SQLite journal
def test_connect_uses_delete_journal_mode_on_emscripten(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "emscripten")
    conn = db.connect(tmp_path / "emscripten.db")
    try:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
    finally:
        conn.close()
    assert str(mode).lower() == "delete"


def test_connect_keeps_wal_journal_mode_on_native_hosts(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    conn = db.connect(tmp_path / "native.db")
    try:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
    finally:
        conn.close()
    assert str(mode).lower() == "wal"


# ------------------------------------------------------- Emscripten transport
def test_pyfetch_transport_dispatches_chat_completion_on_emscripten(monkeypatch):
    calls = []
    messages = [{"role": "user", "content": "тест"}]

    async def fake_pyfetch(url, **kwargs):
        calls.append((url, kwargs))
        return _FakePyfetchResponse(200, _completion('{"answer": "ok"}'))

    _install_fake_pyodide(monkeypatch, fake_pyfetch)
    monkeypatch.setattr(sys, "platform", "emscripten")

    content = ai.chat_completion(_config(), messages)

    assert content == '{"answer": "ok"}'
    assert len(calls) == 1
    url, kwargs = calls[0]
    assert url == "http://ai.test/v1/chat/completions"
    assert kwargs["method"] == "POST"
    assert kwargs["headers"] == {
        "Authorization": "Bearer test-key",
        "Content-Type": "application/json",
    }
    assert json.loads(kwargs["body"]) == {"model": "test-model", "messages": messages}


def test_pyfetch_timeout_maps_to_the_configured_timeout(monkeypatch):
    async def slow_pyfetch(url, **kwargs):
        await asyncio.sleep(10)
        return _FakePyfetchResponse(200, _completion("late"))

    _install_fake_pyodide(monkeypatch, slow_pyfetch)
    monkeypatch.setattr(sys, "platform", "emscripten")

    started = time.monotonic()
    with pytest.raises(ai.AiProviderError) as excinfo:
        ai.chat_completion(_config(timeout_s=0.05), [])
    elapsed = time.monotonic() - started

    assert "0.05" in str(excinfo.value)
    assert elapsed < 2


def test_pyfetch_non_200_maps_to_an_explicit_provider_error(monkeypatch):
    async def failing_pyfetch(url, **kwargs):
        return _FakePyfetchResponse(500, {"error": "boom"})

    _install_fake_pyodide(monkeypatch, failing_pyfetch)
    monkeypatch.setattr(sys, "platform", "emscripten")

    with pytest.raises(ai.AiProviderError) as excinfo:
        ai.chat_completion(_config(), [])
    assert "500" in str(excinfo.value)


def test_pyfetch_provider_failure_maps_to_http_503_route(client, monkeypatch):
    configure(monkeypatch)

    async def failing_pyfetch(url, **kwargs):
        return _FakePyfetchResponse(503, {"error": "unavailable"})

    _install_fake_pyodide(monkeypatch, failing_pyfetch)
    monkeypatch.setattr(sys, "platform", "emscripten")

    response = client.post(
        "/api/ai/workout-steer",
        json={**starter_selection(client, 1), "request": "без штанги"},
    )
    assert response.status_code == 503
    assert "503" in response.json()["detail"]


def test_pyfetch_keeps_the_single_retry_on_malformed_output(monkeypatch):
    calls = []

    async def flaky_pyfetch(url, **kwargs):
        calls.append(url)
        if len(calls) == 1:
            return _FakePyfetchResponse(200, json_error=ValueError("not json"))
        return _FakePyfetchResponse(
            200,
            _completion('{"answer": "Безпечно", "suggested_exercise_ids": []}'),
        )

    _install_fake_pyodide(monkeypatch, flaky_pyfetch)
    monkeypatch.setattr(sys, "platform", "emscripten")

    result = ai.coach_answer(_config(), [])
    assert result == {"answer": "Безпечно", "suggested_exercise_ids": []}
    assert len(calls) == 2


def test_pyfetch_error_details_never_include_the_api_key(monkeypatch):
    secret = "sk-super-secret-key"
    config = _config(api_key=secret)

    async def failing_pyfetch(url, **kwargs):
        raise RuntimeError(f"browser fetch failed with key {secret}")

    _install_fake_pyodide(monkeypatch, failing_pyfetch)
    monkeypatch.setattr(sys, "platform", "emscripten")

    with pytest.raises(ai.AiProviderError) as excinfo:
        ai.chat_completion(config, [])
    assert secret not in str(excinfo.value)
    assert "***" in str(excinfo.value)


# ------------------------------------------------------------ native transport
def test_native_http_transport_never_imports_pyodide(monkeypatch):
    monkeypatch.setitem(sys.modules, "pyodide", None)
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        return httpx.Response(200, json=_completion("ok"))

    content = ai.chat_completion(
        _config(), [{"role": "user", "content": "hi"}], transport=httpx.MockTransport(handler)
    )
    assert content == "ok"
    assert seen["url"] == "http://ai.test/v1/chat/completions"


# ------------------------------------------------------- live env / status
def test_ai_status_reads_live_environment_without_restart(client, monkeypatch):
    body = client.get("/api/ai/status")
    assert body.json() == {"enabled": False, "provider": None, "detail": None}

    secret = "live-" + "secret" + "-key-" + "12345"
    monkeypatch.setenv(ai.PROVIDER_VAR, "custom-provider")
    monkeypatch.setenv(ai.BASE_URL_VAR, "http://localhost:9999/v1")
    monkeypatch.setenv(ai.MODEL_VAR, "custom-model")
    monkeypatch.setenv(ai.API_KEY_VAR, secret)

    enabled = client.get("/api/ai/status")
    assert enabled.json() == {
        "enabled": True,
        "provider": "custom-provider",
        "detail": None,
    }
    assert secret not in enabled.text
    assert ai.get_config().api_key == secret

    monkeypatch.delenv(ai.API_KEY_VAR)
    disabled = client.get("/api/ai/status")
    assert disabled.json()["enabled"] is False
    assert ai.API_KEY_VAR in disabled.json()["detail"]
    assert secret not in disabled.text
    with pytest.raises(ai.AiUnconfigured) as excinfo:
        ai.get_config()
    assert secret not in str(excinfo.value)
