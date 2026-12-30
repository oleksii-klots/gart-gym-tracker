"""PWA delivery contract: shell cache directives, update announcement, UI prompt.

These tests state the rules that keep an installed PWA from running stale
`app.js` after a deploy: the shell must revalidate, the service worker must
announce a new activation, the page must ask before reloading, and a missing
optional control must never abort startup.
"""

from __future__ import annotations

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
APP_JS = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
SW_JS = (PROJECT_ROOT / "static" / "sw.js").read_text(encoding="utf-8")
INDEX_HTML = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")


def test_index_is_served_no_cache(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["content-type"].startswith("text/html")
    assert "{{GYM_VERSION}}" not in response.text


def test_static_assets_are_served_no_cache(client):
    for path in ("/static/app.js", "/static/styles.css", "/static/sw.js"):
        response = client.get(path)
        assert response.status_code == 200, path
        assert response.headers["cache-control"] == "no-cache", path


def test_versioned_shell_asset_request_is_served_no_cache(client):
    import backend.main as main

    response = client.get(f"/static/app.js?v={main.APP_VERSION}")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-cache"


def test_service_worker_keeps_its_scope_and_cache_headers(client):
    response = client.get("/sw.js")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["service-worker-allowed"] == "/"


def test_api_responses_are_not_given_shell_cache_directives(client):
    response = client.get("/api/version")
    assert response.status_code == 200
    assert "no-cache" not in response.headers.get("cache-control", "")


def test_service_worker_announces_new_activation_to_clients():
    assert "clients.claim()" in SW_JS
    assert 'postMessage({ type: "sw-updated" })' in SW_JS
    assert 'type: "window"' in SW_JS
    # The announcement must fire only after claim, and never reload a client.
    assert SW_JS.index("clients.claim()") < SW_JS.index('postMessage({ type: "sw-updated" })')
    assert "location.reload" not in SW_JS


def test_index_offers_the_ukrainian_update_prompt(client):
    html = client.get("/").text
    assert "{{GYM_VERSION}}" not in html
    assert "Доступна нова версія" in html
    assert "Оновити" in html
    assert 'id="update-banner"' in html
    assert 'id="btn-update"' in html
    # Hidden until a version check finds the server differs from the running shell.
    assert 'id="update-banner" class="update-banner" role="status" aria-live="polite" hidden' in html


def test_served_index_versions_every_shell_asset_url_with_app_version(client):
    import backend.main as main

    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-cache"
    html = response.text
    assert "{{GYM_VERSION}}" not in html
    version = main.APP_VERSION
    for tag in (
        f'<link rel="stylesheet" href="/static/styles.css?v={version}">',
        f'<script src="/static/timer.js?v={version}" defer></script>',
        f'<script src="/static/draft.js?v={version}" defer></script>',
        f'<script src="/static/i18n.js?v={version}" defer></script>',
        f'<script src="/static/build-info.js?v={version}" defer></script>',
        f'<script src="/static/app.js?v={version}" defer></script>',
    ):
        assert tag in html, tag
    assert (
        html.index("/static/timer.js")
        < html.index("/static/draft.js")
        < html.index("/static/i18n.js")
        < html.index("/static/build-info.js")
        < html.index("/static/app.js")
    )
    # Manifest and icons stay un-versioned: the manifest is a dynamic route.
    assert 'href="/manifest.webmanifest"' in html
    assert 'href="/static/icons/icon-192.png"' in html
    assert "/manifest.webmanifest?v=" not in html
    assert "/static/icons/icon-192.png?v=" not in html


def test_service_worker_registration_url_stays_unversioned():
    assert 'window.__GYM_RUNTIME__ === "local" ? "sw.js" : "/sw.js";' in APP_JS
    assert "navigator.serviceWorker.register(swUrl)" in APP_JS
    assert "swUrl ?v=" not in APP_JS


def test_root_service_worker_precaches_build_info_and_serves_shell_network_first():
    assert 'const CACHE_NAME = "gym-tracker-v78";' in SW_JS
    shell = re.search(r"const SHELL = \[(.*?)\];", SW_JS, re.S).group(1)
    assert '"/static/build-info.js"' in shell
    network = re.search(r"const NETWORK_FIRST = new Set\(\[(.*?)\]\);", SW_JS, re.S).group(1)
    for path in (
        "/",
        "/manifest.webmanifest",
        "/static/app.js",
        "/static/draft.js",
        "/static/i18n.js",
        "/static/timer.js",
        "/static/styles.css",
        "/static/build-info.js",
    ):
        assert f'"{path}"' in network, path
    # The precache keys stay un-versioned; the markup requests versioned URLs.
    assert "?v=" not in shell
    branch = SW_JS[
        SW_JS.index("if (NETWORK_FIRST.has(url.pathname))") : SW_JS.index("// Exercise photos")
    ]
    assert 'fetch(request, { cache: "no-store" })' in branch
    assert "caches.open(CACHE_NAME).then((cache) => cache.put(request, copy))" in branch
    assert ".catch(() => caches.match(request, { ignoreSearch: true }))" in branch
    assert ".catch(() => caches.match(request))" not in branch
    # Exercise photos stay lazy cache-first and never install-precached.
    assert "/static/exercises" not in shell
    photos = SW_JS[
        SW_JS.index('url.pathname.startsWith("/static/exercises/")') : SW_JS.index(
            "// Static assets: cache-first"
        )
    ]
    assert "caches.match(request)" not in photos


def test_index_loads_build_info_before_app_js(client):
    import backend.main as main

    html = client.get("/").text
    build_tag = f'<script src="/static/build-info.js?v={main.APP_VERSION}" defer></script>'
    assert build_tag in html
    assert (
        html.index("/static/i18n.js")
        < html.index("/static/build-info.js")
        < html.index("/static/app.js")
    )


def test_app_js_update_prompt_compares_running_shell_with_server_version():
    assert "window.__GYM_BUILD_VERSION__" in APP_JS
    assert "function runningBuildVersion()" in APP_JS
    assert "function applyUpdateStatus(" in APP_JS
    apply = APP_JS[APP_JS.index("function applyUpdateStatus(") : APP_JS.index("async function refreshServerVersion")]
    assert "banner.hidden = !mismatch" in apply
    prompt = APP_JS[APP_JS.index("function initUpdatePrompt()") : APP_JS.index("function registerServiceWorkerEarly()")]
    assert "banner.hidden = false" not in prompt
    assert prompt.count("refreshServerVersion()") == 2
    refresh = APP_JS[
        APP_JS.index("async function refreshServerVersion()") : APP_JS.index(
            "function checkForServiceWorkerUpdate()"
        )
    ]
    assert 'api("/api/version", { cache: "no-store" })' in refresh
    assert "applyUpdateStatus(latest)" in refresh


def test_app_js_handles_update_message_and_reloads_only_on_tap():
    assert "sw-updated" in APP_JS
    assert '("serviceWorker" in navigator)' in APP_JS
    assert 'addEventListener("message"' in APP_JS
    assert "window.location.reload()" in APP_JS
    # The reload lives in the click handler for the prompt button, not on boot.
    assert 'button.addEventListener("click", () => window.location.reload())' in APP_JS
    assert "setTimeout(() => window.location.reload" not in APP_JS
    assert "setInterval(() => window.location.reload" not in APP_JS


def test_app_js_looks_up_optional_controls_defensively():
    """A cached script against newer markup must degrade, not abort boot()."""
    assert "function on(selector, eventName, handler)" in APP_JS
    assert 'if (!output) return;' in APP_JS
    assert 'if (!banner || !("serviceWorker" in navigator)) return;' in APP_JS
    # No bare addEventListener on a possibly-missing control inside wireEvents.
    assert '$("#btn-generate").addEventListener' not in APP_JS
    assert '$("#history-output").addEventListener' not in APP_JS
