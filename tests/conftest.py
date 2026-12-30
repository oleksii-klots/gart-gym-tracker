"""Shared pytest fixtures: an isolated SQLite file and a TestClient per test."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# The app deliberately has no version fallback, so the test process must supply
# one before `backend.main` resolves it at import time. This is test scaffolding,
# not a runtime default: the app still refuses to start without GYM_VERSION.
os.environ.setdefault("GYM_VERSION", "v0.0.0-test")

from backend.main import app  # noqa: E402
from backend import db  # noqa: E402
from backend.seed import EXERCISE_RENAMES  # noqa: E402


def uk_name(english_name: str) -> str:
    """Ukrainian display name of a seeded exercise, keyed by its old English name."""
    return EXERCISE_RENAMES[english_name]["name"]


# The curated import owns the abs pool, and the generator refuses to invent a
# core exercise. API tests seed only the starter pool, so the fixed core default
# (the imported `Crunches` row) is added here — same identity the import writes.
CORE_DEFAULT = {
    "name": "Скручування",
    "name_en": "Crunches",
    "source_id": "Crunches",
    "muscle_group_id": "abs",
    "type": "isolation",
    "equipment": "bodyweight",
    "rep_range": "12-15",
    "rest_seconds": 60,
}


def _add_core_default() -> None:
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO exercises (name, name_en, source_id, muscle_group_id, type,"
            " equipment, rep_range, rest_seconds, shoulder_safe, active)"
            " SELECT ?, ?, ?, ?, ?, ?, ?, ?, 1, 1"
            " WHERE NOT EXISTS (SELECT 1 FROM exercises WHERE source_id = ?)",
            (
                CORE_DEFAULT["name"],
                CORE_DEFAULT["name_en"],
                CORE_DEFAULT["source_id"],
                CORE_DEFAULT["muscle_group_id"],
                CORE_DEFAULT["type"],
                CORE_DEFAULT["equipment"],
                CORE_DEFAULT["rep_range"],
                CORE_DEFAULT["rest_seconds"],
                CORE_DEFAULT["source_id"],
            ),
        )
        conn.commit()
    finally:
        conn.close()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("GYM_DB_PATH", str(tmp_path / "test.db"))
    with TestClient(app) as test_client:
        _add_core_default()
        yield test_client


@pytest.fixture()
def exercises(client):
    """The full seeded library keyed by (muscle_group_id, name)."""
    response = client.get("/api/exercises")
    assert response.status_code == 200
    return {(ex["muscle_group_id"], ex["name"]): ex for ex in response.json()}


def set_language(client, lang: str) -> None:
    """Persist the active language through the real settings API."""
    current = client.get("/api/settings").json()
    body = {
        key: current[key]
        for key in (
            "per_group_count",
            "compound_min",
            "rotation_window",
            "allowed_repeats",
            "max_level",
        )
    }
    body["language"] = lang
    response = client.put("/api/settings", json=body)
    assert response.status_code == 200, response.text
    assert response.json()["language"] == lang


def exercises_in(client, group: str) -> list[dict]:
    response = client.get("/api/exercises", params={"group": group})
    assert response.status_code == 200
    return response.json()


def starter_selection(client, day: int) -> dict:
    """Request fragment naming the seeded starter template for a legacy day.

    Generation no longer knows a training day: these tests ask for the starter
    template that holds the v0.1.31 Day 1 / Day 2 lineup, so their assertions
    keep proving the shipped composition rather than a code branch.
    """
    templates = client.get("/api/templates").json()
    for template in templates:
        if template["sort_order"] == day - 1:
            return {"template_id": template["id"]}
    raise AssertionError(f"no starter template at sort order {day - 1}")
