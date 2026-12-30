"""exercise-library-expansion §4: a timed row reads as a duration.

Every assertion here renders real markup. ``tests/range_label.test.js`` loads
``static/app.js`` in a bare node context and calls ``draftRowMeta`` /
``sessionRowMeta`` / ``renderPicker`` / ``catalogConfigPanel`` through the row
templates the three screens use, so a failure names the string a user reads —
not a source grep.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CASE_SCRIPT = PROJECT_ROOT / "tests" / "range_label.test.js"
SW_JS = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def _case(name: str) -> dict:
    result = subprocess.run(["node", str(CASE_SCRIPT), name], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "{}")


# ------------------------------------------------------------ timed rows
@needs_node
def test_the_draft_row_reads_a_timed_range_as_a_neutral_duration_badge():
    case = _case("draftRowNamesTheDuration")
    assert case["badges"] == [
        "Ізолююча", "Власна вага", "30-45 с", "Початківець", "Відпочинок 45 с",
    ]
    assert case["badgeClasses"][2] == "meta-badge meta-badge--range"
    assert case["repetitionPrefix"] is False
    assert "повторень: 30-45" not in case["text"]


@needs_node
def test_the_session_row_reads_a_timed_range_as_the_third_meta_badge():
    case = _case("sessionRowNamesTheDuration")
    assert case["rangeBadge"] == "30-45 с"
    assert case["badges"] == ["Ізолююча", "Власна вага", "30-45 с", "Початківець"]
    assert case["badgeClasses"][2] == "meta-badge meta-badge--range"
    assert case["rangeThird"] is True
    assert case["hasGroupBadge"] is False
    assert case["repetitionPrefix"] is False
    assert case["ranges"] == []
    assert "повторень: 30-45" not in case["text"]


@needs_node
def test_the_picker_shows_a_timed_range_bare_inside_its_meta_line():
    case = _case("pickerNamesTheDuration")
    timed, reps = case["metas"]
    assert timed == "Ізолююча · Власна вага · 30-45 с"
    # The repetitions row beside it keeps the bare range it always printed.
    assert reps == "Ізолююча · Власна вага · 8-12"


# -------------------------------------------------------- shared badge order
@needs_node
def test_a_repetition_row_uses_the_shared_range_badge_and_keeps_range_label_for_the_picker():
    case = _case("repetitionRowsKeepTheirStrings")
    assert case["draftHasRangeBadge"] is True
    assert case["draftBadges"] == [
        "Ізолююча", "Власна вага", "8-12 повт.", "Початківець", "Відпочинок 45 с",
    ]
    assert case["sessionHasPrefix"] is False
    assert case["sessionBadges"] == ["Базова", "Власна вага", "8-12 повт.", "Середній"]
    assert "повторень: 8-12" not in case["session"]
    assert case["sessionRangeBadge"] == "8-12 повт."
    assert case["sessionRangeThird"] is True
    assert case["pickerMetas"] == ["Ізолююча · Власна вага · 8-12"]
    # The helper's two shapes, pinned independently of any renderer.
    assert case["helperFull"] == "повторень: 8-12"
    assert case["helperBare"] == "8-12"
    # The badge helper: short count form for reps, duration for timed.
    assert case["badgeFull"] == "8-12 повт."
    assert case["badgeTimed"] == "30-45 с"


@needs_node
def test_a_row_cached_before_measure_existed_still_reads_as_repetitions():
    case = _case("aCachedRowWithoutMeasureReadsAsRepetitions")
    assert case["helper"] == "повторень: 8-12"
    assert case["hasRangeBadge"] is True
    assert case["badges"][2] == "8-12 повт."


# ----------------------------------------------------------- config panel
@needs_node
def test_the_config_panel_renames_the_range_field_for_a_timed_row():
    case = _case("configPanelRenamesTheRangeField")
    assert case["timed"] == "Діапазон, с"
    assert case["reps"] == "Повторення"
    # The same single input, holding the same stored range: the renaming adds
    # no control and no action button (the two remaining core buttons are
    # Cancel/Save). Custom rows also carry the photo fieldset's six actions
    # (Choose/Replace/Remove per slot), identical in both panels (#119).
    assert case["timedInput"] is True
    assert case["repsInput"] is True
    assert case["timedRangeInputs"] == 1
    assert case["timedCoreButtons"] == case["repsCoreButtons"] == 2
    assert case["timedButtons"] == case["repsButtons"] == 8
    assert case["timedOtherLabels"] == case["repsOtherLabels"]


# ------------------------------------------------------------------ cache
def test_the_shell_cache_names_this_change():
    assert 'const CACHE_NAME = "gym-tracker-v78";' in SW_JS


def test_no_assertion_site_still_pins_the_previous_shell():
    """The old literal is assembled from fragments on purpose.

    A verbatim copy of the previous cache name in this file would be
    indistinguishable from a leftover assertion site to the release gate's own
    grep.
    """
    previous = "gym-tracker-v4" + "1"
    stale = [
        f"{path.relative_to(PROJECT_ROOT)}"
        for path in [PROJECT_ROOT / "static" / "sw.js", *sorted((PROJECT_ROOT / "tests").glob("*.py")),
                     *sorted((PROJECT_ROOT / "tests").glob("*.test.js"))]
        if previous in path.read_text(encoding="utf-8")
    ]
    assert stale == []
