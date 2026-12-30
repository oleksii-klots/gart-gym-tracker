"""Workout/Session card parity (`2026-12-23-workout-session-card-parity`, #125).

Contract-named checks for Variant A: both card screens render one capitalized
meta-badge order (rest appended on the draft only), the draft steps chip lives
inside «Поради» and stays open across the lazy detail fetch, a stored draft note
renders as the read-only `.note-block`, and the session group header carries
`.group__tools` with the count pill and `.chip--add`. Rendered markup and
behaviour come from the real `static/app.js` under node
(`tests/workout_session_card_parity.test.js`).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
I18N_JS = (PROJECT_ROOT / "static" / "i18n.js").read_text(encoding="utf-8")
INDEX_HTML = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
STYLES_CSS = (PROJECT_ROOT / "static" / "styles.css").read_text(encoding="utf-8")
SW_JS = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")
CASE_SCRIPT = PROJECT_ROOT / "tests" / "workout_session_card_parity.test.js"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def _run_case(case: str, lang: str = "uk") -> dict:
    result = subprocess.run(
        ["node", str(CASE_SCRIPT), case, lang],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "{}")


# ------------------------------------------------------------------ meta line
@needs_node
def test_draft_meta_line_renders_every_capitalized_badge_in_order():
    expected = {
        "uk": (["Базова", "Штанга", "8-12 повт.", "Початківець", "Відпочинок 90 с"], "Відпочинок 90 с"),
        "en": (["Compound", "Barbell", "8-12 reps", "Beginner", "Rest 90 s"], "Rest 90 s"),
    }
    for lang, (badges, rest) in expected.items():
        case = _run_case("draftMetaOrder", lang)
        assert case["badges"] == badges, lang
        assert case["classes"] == [
            "meta-badge meta-badge--type meta-badge--type-compound",
            "meta-badge meta-badge--equipment meta-badge--equipment-barbell",
            "meta-badge meta-badge--range",
            "meta-badge meta-badge--level meta-badge--level-beginner",
            "meta-badge meta-badge--rest",
        ], lang
        assert rest in case["text"], lang
        assert case["hasStepsDisclosure"] is False, lang
        assert case["hasDraftStepsChip"] is True, lang


@needs_node
def test_session_meta_line_renders_the_same_order_with_equipment_and_no_group_badge():
    expected = {
        "uk": ["Базова", "Штанга", "8-12 повт.", "Початківець"],
        "en": ["Compound", "Barbell", "8-12 reps", "Beginner"],
    }
    for lang, badges in expected.items():
        case = _run_case("sessionMetaOrder", lang)
        assert case["badges"] == badges, lang
        assert case["classes"] == [
            "meta-badge meta-badge--type meta-badge--type-compound",
            "meta-badge meta-badge--equipment meta-badge--equipment-barbell",
            "meta-badge meta-badge--range",
            "meta-badge meta-badge--level meta-badge--level-beginner",
        ], lang
        assert case["hasGroup"] is False, lang
        assert case["hasEquipment"] is True, lang
        assert case["restTrigger"] is True, lang


@needs_node
def test_rest_badge_is_draft_only():
    draft = _run_case("draftMetaOrder", "uk")
    session = _run_case("sessionMetaOrder", "uk")
    assert any(cls.endswith("--rest") for cls in draft["classes"])
    assert "meta-badge--rest" not in session["classes"]
    assert session["hasRest"] is False
    assert "Відпочинок 90 с" in draft["text"]
    assert "Відпочинок 90 с" not in " ".join(session["badges"])


def test_exercise_meta_aligns_items_centred_with_tight_gap():
    rule = STYLES_CSS.split(".exercise__meta {", 1)[1].split("}", 1)[0]
    assert "align-items: center;" in rule
    assert "gap: 4px 6px;" in rule
    assert "gap: 4px 8px;" not in rule


# --------------------------------------------------------------- draft steps
@needs_node
def test_draft_steps_chip_leads_the_tips_panel_with_ai_enabled():
    expected = {
        "uk": ["📋 Як виконувати", "🎯 Підказки з техніки", "🛡️ Безпека", "🔀 Альтернативи"],
        "en": ["📋 How to perform", "🎯 Technique tips", "🛡️ Safety", "🔀 Alternatives"],
    }
    for lang, labels in expected.items():
        case = _run_case("stepsPanelMatrix", lang)["on_steps"]
        assert case["chip"] is True and case["panel"] is True, lang
        assert case["chipBlockLabels"] == labels, lang
        assert case["hasDraftStepsChip"] is True, lang
        assert case["stepsChipFirst"] is True, lang
        assert case["ariaControls"] is True, lang
        assert case["ariaExpandedFalse"] is True, lang
        assert case["listHidden"] is True, lang
        assert case["hasCoachMode"] is True, lang
        assert case["hasAsk"] is True and case["hasAnswer"] is True, lang
    no_steps = _run_case("stepsPanelMatrix", "uk")["on_noSteps"]
    assert no_steps["hasDraftStepsChip"] is False
    assert no_steps["chipBlockLabels"] == ["🎯 Підказки з техніки", "🛡️ Безпека", "🔀 Альтернативи"]
    assert no_steps["hasCoachMode"] is True


@needs_node
def test_ai_disabled_draft_tips_panel_is_steps_only():
    expected = {"uk": "📋 Як виконувати", "en": "📋 How to perform"}
    for lang, steps_label in expected.items():
        matrix = _run_case("stepsPanelMatrix", lang)
        case = matrix["off_steps"]
        assert case["chip"] is True and case["panel"] is True, lang
        assert case["chipBlockLabels"] == [steps_label], lang
        assert case["hasCoachMode"] is False, lang
        assert case["hasAsk"] is False and case["hasAnswer"] is False, lang
        assert case["listHidden"] is True, lang
        assert matrix["off_noSteps"]["chip"] is False, lang
        assert matrix["off_noSteps"]["panel"] is False, lang


@needs_node
def test_draft_steps_lazy_fetch_keeps_the_tips_panel_open_and_collapses_on_second_tap():
    case = _run_case("lazyFetchKeepsPanelOpen", "uk")
    opened = case["afterOpen"]
    assert opened["requests"] == ["/api/exercises/5"]
    assert all("/api/ai/" not in url for url in opened["requests"])
    # No renderWorkout(): the sentinel output survives, so the panel stayed open.
    assert opened["sentinel"] is True
    assert opened["chipExpanded"] == "true"
    assert opened["chipOn"] is True
    assert opened["listHidden"] is False
    assert '<li class="instructions__step">Крок один</li>' in opened["listHtml"]
    assert '<li class="instructions__step">Крок два</li>' in opened["listHtml"]
    assert opened["stepsOpen"] is True
    assert opened["instructionsLoaded"] is True
    assert opened["instructions"] == ["Крок один", "Крок два"]
    assert opened["instructionsEn"] == ["Step one", "Step two"]

    closed = case["afterClose"]
    assert closed["requests"] == ["/api/exercises/5"]  # no refetch on the second tap
    assert closed["chipExpanded"] == "false"
    assert closed["chipOn"] is False
    assert closed["listHidden"] is True
    assert closed["stepsOpen"] is False


def test_draft_steps_chip_is_the_named_button_not_a_disclosure_line():
    assert 'T("btn.steps")' in APP_JS
    assert 'data-draft-steps="${exercise.id}"' in APP_JS
    assert 'aria-controls="steps-draft-${exercise.id}"' in APP_JS
    assert 'closest("[data-draft-steps]")' in APP_JS
    assert "function draftSteps(" not in APP_JS
    row_match = re.search(r"function exerciseRow\(.*?\n\}", APP_JS, re.DOTALL)
    assert row_match
    row = row_match.group(0)
    assert "steps:" not in row


# --------------------------------------------------------------- draft note
@needs_node
def test_draft_stored_note_renders_the_readonly_note_block_in_the_active_language():
    expected = {
        "uk": ("Моя нотатка", "Тримай лікті ближче до корпусу"),
        "en": ("My note", "Keep elbows tucked to the torso"),
    }
    for lang, (title, text) in expected.items():
        case = _run_case("draftNoteBlock", lang)
        assert case["title"] == title, lang
        assert case["text"] == text, lang
        assert 'class="note-block"' in case["block"], lang
        assert 'class="note-block__title"' in case["block"], lang
        assert 'class="note-block__text"' in case["block"], lang
        assert case["hasEditControl"] is False, lang
        assert case["hasInlineStyledMeta"] is False, lang


@needs_node
def test_draft_without_a_note_renders_no_note_block_and_no_add_control():
    case = _run_case("draftNoteBlock", "uk")
    assert case["withoutBlock"] is False
    assert case["withoutAddControl"] is False


# ------------------------------------------------------- session group header
@needs_node
def test_session_group_header_carries_the_tools_wrapper_count_pill_and_add_chip():
    expected = {
        "uk": ("вправ: 3", "➕ Додати вправу", "Додати вправу в групу"),
        "en": ("exercises: 3", "➕ Add exercise", "Add exercise to group"),
    }
    for lang, (pill, label, aria_prefix) in expected.items():
        case = _run_case("sessionGroupHeader", lang)
        assert case["hasTools"] is True, lang
        assert case["groupSections"] == 1, lang
        assert case["pill"] == pill, lang
        assert case["addButton"] is not None, lang
        assert 'class="chip chip--add"' in case["addButton"]["attrs"], lang
        assert 'data-session-add="chest"' in case["addButton"]["attrs"], lang
        assert f'aria-label="{aria_prefix} ' in case["addButton"]["attrs"], lang
        assert case["addButton"]["label"] == label, lang
        h3 = re.search(r"<h3>([^<]*)</h3>", case["head"])
        assert h3, lang
        assert f'aria-label="{aria_prefix} {h3.group(1)}"' in case["addButton"]["attrs"], lang


# ------------------------------------------------------- dictionary and shell
def test_oval_badge_labels_are_capitalized_in_both_dictionaries():
    for key, value in (
        ("type.compound", "Compound"),
        ("type.isolation", "Isolation"),
        ("equipment.barbell", "Barbell"),
        ("equipment.dumbbell", "Dumbbell"),
        ("equipment.machine", "Machine"),
        ("equipment.cable", "Cable"),
        ("equipment.bodyweight", "Bodyweight"),
        ("label.meta.rest", "Rest {seconds} s"),
    ):
        assert f'"{key}": "{value}"' in I18N_JS, key
    for key, value in (
        ("type.compound", "Базова"),
        ("type.isolation", "Ізолююча"),
        ("equipment.barbell", "Штанга"),
        ("equipment.dumbbell", "Гантелі"),
        ("equipment.machine", "Тренажер"),
        ("equipment.cable", "Блок"),
        ("equipment.bodyweight", "Власна вага"),
        ("label.meta.rest", "Відпочинок {seconds} с"),
    ):
        assert f'"{key}": "{value}"' in I18N_JS, key
    # Digit-led range labels keep their lowercase units.
    assert '"range.repsBadge": "{range} reps"' in I18N_JS
    assert '"range.repsBadge": "{range} повт."' in I18N_JS
    assert '"range.seconds": "{range} s"' in I18N_JS
    assert '"range.seconds": "{range} с"' in I18N_JS


def test_static_equipment_select_fallback_options_are_capitalized():
    assert ">Штанга</option>" in INDEX_HTML
    assert ">Гантелі</option>" in INDEX_HTML
    assert ">Тренажер</option>" in INDEX_HTML
    assert ">Блок</option>" in INDEX_HTML
    assert ">Власна вага</option>" in INDEX_HTML
    for lowercase in (">штанга<", ">гантелі<", ">тренажер<", ">блок<", ">власна вага<"):
        assert lowercase not in INDEX_HTML, lowercase


def test_shell_cache_name_for_card_parity_is_v63():
    assert 'const CACHE_NAME = "gym-tracker-v78";' in SW_JS
