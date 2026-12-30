"""Guards for the ``version-reporting`` capability.

The running version has exactly one source: the ``GYM_VERSION`` build argument
(the git tag), baked into the image environment by the Dockerfile. These tests
pin the whole chain — resolution, both endpoints, the UI wiring, fail-fast
startup and the build guard — and they never accept a placeholder.

The image/CI assertions read files as text (no YAML/docker dependency), mirroring
``tests/test_deployment.py``.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DOCKERFILE_PATH = PROJECT_ROOT / "Dockerfile"
CI_PATH = PROJECT_ROOT / ".github" / "workflows" / "release.yml"
INDEX_PATH = PROJECT_ROOT / "static" / "index.html"
APP_JS_PATH = PROJECT_ROOT / "static" / "app.js"
BUILD_INFO_PATH = PROJECT_ROOT / "static" / "build-info.js"
MAIN_PATH = PROJECT_ROOT / "backend" / "main.py"


def read(path: Path) -> str:
    assert path.is_file(), f"missing {path}"
    return path.read_text(encoding="utf-8")


# --------------------------------------------------------------------------- #
# Resolution
# --------------------------------------------------------------------------- #
def test_resolve_version_reads_injected_value(monkeypatch):
    import backend.main as main

    monkeypatch.setenv("GYM_VERSION", " v0.1.2 ")
    assert main.resolve_version() == "v0.1.2"


@pytest.mark.parametrize("blank", ["", "   ", "\t\n  "])
def test_resolve_version_rejects_blank(monkeypatch, blank):
    import backend.main as main

    monkeypatch.setenv("GYM_VERSION", blank)
    with pytest.raises(RuntimeError):
        main.resolve_version()


def test_resolve_version_rejects_missing(monkeypatch):
    import backend.main as main

    monkeypatch.delenv("GYM_VERSION", raising=False)
    with pytest.raises(RuntimeError) as excinfo:
        main.resolve_version()
    assert "GYM_VERSION" in str(excinfo.value)


def test_app_version_matches_environment():
    import backend.main as main

    assert main.APP_VERSION == os.environ["GYM_VERSION"].strip()
    assert main.app.version == main.APP_VERSION


def test_backend_has_no_hardcoded_version_literal():
    source = read(MAIN_PATH)
    assert '"1.0.0"' not in source
    assert "'1.0.0'" not in source
    assert '"unknown"' not in source
    assert '"dev"' not in source


def test_startup_without_version_fails_fast():
    """A fresh process without GYM_VERSION must die at import, not report a guess."""
    env = {key: value for key, value in os.environ.items() if key != "GYM_VERSION"}
    result = subprocess.run(
        [sys.executable, "-c", "import backend.main"],
        cwd=PROJECT_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode != 0, "importing the app without GYM_VERSION must fail"
    assert "GYM_VERSION" in result.stderr


# --------------------------------------------------------------------------- #
# API surface
# --------------------------------------------------------------------------- #
def test_api_version_reports_resolved_version(client):
    import backend.main as main

    response = client.get("/api/version")
    assert response.status_code == 200
    assert response.json() == {"version": main.APP_VERSION}


def test_health_reports_resolved_version(client):
    import backend.main as main

    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert body["version"] == main.APP_VERSION


def test_endpoints_report_the_same_version(client):
    assert client.get("/health").json()["version"] == client.get("/api/version").json()["version"]


# --------------------------------------------------------------------------- #
# UI wiring
# --------------------------------------------------------------------------- #
def test_index_has_the_app_menu_footer_version():
    html = read(INDEX_PATH)
    footer = html[html.index('id="app-menu-foot"'):]
    assert 'id="app-menu-foot"' in html
    assert 'GART · ' in footer
    assert 'id="app-version"' in footer
    assert 'class="app-footer"' not in html
    assert "Версія" not in html


def test_app_js_fetches_version_endpoint():
    script = read(APP_JS_PATH)
    assert "/api/version" in script
    assert "app-version" in script


def test_repository_build_info_placeholder_is_empty():
    source = read(BUILD_INFO_PATH)
    assert 'window.__GYM_BUILD_VERSION__ = "";' in source
    assert "__GYM_BUILD_VERSION__" in source


def test_index_loads_build_info_script_before_app_js():
    html = read(INDEX_PATH)
    build_tag = '<script src="/static/build-info.js?v={{GYM_VERSION}}" defer></script>'
    assert build_tag in html
    assert html.index("/static/i18n.js") < html.index(build_tag) < html.index("/static/app.js")


def test_app_js_footer_and_banner_use_running_shell_build_version():
    script = read(APP_JS_PATH)
    assert "window.__GYM_BUILD_VERSION__" in script
    assert "function runningBuildVersion()" in script
    assert "function applyUpdateStatus(" in script
    assert "banner.hidden = !mismatch" in script
    load_version = script[script.index("async function loadVersion()") : script.index("async function boot()")]
    assert "runningBuildVersion()" in load_version
    assert 'api("/api/version")' in load_version
    assert "state.latestVersion = data.version" in load_version
    assert "applyUpdateStatus(data.version)" in load_version
    # The footer keeps the running shell version when present and falls back to
    # the server answer only for an empty build placeholder.
    assert "if (el && !running) el.textContent = data.version;" in load_version


# --------------------------------------------------------------------------- #
# Image build + release pipeline
# --------------------------------------------------------------------------- #
def test_dockerfile_declares_version_arg_without_default():
    arg_lines = [
        line.strip()
        for line in read(DOCKERFILE_PATH).splitlines()
        if re.match(r"^\s*ARG\s+GYM_VERSION\b", line)
    ]
    assert len(arg_lines) == 1, f"expected exactly one GYM_VERSION ARG, got {arg_lines}"
    assert arg_lines[0] == "ARG GYM_VERSION", f"ARG must have no default: {arg_lines[0]!r}"


def test_dockerfile_fails_build_without_version_arg():
    text = read(DOCKERFILE_PATH)
    guard = re.search(r'^RUN\s+test\s+-n\s+"\$GYM_VERSION".*$', text, flags=re.MULTILINE)
    assert guard, "Dockerfile must guard the build with RUN test -n \"$GYM_VERSION\""
    arg_position = text.index("ARG GYM_VERSION")
    assert arg_position < guard.start(), "the ARG must be declared before the guard runs"


def test_dockerfile_bakes_version_into_image_environment():
    text = read(DOCKERFILE_PATH)
    assert re.search(
        r"^ENV\s+GYM_VERSION=\$\{?GYM_VERSION\}?\s*$", text, flags=re.MULTILINE
    ), "the build argument must be baked into the image with ENV GYM_VERSION"


def test_dockerfile_writes_build_info_from_gym_version_after_copying_static():
    text = read(DOCKERFILE_PATH)
    match = re.search(
        r"^RUN\s+printf\s+'window\.__GYM_BUILD_VERSION__ = \"%s\";\\n'\s+\"\$GYM_VERSION\"\s+>\s+static/build-info\.js\s*$",
        text,
        flags=re.MULTILINE,
    )
    assert match, "Dockerfile must write static/build-info.js from $GYM_VERSION"
    assert text.index("ARG GYM_VERSION") < match.start()
    assert text.index('RUN test -n "$GYM_VERSION"') < match.start()
    assert text.index("COPY static ./static") < match.start()


def test_release_workflow_passes_git_tag_as_build_arg():
    workflow = read(CI_PATH)
    assert "GYM_VERSION=${{ github.ref_name }}" in workflow
    assert "build-args:" in workflow
