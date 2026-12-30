"""Contract tests: the per-session body-weight field (issue #5).

Covers the API surface (create/update/history/detail/pre-fill source) and the
served UI contract (field label, decimal step, conditional history rendering).
"""

from __future__ import annotations

import pytest

from conftest import exercises_in

UNSET = object()


def _ids(client, group: str = "back", n: int = 2) -> list[int]:
    return [ex["id"] for ex in exercises_in(client, group)[:n]]


def _create(client, *, date: str = "2026-12-01", body_weight=UNSET, **metrics):
    payload = {
        "date": date,
        "exercises": [{"exercise_id": ex_id} for ex_id in _ids(client)],
        **metrics,
    }
    if body_weight is not UNSET:
        payload["body_weight"] = body_weight
    return client.post("/api/sessions", json=payload)


def test_create_session_round_trips_body_weight(client):
    response = _create(client, body_weight=82.4)
    assert response.status_code == 201, response.text
    session = response.json()
    assert session["body_weight"] == 82.4

    assert client.get(f"/api/sessions/{session['id']}").json()["body_weight"] == 82.4
    assert client.get("/api/sessions").json()[0]["body_weight"] == 82.4


def test_session_without_body_weight_stores_null(client):
    """Older clients that omit the field keep working; the weight stays NULL."""
    omitted = _create(client)
    assert omitted.status_code == 201, omitted.text
    assert omitted.json()["body_weight"] is None

    explicit_null = _create(client, date="2026-12-02", body_weight=None)
    assert explicit_null.status_code == 201, explicit_null.text
    assert explicit_null.json()["body_weight"] is None


def test_body_weight_upper_bound_is_inclusive(client):
    assert _create(client, body_weight=999).status_code == 201


@pytest.mark.parametrize(
    "bad_weight", [0, "0", -5, -0.1, 999.01, 1000, "важко", "nan", "inf"]
)
def test_create_session_rejects_invalid_body_weight_and_stores_nothing(client, bad_weight):
    response = _create(client, body_weight=bad_weight)
    assert response.status_code == 422, response.text
    assert client.get("/api/sessions").json() == []


def test_update_session_records_and_clears_body_weight(client):
    session = _create(client).json()

    updated = client.patch(f"/api/sessions/{session['id']}", json={"body_weight": 77.7})
    assert updated.status_code == 200, updated.text
    assert updated.json()["body_weight"] == 77.7

    cleared = client.patch(f"/api/sessions/{session['id']}", json={"body_weight": None})
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["body_weight"] is None


def test_update_session_rejects_invalid_body_weight_and_keeps_previous(client):
    session = _create(client, body_weight=70.0).json()
    for bad_weight in (0, -1, 1000, "важко"):
        response = client.patch(
            f"/api/sessions/{session['id']}", json={"body_weight": bad_weight}
        )
        assert response.status_code == 422, (bad_weight, response.text)
    assert client.get(f"/api/sessions/{session['id']}").json()["body_weight"] == 70.0


def test_latest_body_weight_is_null_before_any_session_records_one(client):
    assert client.get("/api/sessions/latest-body-weight").json() == {"body_weight": None}
    _create(client)
    assert client.get("/api/sessions/latest-body-weight").json() == {"body_weight": None}


def test_latest_body_weight_is_the_newest_date_then_newest_id(client):
    _create(client, date="2026-12-01", body_weight=80.5)
    _create(client, date="2026-12-03", body_weight=81.0)
    _create(client, date="2026-12-03", body_weight=82.5)

    assert client.get("/api/sessions/latest-body-weight").json()["body_weight"] == 82.5


def test_latest_body_weight_skips_sessions_that_recorded_none(client):
    _create(client, date="2026-12-01", body_weight=80.5)
    _create(client, date="2026-12-05")  # newer, but the weight is NULL

    assert client.get("/api/sessions/latest-body-weight").json()["body_weight"] == 80.5


def test_session_form_places_ukrainian_weight_input_with_the_other_metrics(client):
    html = client.get("/").text
    assert "Вага (кг)" in html
    assert 'id="session-weight"' in html
    assert 'step="0.1"' in html

    metrics = html[html.index('class="metrics"') : html.index('id="session-output"')]
    for field_id in ("session-date", "session-duration", "session-calories", "session-weight"):
        assert f'id="{field_id}"' in metrics, field_id


def test_session_form_prefills_the_latest_recorded_body_weight(client):
    js = client.get("/static/app.js").text
    assert 'api("/api/sessions/latest-body-weight")' in js
    assert "state.prefillWeight" in js
    # The session's own stored weight wins over the pre-fill.
    assert "session.body_weight ?? state.prefillWeight ?? \"\"" in js


def test_history_renders_body_weight_only_when_recorded(client):
    js = client.get("/static/app.js").text
    i18n = client.get("/static/i18n.js").text
    assert 'T("history.weight", { value: Number(session.body_weight).toFixed(1) })' in js
    assert '"history.weight": "Weight: {value} kg"' in i18n
    assert '"history.weight": "Вага: {value} кг"' in i18n
    assert ".toFixed(1)" in js
    assert 'session.body_weight == null ? ""' in js
