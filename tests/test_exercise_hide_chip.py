"""exercise-hide-chip: the fifth chip on the catalog detail actions row.

Every markup and behaviour assertion runs ``tests/exercise_hide_chip.test.js``,
which loads ``static/app.js`` in a bare node context with a stub DOM and a
recording ``fetch``: the chip is rendered by the real ``detailActions()`` and the
tap runs the real ``toggleExerciseActive()``, so a failure names the rule a user
would hit. The session-history regression is a real API test against a temp DB.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from backend import db

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CASE_SCRIPT = PROJECT_ROOT / "tests" / "exercise_hide_chip.test.js"
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
STYLES_CSS = (PROJECT_ROOT / "static" / "styles.css").read_text(encoding="utf-8")
SW_JS = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

HIDE_TOAST = "Приховано. Повернути — “Показати вимкнені” у каталозі"
RESTORE_TOAST = "Повернуто в генератор"
PINNED_REASON = "Фіксований слот генератора — приховати не можна"


def _case(name: str) -> dict:
    result = subprocess.run(["node", str(CASE_SCRIPT), name], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "{}")


def _mutations(calls: list[dict]) -> list[dict]:
    return [call for call in calls if call["method"] != "GET"]


# ----------------------------------------------------------- label and place
@needs_node
def test_the_hide_chip_is_last_in_the_row_and_names_the_tap():
    case = _case("chipLabels")
    assert case["allLabels"] == ["🖼️ Фото", "💡 Поради", "📝 Нотатка", "⚙️ Налаштувати", "🚫 Приховати"]
    assert case["activeLast"]["label"] == "🚫 Приховати"
    assert case["inactiveLast"]["label"] == "♻️ Повернути"
    # The action chip is last in every state; it toggles no panel of its own.
    assert case["activeLast"]["activeAction"] is True
    assert case["activeLast"]["ariaControls"] is None


@needs_node
def test_the_hide_chip_takes_the_danger_tint_and_the_restore_chip_the_add_tint():
    case = _case("chipLabels")
    assert case["activeLast"]["danger"] is True
    assert case["activeLast"]["add"] is False
    assert case["inactiveLast"]["add"] is True
    assert case["inactiveLast"]["danger"] is False


@needs_node
def test_the_pinned_core_chip_is_disabled_and_described_by_the_fixed_slot_reason():
    case = _case("chipLabels")
    pinned = case["pinnedLast"]
    assert pinned["label"] == "🚫 Приховати"
    assert pinned["disabled"] is True
    assert pinned["ariaDescribedby"] == "catalog-hide-reason"
    assert case["pinnedHint"] is True
    assert case["activeHasHint"] is False
    # The reason sits under the chip row, so it never becomes a flex item in it.
    assert case["pinnedHintAfterRow"] is True


# ------------------------------------------------------------------ requests
@needs_node
def test_hiding_sends_one_delete_and_flips_the_chip_and_the_pools():
    case = _case("hideSendsOneDelete")
    mutations = _mutations(case["calls"])
    assert mutations == [{"method": "DELETE", "url": "/api/exercises/5", "body": None}]
    assert case["detailActive"] is False
    # The retired panel state field is gone: the chip is the only owner of it.
    assert case["configFieldGone"] is True
    # The detail screen stays open on the now-inactive exercise: the chip is the undo.
    assert case["detailOpen"] is True
    assert case["beforeLabel"] == "🚫 Приховати"
    assert case["afterLabel"] == "♻️ Повернути"
    # The active pool and the coach's id index were re-read and no longer offer it.
    assert case["poolIds"] == []
    assert case["indexHas"] is False
    # Every loaded workout/session row carrying it now reads inactive.
    assert case["sessionRowActive"] is False
    assert case["workoutRowActive"] is False
    assert case["toast"] == HIDE_TOAST
    assert case["toastIsError"] is False


@needs_node
def test_restoring_sends_one_patch_with_active_true_and_rejoins_the_pool():
    case = _case("restoreSendsOnePatch")
    mutations = _mutations(case["calls"])
    assert mutations == [
        {"method": "PATCH", "url": "/api/exercises/5", "body": {"active": True}}
    ]
    assert case["detailActive"] is True
    assert case["beforeLabel"] == "♻️ Повернути"
    assert case["afterLabel"] == "🚫 Приховати"
    assert case["poolIds"] == [5]
    assert case["indexHas"] is True
    assert case["toast"] == RESTORE_TOAST


@needs_node
def test_the_pinned_core_chip_issues_no_request_even_when_tapped():
    case = _case("pinnedSendsNoRequest")
    assert case["calls"] == []
    assert case["detailActive"] is True
    assert case["afterLabel"] == "🚫 Приховати"


@needs_node
def test_a_rejected_hide_keeps_the_label_and_claims_nothing():
    case = _case("failureKeepsTheLabel")
    assert _mutations(case["calls"]) == [
        {"method": "DELETE", "url": "/api/exercises/5", "body": None}
    ]
    assert case["detailActive"] is True
    assert case["afterLabel"] == "🚫 Приховати"
    assert case["toast"] == "Не приховано: Не вдалося"
    assert case["toastIsError"] is True


# ----------------------------------------------------- settings panel (no hide)
PANEL_FORBIDDEN = (
    "data-config-active",
    "У генераторі",
    "Приховати з генератора",
    "Повернути в генератор",
    "catalog-config__active",
)


@needs_node
def test_the_panel_renders_no_visibility_control_in_the_slot():
    case = _case("panelHasNoVisibilityControl")
    for key in ("activeSlot", "inactiveSlot", "pinnedSlot"):
        slot = case[key]
        assert "Налаштувати вправу" in slot, key
        for forbidden in PANEL_FORBIDDEN:
            assert forbidden not in slot, (key, forbidden)
        # The form's own controls and its one save row are still there.
        assert 'id="config-name"' in slot
        assert "data-config-save>💾 Зберегти" in slot
        assert "data-config-cancel>✕ Скасувати" in slot
    # The single hide control stays in the actions row, disabled for the pinned core.
    assert case["pinnedChips"] == ["🖼️ Фото", "💡 Поради", "📝 Нотатка", "⚙️ Налаштувати", "🚫 Приховати"]
    assert case["pinnedChipDisabled"] is True


@needs_node
def test_the_panel_save_sends_one_patch_without_an_active_field():
    case = _case("panelSaveSendsNoActive")
    assert case["fields"] == {"rep_range": "10-12"}
    assert case["mutations"] == [
        {"method": "PATCH", "url": "/api/exercises/5", "body": {"rep_range": "10-12"}}
    ]
    assert case["panelClosed"] is True
    assert case["toast"] == "Зміни збережено"
    # An untouched form sends nothing at all.
    assert case["secondMutations"] == []
    assert case["secondToast"] == "Немає змін для збереження"


# --------------------------------------------------------------- regressions
@needs_node
def test_hiding_keeps_the_note_config_and_inactive_filter_flows_working():
    case = _case("detailFlowsSurviveTheFlip")
    assert case["hidden"] is True
    # «Нотатка» still opens and still sends exactly one PATCH; the write lands.
    assert case["noteOpen"] is True
    assert case["noteChipSelected"] is True
    assert case["noteCalls"] == [
        {"method": "PATCH", "url": "/api/exercises/5", "body": {"notes": "Нова нотатка"}}
    ]
    assert case["noteSaved"] == "Нова нотатка"
    # «Налаштувати» still opens the form, which now offers no hide control of
    # its own — the chip above is the only one.
    assert case["configOpen"] is True
    assert case["configHasActiveControl"] is False
    assert case["configLabelAbsent"] is True
    # «Показати вимкнені» still marks itself pressed and extends the query.
    assert case["togglePressed"] == "true"
    assert case["query"] == "?only_inactive=true"


def test_a_hidden_exercise_still_appears_in_its_past_session(client):
    created = client.post(
        "/api/exercises",
        json={
            "name": "Гак у тренажері хований",
            "muscle_group_id": "back",
            "type": "isolation",
            "equipment": "machine",
            "rep_range": "10-12",
            "rest_seconds": 90,
            "shoulder_safe": True,
            "notes": "сидіння 4, блок 6",
            "instructions": ["Сядь рівно", "Тягни до пояса"],
        },
    )
    assert created.status_code == 201, created.text
    exercise = created.json()

    session = client.post(
        "/api/sessions",
        json={"day": 1, "date": "2026-12-10", "exercises": [{"exercise_id": exercise["id"]}]},
    )
    assert session.status_code == 201, session.text
    session_id = session.json()["id"]

    hidden = client.delete(f"/api/exercises/{exercise['id']}")
    assert hidden.status_code == 200, hidden.text
    assert hidden.json()["active"] is False

    # Gone from the active library and the generator's pool…
    assert exercise["id"] not in {row["id"] for row in client.get("/api/exercises").json()}
    assert exercise["id"] in {
        row["id"]
        for row in client.get("/api/exercises", params={"include_inactive": True}).json()
    }
    # …but the session keeps the row, its stored note and its steps.
    history = client.get(f"/api/sessions/{session_id}").json()
    assert [row["exercise_id"] for row in history["exercises"]] == [exercise["id"]]
    row = history["exercises"][0]
    assert row["name"] == "Гак у тренажері хований"
    assert row["notes"] == "сидіння 4, блок 6"
    assert row["instructions"] == ["Сядь рівно", "Тягни до пояса"]


# ------------------------------------------------- only_inactive API contract
def _hidden_exercise(client, name: str, *, group: str = "back", equipment: str = "machine") -> dict:
    created = client.post(
        "/api/exercises",
        json={
            "name": name,
            "muscle_group_id": group,
            "type": "isolation",
            "equipment": equipment,
            "rep_range": "10-12",
            "rest_seconds": 90,
            "shoulder_safe": True,
            "instructions": ["Сядь рівно", "Тягни до пояса"],
        },
    )
    assert created.status_code == 201, created.text
    exercise = created.json()
    hidden = client.delete(f"/api/exercises/{exercise['id']}")
    assert hidden.status_code == 200, hidden.text
    assert hidden.json()["active"] is False
    return exercise


def test_only_inactive_lists_exactly_the_hidden_rows_and_no_active_row(client):
    hidden = _hidden_exercise(client, "Гак лише вимкнений")
    active_ids = {row["id"] for row in client.get("/api/exercises").json()}
    assert hidden["id"] not in active_ids

    library = client.get("/api/exercises", params={"include_inactive": True}).json()
    expected = {row["id"] for row in library if row["active"] is False}

    only = client.get("/api/exercises", params={"only_inactive": True})
    assert only.status_code == 200, only.text
    rows = only.json()
    assert {row["id"] for row in rows} == expected
    assert hidden["id"] in expected
    assert all(row["active"] is False for row in rows)
    assert active_ids.isdisjoint({row["id"] for row in rows})


def test_only_inactive_composes_with_group_q_equipment_and_level(client):
    name = "Композитний гак хований"
    hidden = _hidden_exercise(client, name, group="back", equipment="machine")
    conn = db.connect()
    try:
        conn.execute("UPDATE exercises SET level = ? WHERE id = ?", ("intermediate", hidden["id"]))
        conn.commit()
    finally:
        conn.close()

    others = {"group": "back", "q": "композитний", "equipment": "machine", "level": "intermediate"}
    for key, value in others.items():
        params = {"only_inactive": True, key: value}
        response = client.get("/api/exercises", params=params)
        assert response.status_code == 200, (key, response.text)
        rows = response.json()
        assert hidden["id"] in {row["id"] for row in rows}, key
        assert all(row["active"] is False for row in rows), key
        if key == "group":
            assert all(row["muscle_group_id"] == value for row in rows), key
        elif key != "q":
            assert all(row[key] == value for row in rows), key
        assert rows, key

    # A group whose hidden set is empty returns no active rows either.
    empty = client.get(
        "/api/exercises", params={"only_inactive": True, "group": "chest"}
    ).json()
    assert empty == []


def test_only_inactive_contract_keeps_include_inactive_alone_meanings(client):
    hidden = _hidden_exercise(client, "Гак із повної бібліотеки")
    rows = client.get("/api/exercises", params={"include_inactive": True}).json()
    states = {row["active"] for row in rows}
    assert states == {True, False}
    assert hidden["id"] in {row["id"] for row in rows}
    assert any(row["active"] is True for row in rows)


def test_only_inactive_wins_when_include_inactive_is_also_sent(client):
    hidden = _hidden_exercise(client, "Гак із двома прапорцями")
    only = client.get("/api/exercises", params={"only_inactive": True}).json()
    both = client.get(
        "/api/exercises", params={"only_inactive": True, "include_inactive": True}
    ).json()
    assert {row["id"] for row in both} == {row["id"] for row in only} == {hidden["id"]}
    assert all(row["active"] is False for row in both)


def test_only_inactive_is_empty_when_nothing_is_hidden(client):
    rows = client.get("/api/exercises", params={"only_inactive": True}).json()
    assert rows == []


# ------------------------------------------------- UI invariant (inactive pool)
@needs_node
def test_the_pressed_toggle_renders_only_hidden_cards_and_counts_them():
    case = _case("catalogInactivePool")
    assert case["pressed"] == "true"
    assert case["chipOn"] is True
    assert case["hiddenCount"] == 2
    assert case["cards"] == case["hiddenCount"]
    assert case["inactiveCards"] == case["cards"]
    assert str(case["hiddenCount"]) in case["countText"]
    assert case["emptyHidden"] is True
    # An empty hidden-only pool exposes the empty state and blanks the pill.
    assert case["emptyPoolHidden"] is False
    assert case["emptyPoolCount"] == ""
    assert case["emptyPoolPressed"] == "true"


@needs_node
def test_clicking_the_chip_twice_requests_only_inactive_then_the_active_list():
    case = _case("inactiveToggleClickPath")
    assert case["firstPressed"] == "true"
    assert case["firstChipOn"] is True
    assert case["firstUrl"] == "/api/exercises?only_inactive=true"
    assert case["secondPressed"] == "false"
    assert case["secondChipOn"] is False
    assert case["secondUrl"] == "/api/exercises"


# --------------------------------------------------------------- shell / css
def _css_block(selector: str) -> str:
    match = re.search(rf"(?<![\w-]){re.escape(selector)} \{{(.*?)\}}", STYLES_CSS, re.DOTALL)
    assert match, f"missing CSS rule {selector}"
    return match.group(1)


def test_the_disabled_chip_and_the_reason_have_rules_of_their_own():
    assert ".chip[disabled] { opacity: 0.45; cursor: not-allowed; }" in STYLES_CSS
    assert ".detail-actions__hint" in STYLES_CSS


def test_the_actions_row_wraps_onto_a_second_line_instead_of_scrolling():
    row = _css_block(".exercise__controls")
    assert "flex-wrap: wrap;" in row
    assert "nowrap" not in row
    assert "overflow" not in row


def test_the_hide_chip_uses_the_soft_delete_and_never_a_row_delete():
    assert 'method: "DELETE"' in APP_JS
    assert "await patchExercise(exercise.id, { active: true })" in APP_JS
    # Hiding stays the server's soft delete: the DELETE handler flips `active`
    # and never removes the row, so session history keeps its join key.
    backend = (PROJECT_ROOT / "backend" / "main.py").read_text(encoding="utf-8")
    handler = re.search(
        r"def deactivate_exercise\(.*?\n    return _exercise_by_id\(conn, exercise_id\)",
        backend,
        re.DOTALL,
    )
    assert handler, "missing deactivate_exercise()"
    body = handler.group(0)
    assert 'conn.execute("UPDATE exercises SET active = 0 WHERE id = ?", (exercise_id,))' in body
    assert "DELETE" not in body
    assert "session_exercises" not in body


def test_the_shell_cache_names_this_change():
    assert 'const CACHE_NAME = "gym-tracker-v78";' in SW_JS
