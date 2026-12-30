"""Templates UI: the workout picker with its ad-hoc option, the «🗂 Шаблони»
tab and the «Свій день» builder.

The picker is one `<select>` whose last option is `🧩 Свій день` — a normal,
always selectable choice — so the workout screen carries no toggle and no
management panel. Template management lives on its own tab. These tests pin the
markup, the wiring, the cross-screen rules and the selection payload so a dead
button, a lying control or a resurrected toggle cannot ship silently.
"""

from __future__ import annotations

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
I18N_JS = (PROJECT_ROOT / "static" / "i18n.js").read_text(encoding="utf-8")
DRAFT_JS = (PROJECT_ROOT / "static" / "draft.js").read_text(encoding="utf-8")
INDEX_HTML = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
STYLES_CSS = (PROJECT_ROOT / "static" / "styles.css").read_text(encoding="utf-8")
SW_JS = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")

GLYPHS = ("⚙️", "💾", "✏️", "🗑️", "➕", "⬆️", "⬇️", "✨", "📌", "🔁", "🧩")


def _function(name: str) -> str:
    match = re.search(rf"(?:async )?function {name}\(.*?\) \{{(.*?)\n\}}", APP_JS, re.DOTALL)
    assert match, f"missing function {name}()"
    return match.group(1)


def _css_block(selector: str) -> str:
    match = re.search(rf"(?<![\w-]){re.escape(selector)} \{{(.*?)\}}", STYLES_CSS, re.DOTALL)
    assert match, f"missing CSS rule {selector}"
    return match.group(1)


def _leading_glyphs(label: str) -> int:
    return sum(1 for glyph in GLYPHS if label.startswith(glyph))


def _workout_screen() -> str:
    return INDEX_HTML[
        INDEX_HTML.index('id="view-workout"') : INDEX_HTML.index('id="view-session"')
    ]


def _templates_screen() -> str:
    return INDEX_HTML[INDEX_HTML.index('id="view-templates"') : INDEX_HTML.index("</main>")]


# ------------------------------------------------------------- the picker
def test_the_picker_lists_every_template_in_cycle_order():
    body = _function("renderWorkoutPicker")
    assert ".map((template) =>" in body
    assert 'value="${template.id}"' in body
    assert "esc(I18n.templateDisplayName(LANG, template.name))" in body
    # The control's value follows the selection, never a default template.
    assert "const activeId = state.selection.templateId;" in body
    assert "select.value = known ? String(activeId) : AD_HOC_VALUE;" in body


def test_the_ad_hoc_option_is_a_normal_selectable_last_option():
    body = _function("renderWorkoutPicker")
    # It is appended last, like any other option, and carries a real value.
    assert (
        'options.push(`<option value="${AD_HOC_VALUE}">🧩 ${esc(I18n.templateDisplayName(LANG, AD_HOC_NAME))}</option>`)' in body
    )
    assert "disabled selected" not in body
    assert "select.disabled = false;" in body
    assert "options.unshift" not in body
    assert 'const AD_HOC_VALUE = "__own__";' in APP_JS
    # The change handler routes the sentinel to the builder, not to a template.
    wiring = APP_JS[APP_JS.index('on("#template-select"'):]
    handler = wiring[: wiring.index("});")]
    assert "if (value === AD_HOC_VALUE) {" in handler
    assert "chooseOwnDay();" in handler
    assert "selectTemplate(Number(value));" in handler
    assert 'if (value === "") return;' not in handler


def test_the_workout_screen_has_no_management_ui():
    screen = _workout_screen()
    for gone in (
        'id="btn-templates"',
        'id="btn-own-day"',
        'id="templates-panel"',
        'id="templates-list"',
        'id="template-editor"',
        'class="workout-picker__actions"',
    ):
        assert gone not in screen, gone
    # The picker is one control: nothing sits beside it on its row.
    picker = screen[screen.index('class="workout-picker"') : screen.index('id="own-day"')]
    assert '<select id="template-select"' in picker
    assert "<button" not in picker
    # The builder keeps its own content.
    assert 'id="own-day-groups"' in screen
    assert 'id="btn-save-template"' in screen
    # No template management markup anywhere else either: one list, one editor.
    assert INDEX_HTML.count('id="templates-list"') == 1
    assert INDEX_HTML.count('id="template-editor"') == 1
    assert "templates-panel" not in INDEX_HTML
    assert "templates-panel" not in STYLES_CSS
    assert "workout-picker__actions" not in STYLES_CSS


def test_the_toggle_machinery_is_deleted_not_hidden():
    for dead in (
        "renderWorkoutActions",
        "toggleOwnDay",
        "selectOwnDay",
        "state.adHocOpen",
        "adHocOpen:",
        "state.templatesPanelOpen",
        "templatesPanelOpen:",
        "renderTemplatesPanel",
        "btn-own-day",
        "btn-templates",
        "is-pressed",
    ):
        assert dead not in APP_JS, dead
        assert dead not in INDEX_HTML, dead
    # The workout builder carries no pressed-state toggle. The two documented
    # exceptions in the shell's fallback copy are the Settings → Backup &
    # Restore preview trigger (db-backup-and-webp-media §3) and the local-only
    # BYOK AI coach disclosure trigger (offline-browser-runtime §3); both now
    # live in their app-menu subpages, so the builder stays clean.
    screen = _workout_screen()
    assert 'id="view-settings"' not in screen
    assert "aria-pressed" not in screen
    assert '<button id="btn-backup-import"' not in screen
    assert '<button id="btn-ai-toggle"' not in screen
    menu = INDEX_HTML[INDEX_HTML.index('id="app-menu"') :]
    assert menu.count('<button id="btn-backup-import"') == 1
    assert menu.count('<button id="btn-ai-toggle"') == 1
    assert 'aria-pressed="false"' in menu


def test_the_builder_visibility_follows_the_selection_only():
    body = _function("renderOwnDay")
    assert "const open = state.selection.templateId === null;" in body
    assert "panel.hidden = !open;" in body
    # No collapse flag and no pressed-state branch survives.
    assert "adHocOpen" not in body
    assert "renderWorkoutActions" not in body


# -------------------------------------------------- the fifth tab and screen
def test_the_tab_bar_carries_a_fifth_templates_tab_in_five_columns():
    tabbar = INDEX_HTML[INDEX_HTML.index('<nav class="tabbar"') : INDEX_HTML.index("</nav>")]
    assert re.findall(r'data-view="([a-z]+)"', tabbar) == [
        "workout",
        "session",
        "history",
        "catalog",
        "templates",
    ]
    assert "🗂" in tabbar and '<span data-i18n="tab.templates">Шаблони</span>' in tabbar
    assert re.search(
        r"\.tabbar\s*\{[^}]*grid-template-columns:\s*repeat\(5, 1fr\);", STYLES_CSS, re.DOTALL
    )
    # A label must not wrap: the longest one, «Тренування», shares ~78 px.
    assert "white-space: nowrap;" in _css_block(".tabbar__btn > span:last-child")


def test_the_templates_tab_owns_the_list_the_create_action_and_the_editor():
    screen = _templates_screen()
    assert 'id="view-templates" class="view" hidden' in screen
    assert "Шаблони тренувань" in screen
    assert "порядок циклу" in screen
    assert 'id="templates-list"' in screen
    assert 'id="btn-new-template"' in screen and "➕ Новий шаблон" in screen
    assert 'id="template-editor"' in screen
    # The view is registered in showView like the other four.
    assert 'if (name === "templates") renderTemplatesScreen();' in _function("showView")


# --------------------------------------------------------- «Свій день»
def test_the_own_day_panel_has_a_chip_per_group_and_a_count_selector():
    screen = _workout_screen()
    panel = screen[screen.index('id="own-day"') :]
    assert 'id="own-day-groups"' in panel
    assert 'id="own-day-counts"' in panel
    assert 'id="own-day-name"' in panel
    assert "💾 Зберегти як шаблон" in panel
    assert 'id="own-day-empty"' in panel
    body = _function("renderOwnDay")
    assert 'data-own-group="${esc(group.id)}"' in body
    assert 'T("ownDay.auto")' in body
    assert 'data-own-count="${esc(group.muscle_group_id)}"' in body


def test_abs_calves_forearms_and_warmup_start_at_one_exercise_and_other_groups_at_auto():
    # One list carries the rule for both add paths («Свій день» and the editor).
    assert 'const DEFAULT_ONE_GROUPS = new Set(["abs", "calves", "forearms", "warmup"]);' in APP_JS
    body = _function("defaultCount")
    assert body.strip() == "return DEFAULT_ONE_GROUPS.has(groupId) ? 1 : null;"


def test_an_empty_selection_disables_generate_and_save_and_says_why():
    body = _function("renderGenerateState")
    assert "button.disabled = !ready;" in body
    assert "save.disabled = !canSave;" in body
    assert 'T("ownDay.pickTemplateOrGroup")' in body
    assert "empty.hidden = state.adHocGroups.length > 0;" in body
    # Generating also refuses defensively, naming the reason.
    assert "if (!hasSelection())" in _function("generateWorkout")


def test_generating_from_own_day_never_touches_the_templates_api():
    generate = _function("generateWorkout")
    assert '"/api/workouts/generate"' in generate
    assert '"/api/templates"' not in generate
    save = _function("saveOwnDayAsTemplate")
    assert '"/api/templates"' in save
    assert "groups: selectionBody().groups" in save
    # Saving lands on the new template, so the picker and the builder agree.
    assert "await loadTemplates();" in save
    assert "selectTemplate(created.id);" in save


def test_leaving_for_a_template_and_returning_keeps_the_group_list():
    # Clearing the selection never empties the ad-hoc group list, so the
    # builder comes back with the same chips and counts.
    assert "state.adHocGroups = []" not in _function("selectTemplate")
    assert "state.adHocGroups = []" not in _function("chooseOwnDay")
    assert "state.selection = { templateId: null, name: AD_HOC_NAME };" in _function("chooseOwnDay")


# ------------------------------------------------------- «🗂 Шаблони»
def test_the_templates_screen_offers_edit_delete_move_and_create():
    body = _function("renderTemplatesScreen")
    for control in ("data-template-edit", "data-template-delete", "data-template-move"):
        assert control in body, control
    assert 'id="btn-new-template"' in INDEX_HTML
    for key in ("btn.editTemplate", "btn.deleteTemplate", "btn.moveUp", "btn.moveDown"):
        assert f'T("{key}")' in body, key
        assert I18N_JS.count(f'"{key}":') == 2, key
    for label in ("✏️ Редагувати", "🗑️ Видалити", "⬆️ Вгору", "⬇️ Вниз"):
        assert label in I18N_JS, label
        assert _leading_glyphs(label) == 1, label
    # Every list action is wired from the list container, not the old panel.
    assert 'on("#templates-list", "click"' in APP_JS
    assert 'on("#templates-panel", "click"' not in APP_JS
    assert "window.confirm(" in _function("deleteTemplate")
    assert 'T("templates.deleteConfirm"' in _function("deleteTemplate")
    assert '"templates.deleteConfirm": "Delete template “{name}”? Workout history stays — sessions keep this name."' in I18N_JS
    assert '"templates.deleteConfirm": "Видалити шаблон «{name}»? Історія тренувань залишиться — у записах збережеться ця назва."' in I18N_JS
    # No templates yet: the screen says so and still offers the create action.
    assert 'T("templates.empty")' in body
    assert '"templates.empty": "No templates yet. Create the first one — or build a Custom day."' in I18N_JS
    assert '"templates.empty": "Шаблонів ще немає. Створіть перший — або зберіть «Свій день»."' in I18N_JS


def test_reordering_persists_the_cycle_through_the_reorder_endpoint():
    body = _function("moveTemplate")
    assert '"/api/templates/reorder"' in body
    assert 'method: "PUT"' in body
    assert "Draft.reorderedIds(ids, from, to)" in body
    assert "renderTemplatesScreen();" in body


def test_a_refused_edit_keeps_the_editor_open_with_the_server_message():
    body = _function("saveTemplateEditor")
    assert 'api("/api/templates", { method: "POST"' in body
    assert 'method: "PATCH"' in body
    assert "state.templateEditor = null;" in body
    assert "errorBox.textContent = err.message;" in body
    assert "errorBox.hidden = false;" in body
    # The editor and the builder both carry the author-display companion rule.
    assert _css_block(".template-editor[hidden]").strip() == "display: none;"
    assert _css_block(".own-day[hidden]").strip() == "display: none;"


# ------------------------------------------------------ one field style
def test_the_two_name_fields_share_one_class_and_one_style():
    # The ad-hoc name field and the editor's name field are the same control.
    assert '<label class="field" for="own-day-name">' in INDEX_HTML
    assert '<span data-i18n="ownDay.nameLabel">Назва для збереження як шаблон</span>' in INDEX_HTML
    editor = _function("renderTemplateEditor")
    assert '<label class="field">${esc(T("templates.nameLabel"))}' in editor
    assert '"templates.nameLabel": "Name"' in I18N_JS
    assert '"templates.nameLabel": "Назва"' in I18N_JS
    assert 'class="own-day__count">Назва' not in editor
    assert "own-day__field" not in STYLES_CSS
    assert "own-day__field" not in INDEX_HTML
    # One rule carries the box, so the computed values cannot drift apart.
    field_input = _css_block(".field input")
    for prop in ("background:", "border:", "border-radius:", "padding:", "font-size:", "min-height:"):
        assert prop in field_input, prop
    assert "min-height: 42px;" in field_input
    wrapper = _css_block(".field")
    assert "flex-direction: column" in wrapper
    assert "font-size: 0.75rem" in wrapper


# ------------------------------------------------------------ selection
def test_choosing_a_template_in_the_picker_leaves_the_ad_hoc_mode():
    select_template = _function("selectTemplate")
    assert "clearDraft();" in select_template
    assert "state.selection = {" in select_template
    assert "renderWorkoutPicker();" in select_template
    # The builder hides because the selection is no longer ad-hoc.
    assert "renderOwnDay();" in select_template


def test_every_request_sends_a_template_id_or_a_groups_list():
    body = _function("selectionBody")
    assert "return { template_id: state.selection.templateId };" in body
    assert "groups: state.adHocGroups.map((group) => ({" in body
    query = _function("selectionQuery")
    assert "template_id=${encodeURIComponent(state.selection.templateId)}" in query
    assert "groups=${encodeURIComponent(ids.join(\",\"))}" in query
    for name in ("generateWorkout", "applySteering", "explainWorkout"):
        assert "selectionBody()" in _function(name), name
    assert "editor-context?${selectionQuery()}" in APP_JS
    assert "template_name: selectionLabel()" in _function("applySteering")
    # The session write carries the template, never a day.
    start = _function("createSession")
    assert "{ template_id: state.selection.templateId }" in start
    assert "day:" not in start


def test_switching_template_or_own_day_clears_the_draft_and_every_pin():
    for name in ("selectTemplate", "chooseOwnDay", "applyAutoSelection"):
        body = _function(name)
        assert "clearDraft()" in body, name
    assert "clearDraft();" in _function("toggleAdHocGroup")
    assert "clearDraft();" in _function("setAdHocCount")
    # «Скинути зміни» and «Почати тренування» keep clearing them as before.
    assert "state.pinned.clear()" in _function("clearDraft")
    assert "state.pinned.clear()" in _function("createSession")


def test_deleting_the_selected_template_falls_back_and_names_the_fallback():
    body = _function("deleteTemplate")
    assert "const fallback = state.templates[0] || null;" in body
    assert "selectTemplate(fallback ? fallback.id : null, { keepDraft: true });" in body
    # The toast names whichever selection took over in the active language.
    assert 'T("toast.templateDeletedSelected"' in body
    assert '"toast.templateDeletedSelected": "Template “{name}” deleted. Selected “{fallback}”"' in I18N_JS
    assert '"toast.templateDeletedSelected": "Шаблон «{name}» видалено. Обрано «{fallback}»"' in I18N_JS
    # Deleting something that is not selected leaves the selection alone.
    assert "if (wasActive) {" in body
    assert "selectTemplate(null);" not in body


def test_managing_templates_never_clears_the_pending_draft_or_its_pins():
    for name in (
        "renderTemplatesScreen",
        "saveTemplateEditor",
        "moveTemplate",
        "deleteTemplate",
        "openTemplateEditor",
    ):
        body = _function(name)
        assert "clearDraft()" not in body, name
        assert "state.pinned.clear()" not in body, name
    # The fallback is the only selection change that keeps the draft, and it
    # says so through the option instead of a second code path.
    assert "function selectTemplate(templateId, { keepDraft = false } = {})" in APP_JS
    assert "if (!keepDraft) clearDraft();" in _function("selectTemplate")
    # An editor save refreshes the list and the picker but never moves the
    # selection: the picker is the only control that changes what is trained.
    assert "selectTemplate(" not in _function("saveTemplateEditor")


def test_switching_to_the_templates_tab_keeps_the_draft():
    body = _function("showView")
    assert "renderTemplatesScreen();" in body
    assert "clearDraft" not in body
    assert "state.pinned" not in body
    # The tab buttons only switch views — deferred two animation frames out of
    # the click task so Android Chrome's IME stays in sync (#133, #135).
    assert "const view = btn.dataset.view;" in APP_JS
    assert "deferAfterTap(() => showView(view));" in APP_JS


def test_repeat_selects_the_sessions_template_or_rebuilds_an_adhoc_selection():
    body = _function("repeatSession")
    assert "session.template_id == null" in body
    assert "state.selection = { templateId: template.id, name: template.name };" in body
    assert "Draft.adHocGroupsFromSession(session)" in body
    assert "Draft.fromSession(session)" in body
    assert "state.pinned.clear()" in body


def test_the_ad_hoc_rebuild_helper_keeps_the_session_order_without_counts():
    body = re.search(r"function adHocGroupsFromSession\(session\) \{(.*?)\n  \}", DRAFT_JS, re.DOTALL)
    assert body, "missing adHocGroupsFromSession()"
    source = body.group(1)
    assert "seen.has(item.muscle_group_id)" in source
    assert "exercise_count: null" in source


def test_the_hint_names_the_sessions_stored_label():
    body = _function("loadLastSessionHint") + _function("renderLastSessionHint")
    assert 'T("workout.lastSession"' in body
    assert "Draft.nextTemplateIndex(state.templates, lastTemplateId)" in body


def test_the_shell_cache_is_bumped_for_the_templates_tab():
    assert 'const CACHE_NAME = "gym-tracker-v78";' in SW_JS
    assert "gym-tracker-v34" not in SW_JS
