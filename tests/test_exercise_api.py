"""Task 2.x verification: exercise library API."""

from __future__ import annotations

from conftest import starter_selection, uk_name


def test_list_exercises_returns_all_attribute_fields(client):
    response = client.get("/api/exercises")
    assert response.status_code == 200
    body = response.json()
    assert len(body) >= 48
    sample = body[0]
    for field in (
        "id",
        "name",
        "muscle_group_id",
        "muscle_group_name",
        "type",
        "equipment",
        "rep_range",
        "rest_seconds",
        "shoulder_safe",
        "active",
    ):
        assert field in sample, field


def test_list_exercises_group_filter(client):
    response = client.get("/api/exercises", params={"group": "back"})
    assert response.status_code == 200
    body = response.json()
    assert body
    assert {ex["muscle_group_id"] for ex in body} == {"back"}

    unknown = client.get("/api/exercises", params={"group": "neck"})
    assert unknown.status_code == 200
    assert unknown.json() == []


def test_create_update_and_deactivate_exercise(client):
    payload = {
        "name": "Chest-supported row",
        "muscle_group_id": "back",
        "type": "compound",
        "equipment": "machine",
        "rep_range": "10-12",
        "rest_seconds": 90,
        "shoulder_safe": True,
    }
    created = client.post("/api/exercises", json=payload)
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["name"] == "Chest-supported row"
    assert body["active"] is True
    assert body["muscle_group_name"] == "Спина"
    exercise_id = body["id"]

    duplicate = client.post("/api/exercises", json=payload)
    assert duplicate.status_code == 409

    patched = client.patch(f"/api/exercises/{exercise_id}", json={"rep_range": "8-10"})
    assert patched.status_code == 200
    assert patched.json()["rep_range"] == "8-10"

    bad_group = client.patch(f"/api/exercises/{exercise_id}", json={"muscle_group_id": "neck"})
    assert bad_group.status_code == 400

    # Deactivation hides the exercise from active lists but keeps the row.
    deleted = client.delete(f"/api/exercises/{exercise_id}")
    assert deleted.status_code == 200
    assert deleted.json()["active"] is False

    active_names = {ex["name"] for ex in client.get("/api/exercises").json()}
    assert "Chest-supported row" not in active_names

    with_inactive = client.get("/api/exercises", params={"include_inactive": True}).json()
    assert "Chest-supported row" in {ex["name"] for ex in with_inactive}


def test_deactivated_exercise_is_not_generated(client):
    target = next(
        ex
        for ex in client.get("/api/exercises", params={"group": "back"}).json()
        if ex["name"] == uk_name("Lat pulldown")
    )
    assert client.delete(f"/api/exercises/{target['id']}").status_code == 200

    for seed in range(5):
        workout = client.post(
            "/api/workouts/generate",
            json={**starter_selection(client, 1), "seed": seed},
        ).json()
        back_ids = next(g["exercise_ids"] for g in workout["groups"] if g["muscle_group_id"] == "back")
        assert target["id"] not in back_ids


def test_unknown_exercise_returns_404(client):
    assert client.patch("/api/exercises/99999", json={"rest_seconds": 30}).status_code == 404
    assert client.delete("/api/exercises/99999").status_code == 404
