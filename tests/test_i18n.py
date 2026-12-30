"""§2 of `2026-12-14-bilingual-ui`: localized backend copy, warnings and manifest.

Contracts covered:
- `backend/i18n.py` has full `en`/`uk` key parity with non-empty values; every
  English template is free of Cyrillic and every Ukrainian template carries it.
- `stored_language(conn)` defaults to English when the key is absent and raises
  on a corrupt stored value — never a silent Ukrainian fallback.
- generator warnings and override-sanitization notes follow the stored
  language (English on a fresh DB, Ukrainian after switching to `uk`).
- HTTP validation `detail` messages follow the stored language.
- `/manifest.webmanifest` follows the stored language and sends
  `Cache-Control: no-cache`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from backend import db, generator, i18n
from backend.main import stored_language
from backend.seed import (
    LEVELS,
    MUSCLE_GROUPS,
    RESTRICTION_ZONES,
    STARTER_TEMPLATE_NAMES,
)
from conftest import starter_selection

CYRILLIC = re.compile(r"[А-Яа-яІіЇїЄєҐґ]")
PROJECT_ROOT = Path(__file__).resolve().parent.parent

SETTINGS_KEYS = (
    "per_group_count",
    "compound_min",
    "rotation_window",
    "allowed_repeats",
    "max_level",
)


def _set_language(client, lang: str) -> None:
    current = client.get("/api/settings").json()
    body = {key: current[key] for key in SETTINGS_KEYS}
    body["language"] = lang
    response = client.put("/api/settings", json=body)
    assert response.status_code == 200, response.text
    assert response.json()["language"] == lang


def _set_restrictions(client, zones: list[str]) -> None:
    response = client.put("/api/restrictions", json={"restrictions": zones})
    assert response.status_code == 200, response.text


def _thin_quads_pool() -> list[int]:
    """Leave exactly two active knee-safe quads rows in the library."""
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT id, knee_safe FROM exercises WHERE muscle_group_id = 'quads'"
            " AND active = 1 ORDER BY id"
        ).fetchall()
        safe = [row["id"] for row in rows if row["knee_safe"] == 1][:2]
        assert len(safe) == 2
        for row in rows:
            if row["id"] not in safe:
                conn.execute(
                    "UPDATE exercises SET knee_safe = 0 WHERE id = ?", (row["id"],)
                )
        conn.commit()
        return safe
    finally:
        conn.close()


# --------------------------------------------------------------- §2.1 dictionary
def test_i18n_messages_have_full_english_ukrainian_parity_and_non_empty_values():
    en = i18n.MESSAGES["en"]
    uk = i18n.MESSAGES["uk"]
    assert set(en) == set(uk)
    assert len(en) > 40
    for lang, messages in (("en", en), ("uk", uk)):
        assert all(isinstance(value, str) and value.strip() for value in messages.values()), lang
    assert all(not CYRILLIC.search(value) for value in en.values()), [
        key for key, value in en.items() if CYRILLIC.search(value)
    ]
    assert all(CYRILLIC.search(value) for value in uk.values()), [
        key for key, value in uk.items() if not CYRILLIC.search(value)
    ]


def test_i18n_english_name_label_exists_in_both_languages():
    assert i18n.MESSAGES["en"]["field_name_en"] == "English name"
    assert i18n.MESSAGES["uk"]["field_name_en"] == "Англійська назва"


def test_i18n_label_maps_have_both_languages_with_full_coverage():
    for mapping in (
        i18n.RESTRICTION_ZONE_NAMES_BY_LANG,
        i18n.LEVEL_NAMES_BY_LANG,
        i18n.MUSCLE_GROUP_NAMES_BY_LANG,
        i18n.MANIFEST_METADATA,
        i18n.NEUTRAL_LABELS_BY_LANG,
    ):
        assert set(mapping["en"]) == set(mapping["uk"])
        for values in mapping.values():
            assert all(isinstance(value, str) and value.strip() for value in values.values())

    assert set(i18n.RESTRICTION_ZONE_NAMES_BY_LANG["en"]) == set(RESTRICTION_ZONES)
    assert set(i18n.LEVEL_NAMES_BY_LANG["en"]) == set(LEVELS)
    assert set(i18n.MUSCLE_GROUP_NAMES_BY_LANG["en"]) == {
        group["id"] for group in MUSCLE_GROUPS
    }
    assert set(i18n.NEUTRAL_LABELS_BY_LANG["en"]) == {"ad_hoc", "workout"}
    for lang in i18n.LANGUAGES:
        assert len(i18n.STARTER_TEMPLATE_NAMES_BY_LANG[lang]) == len(
            STARTER_TEMPLATE_NAMES[lang]
        )
        assert all(i18n.STARTER_TEMPLATE_NAMES_BY_LANG[lang])
    assert i18n.MANIFEST_METADATA["en"]["name"] == "GART: Gym Tracker & Coach"
    assert i18n.MANIFEST_METADATA["en"]["short_name"] == "GART"
    assert i18n.MANIFEST_METADATA["uk"]["name"] == "GART: Трекер і тренер"
    assert i18n.MANIFEST_METADATA["uk"]["short_name"] == "GART"
    assert CYRILLIC.search(i18n.MANIFEST_METADATA["uk"]["name"])


def test_resolve_language_defaults_to_english_and_rejects_unknown_values():
    assert i18n.resolve_language(None) == "en"
    assert i18n.resolve_language("uk") == "uk"
    assert not CYRILLIC.search(i18n.t(None, "exercise_not_found"))
    assert CYRILLIC.search(i18n.t("uk", "exercise_not_found"))
    with pytest.raises(ValueError, match="unsupported language"):
        i18n.resolve_language("de")
    with pytest.raises(KeyError):
        i18n.t("en", "no-such-template-key")


def test_plural_and_ceiling_helpers_follow_language():
    assert generator._exercises_plural(1, "en") == "active exercise"
    assert generator._exercises_plural(2, "en") == "active exercises"
    assert generator._exercises_plural(1, "uk") == "активна вправа"
    assert generator._exercises_plural(2, "uk") == "активні вправи"
    assert generator._exercises_plural(5, "uk") == "активних вправ"
    assert generator._ceiling_note("beginner", "en") == ", level ≤ Beginner"
    assert generator._ceiling_note("beginner", "uk") == ", рівень ≤ Початківець"
    assert generator._ceiling_note(generator.DEFAULT_MAX_LEVEL, "en") == ""


# ------------------------------------------------------------ §2.2 stored_language
def test_stored_language_defaults_to_english_when_key_is_missing(client):
    conn = db.connect()
    try:
        assert stored_language(conn) == "en"
        conn.execute("DELETE FROM settings WHERE key = 'language'")
        conn.commit()
        assert stored_language(conn) == "en"
    finally:
        conn.close()


def test_stored_language_raises_on_a_corrupt_stored_value(client):
    conn = db.connect()
    try:
        conn.execute("UPDATE settings SET value = 'de' WHERE key = 'language'")
        conn.commit()
        with pytest.raises(ValueError, match="language"):
            stored_language(conn)
    finally:
        conn.close()


# ------------------------------------------------------- §2.2 generator warnings
def test_shallow_pool_warning_follows_the_stored_language(client):
    safe = _thin_quads_pool()
    _set_restrictions(client, ["knee"])
    payload = {
        "groups": [{"muscle_group_id": "quads", "exercise_count": 3}],
        "seed": 0,
    }

    english = client.post("/api/workouts/generate", json=payload)
    assert english.status_code == 200, english.text
    english_body = english.json()
    assert set(english_body["groups"][0]["exercise_ids"]) == set(safe)
    assert (
        "Quads: 2 active exercises available with restrictions (Knee), requested 3"
        in english_body["warnings"]
    )

    _set_language(client, "uk")
    ukrainian = client.post("/api/workouts/generate", json=payload)
    assert ukrainian.status_code == 200, ukrainian.text
    ukrainian_body = ukrainian.json()
    assert (
        "Квадрицепс: доступно 2 активні вправи з урахуванням обмежень (Коліно),"
        " запитано 3"
    ) in ukrainian_body["warnings"]


def test_override_notes_follow_the_stored_language(client):
    payload = {
        **starter_selection(client, 1),
        "seed": 3,
        "overrides": {
            "per_group_count": 9,
            "max_level": "hardcore",
            "focus_groups": ["quads"],
        },
    }

    english = client.post("/api/workouts/generate", json=payload)
    assert english.status_code == 200, english.text
    english_notes = english.json()["rejected_overrides"]
    assert any(
        "Exercises per group clamped to 4 (allowed 2–4)" in note
        for note in english_notes
    ), english_notes
    assert any(
        "Difficulty level «hardcore» is unknown" in note
        and "allowed: beginner, intermediate, expert" in note
        for note in english_notes
    ), english_notes
    assert any(
        "Group «Quads» is not part of this workout" in note
        for note in english_notes
    ), english_notes

    _set_language(client, "uk")
    ukrainian = client.post("/api/workouts/generate", json=payload)
    assert ukrainian.status_code == 200, ukrainian.text
    ukrainian_notes = ukrainian.json()["rejected_overrides"]
    assert any(
        "Кількість вправ на групу обмежено до 4 (дозволено 2–4)" in note
        for note in ukrainian_notes
    ), ukrainian_notes
    assert any(
        "Рівень складності «hardcore» невідомий" in note
        for note in ukrainian_notes
    ), ukrainian_notes
    assert any(
        "Група «Квадрицепс» не входить у це тренування" in note
        for note in ukrainian_notes
    ), ukrainian_notes


def test_pure_validate_overrides_defaults_to_english_and_accepts_ukrainian():
    selection = [{"muscle_group_id": "back"}, {"muscle_group_id": "quads"}]
    raw = {"skip_groups": ["quads"], "focus_groups": ["quads"]}

    _clean, english_notes = generator.validate_overrides(selection, raw)
    assert any(
        "Group «Quads» cannot be both focused and skipped" in note
        for note in english_notes
    ), english_notes

    _clean, ukrainian_notes = generator.validate_overrides(selection, raw, lang="uk")
    assert any("одночасно" in note for note in ukrainian_notes), ukrainian_notes


def test_shoulder_caution_warning_follows_the_stored_language(client):
    payload = {
        **starter_selection(client, 2),
        "seed": 7,
        "overrides": {"extra_shoulder_caution": True},
    }
    english = client.post("/api/workouts/generate", json=payload).json()
    assert any(
        "Shoulder: extra caution today" in warning
        for warning in english["warnings"]
    ), english["warnings"]

    _set_language(client, "uk")
    ukrainian = client.post("/api/workouts/generate", json=payload).json()
    assert any(
        "Плече: сьогодні підвищена обережність" in warning
        for warning in ukrainian["warnings"]
    ), ukrainian["warnings"]


# ---------------------------------------------------- §2.3 HTTP validation details
def test_http_validation_details_follow_the_stored_language(client):
    template = {"name": "  ", "groups": [{"muscle_group_id": "back"}]}
    selection = {"groups": []}

    assert client.post("/api/templates", json=template).json()["detail"] == (
        "Template name cannot be empty"
    )
    assert client.post("/api/workouts/generate", json=selection).json()["detail"] == (
        "Selection must contain at least one muscle group"
    )
    assert client.get("/api/exercises/999999").json()["detail"] == (
        "Exercise not found"
    )
    blank = client.post(
        "/api/exercises",
        json={
            "name": "   ",
            "muscle_group_id": "back",
            "type": "isolation",
            "equipment": "machine",
            "rep_range": "10-12",
            "rest_seconds": 90,
        },
    )
    assert blank.status_code == 422
    assert blank.json()["detail"] == 'Field "Name" cannot be empty'

    _set_language(client, "uk")
    assert client.post("/api/templates", json=template).json()["detail"] == (
        "Назва шаблону не може бути порожньою"
    )
    assert client.post("/api/workouts/generate", json=selection).json()["detail"] == (
        "Вибірка має містити хоча б одну групу м'язів"
    )
    assert client.get("/api/exercises/999999").json()["detail"] == (
        "Вправу не знайдено"
    )
    blank = client.post(
        "/api/exercises",
        json={
            "name": "   ",
            "muscle_group_id": "back",
            "type": "isolation",
            "equipment": "machine",
            "rep_range": "10-12",
            "rest_seconds": 90,
        },
    )
    assert blank.status_code == 422
    assert blank.json()["detail"] == "Поле «Назва» не може бути порожнім"


def test_pinned_core_detail_follows_the_stored_language(client):
    library = client.get("/api/exercises", params={"include_inactive": True}).json()
    pinned = next(ex for ex in library if ex["source_id"] == "Crunches")

    english = client.delete(f"/api/exercises/{pinned['id']}")
    assert english.status_code == 400
    assert english.json()["detail"] == "Pinned generator slot — cannot be disabled"

    _set_language(client, "uk")
    ukrainian = client.patch(f"/api/exercises/{pinned['id']}", json={"active": False})
    assert ukrainian.status_code == 400
    assert ukrainian.json()["detail"] == (
        "Фіксований слот генератора — вимкнути не можна"
    )


def test_step_bounds_detail_follows_the_stored_language(client):
    created = client.post(
        "/api/exercises",
        json={
            "name": "Тест кроків",
            "muscle_group_id": "back",
            "type": "isolation",
            "equipment": "machine",
            "rep_range": "10-12",
            "rest_seconds": 90,
        },
    )
    assert created.status_code == 201, created.text
    exercise_id = created.json()["id"]
    too_many = {"instructions": [f"Step {index}" for index in range(21)]}

    english = client.patch(f"/api/exercises/{exercise_id}", json=too_many)
    assert english.status_code == 422
    assert english.json()["detail"] == "At most 20 steps"

    _set_language(client, "uk")
    ukrainian = client.patch(f"/api/exercises/{exercise_id}", json=too_many)
    assert ukrainian.status_code == 422
    assert ukrainian.json()["detail"] == "Максимум 20 кроків"


# --------------------------------------------------------------- §2.3 manifest
def test_manifest_metadata_follows_the_stored_language_with_no_cache(client):
    template = json.loads(
        (PROJECT_ROOT / "static" / "manifest.webmanifest").read_text(encoding="utf-8")
    )

    fresh = client.get("/manifest.webmanifest")
    assert fresh.status_code == 200
    assert fresh.headers["content-type"].startswith("application/manifest+json")
    assert fresh.headers["cache-control"] == "no-cache"
    english = fresh.json()
    assert english["lang"] == "en"
    for key, value in i18n.MANIFEST_METADATA["en"].items():
        assert english[key] == value
    assert not CYRILLIC.search(english["name"])
    assert not CYRILLIC.search(english["description"])
    for preserved in ("start_url", "scope", "display", "icons"):
        assert english[preserved] == template[preserved]

    response = client.put(
        "/api/settings",
        json={
            **{key: client.get("/api/settings").json()[key] for key in SETTINGS_KEYS},
            "language": "uk",
        },
    )
    assert response.status_code == 200, response.text
    ukrainian = client.get("/manifest.webmanifest")
    assert ukrainian.headers["cache-control"] == "no-cache"
    body = ukrainian.json()
    assert body["lang"] == "uk"
    for key, value in i18n.MANIFEST_METADATA["uk"].items():
        assert body[key] == value
    assert CYRILLIC.search(body["name"])
    assert CYRILLIC.search(body["description"])
