"""Stale plan guard, all-zone markers, picker scope and the multi-zone legends.

Sections §1–§8 of `2026-12-12-restrictions-plan-guard` (issue #63). The contract
these tests state:

* the stale rows are derived from the draft and the active set — the plan is
  never rewritten by a toggle, and the zone set is the only input;
* a stale plan shows a banner naming the zone with one «Перегенерувати» action,
  and «Почати тренування» asks exactly one confirmation: confirm posts the
  unchanged draft, cancel writes and mutates nothing, and a clean plan still
  starts on the first tap;
* «Перегенерувати» swaps only the offending rows through the existing
  `/api/workouts/swap`, keeps every other id, position and pin, and a 409 keeps
  its row with the banner still up;
* a repeated session is checked the same way and loses nothing on load;
* draft and picker markers name every risky zone in the fixed order, the catalog
  output stays byte-identical to the pre-change builder (#66 later scoped the
  draft marker to the active zones and the session marker to every zone);
* the picker names the scope of its list; both legends describe the four-zone
  model and «ризик для плечей» is gone;
* the cache name moves at every assertion site.

The DOM-free rendering cases live in `tests/restrictions_plan_guard.test.js`;
each pytest test below is named after the rule it proves.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import exercises_in

PROJECT_ROOT = Path(__file__).resolve().parent.parent
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
DRAFT_JS = (PROJECT_ROOT / "static" / "draft.js").read_text(encoding="utf-8")
INDEX_HTML = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
STYLES_CSS = (PROJECT_ROOT / "static" / "styles.css").read_text(encoding="utf-8")
SW_JS = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")
TEST_JS = PROJECT_ROOT / "tests" / "restrictions_plan_guard.test.js"
DRAFT_CASE_SCRIPT = PROJECT_ROOT / "tests" / "draft_logic.test.js"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

# One leading emoji per action button; U+FE0F is the variation selector, not a
# second glyph.
GLYPH_RE = re.compile("[\U0001F300-\U0001FAFF\u2190-\u2BFF]")

STALE_BANNER = "У плані є вправи під обмеженням «Коліно»: Присідання зі штангою, Румунська тяга."
STALE_CONFIRM = f"{STALE_BANNER} Почати все одно?"


# ------------------------------------------------------------------ helpers
def _case(name: str) -> dict:
    result = subprocess.run(["node", str(TEST_JS), name], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "{}")


def _draft_case(name: str) -> dict:
    result = subprocess.run(["node", str(DRAFT_CASE_SCRIPT), name], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "{}")


def _function(source: str, name: str) -> str:
    match = re.search(rf"(?:async )?function {name}\(([^)]*)\) \{{(.*?)\n\}}", source, re.DOTALL)
    assert match, f"missing function {name}()"
    return match.group(1) + "\n" + match.group(2)


def _indented_function(source: str, name: str) -> str:
    """`static/draft.js` keeps its helpers inside one IIFE, so the body ends on an
    indented `}`: match the braces instead of a column-0 terminator."""
    start = source.index(f"function {name}(")
    opening = source.index("{", start)
    depth = 0
    for position in range(opening, len(source)):
        char = source[position]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return source[start:position + 1]
    raise AssertionError(f"unbalanced braces in {name}()")


def _set_restrictions(client, zones: list[str]) -> list[str]:
    response = client.put("/api/restrictions", json={"restrictions": zones})
    assert response.status_code == 200, response.text
    return response.json()["restrictions"]


def _flagged(exercises, zone: str) -> list[dict]:
    return [exercise for exercise in exercises if zone in exercise["risk_zones"]]


def _safe(exercises, zone: str) -> list[dict]:
    return [exercise for exercise in exercises if zone not in exercise["risk_zones"]]


# ------------------------------------------------------- §1 stale helper
@needs_node
def test_stale_rows_are_the_intersection_with_the_active_set():
    case = _draft_case("staleRowsMatchOnlyActiveZones")

    assert case["emptyZones"] == []
    assert case["nullZones"] == []
    assert case["noWorkout"] == []
    # A row risky for an inactive zone is not returned; the active one is.
    assert case["inactiveOnly"] == []
    assert case["singleMatch"] == [{"exerciseId": 2, "groupId": "back", "name": "Тяга нижнього блока сидячи", "zones": ["knee"]}]


@needs_node
def test_stale_rows_keep_the_draft_order_and_name_every_matching_zone():
    case = _draft_case("staleRowsKeepDraftOrder")

    assert [row["exerciseId"] for row in case["rows"]] == [1, 10]
    assert case["rows"][0]["zones"] == ["knee", "lower_back"]
    assert case["rows"][1]["groupId"] == "chest"


def test_stale_rows_is_pure_and_touches_nothing_in_the_draft():
    helper = _indented_function(DRAFT_JS, "staleRows")
    for forbidden in ("state.", "localStorage", "fetch(", "splice(", "workout.groups ="):
        assert forbidden not in helper, forbidden
    # Derived, never stored: the helper reads the workout and returns a new list.
    assert "rows.push({" in helper
    assert "return rows;" in helper


# --------------------------------------------------- §2 banner + confirm
@needs_node
def test_a_zone_switch_marks_the_plan_stale_without_rewriting_it():
    case = _case("bannerNamesTheZoneAndTheOffendingRows")

    assert case["hidden"] is False
    assert case["text"] == STALE_BANNER
    assert case["draftUnchanged"] is True
    assert case["staleCount"] == 2


@needs_node
def test_a_compliant_plan_and_an_unknown_or_empty_set_show_no_banner():
    case = _case("cleanPlanHasNoBanner")

    assert case["empty"]["hidden"] is True
    assert case["empty"]["text"] == ""
    assert case["otherZone"]["hidden"] is True
    assert case["clean"]["hidden"] is True


@needs_node
def test_clearing_the_zones_clears_the_warning():
    case = _case("clearingTheZonesClearsTheBanner")

    assert case["shown"] is True
    assert case["cleared"] is True
    assert case["staleCount"] == 0


@needs_node
def test_a_stale_plan_asks_once_and_posts_nothing_until_confirmed():
    case = _case("startOnAStalePlanAsksOnce")

    assert case["dialogHidden"] is False
    assert case["text"] == STALE_CONFIRM
    assert case["posts"] == 0


@needs_node
def test_confirming_posts_the_unchanged_draft_in_the_same_order():
    case = _case("confirmingPostsTheUnchangedDraft")

    assert case["dialogShown"] is True
    assert case["posted"] == case["before"]
    assert case["sameIds"] is True
    assert case["orderBefore"] == [[5, 6], [7, 8]]


@needs_node
def test_cancelling_writes_nothing_and_mutates_nothing():
    case = _case("cancellingChangesNothing")

    assert case["posts"] == 0
    assert case["dialogHidden"] is True
    assert case["draftUnchanged"] is True
    assert case["pinnedUnchanged"] is True
    assert case["bannerStillVisible"] is True


@needs_node
def test_a_clean_plan_starts_on_the_first_tap_without_a_sheet():
    case = _case("cleanPlanStartsOnTheFirstTap")

    assert case["dialogTouched"] is False
    assert case["posts"] == 1


def test_the_banner_and_the_confirmation_are_static_shell_controls():
    """The banner sits inside the sticky actions, above the start button, and the
    sheet carries exactly the two designed actions."""
    actions = INDEX_HTML[INDEX_HTML.index('id="workout-actions"'):INDEX_HTML.index('id="view-session"')]
    assert actions.index('id="stale-banner"') < actions.index('id="btn-start-session"')
    assert actions.index('id="btn-regenerate-stale"') < actions.index('id="btn-start-session"')
    assert actions.index('id="btn-stale-close"') < actions.index('id="btn-start-session"')
    assert 'id="stale-banner"' in actions and "hidden" in actions
    # Two actions in the banner (#66 added the acknowledgement), two in the sheet.
    banner = actions[actions.index('id="stale-banner"'):actions.index('<div class="row">', actions.index('id="stale-banner"'))]
    assert banner.count("<button") == 2
    sheet = INDEX_HTML[INDEX_HTML.index('id="start-confirm"'):INDEX_HTML.index('id="app-menu"')]
    assert sheet.count("<button") == 2
    assert 'role="dialog"' in sheet and 'aria-modal="true"' in sheet
    # The confirmation's confirm path is the plain save, never a second asks.
    wiring = _function(APP_JS, "wireEvents")
    assert 'on("#btn-start-confirm-ok", "click"' in wiring
    assert "closeStartConfirm();" in wiring
    assert "createSession()" in wiring
    assert 'on("#btn-start-confirm-cancel", "click", closeStartConfirm)' in wiring


def test_the_banner_hides_itself_with_an_explicit_display_rule():
    assert re.search(r"\.stale-banner\[hidden\]\s*\{\s*display:\s*none;", STYLES_CSS)
    assert re.search(r"\.confirm\[hidden\]\s*\{\s*display:\s*none;", STYLES_CSS)
    assert "stale-banner__text" in STYLES_CSS


def test_the_three_new_action_buttons_carry_one_leading_glyph_each():
    labels = {
        "btn-regenerate-stale": "🔄 Перегенерувати",
        "btn-start-confirm-ok": "✅ Почати все одно",
        "btn-start-confirm-cancel": "↩️ Скасувати",
    }
    for button_id, label in labels.items():
        match = re.search(rf'<button id="{button_id}"[^>]*>([^<]*)</button>', INDEX_HTML)
        assert match, f"missing #{button_id}"
        rendered = match.group(1).strip()
        assert rendered == label, (button_id, rendered)
        assert len(GLYPH_RE.findall(rendered)) == 1, rendered
        assert GLYPH_RE.match(rendered), rendered


def test_the_text_only_surfaces_stay_glyph_free():
    """Banner body, picker scope line and both legends are statements, not actions."""
    assert len(GLYPH_RE.findall("У плані є вправи під обмеженням «Коліно»: Присідання.")) == 0
    scope = "Показані лише вправи групи «Спина»"
    assert len(GLYPH_RE.findall(scope)) == 0
    for phrase in (
        "зони ризику цієї вправи. Показані всі зони, незалежно від активних обмежень.",
        "ризик для зони. Вправи під активною зоною генератор не обирає; ви можете обрати їх вручну.",
    ):
        assert len(GLYPH_RE.findall(phrase)) == 0, phrase
    # The banner text is set as text, never as markup.
    renderer = _function(APP_JS, "renderStaleBanner")
    assert "textContent = staleSentence(rows)" in renderer
    assert "innerHTML" not in renderer


# --------------------------------------- §3 «Перегенерувати» swaps rows
@needs_node
def test_regenerating_swaps_only_the_offending_rows():
    case = _case("regenerateSwapsOnlyTheOffendingRows")

    assert case["groups"] == [[9, 6], [10, 8]]
    assert case["untouchedAtSameIndex"] is True
    assert case["pinnedKept"] is True
    assert case["countBefore"] == case["countAfter"] == 4
    assert case["swaps"] == 2
    assert case["groupsSent"] == ["quads", "hamstrings_glutes"]
    # The other rows of the draft travel as `keep_exercise_ids`, the replaced one
    # never does.
    assert case["firstKeep"] == [6, 7, 8]
    assert case["secondKeep"] == [9, 6, 8]
    assert case["bannerHidden"] is True


@needs_node
def test_a_group_without_a_free_alternative_keeps_its_row_and_the_banner():
    case = _case("noFreeAlternativeKeepsTheRow")

    assert case["ids"] == [7]
    assert case["bannerVisible"] is True
    assert case["toastIsError"] is True
    assert "Румунська тяга" in case["toast"]
    assert "Задня поверхня стегна / сідниці" in case["toast"]


def test_regenerate_uses_the_shared_swap_endpoint_and_no_new_route():
    regenerate = _function(APP_JS, "regenerateStale")
    assert 'api("/api/workouts/swap"' in regenerate
    assert "replace_exercise_id: row.exerciseId" in regenerate
    assert "keep_exercise_ids: keep" in regenerate
    assert "Draft.replace(state.workout, row.groupId, row.exerciseId, replacement)" in regenerate
    # Nothing new is persisted and no route was added for this change.
    assert "localStorage" not in regenerate
    assert "/api/restrictions" not in regenerate


# --------------------------------------------------------- §4 repeat
@needs_node
def test_a_repeated_violating_session_shows_the_banner_and_loses_nothing():
    case = _case("repeatComputesStalenessAndRemovesNothing")

    assert case["bannerVisible"] is True
    assert case["text"] == "У плані є вправи під обмеженням «Коліно»: Присідання зі штангою."
    assert case["ids"] == [5, 6]
    assert case["staleCount"] == 1


# ------------------------------------- §5 marker scope (kept by #66)
@needs_node
def test_the_picker_marks_every_zone_regardless_of_the_active_set():
    """The picker half of #63 survives #66: the picker is the choice surface, so
    an inactive zone is still named. The draft half is reversed — its marker now
    reads today's active set (test_restriction_marker_followup)."""
    case = _case("pickerNamesItsScope")

    assert case["listMarked"] is True
    picker = _function(APP_JS, "renderPicker")
    assert "markerZones(item).length > 0" in picker
    assert 'riskMarker(item, null, "picker__risk")' in picker
    assert "activeZones" not in picker


@needs_node
def test_the_catalog_marker_output_is_byte_identical_to_the_old_builder():
    case = _case("catalogMarkerIsByteIdentical")

    assert case["identical"] is True
    assert case["html"] == (
        '<span class="exercise__risk" title="Ризик для зон: Коліно, Поперек"'
        ' aria-label="Ризик для зон: Коліно, Поперек">⚠ Коліно, Поперек</span>'
    )


def test_a_saved_session_and_the_history_never_read_todays_set():
    """#66: «Заняття» and «Історія» name every risky zone and never look at the
    active set. The snapshot stays in the API payload but decides nothing."""
    session_row = _function(APP_JS, "sessionExerciseRow")
    assert "marker: (exercise) => riskMarker(exercise, null)" in session_row
    assert "activeZones" not in session_row
    history = _function(APP_JS, "loadHistory")
    assert "<li>${riskMarker(exercise, null)}" in history
    assert "activeZones" not in history
    assert "session.restrictions" not in APP_JS


# ------------------------------------------------------ §6 picker scope
@needs_node
def test_the_picker_names_the_scope_of_its_list():
    case = _case("pickerNamesItsScope")

    assert case["scope"] == "Показані лише вправи групи «Квадрицепс»"
    assert case["hasGlyph"] is False
    assert case["namesTheGroup"] is True
    # A name from another group is not offered: the empty state is the answer.
    assert case["crossGroupEmpty"] is True
    assert 'id="picker-scope"' in INDEX_HTML


def test_the_picker_keeps_one_group_filter_and_no_cross_group_search():
    opener = _function(APP_JS, "openPicker")
    assert 'api(`/api/exercises?group=${encodeURIComponent(groupId)}`)' in opener
    assert "q=" not in opener
    assert "renderPickerChrome();" in opener
    assert "picker-scope" in _function(APP_JS, "renderPickerChrome")


# ---------------------------------------------------------- §7 legends
def test_neither_legend_claims_a_shoulder_only_risk():
    assert "ризик для плечей" not in INDEX_HTML
    assert "ризик для плечей" not in APP_JS
    assert "Генератор її не обирає" not in INDEX_HTML


def test_the_two_legends_describe_the_four_zone_model():
    assert ("⚠ — зони ризику цієї вправи. Показані всі зони, незалежно від активних обмежень."
            in INDEX_HTML)
    assert ("⚠ — ризик для зони. Вправи під активною зоною генератор не обирає;"
            " ви можете обрати їх вручну.") in INDEX_HTML
    assert INDEX_HTML.count("⚠ — ") == 2


# ------------------------------------------------------------ §8 cache
def test_the_cache_name_moves_to_v41_at_every_assertion_site():
    assert 'const CACHE_NAME = "gym-tracker-v78";' in SW_JS
    sites = [
        line
        for path in (PROJECT_ROOT / "tests").glob("*.py")
        if path.resolve() != Path(__file__).resolve()
        for line in path.read_text(encoding="utf-8").splitlines()
        if "gym-tracker-v78" in line
    ]
    # The bump lands with its assertion sites, never alone. The count grows by
    # one per change that touches the shell; what must not grow is the list
    # below of files still pinning an older name.
    assert len(sites) >= 15, sites
    stale = [
        f"{path.name}:{number}"
        for path in (PROJECT_ROOT / "tests").glob("*.py")
        if path.resolve() != Path(__file__).resolve()
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if 'const CACHE_NAME = "gym-tracker-v78"' not in line
        and 'const CACHE_NAME = "gym-tracker-v' in line
    ]
    assert stale == []


# ------------------------------------- the server stays out of the guard
def test_the_session_endpoint_still_accepts_a_restricted_exercise(client):
    """The confirmation is a UI affordance, not a server wall: a manual plan must
    keep saving, and no restriction guard may appear on `POST /api/sessions`."""
    _set_restrictions(client, ["knee"])
    quads = exercises_in(client, "quads")
    risky = _flagged(quads, "knee")
    assert risky, "the seeded pool must carry a knee-flagged quad exercise"

    response = client.post(
        "/api/sessions",
        json={"date": "2026-12-12", "exercises": [{"exercise_id": risky[0]["id"]}]},
    )
    assert response.status_code == 201, response.text
    assert [row["exercise_id"] for row in response.json()["exercises"]] == [risky[0]["id"]]
    # And the session snapshots the set it was trained under.
    assert response.json()["restrictions"] == ["knee"]


def test_the_swap_endpoint_returns_a_row_safe_for_every_active_zone(client):
    """«Перегенерувати» relies on the existing endpoint: the replacement must be
    free of every active zone and must not be one of the kept rows."""
    _set_restrictions(client, ["knee"])
    quads = exercises_in(client, "quads")
    risky = _flagged(quads, "knee")
    safe = _safe(quads, "knee")
    assert risky and len(safe) >= 2, "the pool must hold both kinds"

    keep = [safe[0]["id"], safe[1]["id"]]
    response = client.post(
        "/api/workouts/swap",
        json={
            "muscle_group_id": "quads",
            "replace_exercise_id": risky[0]["id"],
            "keep_exercise_ids": keep,
        },
    )
    assert response.status_code == 200, response.text
    replacement = response.json()["exercise"]
    assert replacement["muscle_group_id"] == "quads"
    assert "knee" not in replacement["risk_zones"]
    assert replacement["id"] not in keep
    assert replacement["id"] != risky[0]["id"]


def test_the_generated_plan_under_a_zone_holds_only_safe_rows(client):
    """The premise of the banner: a plan generated with the zone active is clean,
    so any stale row can only come from a zone switched on afterwards."""
    _set_restrictions(client, ["knee"])
    response = client.post(
        "/api/workouts/generate",
        json={"groups": [{"muscle_group_id": "quads", "exercise_count": 3}], "seed": 4},
    )
    assert response.status_code == 200, response.text
    rows = [row for group in response.json()["groups"] for row in group["exercises"]]
    assert rows
    assert all("knee" not in row["risk_zones"] for row in rows)
