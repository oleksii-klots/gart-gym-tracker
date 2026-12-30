"""App bottom-sheet menu contract (app-menu-sheet §1–§4.2).

Static shell/CSS/i18n/wiring assertions for the approved variant A2: the header
`#app-menu-btn` trigger replaces the language switch, the moved settings/AI/
backup blocks live in their subpages with all IDs intact, the menu footer
carries version + live connection status + the only EN | UK switch, About has
the bilingual attribution copy, `.app-footer` and the static offline claim are
gone, and the shell cache is v55. The rendered open/close/focus/status/update/
install behavior is exercised by `tests/app_menu.test.js` under node (and by
`test_node_menu_contract_suite_passes` below so pytest covers it too).
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
INDEX_HTML = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
STYLES_CSS = (PROJECT_ROOT / "static" / "styles.css").read_text(encoding="utf-8")
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
I18N_JS = (PROJECT_ROOT / "static" / "i18n.js").read_text(encoding="utf-8")
SW_JS = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")
CASE_SCRIPT = PROJECT_ROOT / "tests" / "app_menu.test.js"
GITHUB_URL = "https://github.com/oleksii-klots/gart-gym-tracker"

MENU_KEYS = (
    "menu.open",
    "menu.close",
    "menu.back",
    "menu.title",
    "menu.training",
    "menu.trainingHint",
    "menu.ai",
    "menu.aiHintOn",
    "menu.aiHintOff",
    "menu.backup",
    "menu.backupHint",
    "menu.updates",
    "menu.updatesHint",
    "menu.updatesHintOffline",
    "menu.install",
    "menu.installHint",
    "menu.about",
    "menu.aboutHint",
    "menu.online",
    "menu.offline",
    "menu.updateOffline",
    "menu.updateAvailable",
    "menu.updateLatest",
    "menu.updateUnavailable",
    "menu.aboutDesc",
    "menu.aboutPrivacy",
    "menu.aboutOffline",
    "menu.aboutLicense",
    "menu.aboutData",
    "menu.aboutSource",
)


def _function(name: str) -> str:
    match = re.search(rf"(?:async )?function {name}\(.*?\) \{{(.*?)\n\}}", APP_JS, re.DOTALL)
    assert match, f"missing function {name}()"
    return match.group(1)


def _block(markup: str, open_marker: str, close_marker: str) -> str:
    start = markup.index(open_marker)
    return markup[start : markup.index(close_marker, start) + len(close_marker)]


# ----------------------------------------------------------- header trigger
def test_header_carries_a_menu_trigger_instead_of_the_language_toggle():
    header = _block(INDEX_HTML, '<header class="app-header">', "</header>")
    assert 'class="app-header__brand"' in header
    assert 'class="app-header__logo"' in header
    assert '<h1 data-i18n="app.title">GART</h1>' in header
    assert 'class="brand-ecg"' in header
    assert 'id="header-meta"' in header
    tools = _block(header, '<div class="app-header__tools">', "</div>")
    assert "lang-toggle" not in tools
    assert 'id="app-menu-btn"' in tools
    trigger = re.search(r'<button id="app-menu-btn"[^>]*>', tools).group(0)
    for attr in (
        'type="button"',
        'class="app-menu-btn"',
        'aria-label="Меню"',
        'data-i18n-aria="menu.open"',
        'aria-haspopup="dialog"',
        'aria-controls="app-menu"',
        'aria-expanded="false"',
    ):
        assert attr in trigger, attr
    assert tools.index('id="header-meta"') < tools.index('id="app-menu-btn"')
    assert "<svg" in tools and "<path" in tools


# ---------------------------------------------------------------- menu markup
def test_menu_overlay_has_dialog_shell_rows_and_subpages_in_order():
    root = re.search(r'<div id="app-menu"[^>]*>', INDEX_HTML).group(0)
    for attr in (
        'class="app-menu"',
        'hidden',
        'role="dialog"',
        'aria-modal="true"',
        'aria-labelledby="app-menu-title"',
    ):
        assert attr in root, attr
    for node_id in (
        "app-menu-scrim",
        "app-menu-sheet",
        "app-menu-title",
        "app-menu-close",
        "app-menu-main",
        "app-menu-foot",
        "app-version",
        "app-menu-conn",
        "app-menu-conn-label",
    ):
        assert f'id="{node_id}"' in INDEX_HTML, node_id
    assert 'class="app-menu__body"' in INDEX_HTML
    assert 'id="app-menu-sheet" class="app-menu__sheet" tabindex="-1"' in INDEX_HTML
    assert '<div class="app-menu__grabber"' in INDEX_HTML
    # The body wrapper holds the main list and all four panels; footer is pinned after it.
    body_start = INDEX_HTML.index('class="app-menu__body"')
    foot_start = INDEX_HTML.index('id="app-menu-foot"')
    assert body_start < INDEX_HTML.index('id="app-menu-main"') < foot_start
    for panel in ("training", "ai", "backup", "about"):
        panel_start = INDEX_HTML.index(f'id="menu-panel-{panel}"')
        assert body_start < panel_start < foot_start
        tag = re.search(rf'<section id="menu-panel-{panel}"[^>]*>', INDEX_HTML).group(0)
        assert " hidden" in tag, panel
        assert f'id="menu-back-{panel}"' in INDEX_HTML
        back = re.search(rf'<button id="menu-back-{panel}"[^>]*>', INDEX_HTML).group(0)
        assert 'class="app-menu__back"' in back
        assert 'data-i18n-aria="menu.back"' in back

    main = _block(INDEX_HTML, 'id="app-menu-main"', '<section id="menu-panel-training"')
    rows = re.findall(r'<button id="(menu-row-[a-z]+)"', main)
    assert rows == [
        "menu-row-training",
        "menu-row-ai",
        "menu-row-backup",
        "menu-row-updates",
        "menu-row-install",
        "menu-row-about",
    ]
    for row_id in rows:
        row = re.search(rf'<button id="{row_id}"[^>]*>(.*?)</button>', main, re.DOTALL).group(1)
        assert row.count("<svg") >= 1, row_id
        assert "app-menu__row-icon" in row and "app-menu__row-label" in row
        assert "app-menu__row-hint" in row
        assert not re.search(r"[\U0001F300-\U0001FAFF]", row), row_id
    for row_id, datakey in (
        ("menu-row-training", 'data-menu-panel="training"'),
        ("menu-row-ai", 'data-menu-panel="ai"'),
        ("menu-row-backup", 'data-menu-panel="backup"'),
        ("menu-row-about", 'data-menu-panel="about"'),
        ("menu-row-updates", 'data-menu-action="updates"'),
        ("menu-row-install", 'data-menu-action="install"'),
    ):
        tag = re.search(rf'<button id="{row_id}"[^>]*>', main).group(0)
        assert datakey in tag, row_id
    assert re.search(r'<button id="menu-row-ai"[^>]*\bhidden\b', main)
    assert re.search(r'<button id="menu-row-install"[^>]*\bhidden\b', main)
    # Dynamic hints have stable IDs; static hints bind to the dictionary.
    assert 'id="menu-training-hint"' in main
    assert 'id="menu-ai-hint"' in main
    assert 'id="menu-updates-hint"' in main and 'data-i18n="menu.updatesHint"' in main


def test_footer_carries_version_connection_status_and_the_only_language_switch():
    footer_start = INDEX_HTML.index('id="app-menu-foot"')
    footer = INDEX_HTML[footer_start : INDEX_HTML.index('id="toast"', footer_start)]
    assert "GART · " in footer
    assert 'id="app-version"' in footer
    conn = re.search(r'<span id="app-menu-conn"[^>]*>', footer).group(0)
    assert 'role="status"' in conn and 'aria-live="polite"' in conn
    assert 'class="app-menu__conn-dot"' in footer
    assert 'id="app-menu-conn-label"' in footer
    lang = re.search(r'<div class="lang-toggle app-menu__lang"[^>]*>.*?</div>', footer, re.DOTALL)
    assert lang, "menu footer language toggle is missing"
    assert 'role="group"' in lang.group(0)
    assert 'data-i18n-aria="app.language"' in lang.group(0)
    assert re.findall(r'data-lang="(en|uk)"', lang.group(0)) == ["en", "uk"]
    # The menu footer is the only language control anywhere in the shell.
    assert re.findall(r'class="lang-toggle(?:\s|")', INDEX_HTML) == ['class="lang-toggle ']
    assert INDEX_HTML.count("lang-toggle__btn") == 2
    assert 'id="set-language"' not in INDEX_HTML
    assert 'class="app-footer"' not in INDEX_HTML
    assert "<footer" not in INDEX_HTML.lower()
    assert "100% офлайн" not in INDEX_HTML and "100% offline" not in INDEX_HTML
    assert 'data-i18n="footer.version"' not in INDEX_HTML


# ------------------------------------------------------------ moved isles
def test_workout_screen_no_longer_renders_view_settings_or_moved_cards():
    workout = _block(INDEX_HTML, 'id="view-workout"', 'id="view-session"')
    for gone in (
        'id="view-settings"',
        "<details",
        'id="set-max-level"',
        'id="set-count"',
        'id="set-compound-min"',
        'id="set-rotation"',
        'id="set-repeats"',
        'id="set-language"',
        'id="btn-save-settings"',
        'id="backup-card"',
        'id="ai-byok-card"',
        'settings__grid',
    ):
        assert gone not in workout, gone


def test_training_panel_carries_the_five_selects_and_save_without_a_language_select():
    training = _block(INDEX_HTML, 'id="menu-panel-training"', '<section id="menu-panel-ai"')
    for select_id in ("set-max-level", "set-count", "set-compound-min", "set-rotation", "set-repeats"):
        assert f'id="{select_id}"' in training, select_id
    assert 'id="btn-save-settings"' in training
    assert 'data-i18n="btn.saveSettings"' in training
    assert "settings__grid" in training
    assert 'id="set-language"' not in training
    assert 'data-i18n="menu.training"' in training
    assert 'id="menu-back-training"' in training


def test_ai_panel_holds_the_hidden_local_only_byok_card():
    ai = _block(INDEX_HTML, 'id="menu-panel-ai"', '<section id="menu-panel-backup"')
    assert 'id="ai-byok-card"' in ai
    assert re.search(r'<section id="ai-byok-card"[^>]*\bhidden\b', ai)
    for node_id in (
        "ai-provider",
        "ai-base-url",
        "ai-model",
        "ai-api-key",
        "btn-ai-toggle",
        "ai-byok-panel",
        "ai-byok-error",
        "btn-ai-save",
        "btn-ai-clear",
    ):
        assert f'id="{node_id}"' in ai, node_id


def test_backup_panel_holds_the_backup_card_with_its_flow_ids():
    backup = _block(INDEX_HTML, 'id="menu-panel-backup"', '<section id="menu-panel-about"')
    assert 'id="backup-card"' in backup
    for node_id in (
        "backup-title",
        "btn-backup-export",
        "btn-backup-import",
        "backup-file",
        "backup-error",
        "backup-preview",
        "backup-compare",
        "btn-backup-confirm",
        "btn-backup-cancel",
    ):
        assert f'id="{node_id}"' in backup, node_id


def test_about_panel_carries_bilingual_copy_license_attribution_and_github_link():
    start = INDEX_HTML.index('id="menu-panel-about"')
    about = INDEX_HTML[start : INDEX_HTML.index('id="app-menu-foot"', start)]
    assert "MIT License" in about
    assert "free-exercise-db" in about
    assert f'href="{GITHUB_URL}"' in about
    link = re.search(rf'<a class="app-menu__link" href="{re.escape(GITHUB_URL)}"[^>]*>(.*?)</a>', about)
    assert link, "GitHub attribution link is missing"
    tag = re.search(r'<a class="app-menu__link"[^>]*>', about).group(0)
    assert 'target="_blank"' in tag and 'rel="noopener noreferrer"' in tag
    assert "GitHub" in link.group(1)
    for key in ("menu.aboutDesc", "menu.aboutPrivacy", "menu.aboutOffline", "menu.aboutLicense", "menu.aboutData", "menu.aboutSource"):
        assert f'data-i18n="{key}"' in about, key


# --------------------------------------------------------------- i18n keys
def test_every_menu_key_exists_in_both_dictionaries():
    for key in MENU_KEYS:
        assert I18N_JS.count(f'"{key}":') == 2, key
    for key in ("menu.updateOffline", "menu.updateAvailable", "menu.updateLatest", "menu.updateUnavailable", "menu.offline", "menu.online"):
        match = re.search(rf'"{re.escape(key)}": "([^"]+)"', I18N_JS)
        assert match, key
    assert "menu.updateUnsupported" not in I18N_JS
    assert "menu.updateUnsupported" not in APP_JS


# ---------------------------------------------------------------------- css
def test_menu_css_uses_tokens_companion_hidden_rules_and_stacks_between_tabbar_and_toast():
    assert ".app-footer" not in STYLES_CSS
    assert ".app-menu {" in STYLES_CSS
    assert ".app-menu[hidden] { display: none; }" in STYLES_CSS
    assert ".app-menu__list[hidden] { display: none; }" in STYLES_CSS
    assert ".app-menu__row[hidden] { display: none; }" in STYLES_CSS
    assert ".app-menu__panel[hidden] { display: none; }" in STYLES_CSS
    assert "body.is-app-menu-open { overflow: hidden; }" in STYLES_CSS
    assert "max-height: 92dvh;" in STYLES_CSS
    assert "border-radius: 20px 20px 0 0;" in STYLES_CSS
    assert ".app-menu-btn[aria-expanded=\"true\"]" in STYLES_CSS
    assert 'background: rgba(34, 211, 238, 0.18);' in STYLES_CSS
    assert 'border-color: rgba(34, 211, 238, 0.55);' in STYLES_CSS
    assert ".app-menu__conn--offline .app-menu__conn-dot" in STYLES_CSS
    assert "border: 1.5px solid var(--warn);" in STYLES_CSS
    assert "background: var(--good);" in STYLES_CSS

    def z_index(selector: str) -> int:
        block = re.search(rf"{re.escape(selector)}\s*\{{([^}}]*)\}}", STYLES_CSS, re.DOTALL)
        assert block, selector
        return int(re.search(r"z-index:\s*(\d+);", block.group(1)).group(1))

    assert z_index(".tabbar") < z_index(".app-menu") < z_index(".toast")
    assert z_index(".app-menu") < z_index(".update-banner")


# --------------------------------------------------------------- app.js
def test_app_js_implements_menu_state_helpers_wiring_and_status_updates():
    for name in (
        "openAppMenu",
        "closeAppMenu",
        "showMenuPanel",
        "syncAppMenuUi",
        "openMenuSubpage",
        "updateMenuConnection",
        "updateMenuSummaries",
        "syncAppMenuRows",
        "checkForUpdatesFromMenu",
        "handleBeforeInstallPrompt",
        "initInstallPrompt",
        "handleInstallFromMenu",
    ):
        assert f"function {name}(" in APP_JS, name

    wiring = _function("wireEvents")
    for snippet in (
        'on("#app-menu-btn", "click", openAppMenu)',
        'on("#app-menu-close", "click", closeAppMenu)',
        'on("#app-menu-scrim", "click", closeAppMenu)',
        'on("#menu-row-training", "click"',
        'on("#menu-row-ai", "click"',
        'on("#menu-row-backup", "click"',
        'on("#menu-row-about", "click"',
        'on("#menu-row-updates", "click"',
        'on("#menu-row-install", "click"',
        'window.addEventListener("online", updateMenuConnection)',
        'window.addEventListener("offline", updateMenuConnection)',
    ):
        assert snippet in wiring, snippet
    assert '#set-language' not in APP_JS
    assert '$$(".lang-toggle__btn")' in wiring

    keydown = APP_JS[APP_JS.index('document.addEventListener("keydown"') :]
    assert "event.key === \"Escape\" && state.appMenu" in keydown
    assert "closeAppMenu();" in keydown

    rerender = _function("rerenderForLanguage")
    for call in ("updateMenuSummaries();", "updateMenuConnection();", "syncAppMenuRows();"):
        assert call in rerender, call

    assert 'T("menu.trainingHint"' in _function("updateMenuSummaries")
    assert 'T(state.ai && state.ai.enabled ? "menu.aiHintOn" : "menu.aiHintOff")' in _function("updateMenuSummaries")
    assert "app-menu__conn--offline" in _function("updateMenuConnection")
    assert "navigator.onLine !== false" in _function("updateMenuConnection")
    assert 'T(online ? "menu.online" : "menu.offline")' in _function("updateMenuConnection")
    assert 'T(online ? "menu.updatesHint" : "menu.updatesHintOffline")' in _function("updateMenuConnection")

    check = _function("checkForUpdatesFromMenu")
    assert 'toast(T("menu.updateOffline"), true)' in check
    assert 'api("/api/version", { cache: "no-store" })' in check
    assert "state.version" in check
    assert "runningBuildVersion()" in check
    assert "applyUpdateStatus(latest)" in check
    assert 'toast(T("menu.updateAvailable"))' in check
    assert 'toast(T("menu.updateLatest"))' in check
    assert 'toast(T("menu.updateUnavailable"), true)' in check
    assert "registration.update()" not in check
    assert "waiting" not in check and "installing" not in check
    assert "location.reload" not in check

    install = _function("handleInstallFromMenu")
    assert "deferredInstallPrompt" in install and "promptEvent.prompt()" in install
    assert "revealInstallTip()" in install
    assert 'addEventListener("beforeinstallprompt", handleBeforeInstallPrompt)' in _function("initInstallPrompt")
    tail = APP_JS.rsplit('document.addEventListener("DOMContentLoaded", boot);', 1)[0]
    assert "initInstallPrompt();" in tail

    load_version = _function("loadVersion")
    assert "/api/version" in load_version and "#app-version" in load_version
    assert "state.version" in load_version
    assert "runningBuildVersion()" in load_version
    assert "applyUpdateStatus" in load_version

    # Opening the menu must never trigger a render or reload.
    for name in ("openAppMenu", "closeAppMenu", "showMenuPanel", "syncAppMenuUi"):
        body = _function(name)
        assert "renderWorkout" not in body and "location.reload" not in body, name


def test_update_check_fetches_version_fresh_and_compares_with_running_build_version():
    load_version = _function("loadVersion")
    assert "state.version = null" in load_version
    assert "state.version = data" in load_version
    assert "runningBuildVersion()" in load_version
    assert "applyUpdateStatus(data.version)" in load_version

    check = _function("checkForUpdatesFromMenu")
    assert 'api("/api/version", { cache: "no-store" })' in check
    version_pos = check.index('api("/api/version"')
    compare_pos = check.index("latest !== reference")
    running_pos = check.index("runningBuildVersion()")
    assert version_pos < compare_pos
    assert running_pos < compare_pos
    assert "applyUpdateStatus(latest)" in check
    assert "registration.update()" not in check
    assert "waiting" not in check and "installing" not in check
    assert "menu.updateUnsupported" not in check
    assert "location.reload" not in check


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_node_menu_contract_suite_passes():
    result = subprocess.run(["node", "--test", str(CASE_SCRIPT)], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
