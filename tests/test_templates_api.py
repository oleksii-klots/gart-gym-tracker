"""Templates API: stored workout templates replace the hardcoded day split.

Covers section 2 of the `2026-12-11-workout-templates` change: list, create, patch,
reorder, delete, the Ukrainian `400` refusals, and the muscle-group taxonomy that
no longer carries a training day.
"""

from __future__ import annotations

import re
import sqlite3

import pytest

from backend import db
from backend.seed import STARTER_TEMPLATES
from conftest import set_language

CYRILLIC = re.compile(r"[А-Яа-яІіЇїЄєҐґ]")


def _templates(client) -> list[dict]:
    response = client.get("/api/templates")
    assert response.status_code == 200
    return response.json()


def _insert_session_with_template(template: dict) -> int:
    """Log a session that points at `template` and return its id.

    `POST /api/sessions` gains its `template_id` input in a later card of this
    change; the row is written directly so the delete contract is proven here.
    """
    conn = db.connect()
    try:
        cursor = conn.execute(
            "INSERT INTO sessions (day, date, template_id, template_name)"
            " VALUES (1, '2026-11-30', ?, ?)",
            (template["id"], template["name"]),
        )
        session_id = cursor.lastrowid
        assert session_id is not None
        conn.commit()
    finally:
        conn.close()
    return session_id


# --------------------------------------------------------------------------- #
# GET /api/templates
# --------------------------------------------------------------------------- #
def test_list_returns_the_two_starters_in_cycle_order(client):
    templates = _templates(client)

    assert [template["name"] for template in templates] == [
        starter["name"] for starter in STARTER_TEMPLATES
    ]
    assert [template["sort_order"] for template in templates] == [0, 1]
    for template, starter in zip(templates, STARTER_TEMPLATES):
        assert [
            (group["muscle_group_id"], group["exercise_count"])
            for group in template["groups"]
        ] == [
            (group["muscle_group_id"], group["exercise_count"])
            for group in starter["groups"]
        ]
        assert [group["position"] for group in template["groups"]] == list(
            range(len(starter["groups"]))
        )
        assert all(group["muscle_group_name"] for group in template["groups"])


def test_list_does_not_take_a_training_day(client):
    """A `day` parameter neither filters the templates nor adds a day name."""
    templates = _templates(client)
    assert client.get("/api/templates", params={"day": 1}).json() == templates
    for template in templates:
        assert "day" not in template
        assert "day_name" not in template


def test_list_includes_a_renamed_starter_like_any_other_template(client):
    """Starters carry no lock: they are ordinary rows."""
    starter = _templates(client)[0]
    response = client.patch(
        f"/api/templates/{starter['id']}", json={"name": "Мій день 1"}
    )
    assert response.status_code == 200
    assert _templates(client)[0]["name"] == "Мій день 1"


# --------------------------------------------------------------------------- #
# POST /api/templates
# --------------------------------------------------------------------------- #
def test_create_appends_a_template_and_returns_it(client):
    response = client.post(
        "/api/templates",
        json={
            "name": "  Новий день  ",
            "groups": [
                {"muscle_group_id": "quads", "exercise_count": 2},
                {"muscle_group_id": "abs", "exercise_count": 1},
            ],
        },
    )
    assert response.status_code == 201
    created = response.json()
    assert created["name"] == "Новий день"  # trimmed
    assert created["sort_order"] == len(STARTER_TEMPLATES)  # appended to the cycle
    assert [group["muscle_group_id"] for group in created["groups"]] == ["quads", "abs"]
    assert [group["position"] for group in created["groups"]] == [0, 1]
    assert [group["exercise_count"] for group in created["groups"]] == [2, 1]
    assert _templates(client)[-1]["id"] == created["id"]


def test_create_keeps_an_explicit_sort_order(client):
    response = client.post(
        "/api/templates",
        json={
            "name": "Перший",
            "sort_order": -1,
            "groups": [{"muscle_group_id": "back"}],
        },
    )
    assert response.status_code == 201
    assert response.json()["sort_order"] == -1
    assert _templates(client)[0]["name"] == "Перший"


def test_create_stores_auto_count_as_null(client):
    response = client.post(
        "/api/templates",
        json={"name": "Авто", "groups": [{"muscle_group_id": "chest"}]},
    )
    assert response.status_code == 201
    assert response.json()["groups"][0]["exercise_count"] is None


@pytest.mark.parametrize(
    "body",
    [
        {"name": "   ", "groups": [{"muscle_group_id": "back"}]},
        {"name": "x" * 81, "groups": [{"muscle_group_id": "back"}]},
        {"name": "Порожній", "groups": []},
        {
            "name": "Дубль",
            "groups": [
                {"muscle_group_id": "back"},
                {"muscle_group_id": "back", "exercise_count": 2},
            ],
        },
        {"name": "Хиба", "groups": [{"muscle_group_id": "bogus"}]},
        {"name": "Нуль", "groups": [{"muscle_group_id": "back", "exercise_count": 0}]},
        {"name": "П'ять", "groups": [{"muscle_group_id": "back", "exercise_count": 5}]},
    ],
)
def test_create_rejects_invalid_templates_with_400_and_a_ukrainian_detail(client, body):
    set_language(client, "uk")
    before = _templates(client)
    response = client.post("/api/templates", json=body)

    assert response.status_code == 400
    detail = response.json()["detail"]
    assert detail.strip()
    assert CYRILLIC.search(detail), detail
    assert _templates(client) == before  # nothing written


def test_create_rejects_a_primitive_type_failure_with_422(client):
    response = client.post(
        "/api/templates",
        json={
            "name": "Тип",
            "groups": [{"muscle_group_id": "back", "exercise_count": "багато"}],
        },
    )
    assert response.status_code == 422


def test_create_refuses_a_duplicate_group_in_the_database(client):
    """The composite primary key backs up the validator, not only the reverse."""
    conn = db.connect()
    try:
        template_id = conn.execute(
            "INSERT INTO workout_templates (name, sort_order) VALUES ('Щільний', 9)"
        ).lastrowid
        conn.execute(
            "INSERT INTO workout_template_groups (template_id, muscle_group_id, position)"
            " VALUES (?, 'back', 0)",
            (template_id,),
        )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO workout_template_groups (template_id, muscle_group_id, position)"
                " VALUES (?, 'back', 1)",
                (template_id,),
            )
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# PATCH /api/templates/{id}
# --------------------------------------------------------------------------- #
def test_patch_renames_without_touching_groups_or_order(client):
    template = _templates(client)[0]
    response = client.patch(
        f"/api/templates/{template['id']}", json={"name": "Перейменований"}
    )

    assert response.status_code == 200
    updated = response.json()
    assert updated["name"] == "Перейменований"
    assert updated["groups"] == template["groups"]
    assert updated["sort_order"] == template["sort_order"]


def test_patch_replaces_the_group_list_in_the_given_order(client):
    template = _templates(client)[0]
    response = client.patch(
        f"/api/templates/{template['id']}",
        json={
            "groups": [
                {"muscle_group_id": "calves", "exercise_count": 3},
                {"muscle_group_id": "chest"},
            ]
        },
    )

    assert response.status_code == 200
    updated = response.json()
    assert [
        (group["muscle_group_id"], group["exercise_count"], group["position"])
        for group in updated["groups"]
    ] == [("calves", 3, 0), ("chest", None, 1)]
    assert updated["name"] == template["name"]  # untouched


def test_patch_updates_sort_order_alone(client):
    template = _templates(client)[1]
    response = client.patch(f"/api/templates/{template['id']}", json={"sort_order": -5})
    assert response.status_code == 200
    assert response.json()["sort_order"] == -5
    assert response.json()["groups"] == template["groups"]


@pytest.mark.parametrize(
    "body",
    [
        {"name": "  "},
        {"groups": []},
        {"groups": [{"muscle_group_id": "bogus"}]},
        {"groups": [{"muscle_group_id": "back", "exercise_count": 9}]},
    ],
)
def test_patch_rejects_the_same_semantic_errors_as_create(client, body):
    set_language(client, "uk")
    template = _templates(client)[0]
    response = client.patch(f"/api/templates/{template['id']}", json=body)

    assert response.status_code == 400
    assert CYRILLIC.search(response.json()["detail"])
    assert _templates(client)[0] == template  # nothing written


def test_patch_unknown_template_is_404(client):
    response = client.patch("/api/templates/9999", json={"name": "Хиба"})
    assert response.status_code == 404


# --------------------------------------------------------------------------- #
# PUT /api/templates/reorder
# --------------------------------------------------------------------------- #
def test_reorder_persists_the_cycle(client):
    first, second = _templates(client)
    response = client.put(
        "/api/templates/reorder", json={"order": [second["id"], first["id"]]}
    )

    assert response.status_code == 200
    assert [template["id"] for template in response.json()] == [second["id"], first["id"]]
    assert [template["id"] for template in _templates(client)] == [second["id"], first["id"]]
    assert [template["sort_order"] for template in _templates(client)] == [0, 1]


def test_reorder_rejects_a_list_that_is_not_a_permutation(client):
    set_language(client, "uk")
    first, second = _templates(client)
    before = _templates(client)

    for order in ([first["id"]], [first["id"], first["id"]], [first["id"], second["id"], 9999]):
        response = client.put("/api/templates/reorder", json={"order": order})
        assert response.status_code == 400, order
        assert CYRILLIC.search(response.json()["detail"])

    assert _templates(client) == before


# --------------------------------------------------------------------------- #
# DELETE /api/templates/{id}
# --------------------------------------------------------------------------- #
def test_delete_removes_the_template_and_keeps_the_session_label(client):
    template = _templates(client)[0]
    session_id = _insert_session_with_template(template)
    remaining = [item["id"] for item in _templates(client) if item["id"] != template["id"]]

    response = client.delete(f"/api/templates/{template['id']}")

    assert response.status_code == 204
    assert [item["id"] for item in _templates(client)] == remaining

    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT template_id, template_name FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
    finally:
        conn.close()
    assert row["template_id"] is None
    assert row["template_name"] == template["name"]


def test_delete_removes_the_group_rows_with_the_template(client):
    template = _templates(client)[0]
    client.delete(f"/api/templates/{template['id']}")

    conn = db.connect()
    try:
        count = conn.execute(
            "SELECT COUNT(*) FROM workout_template_groups WHERE template_id = ?",
            (template["id"],),
        ).fetchone()[0]
    finally:
        conn.close()
    assert count == 0


def test_delete_unknown_template_is_404(client):
    assert client.delete("/api/templates/9999").status_code == 404


def test_deleting_every_template_leaves_an_empty_list(client):
    for template in _templates(client):
        assert client.delete(f"/api/templates/{template['id']}").status_code == 204
    assert _templates(client) == []


# --------------------------------------------------------------------------- #
# GET /api/muscle-groups
# --------------------------------------------------------------------------- #
def test_muscle_groups_is_one_taxonomy_without_a_day_filter(client):
    groups = client.get("/api/muscle-groups").json()

    assert len(groups) == 11
    assert all("day_name" not in group for group in groups)
    assert all(isinstance(group["optional"], bool) for group in groups)
    assert [group["id"] for group in groups if group["optional"]] == ["calves", "forearms", "warmup"]
    # The removed filter has no effect: an old `?day=` call returns the same list.
    assert client.get("/api/muscle-groups", params={"day": 2}).json() == groups
