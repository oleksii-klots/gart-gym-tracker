"""Settings → Backup & Restore: the UI contract of `db-backup-and-webp-media`.

Covers §3.1–§3.2 of the change. The static shell is read here; the rendered
wiring (file pick → inspect → preview → cancel vs confirm → import +
localStorage clear + reload, the error path and the export call) is exercised
by the real `static/app.js` under node in `settings_backup_ui.test.js`.

The contract:
- a **Backup & Restore** card inside `#menu-panel-backup`, bilingual (`en` + `uk`),
  action buttons with one leading emoji glyph and the design-table wording;
- Export downloads `GET /api/backup/export` using the dated filename from
  `Content-Disposition` without navigating;
- the hidden file input picks a `.db`, its bytes go to `POST /api/backup/inspect`
  as `application/octet-stream`, and a valid answer opens a comparison preview
  (current vs incoming workouts / exercises / templates / latest session date)
  in the active language;
- Cancel — or a second tap on the Import chip — closes the preview and never
  calls `POST /api/backup/import`;
- Confirm posts the same bytes to `POST /api/backup/import`, clears the stored
  `SESSION_KEY` and every `gymTracker.workoutTimer.*` key, then reloads;
- HTTP 400 shows the localized message, keeps the preview closed (no Confirm)
  and does not reload;
- the conditional preview panel is gated by `hidden` with a
  `[hidden] { display: none; }` companion rule, and the trigger carries
  `aria-expanded`/`aria-pressed` plus the filled `.chip--on` accent.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CASE_SCRIPT = PROJECT_ROOT / "tests" / "settings_backup_ui.test.js"
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
STYLES_CSS = (PROJECT_ROOT / "static" / "styles.css").read_text(encoding="utf-8")
I18N_JS = (PROJECT_ROOT / "static" / "i18n.js").read_text(encoding="utf-8")

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def _run_case(case: str) -> dict:
    result = subprocess.run(["node", str(CASE_SCRIPT), case], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "{}")


def _function(name: str) -> str:
    body = APP_JS.split(f"function {name}(", 1)[1]
    return body.split("\n}\n", 1)[0]


@pytest.fixture()
def shell(client) -> str:
    html = client.get("/").text
    assert html
    return html


@pytest.fixture()
def backup_block(shell) -> str:
    panel = shell.index('id="menu-panel-backup"')
    card = shell.index('id="backup-card"', panel)
    return shell[card : shell.index("</section>", card) + len("</section>")]


# ------------------------------------------------------------- markup hooks
def test_backup_card_lives_in_the_menu_backup_panel_with_the_bilingual_bindings(backup_block, shell):
    card = backup_block
    panel = shell.index('id="menu-panel-backup"')
    assert panel < shell.index('id="backup-card"') < shell.index('id="menu-panel-about"')
    assert 'id="backup-card"' in card
    assert 'id="backup-title" data-i18n="backup.title"' in card
    assert 'data-i18n="backup.hint"' in card
    for button_id, key in (
        ("btn-backup-export", "btn.backupExport"),
        ("btn-backup-import", "btn.backupImport"),
        ("btn-backup-confirm", "btn.backupConfirm"),
        ("btn-backup-cancel", "btn.backupCancel"),
    ):
        match = re.search(rf'<button id="{button_id}"[^>]*>', card)
        assert match, button_id
        assert f'data-i18n="{key}"' in match.group(0), button_id


def test_backup_file_input_accepts_db_mime_and_raw_octet_stream(backup_block):
    match = re.search(r'<input id="backup-file"[^>]*>', backup_block, re.DOTALL)
    assert match, "missing #backup-file"
    tag = " ".join(match.group(0).split())
    assert 'type="file"' in tag
    assert 'accept=".db,application/x-sqlite3,application/octet-stream"' in tag
    assert " hidden" in tag


def test_backup_preview_is_a_hidden_panel_with_an_explicit_display_companion(backup_block):
    assert re.search(r'<div id="backup-preview"[^>]*hidden', backup_block)
    assert '<p id="backup-error" class="backup__error" role="alert" hidden>' in backup_block
    assert re.search(r"\.backup__preview\[hidden\]\s*\{\s*display:\s*none;", STYLES_CSS)
    assert re.search(r"\.backup__error\[hidden\]\s*\{\s*display:\s*none;", STYLES_CSS)
    # The Import chip is the preview's trigger: ARIA + a visible accent fill.
    trigger_match = re.search(r'<button id="btn-backup-import"[^>]*>', backup_block)
    assert trigger_match, "missing #btn-backup-import"
    trigger = trigger_match.group(0)
    assert 'aria-controls="backup-preview"' in trigger
    assert 'aria-expanded="false"' in trigger and 'aria-pressed="false"' in trigger
    assert ".chip--on" in STYLES_CSS


def test_backup_card_uses_existing_design_tokens_and_one_chip_per_row():
    assert ".backup-card" in STYLES_CSS
    block = STYLES_CSS.split(".backup__actions {", 1)[1].split("}", 1)[0]
    # One chip per row: the Ukrainian labels cannot share one 390 px line.
    assert re.search(r"grid-template-columns:\s*minmax\(0, 1fr\);", block)
    assert re.search(r"\.backup__action\s*\{[^}]*white-space:\s*nowrap;", STYLES_CSS)
    # No one-off colour/font: every colour is a documented token.
    card_css = STYLES_CSS.split("/* Settings → Backup & Restore.", 1)[1].split(
        'select, input[type="date"]', 1
    )[0]
    assert "#" not in card_css, "one-off hex colour in the backup card"
    assert "rgba(" not in card_css, "one-off rgba colour in the backup card"
    for size in re.findall(r"font-size:\s*([0-9.]+rem)", card_css):
        assert size in ("0.78rem", "0.82rem"), size


def test_backup_copy_keys_exist_in_both_languages():
    for key in (
        "backup.title",
        "backup.hint",
        "backup.fileAria",
        "btn.backupExport",
        "btn.backupImport",
        "backup.previewTitle",
        "backup.currentLabel",
        "backup.incomingLabel",
        "backup.sessions",
        "backup.exercises",
        "backup.templates",
        "backup.latestSession",
        "backup.noneYet",
        "btn.backupConfirm",
        "btn.backupCancel",
        "backup.exported",
        "backup.restored",
        "backup.exportFailed",
        "backup.importFailed",
        "backup.missingFilename",
        "backup.readFailed",
    ):
        assert I18N_JS.count(f'"{key}":') == 2, key


def test_backup_card_lives_in_the_menu_backup_panel_not_the_workout_screen(shell):
    assert 'id="view-settings"' not in shell
    assert 'id="set-language"' not in shell
    training = shell.index('id="menu-panel-training"')
    save = shell.index('id="btn-save-settings"')
    backup_panel = shell.index('id="menu-panel-backup"')
    card = shell.index('id="backup-card"')
    about_panel = shell.index('id="menu-panel-about"')
    assert training < save < backup_panel < card < about_panel
    workout = shell[shell.index('id="view-workout"') : shell.index('id="view-session"')]
    assert "backup-card" not in workout
    assert "set-max-level" not in workout


# ------------------------------------------------------------ app.js wiring
def test_app_js_wires_every_backup_control_in_wire_events():
    wiring = _function("wireEvents")
    assert 'on("#btn-backup-export", "click", exportBackup)' in wiring
    assert 'on("#btn-backup-import", "click", handleBackupImportClick)' in wiring
    assert 'on("#backup-file", "change", handleBackupFileChange)' in wiring
    assert 'on("#btn-backup-confirm", "click", confirmBackupImport)' in wiring
    assert 'on("#btn-backup-cancel", "click", closeBackupPreview)' in wiring


def test_app_js_inspects_and_imports_the_same_bytes_as_raw_octet_stream():
    post = _function("postBackup")
    assert 'headers: { "Content-Type": "application/octet-stream" }' in post
    assert 'method: "POST"' in post
    inspect = _function("inspectBackupFile")
    assert 'postBackup("/api/backup/inspect", bytes)' in inspect
    assert "state.backup.bytes = bytes;" in inspect
    confirm = _function("confirmBackupImport")
    assert 'postBackup("/api/backup/import", bytes)' in confirm
    assert "clearStaleSessionStorage();" in confirm
    assert "window.location.reload();" in confirm


def test_app_js_clears_the_real_session_and_workout_timer_storage_keys():
    clear = _function("clearStaleSessionStorage")
    assert "localStorage.removeItem(SESSION_KEY);" in clear
    assert "WORKOUT_TIMER_PREFIX" in clear
    assert APP_JS.count('const WORKOUT_TIMER_PREFIX = "gymTracker.workoutTimer.";') == 1
    assert 'const SESSION_KEY = "gymTracker.sessionId";' in APP_JS


def test_backup_preview_labels_repaint_on_language_switch():
    rerender = _function("rerenderForLanguage")
    assert "syncBackupState();" in rerender
    sync = _function("syncBackupState")
    assert 'button.setAttribute("aria-expanded", String(open));' in sync
    assert 'button.setAttribute("aria-pressed", String(open));' in sync
    assert 'button.classList.toggle("chip--on", open);' in sync


def test_export_reads_the_filename_from_content_disposition_and_fails_fast_without_it():
    export = _function("exportBackup")
    assert 'transportFetch("/api/backup/export", { cache: "no-store" })' in export
    assert 'response.headers.get("Content-Disposition")' in export
    assert "link.download = filename;" in export
    assert "link.click();" in export
    parser = _function("backupFilename")
    assert 'throw new Error(T("backup.missingFilename"));' in parser


# --------------------------------------------------- rendered wiring (node)
@needs_node
def test_file_pick_posts_raw_bytes_and_opens_the_preview_with_pressed_state():
    case = _run_case("inspectPreviewEn")
    assert len(case["calls"]) == 1
    call = case["calls"][0]
    assert call["url"] == "/api/backup/inspect"
    assert call["method"] == "POST"
    assert call["headers"] == {"Content-Type": "application/octet-stream"}
    assert call["body"] == [1, 2, 3, 4]
    assert case["previewHidden"] is False
    assert case["ariaExpanded"] == "true"
    assert case["ariaPressed"] == "true"
    assert case["chipOn"] is True
    assert case["errorHidden"] is True
    html = case["compareHtml"]
    assert "Current data" in html and "Backup file" in html
    for label in ("Workouts", "Exercises", "Templates", "Latest workout"):
        assert label in html, label
    assert 'data-backup-metric="sessions_count"' in html
    assert 'data-backup-side="current">3<' in html
    assert 'data-backup-side="incoming">2<' in html
    assert 'data-backup-side="current">2026-12-16<' in html
    assert 'data-backup-side="incoming">2026-12-01<' in html


@needs_node
def test_preview_rows_render_in_the_active_language_and_repaint_on_switch():
    case = _run_case("previewLabelsUk")
    for label in ("Поточні дані", "Файл копії", "Тренування", "Вправи", "Останнє тренування"):
        assert label in case["ukHtml"], label
    assert "Latest workout" not in case["ukHtml"]
    assert "Workouts" not in case["ukHtml"]
    assert "Latest workout" in case["enHtml"]
    assert "Останнє тренування" not in case["enHtml"]
    assert 'data-backup-side="current">None yet<' in case["emptyHtml"]


@needs_node
def test_cancel_and_a_second_tap_close_the_preview_without_calling_import():
    case = _run_case("cancelAndSecondTap")
    assert case["pickerClicksClosed"] == 1
    second = case["afterSecondTap"]
    assert second["previewHidden"] is True
    assert second["ariaExpanded"] == "false"
    assert second["ariaPressed"] == "false"
    assert second["chipOn"] is False
    assert second["pickerClicks"] == 1, "second tap must not reopen the picker"
    assert second["calls"] == ["/api/backup/inspect"]
    cancel = case["afterCancel"]
    assert cancel["previewHidden"] is True
    assert cancel["compareHtml"] == ""
    assert cancel["ariaExpanded"] == "false"
    assert cancel["chipOn"] is False
    assert cancel["stateBytes"] is None
    assert "/api/backup/import" not in cancel["calls"]


@needs_node
def test_confirm_posts_the_same_bytes_clears_local_storage_and_reloads():
    case = _run_case("confirmImportsClearsStorageAndReloads")
    assert [call["url"] for call in case["calls"]] == ["/api/backup/inspect", "/api/backup/import"]
    inspect_call, import_call = case["calls"]
    assert inspect_call["body"] == import_call["body"] == [10, 20, 30, 40]
    assert import_call["method"] == "POST"
    assert import_call["headers"] == {"Content-Type": "application/octet-stream"}
    assert case["storage"] == {"gymTracker.lang": "en", "unrelated": "keep"}
    assert "gymTracker.sessionId" not in case["storage"]
    assert not any(key.startswith("gymTracker.workoutTimer.") for key in case["storage"])
    assert case["reloads"] == 1
    assert case["toast"] == "Backup restored"


@needs_node
def test_inspect_error_shows_the_localized_message_with_no_confirm_and_no_reload():
    case = _run_case("inspectErrorShowsLocalizedDetail")
    assert case["errorHidden"] is False
    assert case["errorText"] == "The uploaded file is not a SQLite database"
    assert case["previewHidden"] is True, "no Confirm button may be visible after an error"
    assert case["compareHtml"] == ""
    assert case["ariaExpanded"] == "false"
    assert case["chipOn"] is False
    assert case["statePreview"] is None
    assert case["calls"] == ["/api/backup/inspect"]
    assert case["reloads"] == 0


@needs_node
def test_import_error_shows_the_localized_message_and_preserves_storage():
    case = _run_case("importErrorKeepsData")
    assert case["errorHidden"] is False
    assert case["errorText"] == "Завантажений файл не є базою даних SQLite"
    assert case["previewHidden"] is True
    assert case["confirmDisabled"] is False
    assert case["reloads"] == 0
    assert case["storage"] == {"gymTracker.lang": "uk", "gymTracker.sessionId": "7"}
    assert case["calls"] == ["/api/backup/inspect", "/api/backup/import"]


@needs_node
def test_export_fetches_the_dated_attachment_and_downloads_it_without_navigating():
    case = _run_case("exportDownloadsDatedFile")
    assert case["calls"] == [{
        "url": "/api/backup/export",
        "method": "GET",
        "headers": {},
        "cache": "no-store",
        "body": None,
    }]
    anchor = case["anchor"]
    assert anchor["download"] == "gym-tracker-backup-2026-12-16.db"
    assert anchor["href"].startswith("blob:")
    assert anchor["rel"] == "noopener"
    assert anchor["clicks"] == 1
    assert anchor["removed"] is True
    assert case["toast"] == "Backup downloaded"


@needs_node
def test_export_failure_surfaces_the_localized_toast_and_never_clicks_an_anchor():
    case = _run_case("exportFailureToasts")
    assert case["toast"] == "Не вдалося експортувати копію: boom"
    assert case["anchor"] is False
