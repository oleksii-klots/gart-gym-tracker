"""Read-only history session detail contract (issue #68 F11).

The pair tests/history_readonly_detail.test.js exercises the renderer and the
click wiring under node; these tests pin the shipped shell, the dictionary and
the source invariants that keep «Заняття» out of the history open path.
"""

from __future__ import annotations

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
I18N_JS = (PROJECT_ROOT / "static" / "i18n.js").read_text(encoding="utf-8")
INDEX_HTML = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
STYLES_CSS = (PROJECT_ROOT / "static" / "styles.css").read_text(encoding="utf-8")
SW_JS = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")

WRITE_CONTROLS = (
    "data-session-add",
    "data-session-remove",
    "data-session-swap",
    "data-session-pick",
    "data-session-move",
    "data-toggle-exercise",
    "data-session-note-edit",
    "data-session-note-input",
    "data-coach-toggle",
    "data-debrief",
    "data-drag-handle",
    "data-rest-start",
    "data-photos-toggle",
    "data-menu-toggle",
)


def _js_function(source: str, name: str) -> str:
    match = re.search(rf"(?:async )?function {name}\([^)]*\) \{{(.*?)\n\}}", source, re.DOTALL)
    assert match, f"missing function {name}()"
    return match.group(1)


def _strip_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    return re.sub(r"//[^\n]*", "", text)


def _history_delegation() -> str:
    start = APP_JS.index('on("#history-output", "click"')
    end = APP_JS.index("});", start)
    return _strip_comments(APP_JS[start:end])


def _css_block(selector: str) -> str:
    start = STYLES_CSS.index(selector)
    return STYLES_CSS[start + len(selector) : STYLES_CSS.index("}", start)]


# ------------------------------------------------------------ shell / copy
def test_history_detail_is_a_sibling_view_with_a_back_control_and_container():
    start = INDEX_HTML.index('<section id="view-history-detail"')
    section = INDEX_HTML[start : INDEX_HTML.index("</section>", start)]
    open_tag = section[: section.index(">") + 1]
    assert 'class="view"' in open_tag
    assert re.search(r"\bhidden\b", open_tag)
    assert 'data-i18n-aria="history.detailAria"' in open_tag
    assert '<button id="btn-history-back" class="btn btn--ghost btn--small" type="button" data-i18n="history.back">' in section
    assert '<div id="history-detail"></div>' in section
    # The detail is a screen inside History, never a sixth tab.
    assert 'data-view="history-detail"' not in INDEX_HTML
    assert INDEX_HTML.count("tabbar__btn") == 5
    # The History tab keeps its own markup untouched.
    for view in ("workout", "session", "history", "catalog", "templates"):
        assert f'data-view="{view}"' in INDEX_HTML


def test_history_copy_is_bilingual_with_the_arrow_back_convention():
    sentence_back = '← History'
    assert '"history.back": "' + sentence_back + '"' in I18N_JS
    assert '"history.back": "← Історія"' in I18N_JS
    assert '"history.detailAria": "Workout details"' in I18N_JS
    assert '"history.detailAria": "Деталі тренування"' in I18N_JS
    assert '"history.hint": "Newest first. Tap a workout to see its details."' in I18N_JS
    assert '"history.hint": "Спочатку новіші. Торкніться тренування, щоб побачити деталі."' in I18N_JS
    # The static shell is the Ukrainian fallback, so it carries the reworded hint too.
    assert "Спочатку новіші. Торкніться тренування, щоб побачити деталі." in INDEX_HTML


def test_back_label_keeps_one_leading_marker_and_the_label_after_it():
    en = "← History"
    uk = "← Історія"
    for label in (en, uk):
        token, rest = label.split(" ", 1)
        assert token == "←"
        assert label.count("←") == 1
        assert rest.strip()
    # Same pattern as the catalog back control it mirrors.
    assert '"catalog.back": "← Catalog"' in I18N_JS
    assert '"catalog.back": "← Каталог"' in I18N_JS
    assert '"history.done": "done"' in I18N_JS and '"history.done": "виконано"' in I18N_JS
    assert '"history.notDone": "not done"' in I18N_JS and '"history.notDone": "не виконано"' in I18N_JS


def test_history_dictionary_keys_have_en_uk_parity():
    en_block = I18N_JS.split("const EN = {", 1)[1].split("const UK = {", 1)[0]
    uk_block = I18N_JS.split("const UK = {", 1)[1].split("\n  };", 1)[0]

    def history_keys(block: str) -> set[str]:
        return set(re.findall(r'"(history\.[A-Za-z]+)":', block))

    en_keys = history_keys(en_block)
    uk_keys = history_keys(uk_block)
    assert {"history.back", "history.detailAria", "history.done", "history.notDone"} <= en_keys
    assert en_keys == uk_keys


# ------------------------------------------------------------------ wiring
def test_show_view_keeps_the_history_tab_lit_and_loads_only_its_own_screen():
    body = _js_function(APP_JS, "showView")
    assert 'if (name !== "history-detail") state.historyDetail = null;' in body
    assert 'name === "history-detail" ? "history"' in body
    assert 'name === "catalog-detail" || name === "catalog-create" ? "catalog"' in body
    assert 'if (name === "history") loadHistory();' in body
    assert 'if (name === "session") loadSession();' in body
    # Neither loader is reachable for history-detail: each is gated on its own name.
    for loader in ("loadHistory", "loadSession"):
        for match in re.finditer(rf"if \(name === [^)]*\) {loader}\(\);", body):
            assert "history-detail" not in match.group(0)


def test_history_delegation_opens_the_readonly_detail_and_keeps_button_order():
    delegation = _history_delegation()
    assert "openHistoryDetail(Number(card.dataset.openSession))" in delegation
    assert "openSession(" not in delegation
    assert delegation.index("[data-repeat-session]") < delegation.index("[data-delete-session]")
    assert delegation.index("[data-delete-session]") < delegation.index("[data-open-session]")
    # The symbol stays defined for the «Заняття» path; only History stops calling it.
    assert "async function openSession(sessionId)" in APP_JS


def test_open_history_detail_is_one_get_and_never_touches_the_active_session():
    body = _js_function(APP_JS, "openHistoryDetail")
    for forbidden in (
        "SESSION_KEY",
        "setItem",
        "localStorage",
        "state.session =",
        "openSession(",
        "stopRestTimer",
        "restoreWorkoutTimer",
        "renderSession",
        'showView("session")',
    ):
        assert forbidden not in body, forbidden
    assert "api(`/api/sessions/${sessionId}`)" in body
    assert 'method: "PATCH"' not in body and 'method: "POST"' not in body and 'method: "DELETE"' not in body
    assert "state.historyDetail = session;" in body
    assert "renderHistoryDetail();" in body
    assert 'showView("history-detail");' in body
    # Failure: toast the error and return before any state/view change.
    failure = body.split("catch (err) {", 1)[1].split("return;", 1)[0]
    assert 'toast(T("toast.sessionOpenFailed", { error: err.message }), true);' in failure
    assert "historyDetail" not in failure and "showView" not in failure
    assert body.index("catch (err) {") < body.index("state.historyDetail = session;")


def test_close_history_detail_clears_and_returns_to_the_list():
    body = _js_function(APP_JS, "closeHistoryDetail")
    assert "state.historyDetail = null;" in body
    assert 'showView("history");' in body


def test_history_detail_state_starts_empty_and_wiring_is_bound():
    state_block = APP_JS.split("const state = {", 1)[1].split("\n};", 1)[0]
    assert re.search(r"^\s*historyDetail: null,", state_block, re.MULTILINE)
    assert 'on("#btn-history-back", "click", () => deferAfterTap(closeHistoryDetail));' in APP_JS
    assert 'on("#history-detail", "click"' in APP_JS
    detail_click = APP_JS[APP_JS.index('on("#history-detail", "click"') :]
    detail_click = detail_click[: detail_click.index("});")]
    assert 'event.target.closest("[data-steps-toggle]")' in detail_click
    assert "togglePanel(stepsButton)" in detail_click
    assert "openHistoryDetail" not in detail_click and "SESSION_KEY" not in detail_click


def test_language_switch_repaints_an_open_history_detail_and_the_list():
    body = _js_function(APP_JS, "rerenderForLanguage")
    assert 'if (state.view === "history") loadHistory();' in body
    assert 'if (state.view === "history-detail") renderHistoryDetail();' in body
    detail_branch = body.split('if (state.view === "history-detail")', 1)[1].split("}", 1)[0]
    assert "SESSION_KEY" not in detail_branch and "localStorage" not in detail_branch


# ----------------------------------------------------------- read-only render
def test_history_detail_renderer_exists_and_shares_the_readonly_helpers():
    assert "function historyDetailHtml(session)" in APP_JS
    assert "function renderHistoryDetail()" in APP_JS
    assert "function historyExerciseHtml(item)" in APP_JS
    body = _js_function(APP_JS, "historyExerciseHtml")
    for helper in (
        "riskMarker(item, null)",
        "displayName(item)",
        "nameEnLine(item)",
        "sessionRowMeta(item)",
        "I18n.exerciseNotes(LANG, item)",
        "I18n.exerciseSteps(LANG, item)",
    ):
        assert helper in body, helper
    detail = _js_function(APP_JS, "historyDetailHtml")
    assert "I18n.templateDisplayName(LANG, session.day_name)" in detail
    assert 'T("session.completedProgress"' in detail
    assert "T(\"history.detailAria\")" in detail
    metrics = _js_function(APP_JS, "historyMetricsTail")
    for key in ("history.minutes", "history.kcal", "label.exercisesCount", "history.weight", "history.feel", "history.discomfort"):
        assert f'T("{key}"' in metrics, key
    assert "feelLabel(session.feel_rating)" in metrics
    assert "Number(session.body_weight).toFixed(1)" in metrics
    # The card and the detail share the same metrics line implementation.
    history = _js_function(APP_JS, "loadHistory")
    assert "historyMetricsHtml(session)" in history
    assert "historyMetricsHtml" in APP_JS


def test_history_detail_renderer_contains_no_write_controls():
    for name in ("historyDetailHtml", "historyExerciseHtml", "renderHistoryDetail"):
        body = _js_function(APP_JS, name)
        for control in WRITE_CONTROLS:
            assert control not in body, f"{name}: {control}"
        assert "<input" not in body.lower(), name
        assert "<textarea" not in body.lower(), name
        for helper in ("sessionNoteBlock(", "sessionCoachChip(", "sessionRowTools(", "renderSession(", "sessionExerciseRow(", "restChip("):
            assert helper not in body, f"{name}: {helper}"
    body = _js_function(APP_JS, "historyExerciseHtml")
    assert "data-steps-toggle" in body
    assert 'aria-controls="${panelId}"' in body
    assert "const panelId = `steps-history-${item.id}`;" in body
    assert 'class="instructions__steps instructions__steps--compact" hidden' in body
    assert 'class="note-block__text"' in body
    # Completion state is a non-interactive pill, never a toggle button.
    assert 'class="pill pill--good"' in body and 'class="pill pill--muted"' in body
    assert "aria-pressed" not in body
    assert "exercises__check" not in body and "exercise__check" not in body


# --------------------------------------------------------------- styles/cache
def test_new_history_detail_css_uses_layout_properties_only():
    head = _css_block(".history-detail__head {")
    status = _css_block(".history-detail__status {")
    for block, name in ((head, "head"), (status, "status")):
        assert not re.search(r"#[0-9a-fA-F]{3,8}\b", block), name
        assert "rgba(" not in block, name
        assert "font-size" not in block, name
        assert "border-radius" not in block, name
        assert "color:" not in block, name
    assert "flex-wrap: wrap" in head
    # The existing roles it composes are the documented ones.
    for selector in (".meta-badge {", ".pill--good {", ".pill--muted {", ".note-block__text {", ".instructions__steps--compact {", ".history-item__metrics {"):
        assert selector in STYLES_CSS, selector


def test_shell_cache_is_v49_and_no_old_literal_survives():
    assert 'const CACHE_NAME = "gym-tracker-v78";' in SW_JS
    old = "gym-tracker-v" + "48"
    assert old not in SW_JS
    for path in (PROJECT_ROOT / "static").glob("*"):
        if path.suffix in {".js", ".html", ".css"}:
            assert old not in path.read_text(encoding="utf-8"), path.name
    assert old not in (PROJECT_ROOT / "tests" / "history_readonly_detail.test.js").read_text(encoding="utf-8")
    # The new literal reaches every assertion site, as the bump requires.
    sites = [
        path.name
        for path in list((PROJECT_ROOT / "tests").glob("*.py")) + list((PROJECT_ROOT / "tests").glob("*.js"))
        if "gym-tracker-v78" in path.read_text(encoding="utf-8")
    ]
    assert len(sites) >= 20, sorted(sites)
    docstring = (PROJECT_ROOT / "tests" / "test_localization.py").read_text(encoding="utf-8")
    assert "v48 the history-readonly-detail view" in docstring
