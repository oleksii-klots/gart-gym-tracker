"""Bilingual localization contract: served fallback shell + dictionary-driven UI.

The static HTML remains the Ukrainian fallback shell (so a page paints before
`/api/settings` resolves); every visible string is bound to a `data-i18n*` key
and the runtime copy is rendered from `static/i18n.js` in the active
`settings.language` (`en` on fresh databases, `uk` on upgraded ones).
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import set_language

CYRILLIC = re.compile(r"[А-Яа-яІіЇїЄєҐґ]")

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Strings from the previous English build that must not survive.
ENGLISH_UI_STRINGS = (
    "Generate workout",
    "Start session",
    "Save settings",
    "Include calves",
    "No active session",
    "No sessions yet",
    "Settings saved",
    "Generate a workout first",
    "Newest first",
)

# Representative keys across every screen: the dictionary must hold both
# languages for each, so the UI is never Ukrainian-only or English-only.
BILINGUAL_KEYS = (
    "app.title",
    "tab.workout",
    "tab.session",
    "tab.history",
    "tab.catalog",
    "tab.templates",
    "workout.generateTitle",
    "btn.generate",
    "btn.startSession",
    "settings.summary",
    "settings.language",
    "catalog.title",
    "btn.catalogAdd",
    "catalog.searchPlaceholder",
    "history.title",
    "templates.title",
    "btn.newTemplate",
    "btn.coach",
    "btn.steps",
    "btn.pin",
    "btn.photo",
    "btn.note",
    "btn.configure",
    "btn.hide",
    "btn.restore",
    "instructions.title",
    "catalog.rangeSeconds",
    "coach.safetyWithZones",
    "coach.title",
    "footer.version",
    "update.available",
    "backup.title",
    "backup.hint",
    "backup.currentLabel",
    "backup.incomingLabel",
    "backup.sessions",
    "backup.latestSession",
    "btn.backupExport",
    "btn.backupImport",
    "btn.backupConfirm",
    "btn.backupCancel",
    "splash.loading",
    "splash.ready",
    "install.tip",
    "install.tipIos",
    "btn.installDismiss",
    "menu.open",
    "menu.title",
    "menu.training",
    "menu.updatesHint",
    "menu.online",
    "menu.aboutLicense",
    "ai.title",
    "ai.hint",
    "ai.corsNote",
    "btn.aiConfigure",
    "btn.aiSave",
    "btn.aiClear",
    "ai.saved",
    "ai.cleared",
)


def test_index_html_is_the_ukrainian_fallback_with_dictionary_bindings(client):
    html = client.get("/").text
    assert html
    assert 'lang="uk"' in html
    assert "<title>GART: Трекер і тренер</title>" in html
    # The fallback paints the Ukrainian shell; the bindings below make it switch.
    assert "Згенерувати тренування" in html
    assert "Почати тренування" in html
    assert "Налаштування тренувань" in html
    assert "Історія" in html
    for key in (
        "workout.generateTitle",
        "btn.startSession",
        "menu.training",
        "tab.history",
        "tab.catalog",
        "tab.templates",
    ):
        assert f'data-i18n="{key}"' in html, key
    for english in ENGLISH_UI_STRINGS:
        assert english not in html, english
    # i18n.js loads before app.js so the first paint can apply the stored hint.
    assert html.index("/static/i18n.js") < html.index("/static/app.js")


def test_app_js_has_no_ukrainian_ui_literals_and_reads_the_dictionary(client):
    js = client.get("/static/app.js").text
    assert js
    # Every user-facing string lives in static/i18n.js; app.js is language-neutral.
    assert not CYRILLIC.search(js), CYRILLIC.search(js)
    for english in ENGLISH_UI_STRINGS:
        assert english not in js, english
    assert "I18n.applyStaticTranslations(LANG, document)" in js
    assert "I18n.templateDisplayName(LANG" in js
    assert "I18n.exerciseTitle(LANG" in js
    assert "I18n.exerciseNotes(LANG" in js
    assert "I18n.exerciseSteps(LANG" in js
    for enum_value in ("barbell", "dumbbell", "machine", "cable", "bodyweight"):
        assert f'"{enum_value}"' in js, enum_value
    # Display helpers exist and the stored enum value still drives the badge tone.
    assert 'metaBadge("type", typeLabel(exercise.type), exercise.type)' in js


def test_frontend_copy_is_dictionary_driven_in_both_languages(client):
    i18n_js = client.get("/static/i18n.js").text
    assert i18n_js
    assert '"type.compound": "Compound"' in i18n_js
    assert '"type.compound": "Базова"' in i18n_js
    assert '"type.isolation": "Isolation"' in i18n_js
    assert '"type.isolation": "Ізолююча"' in i18n_js
    assert '"range.reps": "reps: {range}"' in i18n_js
    assert '"range.reps": "повторень: {range}"' in i18n_js
    for key in BILINGUAL_KEYS:
        assert i18n_js.count(f'"{key}":') == 2, key

    # Every data-i18n* key used by the static shell exists in both dictionaries.
    html = client.get("/").text
    keys = set(re.findall(r'data-i18n(?:-placeholder|-aria|-title|-content)?="([^"]+)"', html))
    assert len(keys) >= 50, f"expected the shell bindings, got {len(keys)}"
    for key in sorted(keys):
        assert i18n_js.count(f'"{key}":') == 2, key


def test_manifest_follows_the_stored_language(client):
    fresh = client.get("/manifest.webmanifest").json()
    assert fresh["lang"] == "en"
    assert fresh["name"] == "GART: Gym Tracker & Coach"
    assert fresh["short_name"] == "GART"
    assert not CYRILLIC.search(fresh["name"])
    assert not CYRILLIC.search(fresh["description"])

    set_language(client, "uk")
    manifest = client.get("/manifest.webmanifest").json()
    assert manifest["lang"] == "uk"
    assert manifest["name"] == "GART: Трекер і тренер"
    assert manifest["short_name"] == "GART"
    assert CYRILLIC.search(manifest["name"])
    assert CYRILLIC.search(manifest["description"])


def test_service_worker_cache_name_bumped(client):
    """The cached shell must be invalidated whenever the shell changes.

    v2 shipped the Ukrainian UI; v3 the History delete button; v4 the release
    footer; v5 the Day 2 calves change (always included, one exercise, checkbox
    removed); v6 the PWA cache-hygiene update prompt; v7 the aligned settings
    row and the day-tab emojis; v8 the per-session body-weight field; v9 the
    pre-save editor (draft controls + exercise picker); v10 the core slot and the
    per-group «Додати вправу» control; v11 exercise photos, the English subtitle
    and the shoulder-risk marker; v12 the «Каталог» tab, its filters, the
    exercise detail screen and «Додати в тренування»; v13 the «Як виконувати»
    steps with the «Оригінал» toggle; v14 the technique coach on the catalog
    detail screen and the session rows; v15 the pre-workout steering bar, the
    `unachievable` notes and the «Чому це сьогодні» rationale; v16 the session
    feedback chips (rating / «Дискомфорт» / note) and the «Підсумок тренування
    (AI)» debrief. v17 the draft «Як виконувати» steps plus the session-step
    collapse fix; v18 the «Заняття» add / remove / replace controls and the
    catalog's explicit «Додати» commit; v19 the session row order numbers, the
    «Скинути зміни» full clear and the wrapping coach presets; v20 the session
    order number moved under the completion checkbox as a pill badge; v21 the
    header brand logo; v22 the AI intent search on the «Каталог» tab; v23 the
    rest countdown and the elapsed workout timer with «Записати (N хв)»; v24 the
    opposite-day default, the last-session hint, «Повторити» and pinned draft
    rows; v25 the shared exercise card (visible «Фото» / «Поради» / «⋯», the
    overflow menu, in-group reordering on both screens, the borderless «Як
    виконувати» disclosure) and the timer / session-load durability fixes; v26
    the row drag moved from HTML5 drag-and-drop to Pointer Events, so the same
    handle reorders rows on a touch screen; v27 the overflow-menu icons, the
    manual «Старт» instead of an auto-started workout timer, and the draft
    consumed by a successful «Почати тренування»; v41 the level tag that closes
    the draft and session meta lines, backed by the new session payload key; v42
    a timed row's range reads as a duration («30-45 с») on the draft, the session
    and the picker, and the config panel names that field «Діапазон, с»; v43 the
    bilingual UI: the /static/i18n.js dictionary module, data-i18n shell markup,
    the header EN | UK switch and the Settings language select; v44 the
    ui-findings-fixes layout pass: the restriction-row gap above «Згенерувати»,
    the wrapping catalog action chips with the photo pair inline, and the
    collapsible catalog «Як виконувати» steps section; v45 the catalog detail
    polish: colour-coded metadata badges, one step typography for both
    languages and the two-option «Оригінал» / «Українською» step switch; v46
    the catalog configure panel edits the active language's name and steps
    and catalog list cards render type / equipment / level as the detail's
    badges; v47 the ui-design-language pass: draft / session metadata renders
    as `.meta-badge` ovals, pressed catalog filters and feedback chips use
    `.chip--on`, one step typography and one English-subtitle size, and the
    confirm title sits on the h2 scale; v48 the history-readonly-detail view:
    a past session opens read-only inside «Історія», never as the active
    session, with grouped read-only exercise rows, stored notes and a
    «Як виконувати» disclosure; v49 the db-backup-and-webp-media shell:
    `Draft.photoFrames()` serves WebP exercise frames (`0.webp`/`1.webp`) and
    the service worker cache covers the updated shell. The Settings
    **Backup & Restore** card (export, inspect preview, confirmed import)
    ships in the same change and therefore under the same v49 cache name —
    card 2 of the change must not bump it a second time; v50 the
    offline-browser-runtime shell: the pluggable local transport
    (`window.GymLocalRuntime`), Pyodide worker runtime files, the
    `./static` photo base used under `/app/`, the local-only startup splash,
    mobile install tip and BYOK AI Settings card (all shipped under the same
    v50 cache name — a second bump would rewrite every pinned assertion for no
    benefit); v51–v53 the public site, header sheet and local-runtime self-heal
    shell updates; v54 the app-header-ecg accent: the app header renders the
    decorative 26×14 `.brand-ecg` ECG line beside the `GART` wordmark, static
    under reduced motion; v55 the app-menu-sheet bottom sheet: the header
    carries a `≡` menu trigger instead of the language switch, settings/AI/
    backup move into subpages, and the menu footer carries the version, live
    connection status and the only EN | UK switch; v56 the Android session-note input
    fix: the feedback note keeps its value and dirty/composing flags so IME
    composition is never reset by a re-render or value assignment; v57 the
    session-sticky-timers dock: `#timer-dock` hangs out of flow under the app
    header on the Session screen, showing the workout timer line once the
    in-card timer scrolls out of view and the single relocated `#rest-timer`
    bar directly beneath it with a progress indicator; v58 the update-check
    fix: the menu's Check for updates row compares the fresh `/api/version`
    response with the version loaded at boot, so backend-only releases are
    detected without a new service worker (the service-worker check remains a
    secondary signal when the versions match); v59 the completion summary step
    and keyboard-safe timer dock: a finished session on «Заняття» shows only
    the summary form plus the «✅ Завершити» action, which clears the stored
    active-session pointer and timer entry while the session stays in History,
    and `interactive-widget=resizes-content` on the viewport meta shrinks the
    layout viewport so the sticky dock stays above the on-screen keyboard;
    v60 the session-summary-keeps-exercise-list fix: a finished session on
    «Заняття» keeps rendering the exercise list, the repeat-as-draft control
    and the editing controls, and only adds the completion summary block with
    the «✅ Завершити» action; v61 the per-set tracking UI: every session
    exercise row gains a collapsed «Записати підходи» disclosure with a
    five-column set grid, per-set ✓ and remove, «➕ Підхід» / «📋 Як минулого
    разу» footer chips and the last-time benchmark line, and the History detail
    lists logged sets read-only. v62 the session-card-sections pass: the session
    exercise row renders an always-visible bordered set block with a header
    button and count-only label, the target range leads the meta line as a
    neutral badge, and «Як виконувати» moves into the «Поради» panel as its
    first chip. v63 the workout-session-card-parity pass: draft and session rows
    share one capitalized meta-badge order (type, equipment, range, level; the
    draft appends rest), the draft steps chip lives inside «Поради» and keeps the
    panel open across the lazy detail fetch, a stored draft note renders as the
    read-only `.note-block`, and the session group header gains `.group__tools`
    with its count pill and add chip. v64 the custom-exercise-photos pass: the
    create form and a non-curated Configure panel gain an optional Start/End
    photo fieldset with browser pre-decode, previews and Choose/Replace/Remove
    actions, custom pairs render through `Draft.photoFrames()` on every card,
    detail, draft and session row (local mode via cached object URLs), and
    photo writes apply on Save with the field PATCH. v65 the
    app-watercolor-illustrations pass: every catalogue exercise serves reviewed
    AI watercolor start/end illustrations (`static/exercises/<id>/{0,1}.webp`),
    replacing the free-exercise-db photos. v66 the cached-exercise-photo-refresh
    pass: curated photo URLs append `?v=<PHOTO_ASSET_VERSION>` so replaced
    frames bypass old cache entries, the service worker only reads/writes its
    own `CACHE_NAME` cache for them, and a resumed or focused app asks the
    browser to update the worker at most once per five minutes without
    reloading. v67 the android-ime-view-switch pass: view switches and
    text-input reveals run from a zero-delay timer out of click handlers and
    Enter ignores an active IME composition, so Chrome for Android opens Gboard
    on the first tap with a valid InputConnection. v68 the
    android-ime-focus-recovery pass: tap-driven reveals wait two animation
    frames (`deferAfterTap`), programmatic auto-focus runs only with a fine
    pointer, and Android Chrome blurs and re-focuses an already-focused text
    field whose keyboard never opened, rebuilding the InputConnection. v69 the
    android-ime-tabbar-focus pass: the Android Chrome pointerdown recovery only
    blurs the already-focused field (no synchronous re-focus), a tab bar click
    blurs its own button inside the click task, and `showView` blurs a focused
    tab bar button before the view switch, so the next tap gets a fresh
    InputConnection. v70 the android-ime-tap-warmup pass: a tab bar click on
    Android Chrome arms a one-shot flag, and the first text-entry pointerdown
    after it focuses the field inside the gesture (`preventScroll: true`) and
    blurs it on the next animation frame unless the pointer was released first,
    so the browser's own tap focus opens Gboard on the first tap. v71 the
    pwa-update-version-truth pass: the shell names its own build version from a
    precached `static/build-info.js`, the Docker service worker fetches shell
    files network-first, and the update prompt appears only when `/api/version`
    differs from the running shell build version. v72 the versioned-shell-urls
    pass: the served `/` markup requests every shell asset with `?v=<release>`
    (substituted by the server or by the `/app/` bundle) so a previous release's
    service-worker cache cannot answer the fresh page, and the root service
    worker's network-first fallback matches the un-versioned precache entry
    with `{ ignoreSearch: true }`. v73 the catalog-create-screen pass:
    «Додати вправу» opens a dedicated «Нова вправа» screen with a «← Каталог»
    back control instead of the inline catalog panel. v74 the
    catalog-only-inactive pass: «Показати вимкнені» lists only the hidden
    exercises through the new `only_inactive=true` query parameter. v75 the
    history-periodic-digest pass: the History screen gains the collapsed
    `#history-digest` period card with 14/30/90 window chips, a `📊 Статистика`
    action chip, inline-SVG gauges and micro-charts from
    `GET /api/history/digest`, and an on-demand `POST /api/ai/history-digest`
    overview. v76 the digest-pair-and-tonnage-bars pass: the completion and
    cadence cards share one `.digest-pair` row and the volume card renders
    per-session tonnage bars from a single `volume_points` entry. v77 the
    digest-mockup-visual-redesign pass: the digest renders as one hero tile
    row plus two sparkline chart cards and ruled `.digest-section` blocks from
    the #36 mockup, with short-month range copy and AI last. v78 the
    public-docs-bilingual pass: the About GART GitHub link moves to the public
    repository slug; only the shell HTML changed (no `app.js`/`styles.css`
    change), and the cache is bumped so installed PWAs pick up the new markup.
    Bump this assertion in the same commit whenever
    `app.js`/`styles.css` change.
    """
    js = client.get("/sw.js").text
    assert 'const CACHE_NAME = "gym-tracker-v78";' in js
    # The previous name is assembled so this guard cannot match its own source.
    previous = "gym-tracker-v7" + "7"
    assert previous not in js
    for path in (PROJECT_ROOT / "static").glob("*"):
        if path.suffix in {".js", ".html", ".css"}:
            assert previous not in path.read_text(encoding="utf-8"), path.name
    for path in list((PROJECT_ROOT / "tests").glob("*.py")) + list((PROJECT_ROOT / "tests").glob("*.js")):
        assert previous not in path.read_text(encoding="utf-8"), path.name


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_app_js_parses():
    """Catch syntax errors in the hand-written frontend (string assertions do not)."""
    result = subprocess.run(
        ["node", "--check", str(PROJECT_ROOT / "static" / "app.js")],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_i18n_js_parses():
    result = subprocess.run(
        ["node", "--check", str(PROJECT_ROOT / "static" / "i18n.js")],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
