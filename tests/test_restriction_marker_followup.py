"""Restriction marker follow-up (#66, `2026-12-12-restriction-marker-followup`).

The contract these tests state:

* the draft names only the zones that are active today, so no zone active means
  no marker on any draft row; the row still names the active zone in the fixed
  order and an unknown set is not "all zones";
* «Заняття» and «Історія» name every risky zone of the exercise whatever the
  session's stored snapshot says (`[]` and `null` included), and the snapshot
  keeps being stored and returned by the API untouched;
* the stale banner carries its own close control («✕ Закрити», a real button with
  a `stopPropagation` handler), and closing it acknowledges the plan for the
  current draft: the banner goes, starting posts the unchanged draft with no
  confirmation, and the plan's ids, order and pins are identical after the tap;
* the acknowledgement lives in `state.staleAcknowledged`, is in memory only, is
  cleared by generate, repeat, «Скинути зміни», pick, swap, re-generation and a
  zone toggle (and by a reload, because nothing is stored), and is never sent to
  the server;
* the `⚠` chip stays informational on every screen — no dismiss control on the
  draft, the session, the picker or the history.

The DOM-free rendering cases live in `tests/restriction_marker_followup.test.js`;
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
INDEX_HTML = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
STYLES_CSS = (PROJECT_ROOT / "static" / "styles.css").read_text(encoding="utf-8")
SW_JS = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")
TEST_JS = PROJECT_ROOT / "tests" / "restriction_marker_followup.test.js"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

GLYPH_WARN = "⚠"
GLYPH_CLOSE = "✕"


# ------------------------------------------------------------------ helpers
def _case(name: str) -> dict:
    result = subprocess.run(["node", str(TEST_JS), name], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "{}")


def _function(source: str, name: str) -> str:
    match = re.search(rf"(?:async )?function {name}\(([^)]*)\) \{{(.*?)\n\}}", source, re.DOTALL)
    assert match, f"missing function {name}()"
    return match.group(1) + "\n" + match.group(2)


def _set_restrictions(client, zones: list[str]) -> list[str]:
    response = client.put("/api/restrictions", json={"restrictions": zones})
    assert response.status_code == 200, response.text
    return response.json()["restrictions"]


def _log_session(client, exercise_ids: list[int], date: str = "2026-12-10") -> dict:
    response = client.post(
        "/api/sessions",
        json={"date": date, "exercises": [{"exercise_id": i} for i in exercise_ids]},
    )
    assert response.status_code == 201, response.text
    return response.json()


# ------------------------------------------------------------ §1 draft scope
@needs_node
def test_a_draft_row_names_only_the_active_zones_in_the_fixed_order():
    case = _case("draftNamesOnlyActiveZonesInTheFixedOrder")

    # No zone active: the row risky for Коліно + Поперек + Лікоть reads clean.
    assert case["offMarkers"] == []
    # Only «Коліно» active: exactly that zone is named.
    assert case["kneeText"] == "⚠ Коліно"
    assert case["kneeMarkers"] == ["Коліно"]
    # Two active zones keep the fixed order (shoulder, knee, lower_back, elbow).
    assert case["kneeAndBackText"] == "⚠ Коліно, Поперек"
    assert case["order"] is True
    # A different active zone leaves the row silent.
    assert case["otherZoneMarkers"] == []
    # The chip is informational: the draft row exposes no dismiss control.
    assert case["dismissControls"] == 0


@needs_node
def test_an_unknown_set_marks_no_draft_row(client):
    """Before the bar's answer arrives the set is unknown — which is not the same
    as "every zone risky", so nothing is marked and nothing is guessed."""
    case = _case("draftHasNoMarkerWhileTheSetIsUnknown")

    assert case["unknown"] == []
    assert case["empty"] == []


def test_the_draft_marker_reads_the_active_set_and_never_the_snapshot():
    draft = _function(APP_JS, "exerciseRow")
    assert "marker: (item) => riskMarker(item, activeZones() || [])" in draft
    assert "session.restrictions" not in draft
    assert "dismiss" not in draft


# ------------------------------------------------- §2 session/history scope
@needs_node
def test_a_session_with_an_empty_snapshot_marks_every_risky_row():
    case = _case("sessionRowMarksEveryZoneRegardlessOfTheSnapshot")

    # `restrictions: []` — the live session 52 shape — marks both rows.
    assert case["emptyMarkers"] == ["Коліно", "Плече"]
    assert case["emptyNamesKnee"] is True
    assert case["emptyNamesShoulder"] is True
    # A pre-restriction session (null snapshot) marks them too.
    assert case["nullNamesKnee"] is True
    assert case["nullNamesShoulder"] is True
    # A snapshot naming one zone does not narrow the marker either.
    assert case["storedNamesKnee"] is True
    # Rendering never rewrites what the session stored.
    assert case["storedRestrictions"] == ["shoulder"]
    # The session marker is informational too.
    assert case["dismissControls"] == 0


@needs_node
def test_the_history_marks_every_risky_zone_as_plain_text():
    case = _case("historyMarkerNamesEveryZoneAndStaysInert")

    assert case["namesKnee"] is True
    assert case["namesShoulder"] is True
    assert case["dismissControls"] == 0
    assert case["rows"] == 2


def test_the_stored_restrictions_are_untouched_by_the_display_rule(client):
    """The API keeps returning the snapshot it saved: `[]` stays `[]`."""
    _set_restrictions(client, [])
    exercises = exercises_in(client, "back")[:2]
    session = _log_session(client, [exercise["id"] for exercise in exercises])

    stored = client.get(f"/api/sessions/{session['id']}").json()["restrictions"]
    assert stored == []

    _set_restrictions(client, ["knee"])
    assert client.get(f"/api/sessions/{session['id']}").json()["restrictions"] == []


def test_neither_surface_reads_the_snapshot_any_more():
    """`sessionRiskMarker` is gone: both «Заняття» and «Історія» name every zone."""
    assert "sessionRiskMarker" not in APP_JS
    session_row = _function(APP_JS, "sessionExerciseRow")
    assert "marker: (exercise) => riskMarker(exercise, null)" in session_row
    assert "activeZones" not in session_row
    history = _function(APP_JS, "loadHistory")
    assert "<li>${riskMarker(exercise, null)}" in history
    assert "state.session.restrictions" not in APP_JS


@needs_node
def test_the_picker_marker_has_no_dismiss_control():
    case = _case("pickerMarkerStaysInert")

    assert case["namesKnee"] is True
    assert case["namesLowerBack"] is True
    assert case["dismissControls"] == 0
    assert case["isSpan"] is True
    assert case["riskyRow"] is True


def test_no_dismiss_control_survives_anywhere_in_the_ui():
    """The amended spec has no per-row dismissal: no state, no attribute, no CSS.

    The literals are assembled so this guard cannot trip its own grep."""
    needle_attr = "data-" + "dismiss-risk"
    needle_state = "dismissed" + "Risks"
    for source in (APP_JS, INDEX_HTML, STYLES_CSS):
        assert needle_attr not in source
        assert needle_state not in source
        assert ("dismissible" + "RiskMarker") not in source
        assert "exercise__risk--dismiss" not in source


# ------------------------------------------------- §3 banner acknowledgement
@needs_node
def test_closing_the_banner_hides_it_and_leaves_the_plan_identical():
    case = _case("acknowledgingTheBannerHidesItAndKeepsThePlan")

    assert case["hiddenBefore"] is False
    assert case["acknowledgedBefore"] is False
    assert case["staleBefore"] == 2
    assert case["textBefore"].startswith("У плані є вправи під обмеженням «Коліно»")
    # The tap hides the banner and says so.
    assert case["hiddenAfter"] is True
    assert case["acknowledgedAfter"] is True
    assert case["textAfter"] == ""
    # The plan — ids, order, pins, rendered rows — is exactly what it was.
    assert case["planAfter"] == case["planBefore"] == {"ids": "5,6,7", "order": "5.6|7", "pins": "6"}
    assert case["rowsIdentical"] is True


@needs_node
def test_starting_an_acknowledged_plan_posts_the_draft_without_a_confirmation():
    case = _case("startAfterAcknowledgementPostsTheDraftWithoutConfirmation")

    # One POST, carrying exactly the draft's ids; the confirmation never opened.
    assert case["posts"] == 1
    assert case["postedIds"] == [5, 6, 7]
    assert case["confirmHidden"] is True
    assert case["confirmText"] == ""
    assert case["sessionId"] == 88


@needs_node
def test_a_stale_unacknowledged_plan_still_asks_first():
    case = _case("startOnAStaleUnacknowledgedPlanAsksFirst")

    assert case["acknowledged"] is False
    assert case["confirmHidden"] is False
    assert case["confirmText"].endswith("Почати все одно?")
    assert case["posts"] == 0
    # Asking changes nothing about the plan.
    assert case["planIds"] == "5,6,7"


@needs_node
def test_a_fresh_page_acknowledges_nothing():
    case = _case("aFreshPageHasNothingAcknowledged")

    assert case["acknowledged"] is False
    assert case["bannerHidden"] is False
    assert case["bannerText"].startswith("У плані є вправи під обмеженням «Коліно»")


@needs_node
def test_a_clean_plan_shows_no_banner_to_close():
    case = _case("aCleanPlanShowsNoBanner")

    assert case["stale"] == 0
    assert case["bannerHidden"] is True
    assert case["bannerText"] == ""
    # No zone active means no draft marker either.
    assert case["markers"] == []


@needs_node
def test_regenerate_brings_the_banner_back():
    case = _case("regenerateBringsTheBannerBack")

    assert case["whileAcknowledgedHidden"] is True
    assert case["acknowledged"] is False
    assert case["banner"]["hidden"] is False
    assert case["banner"]["stale"] == 1
    # The row was swapped; the plan was measured again.
    assert case["ids"] == "12,6"


@needs_node
def test_reset_brings_the_banner_back():
    case = _case("resetBringsTheBannerBack")

    assert case["whileAcknowledgedHidden"] is True
    # «Скинути зміни» drops the plan and the acknowledgement with it.
    assert case["afterResetAcknowledged"] is False
    assert case["afterResetWorkout"] is None
    # The next generated plan is measured from scratch: the banner is up again.
    assert case["regeneratedBanner"]["hidden"] is False
    assert case["regeneratedBanner"]["acknowledged"] is False


@needs_node
def test_a_pick_brings_the_banner_back():
    case = _case("aPickBringsTheBannerBack")

    assert case["whileAcknowledgedHidden"] is True
    assert case["ids"] == "11,6"
    assert case["acknowledged"] is False
    assert case["banner"]["hidden"] is False
    assert case["markers"] == ["Коліно"]


@needs_node
def test_a_swap_brings_the_banner_back():
    case = _case("aSwapBringsTheBannerBack")

    assert case["whileAcknowledgedHidden"] is True
    assert case["ids"] == "12,6"
    assert case["acknowledged"] is False
    assert case["banner"]["hidden"] is False


@needs_node
def test_a_repeated_session_brings_the_banner_back():
    case = _case("repeatBringsTheBannerBack")

    assert case["whileAcknowledgedHidden"] is True
    assert case["ids"] == "5,6"
    assert case["acknowledged"] is False
    assert case["banner"]["hidden"] is False


@needs_node
def test_a_zone_toggle_brings_the_banner_back():
    case = _case("zoneToggleBringsTheBannerBack")

    assert case["whileAcknowledgedHidden"] is True
    # The bar wrote the whole set and paints the server's answer.
    assert case["sent"] == ["shoulder", "knee"]
    assert case["stored"] == ["knee", "shoulder"]
    assert case["acknowledged"] is False
    assert case["banner"]["hidden"] is False


@needs_node
def test_a_new_generate_is_not_acknowledged():
    case = _case("aNewGenerateIsNotAcknowledged")

    assert case["whileAcknowledgedHidden"] is True
    assert case["posts"] == 1
    assert case["acknowledged"] is False
    assert case["banner"]["hidden"] is False


@needs_node
def test_the_acknowledgement_is_never_sent_to_the_server():
    case = _case("theAcknowledgementIsNeverSentToTheServer")

    assert case["posts"] == 1
    # The session body carries the plan and its selection — nothing else.
    assert case["bodyKeys"] == ["date", "exercises", "template_id"]
    assert case["mentionsAcknowledgement"] is False


def test_the_acknowledgement_is_in_memory_state_only():
    start = APP_JS.index("const state = {")
    state_block = APP_JS[start:APP_JS.index("\n};", start)]
    assert "staleAcknowledged: false," in state_block
    acknowledge = _function(APP_JS, "acknowledgeStale")
    assert "state.staleAcknowledged = true;" in acknowledge
    # Never persisted, never sent.
    assert "localStorage" not in acknowledge
    assert "sessionStorage" not in acknowledge
    assert "api(" not in acknowledge
    # The start path reads it and nothing else.
    assert "state.staleAcknowledged" in _function(APP_JS, "startSession")
    assert "staleAcknowledged" not in _function(APP_JS, "createSession")


def test_every_plan_change_clears_the_acknowledgement():
    """One helper, called from each path that produces a new plan or set."""
    assert "resetStaleAcknowledged" in _function(APP_JS, "generateWorkout")
    assert "resetStaleAcknowledged" in _function(APP_JS, "clearDraft")
    assert "resetStaleAcknowledged" in _function(APP_JS, "repeatSession")
    assert "resetStaleAcknowledged" in _function(APP_JS, "applyPick")
    assert "resetStaleAcknowledged" in _function(APP_JS, "swapExercise")
    assert "resetStaleAcknowledged" in _function(APP_JS, "toggleRestriction")
    assert "resetStaleAcknowledged" in _function(APP_JS, "regenerateStale")
    # «Скинути зміни» goes through clearDraft(), which resets it.
    reset = _function(APP_JS, "resetDraft")
    assert "clearDraft()" in reset


def test_the_banner_renders_nothing_while_acknowledged():
    banner = _function(APP_JS, "renderStaleBanner")
    assert "if (!rows.length || state.staleAcknowledged)" in banner


# ------------------------------------------------------ §3 the close control
def test_the_close_control_is_a_glyph_labelled_button_inside_the_banner():
    banner_start = INDEX_HTML.index('id="stale-banner"')
    banner_end = INDEX_HTML.index('<div class="row">', banner_start)
    banner = INDEX_HTML[banner_start:banner_end]
    close = re.search(r'<button id="btn-stale-close"[^>]*>([^<]*)</button>', banner)
    assert close, "the banner must carry its own close control"
    # One leading glyph, then the label — the glyph decorates, never replaces.
    assert close.group(1) == f"{GLYPH_CLOSE} Закрити"
    assert 'type="button"' in close.group(0)
    # «🔄 Перегенерувати» is still there, and the two are siblings in one row.
    assert "btn-regenerate-stale" in banner
    assert 'class="stale-banner__actions"' in banner


def test_the_close_handler_stops_the_event_before_it_acknowledges():
    handler = APP_JS[APP_JS.index('on("#btn-stale-close", "click"'):]
    handler = handler[: handler.index("});")]
    assert "event.stopPropagation();" in handler
    assert "acknowledgeStale();" in handler
    # The sibling «Перегенерувати» handler is a different, narrower one.
    regenerate = APP_JS[APP_JS.index('on("#btn-regenerate-stale", "click"'):]
    regenerate = regenerate[: regenerate.index("});")]
    assert "acknowledgeStale" not in regenerate
    # The acknowledgement is not a row gesture: neither screen's delegated
    # handler knows about it.
    for selector in ('on("#workout-output", "click"', 'on("#session-output", "click"'):
        block = APP_JS[APP_JS.index(selector):]
        block = block[: block.index("});")]
        assert "acknowledge" not in block
        assert "dismiss" not in block


def test_the_banner_text_carries_no_glyph():
    """The glyph belongs on the button; the sentence is prose."""
    sentence = _function(APP_JS, "staleSentence") + _function(APP_JS, "staleRowNames")
    for glyph in (GLYPH_WARN, GLYPH_CLOSE, "🔄", "🏋️", "✅", "↩️"):
        assert glyph not in sentence


def test_the_banner_actions_stay_on_one_line_at_390():
    """Two buttons, one row: the layout never wraps into a second action line."""
    block = re.search(r"\.stale-banner__actions \{(.*?)\}", STYLES_CSS, re.DOTALL)
    assert block, "missing .stale-banner__actions rule"
    assert "display: flex" in block.group(1)
    assert "flex-wrap: nowrap" in block.group(1)


# -------------------------------------------------------------------- §4 cache
def test_the_cache_name_is_v41_at_every_site_and_v37_survives_nowhere():
    assert 'const CACHE_NAME = "gym-tracker-v78";' in SW_JS
    names = [
        path
        for path in list((PROJECT_ROOT / "tests").glob("*.py"))
        + list((PROJECT_ROOT / "tests").glob("*.js"))
        + [PROJECT_ROOT / "static" / "sw.js"]
        if ("gym-tracker-v3" + "7") in path.read_text(encoding="utf-8")
    ]
    assert names == []
