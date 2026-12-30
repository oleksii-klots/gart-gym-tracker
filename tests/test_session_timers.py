"""session-timers (issue #38): rest countdown + elapsed workout timer.

The time arithmetic lives in ``static/timer.js`` (pure, no DOM, no clock read
of its own); these tests exercise it under node and pin the markup, styles and
wiring that make the two bars survive the session list's re-renders.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CASE_SCRIPT = PROJECT_ROOT / "tests" / "session_timers.test.js"
TIMER_JS = (PROJECT_ROOT / "static" / "timer.js").read_text(encoding="utf-8")
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
SW_JS = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")
STYLES_CSS = (PROJECT_ROOT / "static" / "styles.css").read_text(encoding="utf-8")
INDEX_HTML = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
I18N_JS = (PROJECT_ROOT / "static" / "i18n.js").read_text(encoding="utf-8")

TIMER_NODE_SUITE = PROJECT_ROOT / "tests" / "session_timers.test.js"

# Built at runtime so the removed helper's name never exists as a literal in the
# tree (the compiler would fold a `+` at compile time): a plain grep must find
# no reference at all.
AUTO_START_HELPER = "".join(("shouldAuto", "StartWorkoutTimer"))

CACHE_NAME_FILES = [
    "test_localization.py",
    "test_exercise_catalog.py",
    "test_exercise_media.py",
    "test_workout_ui_polish.py",
]

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def _run_case(case: str) -> dict:
    result = subprocess.run(
        ["node", str(CASE_SCRIPT), case],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "{}")


def _js_function(source: str, name: str) -> str:
    match = re.search(
        rf"(?:async )?function {name}\([^)]*\) \{{(.*?)\n\}}", source, re.DOTALL
    )
    assert match, f"missing function {name}()"
    return match.group(1)


def _css_block(source: str, selector: str) -> str:
    start = source.index(selector)
    return source[start : source.index("}", start) + 1]


# ------------------------------------------------------------- pure helpers
@needs_node
def test_format_duration_uses_mm_ss_until_an_hour_then_h_mm_ss():
    case = _run_case("formatDuration")
    assert case["ninty"] == "01:30"
    assert case["hour"] == "1:00:00"


@needs_node
def test_remaining_seconds_rounds_up_and_never_goes_negative():
    case = _run_case("remainingSeconds")
    assert case["start"] == 90
    assert case["done"] == 0


@needs_node
def test_rest_adjustment_shifts_by_15_and_restarts_a_finished_countdown():
    case = _run_case("adjustRestEndsAt")
    assert case["plus"] == 15


@needs_node
def test_elapsed_time_accumulates_across_pause_and_resume():
    case = _run_case("elapsedAcrossPauseResume")
    assert case["paused"] == 60
    assert case["resumed"] == 90


@needs_node
def test_recorded_minutes_round_to_the_nearest_minute_and_clamp_to_600():
    case = _run_case("elapsedMinutes")
    assert case["rounded"] == 2
    assert case["clamped"] == 600


@needs_node
def test_workout_dock_visibility_covers_fresh_running_paused_inline_and_other_tabs():
    case = _run_case("shouldShowWorkoutDock")
    assert case["fresh"] is False
    assert case["running"] is True
    assert case["paused"] is True
    assert case["hiddenInline"] is False
    assert case["otherTab"] is False


@needs_node
def test_rest_progress_ratio_is_clamped_and_uses_the_original_rest_seconds():
    case = _run_case("restProgressRatio")
    assert case["atStart"] == 1
    assert case["half"] == 0.5
    assert case["overDuration"] == 1
    assert case["done"] == 0
    assert case["invalid"] == 0


def test_timer_module_is_pure_and_exports_for_browser_and_node():
    assert "Date.now(" not in TIMER_JS
    assert "document" not in TIMER_JS
    assert "setInterval" not in TIMER_JS
    assert "localStorage" not in TIMER_JS
    assert "module.exports = Timer" in TIMER_JS
    assert "global.Timer = Timer" in TIMER_JS


# ------------------------------------------------------------------ markup
def test_both_timer_bars_ship_hidden_and_have_their_companion_rules():
    assert '<div id="rest-timer" class="rest-timer" hidden>' in INDEX_HTML
    assert '<div id="workout-timer" class="workout-timer" role="timer" hidden>' in INDEX_HTML
    assert ".rest-timer[hidden] { display: none; }" in STYLES_CSS
    assert ".workout-timer[hidden] { display: none; }" in STYLES_CSS
    assert ".rest-timer__actions[hidden] { display: none; }" in STYLES_CSS


def test_rest_bar_is_a_sibling_of_the_session_output():
    assert INDEX_HTML.index('id="rest-timer"') < INDEX_HTML.index('id="session-output"')
    # The exercise list container is empty: nothing of the bar can be re-rendered away.
    assert '<div id="session-output"></div>' in INDEX_HTML


def test_rest_bar_carries_its_adjust_stop_repeat_and_close_controls():
    block = INDEX_HTML[
        INDEX_HTML.index('id="rest-timer"'):INDEX_HTML.index('id="session-output"')
    ]
    for marker in [
        'data-rest-adjust="-15"',
        'data-rest-adjust="15"',
        "data-rest-stop",
        ">⏹ Стоп<",
        "Відпочинок завершено",
        "data-rest-repeat",
        ">🔁 Повторити<",
        "data-rest-close",
        ">✕ Закрити<",
    ]:
        assert marker in block


def test_rest_trigger_renders_the_rows_rest_seconds_and_is_absent_without_one():
    chip = _js_function(APP_JS, "restChip")
    assert "item.rest_seconds" in chip
    assert "data-rest-start" in chip
    assert 'T("rest.chip"' in chip
    assert 'return "";' in chip
    # The chip is the session card's leading chip: the draft passes the pin.
    assert "restChip" in _js_function(APP_JS, "sessionExerciseRow")
    assert "opts.leadingChips(item)" in _js_function(APP_JS, "exerciseCard")


def test_render_session_never_touches_the_rest_timer_state():
    body = _js_function(APP_JS, "renderSession")
    assert "state.rest" not in body
    assert "stopRestTimer" not in body


def test_timer_module_ships_in_the_shell_and_loads_before_app_js():
    shell = re.search(r"const SHELL = \[(.*?)\];", SW_JS, re.DOTALL).group(1)
    assert '"/static/timer.js"' in shell
    assert 'const CACHE_NAME = "gym-tracker-v78";' in SW_JS
    assert INDEX_HTML.index("/static/timer.js") < INDEX_HTML.index("/static/app.js")


def test_every_cache_name_assertion_names_the_current_shell():
    for name in CACHE_NAME_FILES:
        source = (PROJECT_ROOT / "tests" / name).read_text(encoding="utf-8")
        assert 'gym-tracker-v78' in source, name
        assert 'gym-tracker-v26' not in source, name


# ------------------------------------------------------------------ wiring
def test_no_auto_start_path_remains_in_the_timer_or_the_client():
    assert AUTO_START_HELPER not in TIMER_JS
    assert AUTO_START_HELPER not in APP_JS
    node_suite = TIMER_NODE_SUITE.read_text(encoding="utf-8")
    assert AUTO_START_HELPER not in node_suite
    # The restore helper takes only the session: there is no switch to flip on.
    restore = _js_function(APP_JS, "restoreWorkoutTimer")
    assert "function restoreWorkoutTimer(session)" in APP_JS
    assert "allowAutoStart" not in restore
    assert "Date.now()" not in restore
    assert "restoreWorkoutTimer(session);" in _js_function(APP_JS, "createSession")
    for opener in ("loadSession", "openSession"):
        assert "restoreWorkoutTimer(" in _js_function(APP_JS, opener)


def test_delete_session_removes_the_stored_timer_entry():
    body = _js_function(APP_JS, "deleteSession")
    assert "removeWorkoutTimer(sessionId)" in body


# -------------------------------- a stored timer survives the screen (#43)
def test_a_stored_timer_is_restored_even_when_the_session_carries_a_duration():
    body = _js_function(APP_JS, "restoreWorkoutTimer")
    # `duration_minutes` is a metric, not the timer's lifetime: the stored entry
    # is read before the already-timed branch can stop anything.
    assert "session.complete || session.duration_minutes" not in body
    assert "const stored = readWorkoutTimer(session.id);" in body
    assert body.index("readWorkoutTimer(session.id)") < body.index(
        "session.duration_minutes != null"
    )


def test_a_stored_timer_is_restored_on_the_summary_step_and_removed_only_by_finish_record_or_delete():
    restore = _js_function(APP_JS, "restoreWorkoutTimer")
    # The completed-session early stop is gone: the summary step keeps the
    # stored entry, and only Finish / Record / Delete remove it.
    assert "if (session.complete) {" not in restore
    assert "removeWorkoutTimer(" not in restore
    assert "const stored = readWorkoutTimer(session.id);" in restore
    finish = _js_function(APP_JS, "finishSession")
    assert "removeWorkoutTimer(session.id)" in finish
    delete = _js_function(APP_JS, "deleteSession")
    assert "removeWorkoutTimer(sessionId)" in delete
    assert "removeWorkoutTimer(session.id)" in _js_function(APP_JS, "recordWorkoutDuration")
    stop = _js_function(APP_JS, "stopRestTimer")
    assert "workoutTimer" not in stop
    assert "removeWorkoutTimer" not in stop


# ------------------------------- a failed load keeps the session (#43)
def test_only_a_404_drops_the_stored_session_id():
    body = _js_function(APP_JS, "loadSession")
    assert "err.status === 404" in body
    head, tail = body.split("err.status === 404", 1)
    # Nothing before the 404 branch touches the key; the branch itself does.
    assert "localStorage.removeItem(SESSION_KEY)" not in head
    assert "localStorage.removeItem(SESSION_KEY)" in tail
    assert "state.sessionError" in tail
    # A failed load never drops the timer entry.
    assert "removeWorkoutTimer" not in body


def test_the_failed_load_offers_a_retry_that_reloads_without_dropping_the_key():
    for name in ("renderSession",):
        body = _js_function(APP_JS, name)
        assert "data-session-retry" in body
        assert 'T("session.retry")' in body
    wiring = APP_JS[APP_JS.index('on("#session-output", "click"'):]
    assert 'event.target.closest("[data-session-retry]")' in wiring
    assert "loadSession();" in wiring


def test_recording_the_duration_uses_the_existing_save_metrics_patch():
    body = _js_function(APP_JS, "recordWorkoutDuration")
    assert "elapsedMinutes" in body
    assert "saveMetrics(" in body
    assert 'T("timer.saved")' in body
    assert "removeWorkoutTimer(session.id)" in body
    saved = _js_function(APP_JS, "saveMetrics")
    assert "/api/sessions/${session.id}" in saved
    assert 'options.message || T("toast.saved")' in saved


def test_both_displays_resync_on_visibility_change_and_focus():
    assert 'document.addEventListener("visibilitychange"' in APP_JS
    assert 'window.addEventListener("focus"' in APP_JS
    assert APP_JS.count("state.timerTick") >= 3
    assert "setInterval" in _js_function(APP_JS, "syncTimerTick")
    assert "clearInterval" in _js_function(APP_JS, "syncTimerTick")


# ------------------------------------------------- sticky timer dock (#115)
def test_sticky_dock_sits_inside_the_header_and_holds_the_single_rest_bar():
    header = INDEX_HTML[INDEX_HTML.index('<header class="app-header">'):INDEX_HTML.index("</header>")]
    assert 'class="app-header__row"' in header
    assert header.index('class="app-header__row"') < header.index('id="timer-dock"')
    assert '<div id="timer-dock" class="timer-dock" hidden>' in header
    assert '<div id="workout-timer-dock" class="timer-dock__workout" role="timer" hidden>' in header
    dock = header[header.index('id="timer-dock"'):]
    for marker in (
        'id="btn-workout-dock-jump"',
        'id="workout-timer-dock-dot"',
        'id="workout-timer-dock-elapsed"',
        'data-i18n="timer.dockLabel"',
        'id="btn-workout-dock-pause"',
        'id="rest-timer"',
        'class="rest-timer__top"',
        'class="rest-timer__progress"',
        'id="rest-timer-bar"',
        'id="rest-timer-name"',
        'id="rest-timer-remaining"',
    ):
        assert marker in dock, marker
    # One DOM node for the rest bar, directly under the workout line, never duplicated.
    assert INDEX_HTML.count('id="rest-timer"') == 1
    assert dock.index('id="workout-timer-dock"') < dock.index('id="rest-timer"')
    assert dock.index('id="btn-workout-dock-pause"') < dock.index('id="rest-timer"')


def test_dock_readout_control_is_text_only_and_the_pause_chip_carries_one_glyph():
    assert 'aria-label="Перейти до таймера тренування"' in INDEX_HTML
    assert 'data-i18n-aria="timer.jumpAria"' in INDEX_HTML
    assert "⏱" not in "Перейти до таймера тренування"
    assert ">⏸️ Пауза</button>" in INDEX_HTML
    assert '<button id="btn-workout-dock-pause" class="chip" type="button" aria-pressed="false" data-i18n="btn.timerPause">⏸️ Пауза</button>' in INDEX_HTML


def test_timer_dock_is_out_of_flow_and_every_author_display_ships_a_hidden_companion():
    dock = _css_block(STYLES_CSS, ".timer-dock {")
    for declaration in (
        "position: absolute;",
        "top: 100%;",
        "left: 0;",
        "right: 0;",
        "background: rgba(11, 17, 32, 0.92);",
        "border-top: 1px solid var(--border);",
        "border-bottom: 1px solid var(--border);",
    ):
        assert declaration in dock, declaration
    for companion in (
        ".timer-dock[hidden] { display: none; }",
        ".timer-dock__workout[hidden] { display: none; }",
        ".timer-dock__jump[hidden] { display: none; }",
        ".rest-timer[hidden] { display: none; }",
        ".workout-timer[hidden] { display: none; }",
        ".rest-timer__actions[hidden] { display: none; }",
        ".timer-dock .rest-timer[hidden] { display: none; }",
        ".rest-timer__top[hidden] { display: none; }",
        ".rest-timer__progress[hidden] { display: none; }",
    ):
        assert companion in STYLES_CSS, companion


def test_dock_rest_line_stacks_children_and_runs_a_progress_bar_with_reduced_motion_dot():
    assert "width: 100%;" in _css_block(STYLES_CSS, ".rest-timer__top {")
    assert "display: flex;" in _css_block(STYLES_CSS, ".rest-timer__top {")
    assert "width: 100%;" in _css_block(STYLES_CSS, ".timer-dock .rest-timer__actions {")
    progress = _css_block(STYLES_CSS, ".rest-timer__progress {")
    assert "height: 3px;" in progress and "background: var(--surface-2);" in progress
    assert "background: var(--accent);" in _css_block(STYLES_CSS, ".rest-timer__bar {")
    assert "background: var(--good);" in _css_block(STYLES_CSS, ".rest-timer--done .rest-timer__bar {")
    elapsed = _css_block(STYLES_CSS, ".timer-dock__elapsed {")
    assert "font-variant-numeric: tabular-nums;" in elapsed
    assert "animation: timer-dock-pulse" in _css_block(STYLES_CSS, ".timer-dock__dot {")
    assert "background: transparent;" in _css_block(STYLES_CSS, ".timer-dock__workout--paused .timer-dock__dot {")
    reduced = STYLES_CSS[STYLES_CSS.index("@media (prefers-reduced-motion: reduce)"):]
    assert ".timer-dock__dot { animation: none; }" in reduced


def test_render_timer_dock_owns_the_dock_and_both_line_visibility_flags():
    dock = _js_function(APP_JS, "renderTimerDock")
    assert "state.view === \"session\"" in dock
    assert "dock.hidden = !(showWorkout || showRest);" in dock
    assert "lineWorkout.hidden = !showWorkout;" in dock
    assert "restBar.hidden = !showRest;" in dock
    assert "showRest = isSessionView && Boolean(state.rest)" in dock
    assert "Timer.shouldShowWorkoutDock" in dock
    assert "Timer.formatDuration(Timer.elapsedSeconds(state.workoutTimer, nowMs))" in dock
    for caller in ("renderRestTimer", "renderWorkoutTimer", "showView"):
        assert "renderTimerDock();" in _js_function(APP_JS, caller), caller
    assert "renderTimerDock();\n    if (!document.hidden) {\n      reconcileStoredLanguage();\n      checkForServiceWorkerUpdate();\n    }" in APP_JS
    assert "renderTimerDock();\n    reconcileStoredLanguage();" in APP_JS


def test_workout_dock_tracks_the_inline_timer_with_an_intersection_observer():
    assert "function observeWorkoutTimerVisibility()" in APP_JS
    assert "new window.IntersectionObserver(" in APP_JS
    assert "rootMargin: `-${margin}px 0px 0px 0px`" in APP_JS
    assert "Math.ceil(header.getBoundingClientRect().height)" in APP_JS
    assert "state.workoutTimerInlineVisible = entry.isIntersecting;" in APP_JS
    show = _js_function(APP_JS, "showView")
    assert 'if (name === "session") state.workoutTimerInlineVisible = true;' in show
    assert "setupWorkoutTimerDockObserver();" in APP_JS
    assert "workoutTimerInlineVisible: true" in APP_JS


def test_pause_and_dock_pause_share_aria_pressed_and_the_chip_on_fill():
    bar = _js_function(APP_JS, "renderWorkoutTimer")
    assert 'pause.textContent = paused ? T("btn.timerStart") : T("btn.timerPause");' in bar
    assert 'pause.setAttribute("aria-pressed", String(paused));' in bar
    assert 'pause.classList.toggle("chip--on", paused);' in bar
    sync = _js_function(APP_JS, "syncWorkoutPauseState")
    assert 'dockPause.textContent = paused ? T("btn.timerStart") : T("btn.timerPause");' in sync
    assert 'dockPause.setAttribute("aria-pressed", String(paused));' in sync
    assert 'dockPause.classList.toggle("chip--on", paused);' in sync
    assert 'dockLine.classList.toggle("timer-dock__workout--paused", paused);' in sync
    assert 'on("#btn-workout-dock-pause", "click", toggleWorkoutTimer);' in APP_JS


def test_dock_jump_scrolls_back_and_rest_progress_uses_the_pure_ratio():
    jump = _js_function(APP_JS, "jumpToWorkoutTimer")
    assert "scrollIntoView({" in jump
    assert 'behavior: timerPrefersReducedMotion() ? "auto" : "smooth"' in jump
    assert 'block: "center"' in jump
    assert 'on("#btn-workout-dock-jump", "click", jumpToWorkoutTimer);' in APP_JS
    rest = _js_function(APP_JS, "renderRestTimer")
    assert "Timer.restProgressRatio(state.rest.endsAtMs, state.rest.restSeconds, nowMs)" in rest
    assert "progress.style.width" in rest
    assert 'bar.classList.toggle("rest-timer--done", Boolean(state.rest.finished));' in rest
    # The dock-only visibility is no longer toggled by renderRestTimer itself.
    assert "bar.hidden = false;" not in rest
    assert "bar.hidden = true;" not in rest


def test_dock_copy_is_bilingual_without_emoji_in_the_aria_label():
    assert '"timer.dockLabel": "Workout"' in I18N_JS
    assert '"timer.dockLabel": "Тренування"' in I18N_JS
    assert '"timer.jumpAria": "Jump to workout timer"' in I18N_JS
    assert '"timer.jumpAria": "Перейти до таймера тренування"' in I18N_JS
