"""«Обмеження сьогодні» bar and the context-aware risk markers (§5 of
`2026-12-11-restriction-zones`).

The contract these tests state:

* the bar renders four chips in the fixed order, each `aria-pressed` for its own
  zone, pressed exactly when the stored set holds it, and carrying no glyph;
* one tap writes the WHOLE set with a single `PUT /api/restrictions` — there is
  no save control and no per-template copy — and the bar paints the server's
  answer, never a local guess, so a pressed chip can never name a zone the
  stored set has lost;
* an empty set is stated in words («Обмежень немає») instead of looking unloaded,
  and an unknown set is neither pressed nor stated;
* the draft marks only the zones that are active today (#66) — with nothing
  active no draft row carries a marker — while the picker keeps naming every
  risky zone, independent of the active set;
* «Заняття» and «Історія» mark every risky zone of the exercise, whatever the
  session's stored snapshot says (`[]` and `null` included).

The DOM-free rendering cases live in `tests/restriction_zones_ui.test.js`; each
pytest test below is named after the rule it proves.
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
TEST_JS = PROJECT_ROOT / "tests" / "restriction_zones_ui.test.js"

ZONE_ORDER = ["shoulder", "knee", "lower_back", "elbow_wrist"]

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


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


def _log_session(client, exercise_ids: list[int]) -> dict:
    response = client.post(
        "/api/sessions",
        json={"date": "2026-12-10", "exercises": [{"exercise_id": i} for i in exercise_ids]},
    )
    assert response.status_code == 201, response.text
    return response.json()


# ------------------------------------------------------------------ the bar
@needs_node
def test_the_bar_presses_exactly_the_stored_zones_and_carries_no_glyph():
    case = _case("barFollowsTheStoredSet")

    assert case["pressed"] == [True, True, False, False]
    # The four labels, in the fixed order; the apostrophe is HTML-escaped.
    assert case["labels"] == [True, True, True, True]
    # Order on the row is the canonical one, never the payload's order.
    assert case["order"] == sorted(case["order"])
    # A state row, not an action row: no emoji and no ⚠ inside a chip.
    assert case["glyph"] is False
    assert case["noneHidden"] is True


def test_the_four_chips_share_one_row_and_never_wrap():
    """390 px is the target: the row is `nowrap` and each chip is `nowrap`."""
    chips = re.search(r"\.restrictions__chips\s*\{(.*?)\}", STYLES_CSS, re.DOTALL)
    assert chips, "missing .restrictions__chips"
    assert "flex-wrap: nowrap" in chips.group(1)
    assert "overflow: visible" in chips.group(1)
    chip = re.search(r"\.restriction-chip\s*\{(.*?)\}", STYLES_CSS, re.DOTALL)
    assert chip, "missing .restriction-chip"
    assert "white-space: nowrap" in chip.group(1)
    # The bar sits above «✨ Згенерувати» and is one labelled group.
    assert INDEX_HTML.index('id="restriction-chips"') < INDEX_HTML.index('id="btn-generate"')
    assert "Обмеження сьогодні" in INDEX_HTML
    assert 'role="group"' in INDEX_HTML
    assert 'aria-labelledby="restrictions-label"' in INDEX_HTML


@needs_node
def test_a_tap_writes_the_whole_set_with_one_put_and_paints_the_answer():
    case = _case("tapWritesTheWholeSet")

    assert len(case["calls"]) == 1
    assert case["calls"][0]["url"] == "/api/restrictions"
    assert case["calls"][0]["method"] == "PUT"
    # The whole set travels, not a delta.
    assert json.loads(case["calls"][0]["body"]) == {"restrictions": ["shoulder", "knee"]}
    assert case["stored"] == ["shoulder", "knee"]
    assert case["pressedKnee"] is True
    assert case["pressedShoulder"] is True


@needs_node
def test_pressing_a_pressed_zone_sends_the_set_without_it():
    case = _case("tapRemovesAPressedZone")

    assert case["sent"] == ["shoulder"]
    assert case["stored"] == ["shoulder"]


def test_the_bar_has_no_save_control_and_no_per_template_copy():
    """One tap persists; there is no «Зберегти» button and one stored set."""
    toggle = _function(APP_JS, "toggleRestriction")
    assert 'api("/api/restrictions"' in toggle
    assert "restrictions: next" in toggle
    # Exactly one renderer and one writer for the bar.
    assert APP_JS.count("function renderRestrictions(") == 1
    assert APP_JS.count("function toggleRestriction(") == 1
    assert APP_JS.count('api("/api/restrictions"') == 1
    # No settings control writes the set: only the bar does.
    assert 'id="restrictions-none"' in INDEX_HTML
    assert "btn-save-restrictions" not in INDEX_HTML
    # The stored set is read once, from the settings payload.
    settings = _function(APP_JS, "loadSettings")
    assert "state.restrictions = Array.isArray(s.active_restrictions)" in settings
    # Two reads of the settings payload on one line plus the post-write mirror;
    # the period digest renders the backend snapshot's list once and never
    # writes settings, so strip that function before counting the writers.
    digest_renderer = re.search(r"function digestDetailsHtml\(.*?\n\}", APP_JS, re.DOTALL)
    assert digest_renderer and digest_renderer.group(0).count("active_restrictions") == 1
    rest = APP_JS[: digest_renderer.start()] + APP_JS[digest_renderer.end() :]
    assert rest.count("active_restrictions") == 3


@needs_node
def test_the_bar_never_presses_a_zone_the_stored_set_lost():
    """The write's answer is the truth: a rejected/deduplicated zone stays off."""
    case = _case("barPaintsTheStoredAnswerNotTheRequest")

    assert case["stored"] == []
    assert case["anyPressed"] is False
    assert case["noneHidden"] is False


@needs_node
def test_an_empty_set_is_stated_in_words():
    case = _case("emptySetIsStated")

    assert case["noneHidden"] is False
    assert case["anyPressed"] is False
    assert case["chips"] == 4
    assert "Обмежень немає" in INDEX_HTML
    # An author display would beat the UA `[hidden]` rule; the guard is explicit.
    assert re.search(r"\.restrictions__none\[hidden\]\s*\{\s*display:\s*none;", STYLES_CSS)


@needs_node
def test_an_unknown_set_is_not_shown_as_an_empty_one():
    """`null` (not loaded) says nothing and presses nothing; only `[]` is "all off"."""
    case = _case("unknownSetIsNotAnEmptySet")

    assert case["anyPressed"] is False
    assert case["noneHidden"] is True
    assert case["allDisabled"] is True


# -------------------------------------------------------------- persistence
def test_the_stored_set_survives_a_reload_and_is_shared_by_every_selection(client):
    """PUT once; a fresh read of the settings (the reload's first request) keeps
    the set, and the same value backs every template and «Свій день»."""
    assert _set_restrictions(client, ["knee", "elbow_wrist"]) == ["knee", "elbow_wrist"]

    reloaded = client.get("/api/settings").json()["active_restrictions"]
    assert reloaded == ["knee", "elbow_wrist"]
    # A second read is identical: nothing per-template, nothing per-request.
    assert client.get("/api/settings").json()["active_restrictions"] == reloaded

    # One set, one storage key: no template or ad-hoc row carries its own copy.
    template_ids = [row["id"] for row in client.get("/api/templates").json()]
    assert template_ids, "the seeded starters must exist"
    for template_id in template_ids:
        assert client.get(f"/api/templates/{template_id}").json().get("restrictions") is None


def test_the_chip_writes_are_the_only_writer_of_the_set(client):
    client.put("/api/settings", json={"per_group_count": 3})
    assert client.get("/api/settings").json()["active_restrictions"] == ["shoulder"]


# ------------------------------------------------------------------ markers
@needs_node
def test_a_draft_row_marks_only_the_active_zones():
    """#66 reverses #63 for the draft: with nothing active the row flagged for
    Коліно + Поперек reads clean, and an inactive zone is never named."""
    case = _case("draftMarkerNamesOnlyActiveZones")

    assert case["offHasMarker"] is False
    assert case["offNamesKnee"] is False
    assert case["offNamesLowerBack"] is False
    # The active zone is named; the inactive one on the same row is not.
    assert case["onHasMarker"] is True
    assert case["onNamesKnee"] is True
    assert case["onNamesLowerBack"] is False
    # A different active zone leaves the row silent.
    assert case["otherZoneHasMarker"] is False


@needs_node
def test_the_picker_marks_every_zone_independent_of_the_active_set():
    case = _case("pickerMarkerNamesEveryZone")

    assert case["offHasMarker"] is True
    assert case["offRiskyClass"] is True
    assert case["onHasMarker"] is True
    assert case["onNamesKnee"] is True
    assert case["onRiskyClass"] is True


@needs_node
def test_a_session_row_marks_every_zone_whatever_its_snapshot(client):
    """The snapshot is data, not a display rule: a session logged under
    «Плече» marks today's risk too, and the API keeps the stored value."""
    _set_restrictions(client, ["shoulder"])
    session = _log_session(client, [ex["id"] for ex in exercises_in(client, "back")[:2]])

    _set_restrictions(client, ["knee"])
    # Today's set moved on; the session's stored snapshot did not, and nothing
    # in this change rewrites it.
    assert client.get(f"/api/sessions/{session['id']}").json()["restrictions"] == ["shoulder"]

    case = _case("sessionMarkerNamesEveryZone")
    assert case["emptyHasMarker"] is True
    assert case["emptyNamesKnee"] is True
    assert case["nullHasMarker"] is True
    assert case["nullNamesShoulder"] is True
    assert case["storedNamesKnee"] is True
    # Rendering never rewrites what the session stored.
    assert case["snapshotKept"] == ["shoulder"]


def test_the_marker_scope_is_one_rule_per_surface():
    """The draft reads the active set; the picker, the history and the session
    rows read every zone. The session snapshot decides nothing any more."""
    draft = _function(APP_JS, "exerciseRow")
    assert "marker: (item) => riskMarker(item, activeZones() || [])" in draft
    picker = _function(APP_JS, "renderPicker")
    assert 'riskMarker(item, null, "picker__risk")' in picker
    assert "activeZones" not in picker
    history = _function(APP_JS, "loadHistory")
    assert "<li>${riskMarker(exercise, null)}" in history
    # The snapshot no longer reaches any marker.
    assert "session.restrictions" not in APP_JS


# -------------------------------------------------------------------- cache
def test_the_cache_name_is_v41_and_no_stale_assertion_remains():
    assert 'const CACHE_NAME = "gym-tracker-v78";' in SW_JS
    # The previous name is assembled so this guard cannot trip its own grep.
    stale = [
        path
        for path in (PROJECT_ROOT / "tests").glob("*.py")
        if path.resolve() != Path(__file__).resolve()
        and ("gym-tracker-v4" + "0") in path.read_text(encoding="utf-8")
    ]
    assert stale == []
