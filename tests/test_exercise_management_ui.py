"""exercise-management UI: create form, inactive toggle, settings panel, notes.

The catalog and session markup is rendered by template functions in
``static/app.js``, so each test names the screen contract, extracts the one
function that owns it and asserts the rendered fragments, the field set and the
request shape. The pure filter helper runs under node.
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
DRAFT_JS = (PROJECT_ROOT / "static" / "draft.js").read_text(encoding="utf-8")
INDEX_HTML = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
STYLES_CSS = (PROJECT_ROOT / "static" / "styles.css").read_text(encoding="utf-8")
SW_JS = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")
DRAFT_CASE_SCRIPT = PROJECT_ROOT / "tests" / "draft_logic.test.js"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def _function(source: str, name: str) -> str:
    match = re.search(
        rf"(?:async )?function {name}\(([^)]*)\) \{{(.*?)\n\}}", source, re.DOTALL
    )
    assert match, f"missing function {name}()"
    return match.group(2)


def _catch_block(body: str) -> str:
    match = re.search(r"catch \(err\) \{(.*?)\n  \} finally", body, re.DOTALL)
    assert match, "missing catch block"
    return match.group(1)


def _css_block(selector: str) -> str:
    match = re.search(rf"(?<![\w-]){re.escape(selector)} \{{(.*?)\}}", STYLES_CSS, re.DOTALL)
    assert match, f"missing CSS rule {selector}"
    return match.group(1)


# --------------------------------------------------------------- catalog list
def test_catalog_header_opens_the_new_exercise_screen_and_no_new_modal():
    actions = re.search(r'<div class="catalog-actions">(.*?)</div>', INDEX_HTML, re.DOTALL)
    assert actions, "the catalog header has no management actions"
    assert 'id="btn-catalog-create"' in actions.group(1)
    assert "➕ Додати вправу" in actions.group(1)
    assert 'class="btn btn--primary btn--small"' in actions.group(1)
    assert 'id="catalog-inactive-toggle"' in actions.group(1)
    assert "Показати вимкнені" in actions.group(1)
    assert 'aria-pressed="false"' in actions.group(1)

    button = re.search(r'<button id="btn-catalog-create"([^>]*)>', INDEX_HTML)
    assert button, "the add-exercise navigation button is missing"
    assert "aria-expanded" not in button.group(1)
    assert "aria-controls" not in button.group(1)
    assert 'aria-controls="catalog-create"' not in INDEX_HTML

    catalog_view = re.search(r'<section id="view-catalog"[^>]*>.*?</section>', INDEX_HTML, re.DOTALL)
    assert catalog_view, "the catalog view is missing"
    assert 'id="catalog-create"' not in catalog_view.group(0)
    create_view = re.search(r'<section id="view-catalog-create"[^>]*>.*?</section>', INDEX_HTML, re.DOTALL)
    assert create_view, "the new-exercise view is missing"
    assert 'id="catalog-create"' in create_view.group(0)
    # Three dialogs, all named: the exercise picker, the single start
    # confirmation (#63) and the app menu bottom sheet (#109). No other modal
    # may appear without this list moving.
    assert INDEX_HTML.count('role="dialog"') == 3
    assert 'id="picker" class="picker" role="dialog"' in INDEX_HTML
    assert 'id="start-confirm" class="confirm" role="dialog"' in INDEX_HTML
    assert 'id="app-menu" class="app-menu" hidden role="dialog" aria-modal="true" aria-labelledby="app-menu-title"' in INDEX_HTML
    assert INDEX_HTML.index('id="btn-catalog-create"') < INDEX_HTML.index(
        'class="catalog-search-row"'
    )


def test_the_new_exercise_view_is_a_labelled_screen_with_the_back_control():
    view = re.search(r'<section id="view-catalog-create"([^>]*)>', INDEX_HTML)
    assert view, "the new-exercise view is missing"
    assert 'class="view"' in view.group(1)
    assert "hidden" in view.group(1)
    assert 'aria-labelledby="view-catalog-create-title"' in view.group(1)
    assert 'id="view-catalog-create-title"' in INDEX_HTML
    assert INDEX_HTML.index('id="view-catalog-detail"') < INDEX_HTML.index('id="view-catalog-create"')

    back = re.search(r'<button id="btn-catalog-create-back"([^>]*)>(.*?)</button>', INDEX_HTML, re.DOTALL)
    assert back, "the back control is missing"
    assert 'class="btn btn--ghost btn--small"' in back.group(1)
    assert 'type="button"' in back.group(1)
    assert 'data-i18n="catalog.back"' in back.group(1)
    assert "← Каталог" in back.group(2)
    assert back.start() < INDEX_HTML.index('id="view-catalog-create-title"')


def test_the_create_screen_title_is_bilingual_and_the_back_control_reuses_catalog_back():
    assert '"catalog.form.title": "New exercise"' in I18N_JS
    assert '"catalog.form.title": "Нова вправа"' in I18N_JS
    assert '"catalog.back": "← Catalog"' in I18N_JS
    assert '"catalog.back": "← Каталог"' in I18N_JS
    assert 'data-i18n="catalog.form.title"' in INDEX_HTML


def test_show_view_keeps_the_catalog_tab_lit_on_the_create_screen():
    show_view = _function(APP_JS, "showView")
    assert 'name === "catalog-detail" || name === "catalog-create" ? "catalog"' in show_view
    assert 'section.hidden = section.id !== `view-${name}`' in show_view


def test_create_screen_open_and_close_replace_the_inline_toggle():
    assert "function toggleCatalogCreate" not in APP_JS
    open_fn = _function(APP_JS, "openCatalogCreate")
    close_fn = _function(APP_JS, "closeCatalogCreate")
    assert "state.catalog.createOpen = true;" in open_fn
    assert "resetCreatePhotos();" in open_fn
    assert "state.catalog.scrollY = window.scrollY;" in open_fn
    assert 'showView("catalog-create");' in open_fn
    assert 'if (name && canAutoFocus()) name.focus();' in open_fn
    assert "if (!state.catalog.createOpen) return;" in close_fn
    assert "state.catalog.createOpen = false;" in close_fn
    assert 'showView("catalog");' in close_fn
    assert "window.scrollTo({ top: state.catalog.scrollY });" in close_fn

    render = _function(APP_JS, "renderCatalogCreate")
    assert "aria-expanded" not in render
    assert "panel.hidden" not in render
    assert '$("#catalog-create")' in render


def test_create_form_renders_every_field_with_the_documented_defaults():
    form = _function(APP_JS, "renderCatalogCreate")
    labels = {
        "catalog.form.name": ("Name", "Назва"),
        "catalog.form.group": ("Muscle group", "Група м'язів"),
        "catalog.form.type": ("Type", "Тип"),
        "catalog.form.equipment": ("Equipment", "Обладнання"),
        "catalog.form.reps": ("Reps", "Повторення"),
        "catalog.form.rest": ("Rest, s", "Відпочинок, с"),
        "catalog.form.riskLegend": ("Risk zones", "Ризик для зон"),
        "catalog.form.steps": ("How to perform", "Як виконувати"),
        "catalog.form.notes": ("Note / machine setup", "Нотатка / налаштування тренажера"),
    }
    for key, (en, uk) in labels.items():
        assert f'T("{key}")' in form, key
        assert f'"{key}": "{en}"' in I18N_JS, key
        assert f'"{key}": "{uk}"' in I18N_JS, key
    assert 'id="new-exercise-name"' in form
    assert 'id="new-exercise-reps" type="text" maxlength="40" value="8-12"' in form
    assert 'id="new-exercise-rest" type="number" min="1" max="600" value="90"' in form
    # Four zone checkboxes replace the single shoulder control.
    assert 'zoneCheckboxes("new-exercise-zone", [])' in form
    assert "Безпечна для плечей" not in form
    assert 'id="new-exercise-steps" rows="4" placeholder="${esc(T("catalog.form.stepsPlaceholder"))}"' in form
    assert 'id="new-exercise-notes" rows="2" maxlength="1000"' in form
    assert 'data-create-cancel>${esc(T("btn.cancel"))}' in form
    assert 'type="submit">${esc(T("btn.catalogCreateSubmit"))}' in form
    assert '"catalog.form.stepsPlaceholder": "One line per step"' in I18N_JS
    assert '"catalog.form.stepsPlaceholder": "Один рядок — один крок"' in I18N_JS
    assert '"btn.catalogCreateSubmit": "✔️ Add exercise"' in I18N_JS
    assert '"btn.catalogCreateSubmit": "✔️ Додати вправу"' in I18N_JS
    # The muscle-group select is built from the loaded `/api/muscle-groups` rows.
    assert "state.catalog.groups" in form
    assert 'value="${esc(group.id)}"' in form


def test_the_create_form_sends_the_four_zone_checkboxes_as_risk_zones():
    submit = _function(APP_JS, "submitCatalogCreate")
    assert "risk_zones: checkedZones(\"new-exercise-zone\")" in submit
    assert "shoulder_safe" not in submit

    boxes = _function(APP_JS, "zoneCheckboxes")
    assert "ZONE_ORDER.map((zone)" in boxes
    assert 'data-zone="${zone}"' in boxes
    # Fixed order and the Ukrainian labels the spec names.
    order = "ZONE_ORDER = [\"shoulder\", \"knee\", \"lower_back\", \"elbow_wrist\"]"
    assert order in APP_JS
    for zone in ("shoulder", "knee", "lower_back", "elbow_wrist"):
        assert f'"{zone}"' in order, zone
    for label in ("Плече", "Коліно", "Поперек", "Лікоть / зап'ястя"):
        assert f'"{label}"' in I18N_JS, label


def test_create_submit_posts_one_line_per_step_and_keeps_the_form_on_rejection():
    submit = _function(APP_JS, "submitCatalogCreate")
    assert 'api("/api/exercises", {' in submit
    assert 'method: "POST"' in submit
    assert "Instructions: one line = one step" not in submit
    assert 'splitSteps(valueOf("#new-exercise-steps"))' in submit
    assert "instructions: steps.length ? steps : null" in submit
    assert 'notes: valueOf("#new-exercise-notes").trim() || null' in submit
    assert 'valueOf("#new-exercise-group")' in submit

    split = _function(APP_JS, "splitSteps")
    assert '.split("\\n")' in split
    assert ".filter(Boolean)" in split

    # A rejected write keeps every typed value: the catch only reports.
    rejected = _catch_block(submit)
    assert "renderCatalogCreate" not in rejected
    assert "createOpen = false" not in rejected
    assert "err.status === 409" in rejected
    assert 'T("toast.exerciseDuplicate", { name })' in rejected
    assert 'T("toast.notCreated", { error: err.message })' in rejected
    assert '"toast.exerciseDuplicate": "An exercise named “{name}” is already in the catalog"' in I18N_JS
    assert '"toast.exerciseDuplicate": "Вправа з назвою «{name}» вже є в каталозі"' in I18N_JS
    assert '"toast.notCreated": "Not created: {error}"' in I18N_JS
    assert '"toast.notCreated": "Не створено: {error}"' in I18N_JS

    # On 201 the pool and the id index are refreshed before the detail opens.
    success = submit[: submit.index("} catch (err)")]
    assert success.index("state.catalog.createOpen = false;") < success.index("await loadCatalog();")
    assert success.index("await loadCatalog();") < success.index("await loadExerciseIndex();")
    assert success.index("await loadExerciseIndex();") < success.index("openCatalogDetail(created.id);")


def test_inactive_toggle_extends_the_query_and_marks_retired_cards():
    card = _function(APP_JS, "catalogCard")
    assert 'catalog-card--inactive' in card
    assert 'T("catalog.inactiveBadge")' in card
    assert '"catalog.inactiveBadge": "disabled"' in I18N_JS
    assert '"catalog.inactiveBadge": "вимкнено"' in I18N_JS
    assert "exercise.active === false" in card

    toggle = _function(APP_JS, "renderCatalogInactiveToggle")
    assert 'button.setAttribute("aria-pressed", String(on));' in toggle
    assert 'state.catalog.filters.only_inactive === true' in toggle

    reset = _function(APP_JS, "resetCatalogManualFilters")
    assert 'only_inactive: false' in reset
    reset_intent = _function(APP_JS, "resetCatalogIntent")
    assert 'applyCatalogFilters({ q: "", only_inactive: false });' in reset_intent

    assert "if (values.only_inactive === true) params.push(\"only_inactive=true\");" in DRAFT_JS


@needs_node
def test_inactive_toggle_only_appends_its_parameter_while_it_is_on():
    result = subprocess.run(
        ["node", str(DRAFT_CASE_SCRIPT), "catalogQueryInactiveToggle"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    case = json.loads(result.stdout or "{}")
    assert case["on"] == "?group=back&only_inactive=true"
    assert case["off"] == "?group=back"


# ------------------------------------------------------------- catalog detail
def test_detail_puts_the_action_chips_above_the_metadata_and_the_note():
    detail = _function(APP_JS, "catalogDetailHtml")
    order = [
        "exercise__name",
        "detailActions(exercise)",
        "catalog-meta",
        'id="catalog-note-slot"',
        "instructionsSection(exercise)",
        'id="catalog-config-slot"',
        "data-add-to-workout",
        "coachSection(exercise)",
    ]
    positions = [detail.index(token) for token in order]
    assert positions == sorted(positions), positions
    # One trigger per panel: the muted disclosure line is gone.
    assert "data-config-toggle" not in detail
    assert "catalog-config-toggle" not in APP_JS


def test_detail_note_block_is_content_and_the_chip_owns_the_editor():
    block = _function(APP_JS, "detailNoteBlock")
    assert 'T("session.noteMine")' in block
    assert 'T("catalog.notePrompt")' in block
    assert '"session.noteMine": "My note"' in I18N_JS
    assert '"session.noteMine": "Моя нотатка"' in I18N_JS
    assert '"catalog.notePrompt": "Add machine setup, weight or a cue…"' in I18N_JS
    assert '"catalog.notePrompt": "Додати налаштування тренажера, вагу або підказку…"' in I18N_JS
    assert 'id="detail-note-input"' in block
    assert 'data-note-save>${esc(T("btn.save"))}' in block
    assert 'data-note-cancel>${esc(T("btn.cancel"))}' in block
    # The empty and the stored states are different renderings of the same block.
    assert "note-block--empty" in block
    # The «Нотатка» chip is the only trigger: no second disclosure in the block.
    assert "data-note-edit" not in block
    assert ">📝 Змінити<" not in block

    save = _function(APP_JS, "saveDetailNote")
    assert "patchExercise(exercise.id, { notes: notes || null })" in save
    assert save.count("patchExercise(") == 1


def test_settings_panel_edits_every_documented_field_and_saves_one_patch():
    panel = _function(APP_JS, "catalogConfigPanel")
    assert 'T("config.title")' in panel
    assert '"config.title": "Configure exercise"' in I18N_JS
    assert '"config.title": "Налаштувати вправу"' in I18N_JS
    # The panel fills Name and steps from the active language's field helpers.
    assert "const nameField = configNameField(exercise);" in panel
    assert "const stepsField = configStepsField(exercise);" in panel
    assert 'value="${esc(nameField.value)}"' in panel
    assert "const steps = stepsField.value.join(\"\\n\");" in panel
    for control in (
        'id="config-name"',
        'id="config-type"',
        'id="config-equipment"',
        'id="config-reps"',
        'id="config-rest"',
        'zoneCheckboxes("config-zone", exercise.risk_zones)',
        'id="config-steps"',
        'id="config-notes"',
    ):
        assert control in panel, control
    assert 'T("catalog.form.riskLegend")' in panel
    # The single shoulder control is gone: four zones, one group, no fifth box.
    assert "Безпечна для плечей" not in panel
    assert "config-shoulder" not in APP_JS
    assert 'T("catalog.zonesHint")' in panel
    assert '"catalog.zonesHint": "⚠ The generator skips marked zones while they are active."' in I18N_JS
    assert '"catalog.zonesHint": "⚠ Позначені зони генератор обходитиме, поки вони активні."' in I18N_JS
    assert 'data-config-save>${esc(T("btn.save"))}' in panel
    assert 'data-config-cancel>${esc(T("btn.cancel"))}' in panel
    # The range field follows its axis: a duration reads «Range, s» / «Діапазон, с».
    assert 'exercise.measure === "seconds" ? T("catalog.rangeSeconds") : T("catalog.form.reps")' in panel
    assert '"catalog.rangeSeconds": "Range, s"' in I18N_JS
    assert '"catalog.rangeSeconds": "Діапазон, с"' in I18N_JS
    # The panel owns no visibility control: hiding belongs to the actions row chip.
    assert "У генераторі" not in panel
    assert "data-config-active" not in panel
    assert "Приховати з генератора" not in panel
    assert "Повернути в генератор" not in panel
    assert "catalog-config__active" not in panel

    collect = _function(APP_JS, "collectConfigPatch")
    for assignment in (
        "fields[nameField.field] = name",
        "fields.rep_range = repRange",
        "fields.rest_seconds = Math.round(rest)",
        "fields.type = type",
        "fields.equipment = equipment",
        "fields.risk_zones = zones",
        "fields[stepsField.field] = steps",
        "fields.notes = notes || null",
    ):
        assert assignment in collect, assignment
    # Both changed fields land in the key the active language resolves to.
    assert "const nameField = configNameField(exercise);" in collect
    assert "if (name !== nameField.value) fields[nameField.field] = name;" in collect
    assert "const stepsField = configStepsField(exercise);" in collect
    assert "if (steps.join(\"\\n\") !== stepsField.value.join(\"\\n\")) fields[stepsField.field] = steps;" in collect
    # The panel's one PATCH never carries the visibility column any more, and
    # the shoulder flag is written only through the complete zone list.
    assert "active" not in collect
    assert "shoulder_safe" not in collect
    assert "configActive" not in APP_JS
    # Clearing the steps is a real change: it sends the empty list.
    assert "const steps = splitSteps(valueOf(\"#config-steps\"));" in collect

    save = _function(APP_JS, "saveCatalogConfig")
    assert save.count("patchExercise(") == 1
    assert "await patchExercise(exercise.id, fields);" in save
    assert 'T("toast.notSaved", { error: err.message })' in _catch_block(save)


def test_pinned_core_panel_offers_no_visibility_control_at_all():
    assert 'const CORE_GROUP_ID = "abs";' in APP_JS
    assert 'const CORE_DEFAULT_SOURCE_ID = "Crunches";' in APP_JS
    pinned = _function(APP_JS, "isPinnedCore")
    assert "exercise.muscle_group_id === CORE_GROUP_ID" in pinned
    assert "exercise.source_id === CORE_DEFAULT_SOURCE_ID" in pinned

    # The disabled chip and its reason live in the actions row only; the panel
    # carries neither the chip nor a second copy of the sentence.
    detail = _function(APP_JS, "catalogDetailHtml")
    assert "detailActions(exercise)" in detail
    assert "catalog-hide-reason" in _function(APP_JS, "detailActions")
    panel = _function(APP_JS, "catalogConfigPanel")
    assert 'disabled aria-disabled="true"' not in panel
    assert "Фіксований слот генератора — вимкнути не можна" not in panel
    # The toggle helper is gone with the control it drove.
    assert "toggleConfigActive" not in APP_JS
    assert "configActiveLabel" not in APP_JS


def test_a_write_refreshes_the_detail_pool_index_and_loaded_rows():
    merge = _function(APP_JS, "mergeExerciseIntoState")
    for target in (
        "state.catalog.detail",
        "state.catalog.pool",
        "state.exerciseIndex",
        "state.workout",
        "state.session",
    ):
        assert target in merge, target
    assert ".set(id, { ...state.exerciseIndex.get(id), ...updated })" in merge
    # A session row's own `id` (the session_exercises row) must survive the merge:
    # the note block, the menu and the completion toggle are keyed by it.
    assert "if (row.exercise_id === id) applyExerciseFields(row, updated);" in merge
    fields = _function(APP_JS, "applyExerciseFields")
    assert "row[key] = updated[key];" in fields
    row_fields = re.search(r"const EXERCISE_ROW_FIELDS = \[(.*?)\];", APP_JS, re.DOTALL)
    assert row_fields, "the shared row field list is missing"
    for key in ("name", "rep_range", "rest_seconds", "shoulder_safe", "notes"):
        assert f'"{key}"' in row_fields.group(1), key

    refresh = _function(APP_JS, "refreshExerciseViews")
    assert "await loadCatalog();" in refresh
    assert "await loadExerciseIndex();" in refresh
    assert "renderCatalogDetail();" in refresh
    assert "renderWorkout();" in refresh
    assert "renderSession();" in refresh


# -------------------------------------------------------------- session note
def test_session_row_renders_the_note_as_a_line_not_a_chip():
    block = _function(APP_JS, "sessionNoteBlock")
    assert 'T("session.noteMine")' in block
    assert "data-session-note-edit" in block
    assert 'T("btn.noteEdit")' in block
    assert 'T("btn.noteAdd")' in block
    assert "data-session-note-input" in block
    assert "data-session-note-save" in block
    assert "data-session-note-cancel" in block
    # No chip: the fixed `.exercise__controls` set stays untouched.
    assert 'class="chip' not in block

    row = _function(APP_JS, "sessionExerciseRow")
    assert "notes: sessionNoteBlock(item)," in row
    # The note closes the row body, below the chips and «Як виконувати».
    card = _function(APP_JS, "exerciseCard")
    assert card.index('class="exercise__controls"') < card.index('${opts.notes || ""}')
    assert card.index('${opts.steps || ""}') < card.index('${opts.notes || ""}')


def test_session_note_save_sends_one_patch_and_repaints_only_the_block():
    save = _function(APP_JS, "saveSessionNote")
    assert "patchExercise(item.exercise_id, { notes: notes || null })" in save
    assert save.count("patchExercise(") == 1
    assert "repaintSessionNote(itemId);" in save
    # Completion flags, the rest trigger, open panels and the order survive.
    assert "renderSession(" not in save
    assert "state.session =" not in save
    assert 'T("toast.notSaved", { error: err.message })' in _catch_block(save)

    cancel = _function(APP_JS, "closeSessionNoteEditor")
    assert "state.sessionNoteEditor = null;" in cancel


# ---------------------------------------------------------------- shell / css
def test_new_collapsibles_bring_their_hidden_companions():
    assert _css_block(".catalog-create").strip() == "margin-top: 10px;"
    assert ".catalog-create[hidden]" not in STYLES_CSS
    assert ".catalog-form,\n.catalog-config {\n  display: flex;" in STYLES_CSS
    assert "margin-top: 10px" in _css_block(".note-block")
    assert "opacity: 0.62" in _css_block(".catalog-card--inactive")


def test_the_settings_panel_keeps_the_block_rhythm_below_its_save_row():
    # The gap lives on the panel, the element that appears and disappears, so
    # the save row never touches «Додати в тренування» and a closed panel adds
    # no band of its own.
    assert ".catalog-config {\n  margin-top: 8px;\n  margin-bottom: 12px;" in STYLES_CSS
    # The retired visibility row leaves no dead rules behind.
    assert ".catalog-config__active" not in STYLES_CSS
    assert ".catalog-config__label" not in STYLES_CSS


def test_the_shell_cache_names_this_change():
    assert 'const CACHE_NAME = "gym-tracker-v78";' in SW_JS
    assert 'id="catalog-create"' in INDEX_HTML
    assert 'id="view-catalog-create"' in INDEX_HTML
