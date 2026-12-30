"""session-start-polish: menu icons, manual timer start, consumed draft.

Three contracts, each named after the behaviour it pins:

* every overflow-menu item renders a decorative inline icon before its label,
  the same action carries the same glyph on «Тренування» and «Заняття», and the
  destructive item's icon inherits the danger colour through ``currentColor``;
* the workout timer never starts itself — ``restoreWorkoutTimer()`` takes only
  the session, and no auto-start helper survives anywhere in the client;
* «Почати тренування» consumes the draft only after ``POST /api/sessions``
  resolves, so a failed start leaves the plan, its order and its pins intact.
"""

from __future__ import annotations

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = PROJECT_ROOT / "static"
APP_JS = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
TIMER_JS = (STATIC_DIR / "timer.js").read_text(encoding="utf-8")
STYLES_CSS = (STATIC_DIR / "styles.css").read_text(encoding="utf-8")
TIMER_NODE_SUITE = (PROJECT_ROOT / "tests" / "session_timers.test.js").read_text(encoding="utf-8")

# Built at runtime so the removed helper's name never exists as a literal in the
# tree (the compiler would fold a `+` at compile time): a plain grep for it must
# come back empty, which is the contract.
AUTO_START_HELPER = "".join(("shouldAuto", "StartWorkoutTimer"))


def _function(source: str, name: str) -> str:
    match = re.search(rf"(?:async )?function {name}\(([^)]*)\) \{{(.*?)\n\}}", source, re.DOTALL)
    assert match, f"missing function {name}()"
    return match.group(1) + "\n" + match.group(2)


def _css_block(selector: str) -> str:
    match = re.search(rf"(?<![\w-]){re.escape(selector)} \{{(.*?)\}}", STYLES_CSS, re.DOTALL)
    assert match, f"missing CSS rule {selector}"
    return match.group(1)


def _icon_registry() -> str:
    match = re.search(r"const MENU_ICONS = \{(.*?)\n\};", APP_JS, re.DOTALL)
    assert match, "missing MENU_ICONS registry"
    return match.group(1)


def _tool_icons(name: str) -> dict[str, str]:
    """`{label: glyph name}` in descriptor order for one menu builder."""
    body = _function(APP_JS, name)
    pairs = re.findall(r'label: (?:T\("([^"]+)"\)|"([^"]+)")[\s\S]*?icon: MENU_ICONS\.(\w+)', body)
    assert pairs, f"{name}() hands no icon to its descriptors"
    return {(t_key or literal): glyph for t_key, literal, glyph in pairs}


# ------------------------------------------------------------------ icons
def test_every_menu_item_renders_an_inline_icon_inside_the_ic_span():
    items = _function(APP_JS, "exerciseMenuItems")
    assert 'const icon = tool.icon ? `<span class="ic">${tool.icon}</span>` : "";' in items
    assert "${icon}" in items
    registry = _icon_registry()
    assert registry.count('class="ic__svg"') == 5
    assert registry.count('stroke="currentColor"') == 5
    assert registry.count('aria-hidden="true"') == 5


def test_every_action_in_both_menus_carries_one_of_the_registered_glyphs():
    registered = set(re.findall(r"^\s*(\w+): '", _icon_registry(), re.MULTILINE))
    assert registered == {"up", "down", "swap", "pick", "remove"}
    for name in ("draftRowTools", "sessionRowTools"):
        body = _function(APP_JS, name)
        assert body.count("icon: MENU_ICONS.") == 5, name
        for glyph in _tool_icons(name).values():
            assert glyph in registered, (name, glyph)


def test_the_same_action_carries_the_same_icon_on_both_screens():
    session = _tool_icons("sessionRowTools")
    draft = _tool_icons("draftRowTools")
    # The remove action is worded per screen; everything else is identical.
    shared = set(session) & set(draft)
    assert shared == {
        "menu.moveUp",
        "menu.moveDown",
        "menu.swapAuto",
        "menu.pick",
    }
    for label in shared:
        assert session[label] == draft[label], label
    assert session["menu.removeSession"] == draft["menu.removeDraft"] == "remove"


def test_the_destructive_icon_inherits_the_danger_colour_instead_of_a_hard_coded_fill():
    assert ".sheet__item--danger" in STYLES_CSS
    danger = _css_block(".sheet__item--danger")
    assert "color: var(--danger)" in danger
    icon_box = _css_block(".sheet__item .ic")
    assert "color: inherit" in icon_box
    glyphs = _icon_registry()
    assert "fill=\"none\"" in glyphs
    assert 'fill="#' not in glyphs and "stroke=\"#" not in glyphs


def test_the_menu_keeps_its_width_and_the_hint_never_wraps_into_the_icon():
    item = _css_block(".sheet__item")
    assert "display: flex" in item
    assert "align-items: flex-start" in item
    assert "width: 100%" in item
    icon_box = _css_block(".sheet__item .ic")
    assert "flex: 0 0 16px" in icon_box
    text_box = _css_block(".sheet__text")
    assert "flex: 1 1 auto" in text_box
    assert "min-width: 0" in text_box
    # The label and its hint share the text column, never the icon column.
    items = _function(APP_JS, "exerciseMenuItems")
    assert '<span class="sheet__text">${esc(tool.label)}${hint}</span>' in items


def test_the_icon_is_decorative_and_the_label_stays_the_accessible_name():
    items = _function(APP_JS, "exerciseMenuItems")
    assert 'const label = tool.ariaLabel ? ` aria-label="${esc(tool.ariaLabel)}"` : "";' in items
    assert 'aria-hidden="true"' in _icon_registry()
    # The icon introduces no accessible name of its own.
    assert "aria-label=\"${esc(tool.icon)}\"" not in items
    assert "aria-label=\"${esc(tool.label)}\"" not in items


# ------------------------------------------------------------ manual start
def test_no_auto_start_helper_survives_anywhere_in_the_client():
    for source in (APP_JS, TIMER_JS):
        assert AUTO_START_HELPER not in source
    assert AUTO_START_HELPER not in TIMER_NODE_SUITE
    for path in STATIC_DIR.glob("*.js"):
        assert AUTO_START_HELPER not in path.read_text(encoding="utf-8"), path.name


def test_restore_workout_timer_takes_only_the_session_and_cannot_start_anything():
    assert "function restoreWorkoutTimer(session)" in APP_JS
    restore = _function(APP_JS, "restoreWorkoutTimer")
    assert "allowAutoStart" not in restore
    # Nothing in the restore path starts the clock or writes a running entry.
    assert "Date.now()" not in restore
    assert "resumeTimer" not in restore
    assert "writeWorkoutTimer" not in restore
    assert "startedAtMs: null, accumulatedMs: 0, paused: true" in restore


def test_starting_a_session_leaves_the_timer_paused_at_zero():
    start = _function(APP_JS, "createSession")
    assert "restoreWorkoutTimer(session);" in start
    assert "restoreWorkoutTimer(session, true)" not in APP_JS
    # The entry point only decides whether one confirmation is needed.
    assert "await createSession();" in _function(APP_JS, "startSession")
    # The bar already renders the paused control as «Старт»; no new UI needed.
    bar = _function(APP_JS, "renderWorkoutTimer")
    assert 'pause.textContent = paused ? T("btn.timerStart") : T("btn.timerPause");' in bar


# ---------------------------------------------------------- consumed draft
def test_start_session_consumes_the_draft_only_after_the_create_resolves():
    start = _function(APP_JS, "createSession")
    create_at = start.index('await api("/api/sessions"')
    assert create_at < start.index("clearDraft();")
    assert start.count("clearDraft();") == 1


def test_a_failed_start_never_clears_the_plan_its_pins_or_its_manual_picks():
    start = _function(APP_JS, "createSession")
    assert '} catch (err) {' in start
    catch_path = start.split("} catch (err) {", 1)[1]
    for forbidden in ("clearDraft", "state.pinned.clear()", "state.manualIds.clear()", "state.workout ="):
        assert forbidden not in catch_path, forbidden
    assert 'T("toast.sessionStartFailed", { error: err.message })' in catch_path


def test_a_successful_start_clears_pins_manual_picks_and_refreshes_the_hint():
    start = _function(APP_JS, "createSession")
    for marker in (
        "clearDraft();",
        "state.pinned.clear();",
        "state.manualIds.clear();",
        "loadLastSessionHint();",
    ):
        assert marker in start, marker
    # clearDraft() renders the empty «Тренування» state through the one reset
    # path «Скинути зміни» already uses.
    reset = _function(APP_JS, "clearDraft")
    assert "state.workout = null;" in reset
    assert "renderWorkout();" in reset


def test_repeating_a_session_still_loads_it_back_into_the_draft():
    repeat = _function(APP_JS, "repeatSession")
    assert "state.workout = Draft.fromSession(session);" in repeat
    assert "showView(\"workout\");" in repeat
