"""session-finish-step (issue #68 F16): the completion summary step and the
keyboard-safe timer dock viewport declaration.

Static contracts over the shipped files: markup, copy, styles and the client
functions that show the summary step, restore the stored timer on it and empty
the tab when «✅ Завершити» is tapped without touching the server.
"""

from __future__ import annotations

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
INDEX_HTML = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
I18N_JS = (PROJECT_ROOT / "static" / "i18n.js").read_text(encoding="utf-8")
STYLES_CSS = (PROJECT_ROOT / "static" / "styles.css").read_text(encoding="utf-8")
SW_JS = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")


def _js_function(name: str) -> str:
    match = re.search(
        rf"(?:async )?function {name}\([^)]*\) \{{(.*?)\n\}}", APP_JS, re.DOTALL
    )
    assert match, f"missing function {name}()"
    return match.group(1)


def _css_block(selector: str) -> str:
    start = STYLES_CSS.index(selector)
    return STYLES_CSS[start: STYLES_CSS.index("}", start) + 1]


def _meta(name: str) -> str:
    match = re.search(rf'<meta\s+name="{name}"\s+content="([^"]*)"', INDEX_HTML)
    assert match, f"missing meta {name}"
    return match.group(1)


# ------------------------------------------------------------------- markup
def test_summary_step_ships_hidden_after_the_debrief_inside_the_session_view():
    assert '<section id="session-finish" class="session-finish" hidden>' in INDEX_HTML
    view_start = INDEX_HTML.index('id="view-session"')
    view_end = INDEX_HTML.index("</section>", INDEX_HTML.index('id="session-finish"')) + len(
        "</section>"
    )
    finish = INDEX_HTML[INDEX_HTML.index('id="session-finish"'):]
    assert view_start < INDEX_HTML.index('id="session-debrief"') < INDEX_HTML.index(
        'id="session-finish"'
    )
    assert INDEX_HTML.index('id="session-output"') < INDEX_HTML.index('id="session-debrief"')
    assert finish.index('id="session-finish"') < finish.index('id="btn-finish-session"')
    # The block closes inside #view-session, before the next view begins.
    assert INDEX_HTML.index('id="session-finish"') < view_end < INDEX_HTML.index('id="view-catalog"')
    assert 'data-i18n="session.finishLead"' in finish
    assert 'id="btn-finish-session"' in finish
    assert 'data-i18n="btn.finishSession"' in finish
    assert 'btn btn--primary btn--block' in finish
    assert ">✅ Завершити</button>" in INDEX_HTML
    assert 'aria-label' not in finish.split('id="btn-finish-session"', 1)[1].split(">", 1)[0]


def test_viewport_meta_declares_resizes_content():
    assert _meta("viewport") == (
        "width=device-width, initial-scale=1, viewport-fit=cover, "
        "interactive-widget=resizes-content"
    )
    assert INDEX_HTML.count('name="viewport"') == 1


def test_viewport_meta_keeps_its_existing_attributes_and_only_adds_interactive_widget():
    content = _meta("viewport")
    assert content.startswith("width=device-width, initial-scale=1, viewport-fit=cover")
    assert content.count("interactive-widget=resizes-content") == 1
    # The timer bars and the header markup around the dock are not touched.
    assert '<div id="rest-timer" class="rest-timer" hidden>' in INDEX_HTML
    assert '<div id="workout-timer" class="workout-timer" role="timer" hidden>' in INDEX_HTML
    header = INDEX_HTML[INDEX_HTML.index('<header class="app-header">'):INDEX_HTML.index("</header>")]
    assert 'id="timer-dock"' in header


# --------------------------------------------------------------------- copy
def test_summary_step_copy_is_bilingual_and_the_finish_button_has_one_leading_glyph():
    assert '"btn.finishSession": "✅ Finish workout"' in I18N_JS
    assert '"btn.finishSession": "✅ Завершити"' in I18N_JS
    assert (
        '"session.finishLead": "Every exercise is done. Fill in the summary, then finish the workout."'
        in I18N_JS
    )
    assert (
        '"session.finishLead": "Усі вправи виконано. Запишіть підсумок і завершити тренування."'
        not in I18N_JS
    )
    assert (
        '"session.finishLead": "Усі вправи виконано. Запишіть підсумок і завершіть тренування."'
        in I18N_JS
    )


# ------------------------------------------------------------------- styles
def test_summary_step_ships_its_hidden_companion_and_uses_existing_tokens():
    block = _css_block(".session-finish {")
    assert "margin-top:" in block
    assert "gap:" in block
    assert "display: grid;" in block
    lead = _css_block(".session-finish__lead {")
    assert "color: var(--muted);" in lead
    assert ".session-finish[hidden] { display: none; }" in STYLES_CSS
    assert not re.search(r"#[0-9a-fA-F]{3,6}\b", block), "no one-off hex colour"
    assert "rgba(" not in block, "no one-off rgba colour"


# ------------------------------------------------------------------ summary
def test_summary_step_is_derived_from_session_complete_only():
    body = _js_function("renderSession")
    assert "const complete = Boolean(session.complete);" in body
    assert "if (finish) finish.hidden = !complete;" in body
    # The list and the repeat-as-draft control are never hidden because the
    # session is complete: the summary block is an addition, not a replacement.
    assert "if (complete) {" not in body
    assert 'output.innerHTML = "";' not in body
    assert "output.hidden = complete;" not in body
    assert "repeatRow.hidden = complete" not in body
    assert '$("#btn-repeat-session").hidden = complete' not in body
    assert "output.hidden = false;" in body
    # A loaded session (summary step included) keeps the repeat-as-draft row.
    assert "if (repeatRow) repeatRow.hidden = false;" in body
    assert '$("#btn-repeat-session").hidden = false;' in body
    # Empty session: output visible, finish block hidden.
    empty = body.split("if (!session) {", 1)[1].split("return;", 1)[0]
    assert "output.hidden = false;" in empty
    assert "if (finish) finish.hidden = true;" in empty
    assert "if (repeatRow) repeatRow.hidden = true;" in empty


def test_partial_session_keeps_the_exercise_list_and_the_summary_step_keeps_editing_controls():
    body = _js_function("renderSession")
    assert "if (complete) {" not in body, "the exercise list is no longer gated on complete"
    assert "sessionExerciseRow(item, index, group.items.length)" in body
    assert "state.sessionError" in body
    assert "+ output.innerHTML" in body, "the stale-error block is prepended to the list"
    # The rows on the summary step keep their checkbox, drag handle, row menu,
    # rest chip and the add-exercise control.
    row = _js_function("sessionExerciseRow")
    assert 'completeAttrs: `data-toggle-exercise="${item.id}"`' in row
    assert 'gripAttrs: `data-drag-handle="session"' in row
    assert "tools: sessionRowTools(item, index, total)" in row
    assert "leadingChips: restChip" in row
    card = _js_function("exerciseCard")
    assert "opts.completeAttrs" in card
    assert "opts.gripAttrs" in card
    assert "data-menu-toggle=" in card
    tools = _js_function("sessionRowTools")
    for marker in (
        "data-session-move=",
        "data-session-remove=",
        "data-session-swap=",
        "data-session-pick=",
    ):
        assert marker in tools, marker
    assert "data-session-add=" in body
    # The summary block itself still carries only the lead line and the finish
    # button; the editing controls live in the list above it.
    finish = INDEX_HTML[
        INDEX_HTML.index('id="session-finish"'):INDEX_HTML.index(
            "</section>", INDEX_HTML.index('id="session-finish"')
        )
    ]
    for marker in (
        'type="checkbox"',
        "data-session-add",
        "data-session-remove",
        "data-rest-start",
        "draggable",
        "data-session-move",
        "data-session-replace",
        "btn-repeat-session",
    ):
        assert marker not in finish, marker


def test_summary_step_keeps_header_metrics_timer_feedback_and_debrief_rendering():
    body = _js_function("renderSession")
    tail = body.split("output.hidden = false;", 1)[1]
    for call in ("renderWorkoutTimer();", "renderFeedback();", "renderDebrief();"):
        assert call in tail, call
    assert "if (finish) finish.hidden = !complete;" in tail
    # Metrics, header meta and progress are filled before the summary branch.
    before = body.split("const complete = Boolean(session.complete);", 1)[0]
    for marker in (
        '"#session-date"',
        '"#session-duration"',
        '"#session-calories"',
        '"#session-weight"',
        '"#session-subtitle"',
        '"#session-progress"',
        "setHeaderMeta(",
    ):
        assert marker in before, marker


def test_last_tick_reveals_the_summary_block_with_the_exercise_list_still_rendered():
    body = _js_function("renderSession")
    assert "const complete = Boolean(session.complete);" in body
    assert "if (finish) finish.hidden = !complete;" in body
    rows_at = body.index("sessionExerciseRow(item, index, group.items.length)")
    finish_at = body.index("if (finish) finish.hidden = !complete;")
    assert rows_at < finish_at, "the list renders on the same screen as the summary block"
    assert 'output.innerHTML = "";' not in body
    assert "output.hidden = complete" not in body
    # The tick persists through the existing PATCH and re-renders from its
    # server payload, so `complete` stays server-derived.
    toggle = _js_function("toggleExercise")
    assert "state.session = await api(" in toggle
    assert "renderSession();" in toggle


def test_unticking_an_exercise_hides_the_summary_block():
    body = _js_function("renderSession")
    assert "if (finish) finish.hidden = !complete;" in body
    assert "if (complete) {" not in body
    toggle = _js_function("toggleExercise")
    assert 'body: JSON.stringify({ completed: !item.completed })' in toggle
    assert "renderSession();" in toggle
    # No extra handler or local flag decides the summary block: the existing
    # PATCH response flips `complete` and the render hides it.
    assert "finish.hidden" not in toggle
    assert "localStorage" not in toggle


def test_reload_keeps_the_completed_screen_with_the_list_and_summary_block():
    load = _js_function("loadSession")
    assert "state.session = await api(`/api/sessions/${storedId}`);" in load
    assert "restoreWorkoutTimer(state.session);" in load
    assert "renderSession();" in load
    assert "complete" not in load, "the client never decides complete locally"
    body = _js_function("renderSession")
    assert "const complete = Boolean(session.complete);" in body
    assert "sessionExerciseRow(item, index, group.items.length)" in body
    assert "if (finish) finish.hidden = !complete;" in body
    assert 'output.innerHTML = "";' not in body


def test_finish_button_clears_state_and_shows_the_empty_tab():
    finish = _js_function("finishSession")
    assert "localStorage.removeItem(SESSION_KEY)" in finish
    assert "removeWorkoutTimer(session.id)" in finish
    assert "stopRestTimer()" in finish
    assert "state.session = null;" in finish
    assert "renderSession();" in finish
    body = _js_function("renderSession")
    empty = body.split("if (!session) {", 1)[1].split("return;", 1)[0]
    assert 'T("session.emptyLead")' in empty
    assert "if (finish) finish.hidden = true;" in empty
    assert "if (repeatRow) repeatRow.hidden = true;" in empty


# -------------------------------------------------------------------- finish
def test_finish_session_clears_local_pointer_timer_and_rest_and_returns_to_empty_state():
    body = _js_function("finishSession")
    assert "localStorage.removeItem(SESSION_KEY)" in body
    assert "removeWorkoutTimer(session.id)" in body
    assert "stopRestTimer()" in body
    assert "state.session = null;" in body
    assert "state.sessionError = null;" in body
    assert "restoreWorkoutTimer(null)" in body
    assert "renderSession()" in body
    # Local cleanup only: no request reaches the server.
    assert "api(" not in body
    assert "fetch(" not in body
    assert "await" not in body
    assert 'on("#btn-finish-session", "click", finishSession)' in APP_JS


def test_finish_session_never_deletes_or_modifies_the_saved_session():
    body = _js_function("finishSession")
    assert "DELETE" not in body
    assert "method:" not in body
    assert "/api/" not in body
    # The finished session stays readable in History after the tab empties.
    detail = _js_function("openHistoryDetail")
    assert "api(`/api/sessions/${sessionId}`)" in detail


def test_toggle_exercise_still_uses_the_existing_session_exercise_patch():
    body = _js_function("toggleExercise")
    assert "`/api/sessions/${session.id}/exercises/${sessionExerciseId}`" in body
    assert 'method: "PATCH"' in body
    assert "renderSession();" in body
    assert "state.session.complete" not in body


def test_summary_step_saves_through_the_existing_session_patch():
    feedback = _js_function("saveFeedback")
    assert "api(`/api/sessions/${session.id}`, {" in feedback
    assert 'method: "PATCH"' in feedback
    metrics = _js_function("saveMetrics")
    assert "/api/sessions/${session.id}" in metrics
    assert 'method: "PATCH"' in metrics
    # Both save paths re-render the summary pieces on the summary step.
    assert "renderFeedback();" in feedback
    assert "renderDebrief();" in feedback


# ------------------------------------------------------------------- timers
def test_restore_workout_timer_restores_the_summary_step_entry_as_is():
    body = _js_function("restoreWorkoutTimer")
    assert "if (session.complete) {" not in body
    assert "removeWorkoutTimer(" not in body
    assert "const stored = readWorkoutTimer(session.id);" in body
    assert body.index("readWorkoutTimer(session.id)") < body.index(
        "session.duration_minutes != null"
    )
    # A stored entry is restored before the already-timed stopped branch.
    stored = body.split("if (stored) {", 1)[1].split("return;", 1)[0]
    assert "state.workoutTimer = stored;" in stored
    timed = body.split("if (session.duration_minutes != null) {", 1)[1].split("return;", 1)[0]
    assert "startedAtMs: null" in timed
    assert "accumulatedMs: 0" in timed
    assert "paused: true" in timed


def test_reload_keeps_the_summary_step_through_the_stored_session_pointer():
    body = _js_function("loadSession")
    assert "const storedId = localStorage.getItem(SESSION_KEY);" in body
    assert "state.session = await api(`/api/sessions/${sessionId}`);" not in body
    assert "state.session = await api(`/api/sessions/${storedId}`);" in body
    assert "restoreWorkoutTimer(state.session);" in body
    assert "state.session.complete" not in body
    # The complete flag is server-derived; the client only reads it.
    assert "complete =" not in body
    assert "localStorage.removeItem(SESSION_KEY)" in body.split("err.status === 404", 1)[1]


def test_cache_bump_names_the_new_shell():
    assert 'const CACHE_NAME = "gym-tracker-v78";' in SW_JS
