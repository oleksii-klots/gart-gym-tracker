"""Offline-browser-runtime §3 + §5.2: local-runtime phone UX and BYOK AI Settings.

Covers the local-only UI contract of `offline-browser-runtime`:
- a bilingual startup splash hidden by default in the shell (with a
  `[hidden] { display: none; }` companion) and revealed/hidden by `app.js`
  from the worker's boot-progress/ready events only in local mode;
- a bilingual dismissible "Add to Home Screen" tip whose iOS copy names
  Share → Add to Home Screen and protects saved history, persisted under
  `gymTracker.installTipDismissed`, hidden in Docker and standalone mode;
- a local-mode-only collapsible BYOK AI Settings card (`aria-expanded` /
  `aria-pressed` + `.chip--on`) with `.field` inputs, a password-type API key,
  Save/Clear action buttons carrying one leading glyph, and a CORS note; its
  credentials live only in `localStorage` `gymTracker.localAiConfig` and are
  forwarded to the worker via `set-ai-config` (never leaked into status
  payloads, toasts or console output).

The static shell/CSS/copy is read here; the rendered local-vs-Docker gating,
splash lifecycle, banner dismissal and BYOK storage/sync flows are exercised
by the real `static/app.js` under node in `offline_runtime_ui.test.js`.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CASE_SCRIPT = PROJECT_ROOT / "tests" / "offline_runtime_ui.test.js"
INDEX_HTML = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
STYLES_CSS = (PROJECT_ROOT / "static" / "styles.css").read_text(encoding="utf-8")
I18N_JS = (PROJECT_ROOT / "static" / "i18n.js").read_text(encoding="utf-8")
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
SW_JS = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

SPLASH_KEYS = (
    "splash.loading",
    "splash.ready",
    "splash.failed",
)

INSTALL_KEYS = (
    "install.tip",
    "install.tipIos",
    "btn.installDismiss",
)

BYOK_KEYS = (
    "ai.title",
    "ai.hint",
    "btn.aiConfigure",
    "ai.provider",
    "ai.providerPlaceholder",
    "ai.baseUrl",
    "ai.baseUrlPlaceholder",
    "ai.model",
    "ai.modelPlaceholder",
    "ai.apiKey",
    "ai.apiKeyPlaceholder",
    "ai.corsNote",
    "btn.aiSave",
    "btn.aiClear",
    "ai.saved",
    "ai.cleared",
    "ai.incomplete",
    "ai.notEnabled",
    "ai.notEnabledUnknown",
    "ai.storageFailed",
    "ai.syncFailed",
)

GLYPHS = "✨🪄💾↩️🏋️➕📌🖼️📋💡🔁▶️⏸️↺⏳😌🙂😣😫📝⏹✕📊🎯🛡️🔀💬🔄🗑👁️🤖✔️🚫♻️📥⚙️🌐✅"
GLYPH_RE = re.compile(
    "[" + "".join(re.escape(ch) for ch in GLYPHS if not ch.isascii() and ch != "\ufe0f") + "]"
)


def _run_case(case: str, env: dict | None = None) -> dict:
    full_env = None
    if env:
        import os

        full_env = dict(os.environ)
        full_env.update(env)
    result = subprocess.run(["node", str(CASE_SCRIPT), case], capture_output=True, text=True, env=full_env)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout or "{}")


def _function(name: str) -> str:
    body = APP_JS.split(f"function {name}(", 1)[1]
    return body.split("\n}\n", 1)[0]


def _button_text(html: str, button_id: str) -> str:
    match = re.search(rf'<button id="{re.escape(button_id)}"[^>]*>(.*?)</button>', html, re.DOTALL)
    assert match, f"missing button #{button_id}"
    text = re.sub(r"<[^>]+>", "", match.group(1))
    return " ".join(text.split())


def _glyph_count(label: str) -> int:
    return len(GLYPH_RE.findall(label))


def _leading_tokens(label: str) -> tuple[str, str]:
    match = re.match(r"^(\S+)\s+(\S[\s\S]*)$", label)
    assert match, f"label has no leading glyph token plus text: {label!r}"
    return match.group(1), match.group(2)


@pytest.fixture()
def shell(client) -> str:
    html = client.get("/").text
    assert html
    return html


@pytest.fixture()
def ai_panel(shell) -> str:
    start = shell.index('id="menu-panel-ai"')
    return shell[start : shell.index('id="menu-panel-backup"', start)]


@pytest.fixture()
def byok_block(ai_panel) -> str:
    start = ai_panel.index('<section id="ai-byok-card"')
    return ai_panel[start:]


# ------------------------------------------------------------- splash markup
def test_splash_markup_is_hidden_by_default_with_a_display_none_companion(shell):
    match = re.search(r'<div id="offline-splash"[^>]*>', shell)
    assert match, "missing #offline-splash"
    tag = " ".join(match.group(0).split())
    assert 'class="splash"' in tag
    assert 'role="status"' in tag
    assert " hidden" in tag, "splash must be hidden by default (Docker never shows it)"
    assert 'data-i18n="app.title"' in shell
    assert 'id="offline-splash-progress"' in shell
    assert 'id="offline-splash-bar"' in shell
    assert 'id="offline-splash-pct"' in shell
    assert 'id="offline-splash-status"' in shell
    assert 'data-i18n="splash.loading"' in shell
    assert 'data-i18n="splash.hint"' not in shell, "splash must stay minimal without technical server hints"
    assert re.search(r"\.splash\[hidden\]\s*\{\s*display:\s*none;", STYLES_CSS)
    # Static shell never loads the local runtime/worker itself.
    assert "local-runtime.js" not in shell
    assert "local-worker.js" not in shell


def test_splash_copy_keys_exist_in_both_languages():
    for key in SPLASH_KEYS:
        assert I18N_JS.count(f'"{key}":') == 2, key
    assert '"splash.loading": "Loading…"' in I18N_JS
    assert '"splash.loading": "Завантаження…"' in I18N_JS
    # Technical runtime/server jargon must not be exposed on the splash screen.
    for forbidden in ("splash.hint", "splash.loadingRuntime", "splash.loadingPackages", "Python runtime", "no server needed"):
        assert forbidden not in I18N_JS, forbidden


# ------------------------------------------------------- install tip markup/copy
def test_install_tip_is_hidden_by_default_bilingual_and_dismissible(shell):
    match = re.search(r'<aside id="install-tip"[^>]*>', shell)
    assert match, "missing #install-tip"
    tag = " ".join(match.group(0).split())
    assert 'class="install-tip"' in tag
    assert " hidden" in tag, "banner must be hidden by default; JS reveals it in local mobile mode"
    assert 'id="install-tip-text"' in shell
    assert 'id="btn-install-dismiss"' in shell
    assert 'data-i18n="btn.installDismiss"' in shell
    assert re.search(r"\.install-tip\[hidden\]\s*\{\s*display:\s*none;", STYLES_CSS)
    for key in INSTALL_KEYS:
        assert I18N_JS.count(f'"{key}":') == 2, key
    assert "gymTracker.installTipDismissed" in APP_JS
    assert "localStorage.setItem(INSTALL_TIP_KEY" in APP_JS


def test_install_tip_ios_copy_warns_that_home_screen_protects_history():
    assert (
        '"install.tipIos": "On iPhone, install via Share → Add to Home Screen '
        'so Safari does not clear your saved workout history."'
    ) in I18N_JS
    assert "«Поділитися»" in I18N_JS
    assert "«Домівка»" in I18N_JS
    assert "історію тренувань" in I18N_JS
    # The generic copy (non-iOS) is also bilingual and names Home Screen.
    assert '"install.tip": "Add this app to your Home Screen' in I18N_JS
    assert '"install.tip": "Додайте застосунок на екран «Домівка»' in I18N_JS


# ------------------------------------------------------- BYOK card markup/CSS
def test_byok_card_lives_in_the_ai_panel_hidden_with_field_wrappers(byok_block, shell):
    assert 'id="ai-byok-card"' in byok_block
    card = re.search(r'<section id="ai-byok-card"[^>]*>', byok_block)
    assert card, "missing #ai-byok-card"
    tag = " ".join(card.group(0).split())
    assert 'class="card ai-card"' in tag
    assert " hidden" in tag, "Docker mode must never show the BYOK card"
    ai_panel = shell.index('id="menu-panel-ai"')
    backup_panel = shell.index('id="menu-panel-backup"')
    assert ai_panel < shell.index('id="ai-byok-card"') < backup_panel
    assert 'data-i18n="ai.title"' in byok_block
    assert 'data-i18n="ai.hint"' in byok_block

    fields = (
        ("ai-provider", "text", "ai.provider", "ai.providerPlaceholder"),
        ("ai-base-url", "url", "ai.baseUrl", "ai.baseUrlPlaceholder"),
        ("ai-model", "text", "ai.model", "ai.modelPlaceholder"),
        ("ai-api-key", "password", "ai.apiKey", "ai.apiKeyPlaceholder"),
    )
    for input_id, input_type, label_key, placeholder_key in fields:
        label = re.search(rf'<label class="field" for="{input_id}">(.*?)</label>', byok_block, re.DOTALL)
        assert label, f"missing .field wrapper label for #{input_id}"
        inner = label.group(1)
        assert f'data-i18n="{label_key}"' in inner
        assert f'id="{input_id}"' in inner
        assert f'type="{input_type}"' in inner
        assert f'data-i18n-placeholder="{placeholder_key}"' in inner
    api_key_tag = re.search(r'<input id="ai-api-key"[^>]*>', byok_block).group(0)
    assert 'type="password"' in api_key_tag
    assert "value=" not in api_key_tag, "the API key must never be embedded in the shell markup"
    assert "autocomplete=\"off\"" in api_key_tag
    assert 'data-i18n="ai.corsNote"' in byok_block
    assert "CORS" in I18N_JS


def test_byok_card_uses_existing_tokens_and_hidden_companions():
    css = STYLES_CSS.split("/* Local offline runtime shell:", 1)[1].split(
        "/* Settings → Backup & Restore.", 1
    )[0]
    for selector in (
        r"\.splash\[hidden\]\s*\{\s*display:\s*none;",
        r"\.install-tip\[hidden\]\s*\{\s*display:\s*none;",
        r"\.ai-card\[hidden\]\s*\{\s*display:\s*none;",
        r"\.ai-card__panel\[hidden\]\s*\{\s*display:\s*none;",
        r"\.ai-card__error\[hidden\]\s*\{\s*display:\s*none;",
    ):
        assert re.search(selector, css), selector
    # No one-off colours or font sizes: existing tokens/scale only.
    assert "#" not in css, "one-off hex colour in the local-runtime shell CSS"
    assert "rgba(" not in css, "one-off rgba colour in the local-runtime shell CSS"
    for size in re.findall(r"font-size:\s*([0-9.]+rem)", css):
        assert size in ("0.78rem", "0.82rem", "0.85rem"), size
    for token in ("var(--bg)", "var(--surface-2)", "var(--accent)", "var(--muted)", "var(--danger)", "var(--radius)"):
        assert token in css, token


def test_byok_collapsible_trigger_and_action_buttons_follow_glyph_and_aria_rules(byok_block):
    toggle = re.search(r'<button id="btn-ai-toggle"[^>]*>', byok_block).group(0)
    assert 'class="chip"' in toggle
    assert 'aria-expanded="false"' in toggle
    assert 'aria-pressed="false"' in toggle
    assert 'aria-controls="ai-byok-panel"' in toggle
    assert 'data-i18n="btn.aiConfigure"' in toggle
    assert re.search(r'<div id="ai-byok-panel"[^>]*hidden', byok_block)
    assert ".chip--on" in STYLES_CSS
    assert '.chip[aria-expanded="true"]' in STYLES_CSS
    assert re.search(r"\.chip--on\s*\{[^}]*background:\s*rgba\(34,\s*211,\s*238,\s*0\.14\)", STYLES_CSS)

    for button_id, key, expected in (
        ("btn-ai-toggle", "btn.aiConfigure", "⚙️ Налаштувати AI-тренера"),
        ("btn-ai-save", "btn.aiSave", "💾 Зберегти"),
        ("btn-ai-clear", "btn.aiClear", "🗑 Очистити"),
        ("btn-install-dismiss", "btn.installDismiss", "✕ Закрити"),
    ):
        html = INDEX_HTML
        tag = re.search(rf'<button id="{button_id}"[^>]*>', html).group(0)
        assert f'data-i18n="{key}"' in tag, button_id
        label = _button_text(html, button_id)
        assert label == expected, button_id
        assert _glyph_count(label) == 1, label
        assert not label.startswith(("+", "-", "*", ">")), label
        token, rest = _leading_tokens(label)
        assert _glyph_count(token) == 1, label
        assert rest[0].isalpha(), label
    for name in re.findall(r'aria-label="([^"]*)"', byok_block):
        assert _glyph_count(name) == 0, name


def test_byok_copy_keys_exist_in_both_languages():
    for key in BYOK_KEYS:
        assert I18N_JS.count(f'"{key}":') == 2, key
    # Provider/base URL/model/API key labels, save/clear, toasts and CORS note
    # each carry a non-empty value in both dictionaries (parity is enforced by
    # tests/i18n.test.js; these pin the new keys' presence).
    for key in ("ai.title", "ai.provider", "ai.baseUrl", "ai.model", "ai.apiKey", "ai.corsNote", "ai.saved", "ai.cleared"):
        assert re.search(rf'"{re.escape(key)}": "[^"]+"', I18N_JS), key


def test_local_shell_copy_is_bilingual_and_cors_note_is_explicit():
    assert '"ai.corsNote": "Some third-party AI endpoints block browser requests (CORS).' in I18N_JS
    assert '"ai.corsNote": "Деякі сторонні AI-сервіси блокують запити з браузера (CORS).' in I18N_JS
    assert '"ai.saved": "AI coach settings saved"' in I18N_JS
    assert '"ai.saved": "Налаштування AI-тренера збережено"' in I18N_JS
    assert '"ai.cleared": "AI coach settings cleared"' in I18N_JS
    assert '"ai.cleared": "Налаштування AI-тренера очищено"' in I18N_JS


# ---------------------------------------------------------------- app.js wiring
def test_app_js_gates_splash_install_tip_and_byok_card_to_local_mode():
    splash = _function("initLocalSplash")
    assert "if (!isLocalOfflineMode()) return;" in splash
    assert "runtime.onProgress" in splash
    assert "hideLocalSplash()" in splash
    assert "splash.failed" in splash

    tip = _function("renderInstallTip")
    assert "if (!local) {" in tip
    assert "banner.hidden = true;" in tip
    assert "installTipEligible" in tip
    assert "isStandaloneDisplay(window, navigator)" in tip
    assert "isMobileBrowser(window, navigator)" in tip
    assert 'T("install.tipIos")' in tip
    assert "INSTALL_TIP_KEY" in tip
    dismiss = _function("dismissInstallTip")
    assert "if (!isLocalOfflineMode()) return;" in dismiss
    assert "localStorage.setItem(INSTALL_TIP_KEY, INSTALL_TIP_DISMISSED)" in dismiss

    byok = _function("initLocalByok")
    assert "if (!isLocalOfflineMode()) {" in byok
    assert "if (card) card.hidden = true;" in byok
    assert "if (card) card.hidden = false;" in byok
    assert "pushAiConfigToWorker(config)" in byok
    save = _function("saveAiByok")
    assert "if (!isLocalOfflineMode()) return;" in save
    assert "localStorage.setItem(AI_CONFIG_KEY, JSON.stringify(config))" in save
    assert "pushAiConfigToWorker(config)" in save
    assert "loadAiStatus()" in save
    clear = _function("clearAiByok")
    assert "if (!isLocalOfflineMode()) return;" in clear
    assert "localStorage.removeItem(AI_CONFIG_KEY)" in clear
    assert "pushAiConfigToWorker({})" in clear
    assert "loadAiStatus()" in clear
    toggle = _function("toggleAiByokPanel")
    assert "if (!isLocalOfflineMode()) return;" in toggle
    sync_panel = _function("syncAiByokPanel")
    assert 'button.classList.toggle("chip--on", open);' in sync_panel
    assert 'button.setAttribute("aria-expanded", String(open));' in sync_panel
    assert 'button.setAttribute("aria-pressed", String(open));' in sync_panel

    assert 'const AI_CONFIG_KEY = "gymTracker.localAiConfig";' in APP_JS
    assert 'const INSTALL_TIP_KEY = "gymTracker.installTipDismissed";' in APP_JS
    assert "function isLocalOfflineMode()" in APP_JS


def test_app_js_wires_every_local_shell_control_and_hides_splash_on_boot():
    wiring = _function("wireEvents")
    assert 'on("#btn-install-dismiss", "click", dismissInstallTip)' in wiring
    assert 'on("#btn-ai-toggle", "click", () => deferAfterTap(toggleAiByokPanel));' in wiring
    assert 'on("#btn-ai-save", "click"' in wiring
    assert 'on("#btn-ai-clear", "click"' in wiring
    boot = _function("boot")
    assert "renderInstallTip();" in boot
    assert "await initLocalByok();" in boot
    assert "hideLocalSplash();" in boot
    assert boot.index("await initLocalByok();") < boot.index("await loadAiStatus();")
    rerender = _function("rerenderForLanguage")
    assert "renderInstallTip();" in rerender
    assert "renderAiError();" in rerender
    # The splash is revealed at script execution time (before DOMContentLoaded).
    tail = APP_JS.rsplit("document.addEventListener(\"DOMContentLoaded\", boot);", 1)[0]
    assert "initLocalSplash();" in tail


def test_app_js_never_toasts_logs_or_renders_the_byok_api_key():
    assert not re.search(r"toast\([^;]*api_key", APP_JS), "api_key must never be toasted"
    assert not re.search(r"console\.[^\n]*api_key", APP_JS), "api_key must never be logged"
    assert not re.search(r"console\.[^\n]*AI_CONFIG_KEY", APP_JS), "AI config must never be logged"
    assert not re.search(r"innerHTML[^\n]*api_key", APP_JS), "api_key must never be rendered"
    assert 'T("ai.saved")' in APP_JS
    assert 'T("ai.cleared")' in APP_JS
    assert "AI_CONFIG_KEY" in APP_JS
    # The password input is in the shell with type=password (never a text input).
    assert re.search(r'<input id="ai-api-key"[^>]*type="password"', INDEX_HTML)
    assert not re.search(r'<input id="ai-api-key"[^>]*type="text"', INDEX_HTML)


def test_local_shell_ships_under_v55_cache_name_with_no_old_v54_literals():
    assert 'const CACHE_NAME = "gym-tracker-v78";' in SW_JS
    old = "gym-tracker-v5" + "4"
    roots = [PROJECT_ROOT / "static", PROJECT_ROOT / "tests"]
    for root in roots:
        for path in root.rglob("*"):
            if not path.is_file() or path.suffix not in (".js", ".py", ".html", ".css", ".json"):
                continue
            assert old not in path.read_text(encoding="utf-8", errors="ignore"), path


# --------------------------------------------------- rendered wiring (node)
@needs_node
def test_docker_mode_keeps_splash_install_tip_and_byok_card_hidden():
    case = _run_case("dockerKeepsLocalShellHidden")
    assert case["before"] == {
        "splashHidden": True,
        "installHidden": True,
        "aiCardHidden": True,
        "hasRuntime": False,
    }
    assert case["splashHidden"] is True
    assert case["installHidden"] is True
    assert case["aiCardHidden"] is True
    assert case["aiPanelHidden"] is True
    assert case["aiExpanded"] is None
    assert case["storage"] == {"gymTracker.lang": "en"}
    assert case["fetchCalls"] == []


@needs_node
def test_splash_is_revealed_in_local_mode_tracks_phases_and_hides_on_ready():
    case = _run_case("splashFollowsProgressAndHidesOnReady")
    assert case["initial"] == {"hidden": False, "text": "Loading…", "pct": "10%"}
    assert case["runtime"] == {"text": "Loading…", "pct": "25%"}
    assert case["packages"] == {"text": "Loading…", "pct": "55%"}
    assert case["backend"] == {"text": "Loading…", "pct": "78%"}
    assert case["db"] == {"text": "Loading…", "pct": "92%"}
    assert case["pctAfterReady"] == "100%"
    assert case["hiddenAfterReady"] is True


@needs_node
def test_splash_status_text_is_localized_in_ukrainian():
    case = _run_case("splashIsLocalizedInUkrainian")
    assert case["initial"] == "Завантаження…"
    assert case["runtimeText"] == "Завантаження…"
    assert case["runtimePct"] == "25%"
    assert case["hiddenAfterReady"] is True


@needs_node
def test_splash_shows_explicit_error_when_worker_boot_fails():
    case = _run_case("splashShowsExplicitBootError")
    assert case["hidden"] is False
    assert case["errorClass"] is True
    assert case["text"] == "Could not load the app: pyodide failed"


@needs_node
def test_splash_first_paint_localizes_before_settings_and_honors_resolution_order():
    case = _run_case("splashResolvesFirstVisitLanguage")
    en_text = "Loading…"
    uk_text = "Завантаження…"
    assert case["enBrowser"] == {"initial": en_text, "runtimeText": en_text}
    assert case["deBrowser"] == {"initial": en_text, "runtimeText": en_text}
    assert case["ukBrowser"] == {"initial": uk_text, "runtimeText": uk_text}
    assert case["paramUk"] == {"initial": uk_text, "runtimeText": uk_text}
    assert case["paramEn"] == {"initial": en_text, "runtimeText": en_text}
    assert case["storedWins"] == {"initial": uk_text, "runtimeText": uk_text}


@needs_node
def test_ios_install_tip_shows_share_wording_and_dismissal_persists():
    case = _run_case("installTipIosShownAndDismissPersists")
    shown = case["shown"]
    assert shown["hidden"] is False
    assert "Share → Add to Home Screen" in shown["text"]
    assert "workout history" in shown["text"]
    assert case["afterDismiss"] == {"hidden": True, "flag": "1"}
    assert case["afterReloadHidden"] is True


@needs_node
def test_install_tip_hides_in_docker_standalone_and_desktop_and_android_gets_generic_copy():
    case = _run_case("installTipGatingAndAndroidCopy")
    assert case["dockerHidden"] is True
    assert case["standaloneHidden"] is True
    assert case["iosStandaloneHidden"] is True
    assert case["desktopHidden"] is True
    assert case["androidHidden"] is False
    assert case["androidText"].startswith("Add this app to your Home Screen")
    assert "Share →" not in case["androidText"]


@needs_node
def test_byok_card_is_local_only_collapsible_with_aria_and_accent_state():
    case = _run_case("aiCardLocalCollapsibleWithState")
    assert case["closed"] == {
        "cardHidden": False,
        "panelHidden": True,
        "ariaExpanded": "false",
        "ariaPressed": "false",
        "chipOn": False,
    }
    assert case["opened"] == {
        "panelHidden": False,
        "ariaExpanded": "true",
        "ariaPressed": "true",
        "chipOn": True,
    }
    assert case["reclosed"] == {
        "panelHidden": True,
        "ariaExpanded": "false",
        "ariaPressed": "false",
        "chipOn": False,
    }


@needs_node
def test_byok_save_persists_to_localstorage_syncs_worker_and_never_leaks_key():
    case = _run_case("savePersistsSyncsAndNeverLeaksKey")
    config = {
        "provider": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
        "api_key": "sk-secret-test-key-123",
    }
    assert case["stored"] == config
    assert case["storageKeys"] == ["gymTracker.lang", "gymTracker.localAiConfig"]
    assert case["setAiConfigCalls"] == [config]
    assert case["runtimeUrls"] == ["/api/ai/status"]
    assert case["runtimeMethods"] == ["GET"]
    assert case["fetchCalls"] == []
    assert case["toast"] == "AI coach settings saved"
    assert case["errorHidden"] is True
    assert case["aiEnabled"] is True
    assert case["keyInConsole"] is False
    assert case["keyInToast"] is False
    assert case["keyInError"] is False


@needs_node
def test_byok_incomplete_save_shows_localized_error_without_storage_or_sync():
    case = _run_case("saveIncompleteShowsErrorWithoutPersisting")
    assert case["errorHidden"] is False
    assert case["errorText"] == "Fill in provider, Base URL, model and API key to enable the AI coach"
    assert case["storage"] == {"gymTracker.lang": "en"}
    assert case["setAiConfigCalls"] == []
    assert case["runtimeUrls"] == []
    assert case["toastHidden"] is True


@needs_node
def test_byok_boot_applies_saved_config_to_inputs_and_worker_without_db_writes():
    case = _run_case("bootAppliesSavedConfig")
    assert case["provider"] == "OpenAI"
    assert case["baseUrl"] == "https://api.openai.com/v1"
    assert case["model"] == "gpt-4o-mini"
    assert case["apiKeyValue"] == "sk-secret-test-key-123"
    assert case["setAiConfigCalls"] == [{
        "provider": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
        "api_key": "sk-secret-test-key-123",
    }]
    assert case["runtimeUrls"] == []
    assert case["storageKeys"] == ["gymTracker.lang", "gymTracker.localAiConfig"]


@needs_node
def test_byok_clear_removes_storage_syncs_empty_config_and_disables_ai():
    case = _run_case("clearRemovesStorageSyncsAndDisables")
    assert case["storage"] == {"gymTracker.lang": "en"}
    assert case["provider"] == case["baseUrl"] == case["model"] == case["apiKeyValue"] == ""
    assert case["setAiConfigCalls"][-1] == {}
    assert case["runtimeUrls"] == ["/api/ai/status"]
    assert case["toast"] == "AI coach settings cleared"
    assert case["errorHidden"] is True
    assert case["aiEnabled"] is False
    assert case["toastHasKey"] is False
    assert "sk-secret-test-key-123" not in case["consoleText"]


@needs_node
def test_byok_sync_failure_shows_localized_error_without_leaking_key():
    case = _run_case("syncFailureShowsLocalizedErrorWithoutLeak")
    assert case["errorHidden"] is False
    assert case["errorText"] == "Could not pass AI settings to the offline runtime: worker rejected config"
    assert case["toast"] == "Could not pass AI settings to the offline runtime: worker rejected config"
    assert case["runtimeUrls"] == []
    assert case["errorHasKey"] is False
    assert case["toastHasKey"] is False
    assert "sk-secret-test-key-123" not in case["consoleText"]


@needs_node
def test_byok_save_reports_not_enabled_status_instead_of_claiming_saved():
    case = _run_case("saveReportsNotEnabledStatus")
    assert case["errorHidden"] is False
    assert case["errorText"].startswith("AI coach is not enabled: ")
    assert case["toast"].startswith("AI coach is not enabled: ")
    assert "AI coach settings saved" not in case["toast"]
    assert case["aiEnabled"] is False


@needs_node
def test_language_switch_repaints_install_tip_and_byok_error_copy():
    case = _run_case("languageSwitchRepaintsDynamicCopy")
    assert "Share → Add to Home Screen" in case["enTip"]
    assert "«Поділитися»" in case["ukTip"] and "«Домівка»" in case["ukTip"]
    assert case["enError"].startswith("Fill in provider")
    assert case["ukError"].startswith("Заповніть провайдера")


# ------------------------------------- §3-§4 offline freshness (#102)
def test_app_js_registers_service_worker_and_update_listeners_before_boot_awaits():
    register = _function("registerServiceWorkerEarly")
    assert "await" not in register
    assert 'window.__GYM_RUNTIME__ === "local" ? "sw.js" : "/sw.js"' in register
    assert "navigator.serviceWorker.register(swUrl)" in register

    prompt = _function("initUpdatePrompt")
    assert 'addEventListener("message"' in prompt
    assert 'event.data.type !== "sw-updated"' in prompt
    assert 'addEventListener("controllerchange"' in prompt
    assert 'button.addEventListener("click", () => window.location.reload())' in prompt
    # Lifecycle signals only re-check the server version; they never reveal the
    # banner directly (a first-install claim with matching versions stays quiet).
    assert "banner.hidden" not in prompt
    assert prompt.count("refreshServerVersion()") == 2

    boot = _function("boot")
    assert "registerServiceWorkerEarly" not in boot
    assert "initUpdatePrompt" not in boot
    tail = APP_JS.rsplit('document.addEventListener("DOMContentLoaded", boot);', 1)[0]
    assert "initLocalSplash();" in tail
    assert "initUpdatePrompt();" in tail
    assert "registerServiceWorkerEarly();" in tail
    assert "setTimeout(() => window.location.reload" not in APP_JS
    assert "setInterval(() => window.location.reload" not in APP_JS


@needs_node
def test_sw_registration_and_update_signals_work_at_synchronous_startup():
    case = _run_case("swRegistrationIsEarlyAndUpdateSignalsShowBannerWithoutReload")
    assert case == {
        "localRegistrations": ["sw.js"],
        "dockerRegistrations": ["/sw.js"],
        "bannerBefore": True,
        "afterMessage": True,
        "afterControllerChange": True,
        "reloadAfterMessage": 0,
        "reloadAfterController": 0,
        "reloadAfterTap": 1,
        "controllerBannerBefore": True,
        "controllerBannerAfter": True,
        "controllerReloadCalls": 0,
        "staleBannerBefore": True,
        "staleBannerAfter": False,
        "staleReloadCalls": 0,
        "placeholderBannerAfter": True,
    }


@needs_node
def test_foreground_resume_reveals_the_prompt_for_a_stale_shell_build():
    case = _run_case("foregroundResumeRevealsBannerForStaleShellBuild")
    assert case == {
        "bannerHidden": False,
        "reloadCalls": 0,
        "versionCalls": 1,
        "versionCache": "no-store",
        "updateCalls": 1,
    }


@needs_node
def test_offline_boot_and_resume_name_the_running_build_without_banner():
    case = _run_case("offlineBootAndResumeNameTheRunningBuildWithoutBanner")
    assert case == {
        "footerAfterBoot": "v0.1.62",
        "bannerAfterBoot": True,
        "bannerAfterResume": True,
        "reloadCalls": 0,
        "toast": "",
    }


@needs_node
def test_foreground_resume_checks_sw_update_once_per_window_and_never_reloads():
    case = _run_case("foregroundSwUpdateCheckIsThrottledAndNeverReloads")
    assert case["hiddenCalls"] == {"getRegistration": 0, "update": 0}
    assert case["afterVisible"] == {"getRegistration": 1, "update": 1}
    assert case["afterFocusInsideWindow"] == {"getRegistration": 1, "update": 1}
    assert case["beforeWindowEnd"] == {"getRegistration": 1, "update": 1}
    assert case["afterWindowEnd"] == {"getRegistration": 2, "update": 2}
    assert case["reloadCalls"] == 0
    assert case["bannerHidden"] is True
    assert "SW_UPDATE_CHECK_INTERVAL_MS = 5 * 60 * 1000" in APP_JS
    assert "checkForServiceWorkerUpdate" in APP_JS


@needs_node
def test_foreground_update_failures_are_silent_and_keep_app_usable():
    case = _run_case("foregroundSwUpdateFailuresStaySilent")
    for name, result in case.items():
        assert result["reloadCalls"] == 0, name
        assert result["toast"] == "", name
        assert result["bannerHidden"] is True, name
    assert case["missingSw"]["getRegistrationCalls"] == 0
    assert case["missingGetRegistration"]["getRegistrationCalls"] == 0
    assert case["nullRegistration"]["getRegistrationCalls"] == 1
    assert case["nullRegistration"]["updateCalls"] == 0
    assert case["noUpdateMethod"]["getRegistrationCalls"] == 1
    assert case["noUpdateMethod"]["updateCalls"] == 0
    assert case["offlineRegistration"]["getRegistrationCalls"] == 1
    assert case["offlineRegistration"]["updateCalls"] == 0
    assert case["offlineUpdate"]["getRegistrationCalls"] == 1
    assert case["offlineUpdate"]["updateCalls"] == 1


@needs_node
def test_version_guard_mismatch_clears_app_caches_marks_reload_updates_sw_and_skips_worker():
    case = _run_case("versionGuardMismatchClearsCachesMarkerUpdatesAndReloadsOnce")
    assert case["reloadCount"] == 1
    assert case["deletedCaches"] == ["gym-tracker-app-v0.1.56", "gym-tracker-app-v0.1.57"]
    assert case["remainingCaches"] == ["gym-tracker-v78", "other-cache"]
    assert case["marker"] == "v0.1.56"
    assert case["updateCalls"] == 1
    assert case["workers"] == 0
    assert case["manifestUrl"].endswith("/app/runtime/manifest.json")
    assert case["fetchOptions"] == {"cache": "no-store"}
    assert case["withoutSw"] == {
        "reloadCount": 1,
        "deletedCaches": ["gym-tracker-app-old"],
        "marker": "v0.1.56",
        "updateCalls": 0,
        "workers": 0,
    }


@needs_node
def test_version_guard_marker_prevents_reload_loop_and_boots_worker():
    case = _run_case("versionGuardMarkerPreventsReloadLoopAndBoots")
    assert case["reloadCount"] == 0
    assert case["deletedCaches"] == []
    assert case["updateCalls"] == 0
    assert case["workers"] == 1
    assert case["marker"] == "v0.1.56"
    assert case["workerUrl"].endswith("/app/static/local-worker.js")


@needs_node
def test_version_guard_matching_versions_clear_marker_and_boot_worker():
    case = _run_case("versionGuardMatchClearsMarkerAndBoots")
    assert case["reloadCount"] == 0
    assert case["deletedCaches"] == []
    assert case["updateCalls"] == 0
    assert case["workers"] == 1
    assert case["marker"] is None


@needs_node
def test_version_guard_falls_through_to_boot_on_failure_or_missing_apis():
    case = _run_case("versionGuardFallsThroughToBootOnFailureOrMissingApis")
    for name in (
        "fetchRejected",
        "badStatus",
        "badJson",
        "nonStringVersion",
        "missingBakedVersion",
        "noCaches",
        "noSessionStorage",
    ):
        result = case[name]
        assert result["reloadCount"] == 0, name
        assert result["workers"] == 1, name
        assert result["deletedCaches"] == [], name
        assert result["updateCalls"] == 0, name
    for name in ("fetchRejected", "badStatus", "badJson", "nonStringVersion"):
        assert case[name]["manifestFetches"] == 1, name
    for name in ("missingBakedVersion", "noCaches", "noSessionStorage"):
        assert case[name]["manifestFetches"] == 0, name


# ---------------------------- #102 remediation: inline stale-client self-heal
@needs_node
def test_stale_cache_first_sw_fresh_index_self_heals_once_before_runtime_boot(tmp_path):
    from scripts import build_static

    version = "v9.9.9-gate"
    generated = build_static.render_index_html(INDEX_HTML, version)
    generated_path = tmp_path / "index.html"
    generated_path.write_text(generated, encoding="utf-8")

    case = _run_case(
        "staleCacheFirstSwFreshIndexSelfHealsOnceBeforeBoot",
        env={"GYM_GENERATED_INDEX": str(generated_path)},
    )
    assert case["inlineGuardPresent"] is True
    assert case["guardBeforeRuntime"] is True
    assert case["bakedVersion"] == version

    first = case["firstPass"]
    assert first["reloading"] is True
    assert first["reloadCount"] == 1
    assert first["deletedCaches"] == ["gym-tracker-app-v0.1.56"]
    assert first["remainingCaches"] == ["gym-tracker-v78", "other-cache"]
    assert first["marker"] == "v0.1.56"
    assert first["updateCalls"] == 1
    assert first["manifestUrl"].endswith("/runtime/manifest.json")
    assert first["fetchOptions"] == {"cache": "no-store"}

    second = case["secondPass"]
    assert second["reloading"] is False
    assert second["reloadCount"] == 0
    assert second["deletedCaches"] == []
    assert second["marker"] is None
    assert second["updateCalls"] == 0

    loop = case["loopGuardPass"]
    assert loop["reloading"] is False
    assert loop["reloadCount"] == 0
    assert loop["marker"] == "v0.1.56"
    assert loop["updateCalls"] == 0


@needs_node
def test_local_runtime_skips_worker_when_inline_guard_already_started_self_heal():
    case = _run_case("localRuntimeSkipsWorkerWhenInlineGuardSelfHeals")
    assert case == {
        "workers": 0,
        "reloadCount": 0,
        "manifestFetches": 0,
        "marker": None,
    }
