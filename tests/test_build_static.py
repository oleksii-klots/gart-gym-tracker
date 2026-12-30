"""Offline static build contract (offline-browser-runtime §4 + §5.1, issue #91;
public-docs-and-cloudflare-deploy §2 + §4.1, issue #92).

Pins the combined Cloudflare Workers Static Assets bundle produced by ``scripts/build_static.py``:
docs at ``/`` with the validated release version injected, the self-contained
``/app/`` offline bundle, ``_headers`` cache rules, fail-fast version handling,
the curated starter database, the runtime lock and its drift guards, the
25 MiB per-file cap, the 20,000-file count guard, internal link validation, and
the generated shell / manifest / service worker contracts. One real build runs
per test session into a temporary directory (downloads are verified and cached
outside the repository).
"""

from __future__ import annotations

import copy
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import build_static

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BUILD_VERSION = "v9.9.9-buildtest"


def _locked_pins() -> dict[str, str]:
    return build_static.parse_requirements(
        build_static.REQUIREMENTS_PATH.read_text(encoding="utf-8")
    )


@pytest.fixture(scope="session")
def built(tmp_path_factory):
    """One real build of <out>/app/ shared by the layout assertions."""
    out = tmp_path_factory.mktemp("static-build") / "dist"
    summary = build_static.build(
        version=BUILD_VERSION,
        out=out,
        cache_dir=build_static.DEFAULT_CACHE_DIR,
        site_url="https://example.test",
    )
    app = out / "app"
    assert app.is_dir(), summary
    return {"out": out, "app": app, "summary": summary}


def _shell_entries(sw_text: str) -> list[str]:
    match = re.search(r"const SHELL = \[\n(.*?)\n\];", sw_text, re.S)
    assert match, "generated sw.js has no SHELL array"
    return re.findall(r'"([^"]+)"', match.group(1))


def _network_first_entries(sw_text: str) -> list[str]:
    match = re.search(r"const NETWORK_FIRST = new Set\(\[\n(.*?)\n\]\);", sw_text, re.S)
    assert match, "generated sw.js has no NETWORK_FIRST set"
    return re.findall(r'new URL\("([^"]+)", SCOPE_URL\)\.pathname', match.group(1))


def _parse_headers(text: str) -> dict[str, dict[str, str]]:
    """Parse Cloudflare Workers Static Assets ``_headers`` into {path: {header: value}}."""
    rules: dict[str, dict[str, str]] = {}
    current: str | None = None
    for line in text.splitlines():
        if not line.strip():
            continue
        if line[0].isspace():
            assert current is not None, f"header line without a path rule: {line!r}"
            name, sep, value = line.strip().partition(":")
            assert sep == ":" and name.strip() and value.strip(), f"malformed header line: {line!r}"
            assert name.strip() not in rules[current], f"duplicate header {name!r} for {current}"
            rules[current][name.strip()] = value.strip()
        else:
            assert line.startswith("/"), f"rule path must start with '/': {line!r}"
            current = line.strip()
            assert current not in rules, f"duplicate rule path {current!r}"
            rules[current] = {}
    assert rules, "no _headers rules found"
    return rules


# --------------------------------------------------------------- fail fast CLI
def test_missing_version_exits_nonzero_and_writes_no_partial_artifact(tmp_path, capsys):
    out = tmp_path / "dist"
    code = build_static.main(["--out", str(out)])

    captured = capsys.readouterr()
    assert code != 0
    assert "version" in captured.err.lower()
    assert "--version" in captured.err
    assert not out.exists()
    assert not (out / "app").exists()


@pytest.mark.parametrize("blank", ["", "   ", "\t\n"])
def test_blank_version_exits_nonzero_and_writes_no_partial_artifact(tmp_path, capsys, blank):
    out = tmp_path / "dist"
    code = build_static.main(
        ["--version", blank, "--site-url", "https://example.test", "--out", str(out)]
    )

    captured = capsys.readouterr()
    assert code != 0
    assert "version" in captured.err.lower()
    assert not out.exists()
    assert not (out / "app").exists()


def test_build_function_rejects_blank_version_without_touching_output(tmp_path):
    out = tmp_path / "dist"
    with pytest.raises(build_static.BuildError, match="version"):
        build_static.build(version="   ", out=out, site_url="https://example.test")
    assert not out.exists()


def test_cli_subprocess_without_version_fails_fast(tmp_path):
    out = tmp_path / "cli-dist"
    result = subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "scripts" / "build_static.py"), "--out", str(out)],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "version" in result.stderr.lower()
    assert not out.exists()
    assert not (out / "app").exists()


def test_version_tag_must_be_non_blank_and_safe():
    assert build_static.validate_version(" v0.1.54 ") == "v0.1.54"
    assert build_static.validate_version("v0.0.0-probe") == "v0.0.0-probe"
    for bad in [None, "", "   ", "v0.1.54 beta", "v1/../../escape", "v1<script>"]:
        with pytest.raises(build_static.BuildError):
            build_static.validate_version(bad)


# --------------------------------------------------------------- site URL
def test_missing_site_url_exits_nonzero_naming_the_flag_and_env_var(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("PUBLIC_SITE_URL", raising=False)
    out = tmp_path / "dist"
    code = build_static.main(["--version", BUILD_VERSION, "--out", str(out)])

    captured = capsys.readouterr()
    assert code != 0
    assert "--site-url" in captured.err
    assert "PUBLIC_SITE_URL" in captured.err
    assert not out.exists()
    assert not (out / "app").exists()


def test_validate_site_url_strips_trailing_slash_and_accepts_http_and_https():
    assert build_static.validate_site_url("https://example.test/") == "https://example.test"
    assert build_static.validate_site_url(" http://example.test// ") == "http://example.test"
    assert build_static.validate_site_url("https://example.test") == "https://example.test"


@pytest.mark.parametrize(
    "bad",
    [None, "", "   ", "ftp://example.test", "example.test", "https://", "//example.test"],
)
def test_validate_site_url_rejects_missing_or_invalid_urls(bad):
    with pytest.raises(build_static.BuildError) as excinfo:
        build_static.validate_site_url(bad)
    message = str(excinfo.value)
    assert "--site-url" in message
    assert "PUBLIC_SITE_URL" in message or "valid http(s) URL" in message


def test_stage_site_injects_site_url_into_canonical_and_og_url(tmp_path):
    site_dir = tmp_path / "site"
    site_dir.mkdir()
    (site_dir / "index.html").write_text(
        '<head><link rel="canonical" href="{{PUBLIC_SITE_URL}}/">'
        '<meta property="og:url" content="{{PUBLIC_SITE_URL}}/">'
        "<title>{{GYM_VERSION}}</title></head>",
        encoding="utf-8",
    )
    dest = tmp_path / "dest"
    dest.mkdir()

    stats = build_static.stage_site(site_dir, dest, "v1.2.3", "https://example.test")

    html = (dest / "index.html").read_text(encoding="utf-8")
    assert 'rel="canonical" href="https://example.test/"' in html
    assert 'property="og:url" content="https://example.test/"' in html
    assert "<title>v1.2.3</title>" in html
    assert "{{PUBLIC_SITE_URL}}" not in html
    assert "{{GYM_VERSION}}" not in html
    assert stats["site_url_placeholders"] == 2


def test_stage_site_requires_both_placeholders_in_index_html(tmp_path):
    site_dir = tmp_path / "site"
    site_dir.mkdir()
    (site_dir / "index.html").write_text("<title>{{GYM_VERSION}}</title>", encoding="utf-8")
    dest = tmp_path / "dest"
    dest.mkdir()
    with pytest.raises(build_static.BuildError, match="PUBLIC_SITE_URL"):
        build_static.stage_site(site_dir, dest, "v1.2.3", "https://example.test")


@pytest.mark.parametrize(
    ("version", "site_url", "needle"),
    [
        ("{{GYM_VERSION}}", "https://example.test", "{{GYM_VERSION}}"),
        ("v1.2.3", "{{PUBLIC_SITE_URL}}", "{{PUBLIC_SITE_URL}}"),
    ],
)
def test_stage_site_rejects_emitted_html_that_still_contains_a_placeholder(
    tmp_path, version, site_url, needle
):
    site_dir = tmp_path / "site"
    site_dir.mkdir()
    (site_dir / "index.html").write_text(
        "<title>{{GYM_VERSION}}</title>"
        '<link rel="canonical" href="{{PUBLIC_SITE_URL}}/">',
        encoding="utf-8",
    )
    dest = tmp_path / "dest"
    dest.mkdir()
    with pytest.raises(build_static.BuildError, match="still contains") as excinfo:
        build_static.stage_site(site_dir, dest, version, site_url)
    assert needle in str(excinfo.value)


def test_main_falls_back_to_the_public_site_url_environment_variable(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PUBLIC_SITE_URL", "https://env.example.test/")
    out = tmp_path / "env-dist"
    code = build_static.main(
        [
            "--version",
            BUILD_VERSION,
            "--out",
            str(out),
            "--cache-dir",
            str(build_static.DEFAULT_CACHE_DIR),
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    html = (out / "index.html").read_text(encoding="utf-8")
    assert 'rel="canonical" href="https://env.example.test/"' in html
    assert 'property="og:url" content="https://env.example.test/"' in html
    assert "{{PUBLIC_SITE_URL}}" not in html


def test_cli_subprocess_without_site_url_fails_fast_naming_the_flag(tmp_path):
    out = tmp_path / "cli-site-dist"
    env = {key: value for key, value in os.environ.items() if key != "PUBLIC_SITE_URL"}
    result = subprocess.run(
        [
            sys.executable,
            str(PROJECT_ROOT / "scripts" / "build_static.py"),
            "--version",
            BUILD_VERSION,
            "--out",
            str(out),
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert result.returncode != 0
    assert "--site-url" in result.stderr
    assert not out.exists()


# ---------------------------------------------------------------- runtime lock
def test_committed_lock_records_versions_urls_and_sha256_for_every_wheel():
    lock = build_static.load_lock()
    assert lock["pyodide"]["packages"] == ["sqlite3", "pydantic", "pillow"]
    assert lock["pyodide"]["base_url"].startswith("https://")
    assert lock["wheels"], "runtime lock has no wheels"
    for wheel in lock["wheels"]:
        assert wheel["url"].startswith("https://")
        assert re.fullmatch(r"[0-9a-f]{64}", wheel["sha256"])
        assert wheel["size"] > 0
        assert wheel["file"].endswith("-py3-none-any.whl")
    for runtime_file in lock["pyodide"]["runtime_files"]:
        assert re.fullmatch(r"[0-9a-f]{64}", runtime_file["sha256"])
    for package in lock["pyodide"]["package_files"]:
        assert re.fullmatch(r"[0-9a-f]{64}", package["sha256"])


def test_lock_matches_requirements_direct_dependencies_and_documents_uvicorn():
    lock = build_static.load_lock()
    pins = _locked_pins()
    build_static.validate_version_lock(pins, lock)

    wheel_versions = {build_static.normalize_name(w["name"]): w["version"] for w in lock["wheels"]}
    assert wheel_versions["fastapi"] == pins["fastapi"]
    assert wheel_versions["httpx"] == pins["httpx"]

    direct = lock["direct_requirements"]
    assert set(direct["bundled"]) == {"fastapi", "httpx"}
    assert set(direct["pyodide_bundled"]) == {"pillow"}
    assert set(direct["excluded"]) == {"uvicorn"}
    assert "in-process ASGI" in direct["excluded"]["uvicorn"]
    assert "uvicorn" not in wheel_versions
    assert "pillow" not in wheel_versions
    pillow_files = [
        entry
        for entry in lock["pyodide"]["package_files"]
        if build_static.normalize_name(entry["name"]) == "pillow"
    ]
    assert len(pillow_files) == 1
    assert pillow_files[0]["version"] == "10.2.0"
    assert pillow_files[0]["file"] == "pillow-10.2.0-cp312-cp312-pyodide_2024_0_wasm32.whl"
    assert pins["pillow"] == "13.0.0"


def test_lock_pins_starlette_consistent_with_fastapi_metadata_requirement():
    lock = build_static.load_lock()
    wheel_versions = {build_static.normalize_name(w["name"]): w["version"] for w in lock["wheels"]}
    fastapi_starlette = [
        c for c in lock["constraints"]
        if c["package"] == "starlette" and c["required_by"].startswith("fastapi ")
    ]
    assert fastapi_starlette, "lock records no FastAPI -> starlette constraint"
    for constraint in fastapi_starlette:
        assert build_static.satisfies(wheel_versions["starlette"], constraint["specifier"])


def test_version_drift_guard_fails_when_requirements_pin_changes():
    lock = build_static.load_lock()
    pins = _locked_pins()

    for name in ("fastapi", "httpx"):
        drifted = dict(pins)
        drifted[name] = "999.0.0"
        with pytest.raises(build_static.BuildError, match=name):
            build_static.validate_version_lock(drifted, lock)


def test_version_drift_guard_fails_when_lock_wheel_version_changes():
    lock = build_static.load_lock()
    pins = _locked_pins()

    for name in ("fastapi", "httpx"):
        drifted = copy.deepcopy(lock)
        for wheel in drifted["wheels"]:
            if build_static.normalize_name(wheel["name"]) == name:
                wheel["version"] = "0.0.1-drift"
        with pytest.raises(build_static.BuildError, match=name):
            build_static.validate_version_lock(pins, drifted)


def test_version_drift_guard_rejects_pyodide_bundled_name_missing_from_packages():
    lock = build_static.load_lock()
    pins = _locked_pins()
    drifted = copy.deepcopy(lock)
    drifted["pyodide"]["packages"] = [
        name for name in drifted["pyodide"]["packages"] if name != "pillow"
    ]
    with pytest.raises(build_static.BuildError, match="pillow"):
        build_static.validate_version_lock(pins, drifted)


def test_version_drift_guard_rejects_pyodide_bundled_name_missing_from_package_files():
    lock = build_static.load_lock()
    pins = _locked_pins()
    drifted = copy.deepcopy(lock)
    drifted["pyodide"]["package_files"] = [
        entry
        for entry in drifted["pyodide"]["package_files"]
        if build_static.normalize_name(entry["name"]) != "pillow"
    ]
    with pytest.raises(build_static.BuildError, match="pillow"):
        build_static.validate_version_lock(pins, drifted)


def test_version_drift_guard_rejects_pyodide_bundled_name_duplicated_in_wheels():
    lock = build_static.load_lock()
    pins = _locked_pins()
    drifted = copy.deepcopy(lock)
    drifted["wheels"].append(
        {
            "name": "pillow",
            "version": "10.2.0",
            "file": "pillow-10.2.0-py3-none-any.whl",
            "url": "https://files.pythonhosted.org/packages/example/pillow-10.2.0-py3-none-any.whl",
            "size": 1,
            "sha256": "0" * 64,
        }
    )
    with pytest.raises(build_static.BuildError, match="pillow"):
        build_static.validate_version_lock(pins, drifted)


def test_version_drift_guard_rejects_pyodide_bundled_name_unpinned_in_requirements():
    lock = build_static.load_lock()
    pins = _locked_pins()
    pins.pop("pillow")
    with pytest.raises(build_static.BuildError, match="pillow"):
        build_static.validate_version_lock(pins, lock)


def test_version_drift_guard_rejects_uncovered_requirement_pin():
    lock = build_static.load_lock()
    pins = _locked_pins()
    pins["requests"] = "2.32.0"
    with pytest.raises(build_static.BuildError, match="requests"):
        build_static.validate_version_lock(pins, lock)


def test_lock_shape_rejects_malformed_pyodide_bundled_list():
    lock = build_static.load_lock()
    bad = copy.deepcopy(lock)
    bad["direct_requirements"]["pyodide_bundled"] = "pillow"
    with pytest.raises(build_static.BuildError, match="pyodide_bundled"):
        build_static.validate_lock_shape(bad)
    bad["direct_requirements"]["pyodide_bundled"] = [""]
    with pytest.raises(build_static.BuildError, match="pyodide_bundled"):
        build_static.validate_lock_shape(bad)


def test_version_drift_guard_fails_when_starlette_breaks_fastapi_requirement():
    lock = build_static.load_lock()
    pins = _locked_pins()
    drifted = copy.deepcopy(lock)
    for wheel in drifted["wheels"]:
        if build_static.normalize_name(wheel["name"]) == "starlette":
            wheel["version"] = "1.0.0"
    with pytest.raises(build_static.BuildError, match="starlette"):
        build_static.validate_version_lock(pins, drifted)


def test_version_drift_guard_fails_when_lock_drops_a_wheel_requirement(built):
    lock = build_static.load_lock()
    pins = _locked_pins()
    drifted = copy.deepcopy(lock)
    drifted["constraints"] = [
        c for c in drifted["constraints"]
        if not (c["package"] == "starlette" and c["required_by"].startswith("fastapi "))
    ]
    # Pre-download validation only sees the lock's own constraints; the build's
    # metadata re-derivation catches the dropped constraint from the real wheel.
    build_static.validate_version_lock(pins, drifted)
    app = built["app"]
    wheel_paths = {}
    for entry in drifted["wheels"]:
        wheel_paths[entry["file"]] = app / "runtime" / "wheels" / entry["file"]
    for entry in drifted["pyodide"]["package_files"]:
        wheel_paths[entry["file"]] = app / "runtime" / entry["file"]
    with pytest.raises(build_static.BuildError, match="constraint"):
        build_static.verify_downloaded_wheels(drifted, wheel_paths)


def test_version_drift_guard_rejects_new_undecided_direct_requirement():
    lock = build_static.load_lock()
    pins = _locked_pins()
    pins_with_extra = dict(pins)
    pins_with_extra["pydantic"] = "2.14.4"
    with pytest.raises(build_static.BuildError, match="pydantic"):
        build_static.validate_version_lock(pins_with_extra, lock)


def test_version_drift_guard_requires_a_reason_for_excluded_requirement():
    lock = build_static.load_lock()
    pins = _locked_pins()
    drifted = copy.deepcopy(lock)
    drifted["direct_requirements"]["excluded"]["uvicorn"] = "   "
    with pytest.raises(build_static.BuildError, match="uvicorn"):
        build_static.validate_version_lock(pins, drifted)


def test_version_drift_guard_rejects_wheel_for_excluded_requirement():
    lock = build_static.load_lock()
    pins = _locked_pins()
    drifted = copy.deepcopy(lock)
    drifted["wheels"].append(
        {
            "name": "uvicorn",
            "version": "0.55.0",
            "file": "uvicorn-0.55.0-py3-none-any.whl",
            "url": "https://example.invalid/uvicorn-0.55.0-py3-none-any.whl",
            "size": 1,
            "sha256": "0" * 64,
        }
    )
    with pytest.raises(build_static.BuildError, match="uvicorn"):
        build_static.validate_version_lock(pins, drifted)


def test_parse_requirements_rejects_unpinned_lines():
    with pytest.raises(build_static.BuildError, match="name==version"):
        build_static.parse_requirements("fastapi>=0.1.0\n")


def test_version_specifier_evaluation_handles_common_clauses():
    assert build_static.satisfies("1.10.0", ">=1.6.0")
    assert build_static.satisfies("4.16.0", ">=4.0.0,<5")
    assert build_static.satisfies("1.0.9", "==1.*")
    assert build_static.satisfies("4.16.0", ">=4.6.0,!=4.7.0")
    assert not build_static.satisfies("1.0.0", ">=1.6.0")
    assert not build_static.satisfies("5.0.0", ">=4.0.0,<5")
    assert not build_static.satisfies("4.7.0", ">=4.6.0,!=4.7.0")


# ------------------------------------------------------------- download cache
class _FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return None


def test_fetch_asset_uses_verified_cache_without_network(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    target_dir = cache / "wheels"
    target_dir.mkdir(parents=True)
    payload = b"cached wheel bytes"
    (target_dir / "demo-1.0.0-py3-none-any.whl").write_bytes(payload)
    sha = hashlib.sha256(payload).hexdigest()

    def explode(*args, **kwargs):  # pragma: no cover - only hit on cache miss
        raise AssertionError("network must not be used when the verified cache file exists")

    monkeypatch.setattr(build_static.urllib.request, "urlopen", explode)
    path = build_static.fetch_asset(
        "https://example.invalid/demo-1.0.0-py3-none-any.whl",
        "demo-1.0.0-py3-none-any.whl",
        sha,
        len(payload),
        cache,
        "wheels",
    )
    assert path == target_dir / "demo-1.0.0-py3-none-any.whl"


def test_fetch_asset_rejects_tampered_download_and_leaves_no_partial_file(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    tampered = b"tampered bytes"
    good = b"expected bytes"
    good_sha = hashlib.sha256(good).hexdigest()

    monkeypatch.setattr(
        build_static.urllib.request,
        "urlopen",
        lambda request, timeout=180: _FakeResponse(tampered),
    )
    with pytest.raises(build_static.BuildError, match="sha256 mismatch"):
        build_static.fetch_asset(
            "https://example.invalid/demo-1.0.0-py3-none-any.whl",
            "demo-1.0.0-py3-none-any.whl",
            good_sha,
            len(good),
            cache,
            "wheels",
        )
    assert not (cache / "wheels" / "demo-1.0.0-py3-none-any.whl").exists()
    assert not (cache / "wheels" / "demo-1.0.0-py3-none-any.whl.part").exists()


# ---------------------------------------------------------------- size cap
def test_enforce_file_size_cap_is_strict_at_25_mib(tmp_path):
    assert build_static.MAX_FILE_BYTES == 25 * 1024 * 1024
    root = tmp_path / "tree"
    root.mkdir()
    (root / "small.bin").write_bytes(b"x" * 9)
    (root / "at-limit.bin").write_bytes(b"y" * 10)

    with pytest.raises(build_static.BuildError, match="not strictly smaller"):
        build_static.enforce_file_size_cap(root, 10)

    (root / "at-limit.bin").unlink()
    name, size = build_static.enforce_file_size_cap(root, 10)
    assert (name, size) == ("small.bin", 9)


# ------------------------------------------------------------- built bundle
def test_build_emits_complete_self_contained_app_layout(built):
    app = built["app"]
    summary = built["summary"]

    for relative in [
        "index.html",
        "manifest.webmanifest",
        "sw.js",
        "starter-gym.db",
        "static/app.js",
        "static/draft.js",
        "static/i18n.js",
        "static/timer.js",
        "static/styles.css",
        "static/build-info.js",
        "static/local-runtime.js",
        "static/local-worker.js",
        "static/icons/icon-192.png",
        "backend/main.py",
        "backend/db.py",
        "backend/ai.py",
        "backend/__init__.py",
        "runtime/manifest.json",
        "runtime/lock.json",
        "runtime/pyodide.js",
        "runtime/pyodide.asm.js",
        "runtime/pyodide.asm.wasm",
        "runtime/python_stdlib.zip",
        "runtime/pyodide-lock.json",
    ]:
        assert (app / relative).is_file(), relative

    source_backend = sorted(p.name for p in (PROJECT_ROOT / "backend").glob("*.py"))
    built_backend = sorted(p.name for p in (app / "backend").glob("*.py"))
    assert built_backend == source_backend
    assert not list((app / "backend").glob("*.pyc"))

    source_webp = len(list((PROJECT_ROOT / "static" / "exercises").rglob("*.webp")))
    built_webp = len(list((app / "static" / "exercises").rglob("*.webp")))
    assert source_webp == built_webp == 696
    assert not list((app / "static" / "exercises").rglob("*.jpg"))

    files = [p for p in app.rglob("*") if p.is_file()]
    assert summary["files"] == len(files)
    assert summary["total_bytes"] == sum(p.stat().st_size for p in files)
    largest = max(p.stat().st_size for p in files)
    assert summary["max_file_bytes"] == largest < build_static.MAX_FILE_BYTES
    assert all(p.stat().st_size < build_static.MAX_FILE_BYTES for p in files)
    assert summary["starter_db"]["exercises"] == 365


def test_built_index_preserves_app_shell_markup_and_injects_local_runtime(built):
    app = built["app"]
    source = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
    generated = (app / "index.html").read_text(encoding="utf-8")

    source_ids = set(re.findall(r'id="([^"]+)"', source))
    generated_ids = set(re.findall(r'id="([^"]+)"', generated))
    assert source_ids == generated_ids
    assert set(re.findall(r'data-i18n="([^"]+)"', source)) == set(
        re.findall(r'data-i18n="([^"]+)"', generated)
    )
    assert "local-runtime.js" not in source
    assert "__GYM_RUNTIME__" not in source
    assert 'href="/manifest.webmanifest"' in source

    marker = 'window.__GYM_RUNTIME__ = "local"'
    local_tag = 'src="./static/local-runtime.js"'
    app_tag = f'src="./static/app.js?v={BUILD_VERSION}"'
    assert marker in generated
    assert f'window.GYM_VERSION = "{BUILD_VERSION}"' in generated
    assert generated.index(marker) < generated.index(local_tag) < generated.index(app_tag)
    assert generated.count(local_tag) == 1

    asset_attrs = re.findall(r'(?:href|src)="([^"]+)"', generated)
    github_url = "https://github.com/oleksii-klots/gart-gym-tracker"
    external = [attr for attr in asset_attrs if not attr.startswith("./")]
    # The only non-relative reference is the About-panel GitHub attribution link.
    assert external == [github_url]
    assert f'href="{github_url}" target="_blank" rel="noopener noreferrer"' in generated
    assert 'href="./manifest.webmanifest"' in generated
    assert f'src="./static/app.js?v={BUILD_VERSION}"' in generated

    # Release-scoped shell asset URLs carry the build's --version tag.
    assert "{{GYM_VERSION}}" not in generated
    for tag in (
        f'href="./static/styles.css?v={BUILD_VERSION}"',
        f'src="./static/timer.js?v={BUILD_VERSION}"',
        f'src="./static/draft.js?v={BUILD_VERSION}"',
        f'src="./static/i18n.js?v={BUILD_VERSION}"',
        f'src="./static/build-info.js?v={BUILD_VERSION}"',
        f'src="./static/app.js?v={BUILD_VERSION}"',
    ):
        assert tag in generated, tag
    # Manifest and icons stay un-versioned.
    assert 'href="./manifest.webmanifest?v=' not in generated
    assert './static/icons/icon-192.png?v=' not in generated


def test_built_index_runs_inline_version_guard_before_local_runtime_can_boot_stale_cache(built):
    generated = (built["app"] / "index.html").read_text(encoding="utf-8")
    marker = 'window.__GYM_RUNTIME__ = "local"'
    guard = "window.__GYM_VERSION_GUARD__"
    local_tag = 'src="./static/local-runtime.js"'
    assert generated.count(guard) == 1
    assert generated.index(marker) < generated.index(guard) < generated.index(local_tag)
    assert 'fetch("./runtime/manifest.json", { cache: "no-store" })' in generated
    assert 'gym-tracker-app-' in generated
    assert 'gymTracker.versionReload' in generated
    assert "window.location.reload()" in generated


def test_built_manifest_is_scoped_to_app_and_bakes_version(built):
    manifest = json.loads((built["app"] / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert manifest["start_url"] == "/app/"
    assert manifest["scope"] == "/app/"
    assert manifest["version"] == BUILD_VERSION
    assert manifest["display"] == "standalone"
    assert manifest["name"] and manifest["short_name"]
    for icon in manifest["icons"]:
        assert icon["src"].startswith("/app/static/"), icon

    # Docker's manifest template is untouched: still root scoped.
    source_manifest = json.loads(
        (PROJECT_ROOT / "static" / "manifest.webmanifest").read_text(encoding="utf-8")
    )
    assert source_manifest["start_url"] == "/"
    assert source_manifest["scope"] == "/"
    assert "version" not in source_manifest


def test_built_service_worker_scopes_app_precaches_runtime_and_keeps_photos_lazy(built):
    sw_text = (built["app"] / "sw.js").read_text(encoding="utf-8")
    shell = _shell_entries(sw_text)
    runtime_manifest = json.loads(
        (built["app"] / "runtime" / "manifest.json").read_text(encoding="utf-8")
    )

    assert f'const APP_VERSION = "{BUILD_VERSION}"' in sw_text
    assert "gym-tracker-app-" in sw_text
    assert 'SCOPE_URL = new URL("./", self.location.href)' in sw_text

    for required in [
        "./",
        "./index.html",
        "./manifest.webmanifest",
        "./static/app.js",
        "./static/local-runtime.js",
        "./static/local-worker.js",
        "./static/build-info.js",
        "./starter-gym.db",
        "./backend/main.py",
        "./runtime/manifest.json",
        "./runtime/pyodide.js",
        "./runtime/pyodide.asm.js",
        "./runtime/pyodide.asm.wasm",
        "./runtime/python_stdlib.zip",
        "./runtime/pyodide-lock.json",
    ]:
        assert required in shell, required
    for wheel in runtime_manifest["wheels"]:
        assert f"./runtime/{wheel}" in shell, wheel
    for backend in runtime_manifest["backend"]:
        assert f"./backend/{backend}" in shell, backend

    assert not any("static/exercises" in entry for entry in shell)
    assert "static/exercises/" in sw_text
    assert "EXERCISES_PREFIX" in sw_text
    assert "cache-first" in sw_text.lower()

    for entry in shell:
        if entry == "./":
            continue
        assert (built["app"] / entry[2:]).is_file(), entry


def test_built_build_info_script_names_the_validated_version(built):
    source = (built["app"] / "static" / "build-info.js").read_text(encoding="utf-8")
    assert f'window.__GYM_BUILD_VERSION__ = "{BUILD_VERSION}";' in source
    placeholder = (PROJECT_ROOT / "static" / "build-info.js").read_text(encoding="utf-8")
    assert 'window.__GYM_BUILD_VERSION__ = "";' in placeholder


def test_built_service_worker_prefers_network_for_version_sensitive_shell_with_cache_fallback(built):
    sw_text = (built["app"] / "sw.js").read_text(encoding="utf-8")
    runtime_manifest = json.loads(
        (built["app"] / "runtime" / "manifest.json").read_text(encoding="utf-8")
    )
    entries = _network_first_entries(sw_text)

    expected = {
        "./",
        "./index.html",
        "./manifest.webmanifest",
        "./runtime/manifest.json",
        "./runtime/lock.json",
        "./static/app.js",
        "./static/draft.js",
        "./static/i18n.js",
        "./static/timer.js",
        "./static/styles.css",
        "./static/build-info.js",
        "./static/local-runtime.js",
        "./static/local-worker.js",
        "./backend/main.py",
        "./backend/__init__.py",
    }
    expected |= {f"./backend/{name}" for name in runtime_manifest["backend"]}
    assert set(entries) == expected
    assert len(entries) == len(set(entries)), "duplicate network-first entry"

    # Large runtime assets, the starter DB and icons stay cache-first.
    for cache_first in (
        "./starter-gym.db",
        "./static/icons/logo.png",
        "./runtime/pyodide.js",
        "./runtime/pyodide.asm.wasm",
        "./runtime/python_stdlib.zip",
        "./runtime/wheels/",
    ):
        assert not any(
            entry == cache_first or entry.startswith(cache_first) for entry in entries
        ), cache_first
    assert not any("static/exercises" in entry for entry in entries)

    api = sw_text.index('url.pathname.startsWith("/api/")')
    network_first = sw_text.index("NETWORK_FIRST.has(url.pathname)")
    photos = sw_text.index("url.pathname.startsWith(EXERCISES_PREFIX)")
    cache_first = sw_text.index("cache-first, refresh in background")
    assert api < network_first < photos < cache_first

    branch = sw_text[network_first:photos]
    assert 'fetch(request, { cache: "no-store" })' in branch
    assert "caches.open(CACHE_NAME).then((cache) => cache.put(request, copy))" in branch
    assert ".catch(() => caches.match(request, { ignoreSearch: true }))" in branch
    assert ".catch(() => caches.match(request))" not in branch
    # The precache/network-first lists keep un-versioned keys.
    assert "?v=" not in sw_text[sw_text.index("const SHELL"):sw_text.index("const NETWORK_FIRST")]

    # Photos stay lazy cache-first and are never install-precached.
    shell = _shell_entries(sw_text)
    assert not any("static/exercises" in entry for entry in shell)
    assert "if (cached) return cached;" in sw_text

    # The fallback branch for runtime/wheels/starter DB/icons stays cache-first.
    fallback = sw_text[cache_first:]
    assert "caches.match(request)" in fallback
    assert "return cached || network;" in fallback


def test_built_runtime_manifest_satisfies_the_worker_contract(built):
    app = built["app"]
    manifest = json.loads((app / "runtime" / "manifest.json").read_text(encoding="utf-8"))
    assert set(manifest) == {"version", "packages", "wheels", "backend"}
    assert manifest["version"] == BUILD_VERSION
    assert "sqlite3" in manifest["packages"]
    assert "pydantic" in manifest["packages"]
    assert "main.py" in manifest["backend"]
    assert "__init__.py" in manifest["backend"]
    assert manifest["wheels"], "worker manifest has no wheels"

    for wheel in manifest["wheels"]:
        assert wheel.startswith("wheels/")
        assert ".." not in wheel.split("/")
        assert not re.match(r"^[a-z][a-z0-9+.-]*:", wheel, re.I)
        assert (app / "runtime" / wheel).is_file(), wheel
        assert wheel.endswith("-py3-none-any.whl")

    emitted_lock = json.loads((app / "runtime" / "lock.json").read_text(encoding="utf-8"))
    decisions = {w["file"]: w for w in emitted_lock["wheels"]}
    for entry in emitted_lock["pyodide"]["runtime_files"]:
        decisions[entry["file"]] = entry
    for entry in emitted_lock["pyodide"]["package_files"]:
        decisions[entry["file"]] = entry
    assert len(decisions) == (
        len(emitted_lock["wheels"])
        + len(emitted_lock["pyodide"]["runtime_files"])
        + len(emitted_lock["pyodide"]["package_files"])
    )
    for emitted in manifest["wheels"]:
        assert emitted.split("/", 1)[1] in decisions
    assert "https://" not in json.dumps(emitted_lock)
    assert "http://" not in json.dumps(emitted_lock)


def test_built_runtime_files_match_committed_lock_hashes(built):
    app = built["app"]
    lock = build_static.load_lock()
    for entry in lock["pyodide"]["runtime_files"] + lock["pyodide"]["package_files"]:
        path = app / "runtime" / entry["file"]
        assert path.is_file(), entry["file"]
        assert build_static.sha256_file(path) == entry["sha256"], entry["file"]
        assert path.stat().st_size == entry["size"], entry["file"]
    wheel_paths = {}
    for entry in lock["wheels"]:
        path = app / "runtime" / "wheels" / entry["file"]
        assert path.is_file(), entry["file"]
        assert build_static.sha256_file(path) == entry["sha256"], entry["file"]
        wheel_paths[entry["file"]] = path
    for entry in lock["pyodide"]["package_files"]:
        wheel_paths[entry["file"]] = app / "runtime" / entry["file"]
    # Re-derives the metadata constraints from the staged wheels; fails on drift.
    build_static.verify_downloaded_wheels(lock, wheel_paths)


def test_built_starter_database_is_complete_single_file_delete_journal(built):
    app = built["app"]
    db_path = app / "starter-gym.db"
    assert db_path.is_file()
    assert not (app / "starter-gym.db-wal").exists()
    assert not (app / "starter-gym.db-shm").exists()
    assert not (app / "starter-gym.db-journal").exists()
    assert not list(app.glob("*.db-wal"))
    assert not list(app.glob("*.db-journal"))

    conn = sqlite3.connect(db_path)
    try:
        assert str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower() == "delete"
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("SELECT COUNT(*) FROM exercises").fetchone()[0] == 365
        assert conn.execute("SELECT COUNT(*) FROM exercises WHERE active = 1").fetchone()[0] == 365
        assert (
            conn.execute("SELECT COUNT(*) FROM exercises WHERE source_id IS NOT NULL").fetchone()[0]
            == 296
        )
        crater = conn.execute(
            "SELECT name, name_en, source_id, muscle_group_id, active FROM exercises "
            "WHERE name = ? AND name_en = ?",
            ("Скручування", "Crunches"),
        ).fetchone()
        assert crater == ("Скручування", "Crunches", "Crunches", "abs", 1)
        assert conn.execute("SELECT COUNT(*) FROM workout_templates").fetchone()[0] == 2
        assert conn.execute("SELECT value FROM settings WHERE key = 'language'").fetchone()[0] == "en"
    finally:
        conn.close()


def test_built_shell_and_worker_config_have_zero_external_network_references(built):
    app = built["app"]
    github_url = "https://github.com/oleksii-klots/gart-gym-tracker"
    generated = [
        app / "index.html",
        app / "manifest.webmanifest",
        app / "sw.js",
        app / "runtime" / "manifest.json",
        app / "runtime" / "lock.json",
    ]
    for path in generated:
        text = path.read_text(encoding="utf-8")
        if path.name == "index.html":
            # The About panel's GitHub attribution is the single allowed link;
            # it is opened on tap and never fetched at boot (works offline).
            assert github_url in text
            text = text.replace(github_url, "")
        assert "http://" not in text, path
        assert "https://" not in text, path
        assert "pypi" not in text.lower(), path
        assert "cdn.jsdelivr" not in text.lower(), path


def test_build_fails_when_size_cap_is_exceeded_and_writes_no_partial_artifact(
    tmp_path, capsys, built
):
    out = tmp_path / "cap-dist"
    code = build_static.main(
        [
            "--version",
            BUILD_VERSION,
            "--site-url",
            "https://example.test",
            "--out",
            str(out),
            "--cache-dir",
            str(build_static.DEFAULT_CACHE_DIR),
            "--max-file-bytes",
            str(1024 * 1024),
        ]
    )
    captured = capsys.readouterr()
    assert code != 0
    assert "per-file limit" in captured.err
    assert "not strictly smaller" in captured.err
    assert not out.exists()
    assert not (out / "app").exists()
    assert not list(tmp_path.glob(".cap-dist.build-*"))


# ------------------------------------------------ combined docs + app bundle
def test_combined_build_emits_docs_at_root_and_offline_app_under_app_subpath(built):
    out = built["out"]
    app = built["app"]
    summary = built["summary"]

    for relative in ("index.html", "styles.css", "site.js", "favicon.png", "_headers"):
        assert (out / relative).is_file(), relative
    assert app.is_dir()
    for relative in (
        "app/index.html",
        "app/manifest.webmanifest",
        "app/sw.js",
        "app/starter-gym.db",
        "app/static/app.js",
        "app/runtime/pyodide.js",
    ):
        assert (out / relative).is_file(), relative
    assert not (out / "runtime").exists()
    assert sorted(path.name for path in out.iterdir()) == [
        "_headers",
        "app",
        "assets",
        "favicon.png",
        "index.html",
        "site.js",
        "styles.css",
    ]

    bundle_files = [path for path in out.rglob("*") if path.is_file()]
    assert summary["out"] == str(out.resolve())
    assert summary["app_out"] == str(app.resolve())
    assert summary["bundle"]["files"] == len(bundle_files)
    assert summary["bundle"]["total_bytes"] == sum(path.stat().st_size for path in bundle_files)
    assert summary["bundle"]["max_file_bytes"] == max(path.stat().st_size for path in bundle_files)
    assert summary["bundle"]["files"] > summary["files"], "bundle must include root docs + app"
    assert summary["bundle"]["files"] < build_static.MAX_FILE_COUNT
    assert all(path.stat().st_size < build_static.MAX_FILE_BYTES for path in bundle_files)


def test_combined_build_injects_validated_version_into_badge_and_docker_snippet(built):
    out = built["out"]
    source = (PROJECT_ROOT / "site" / "index.html").read_text(encoding="utf-8")
    generated = (out / "index.html").read_text(encoding="utf-8")

    assert "{{GYM_VERSION}}" not in generated
    assert build_static.VERSION_PLACEHOLDER not in generated
    assert "version-badge" not in generated
    assert f'class="version-tag" data-version="{BUILD_VERSION}">{BUILD_VERSION}</span>' in generated
    assert f"ghcr.io/oleksii-klots/gart-gym-tracker:{BUILD_VERSION}" in generated
    assert generated.count(BUILD_VERSION) >= 3

    # The source keeps its placeholder; only the emitted copy is stamped.
    assert "{{GYM_VERSION}}" in source
    assert BUILD_VERSION not in source
    assert (out / "styles.css").read_bytes() == (PROJECT_ROOT / "site" / "styles.css").read_bytes()
    assert (out / "site.js").read_bytes() == (PROJECT_ROOT / "site" / "site.js").read_bytes()
    assert "{{GYM_VERSION}}" not in (out / "site.js").read_text(encoding="utf-8")


def test_combined_build_emits_cloudflare_headers_for_no_cache_sw_and_immutable_assets(built):
    headers_text = (built["out"] / "_headers").read_text(encoding="utf-8")
    rules = _parse_headers(headers_text)

    for path in build_static.NO_CACHE_PATHS:
        assert rules[path]["Cache-Control"] == "no-cache", path
    assert rules["/app/sw.js"]["Service-Worker-Allowed"] == "/app/"
    for path in build_static.IMMUTABLE_CACHE_PATHS:
        assert rules[path]["Cache-Control"] == "public, max-age=31536000, immutable", path

    for required in (
        "/",
        "/index.html",
        "/styles.css",
        "/site.js",
        "/app/",
        "/app/index.html",
        "/app/sw.js",
        "/app/manifest.webmanifest",
        "/app/static/*.js",
        "/app/static/*.css",
        "/app/static/exercises/*",
        "/app/runtime/*",
    ):
        assert required in rules, required


def test_enforce_file_size_cap_rejects_file_at_25_mib_limit(tmp_path):
    assert build_static.MAX_FILE_BYTES == 25 * 1024 * 1024
    root = tmp_path / "bundle"
    root.mkdir()
    (root / "ok.bin").write_bytes(b"ok")
    oversized = root / "oversized.bin"
    with open(oversized, "wb") as handle:
        handle.truncate(build_static.MAX_FILE_BYTES)

    with pytest.raises(build_static.BuildError, match="25 MiB") as excinfo:
        build_static.enforce_file_size_cap(root)
    message = str(excinfo.value)
    assert "oversized.bin" in message
    assert str(build_static.MAX_FILE_BYTES) in message
    assert "not strictly smaller" in message


def test_enforce_file_count_limit_fails_at_threshold(tmp_path):
    assert build_static.MAX_FILE_COUNT == 20_000
    root = tmp_path / "bundle"
    root.mkdir()
    for index in range(3):
        (root / f"file-{index}.txt").write_text("x", encoding="utf-8")

    assert build_static.enforce_file_count_limit(root, 4) == 3
    with pytest.raises(build_static.BuildError, match="file count") as excinfo:
        build_static.enforce_file_count_limit(root, 3)
    message = str(excinfo.value)
    assert "3" in message and "20,000" in message
    with pytest.raises(build_static.BuildError, match="positive"):
        build_static.enforce_file_count_limit(root, 0)


def test_build_fails_when_file_count_limit_is_reached_and_writes_no_partial_artifact(tmp_path):
    out = tmp_path / "count-dist"
    with pytest.raises(build_static.BuildError, match="file count") as excinfo:
        build_static.build(
            version=BUILD_VERSION,
            out=out,
            cache_dir=build_static.DEFAULT_CACHE_DIR,
            max_files=5,
            site_url="https://example.test",
        )
    assert "guarded limit" in str(excinfo.value)
    assert not out.exists()
    assert not list(tmp_path.glob(".count-dist.build-*"))


def test_internal_link_validation_accepts_app_query_route_anchors_and_external_links(tmp_path):
    root = tmp_path / "bundle"
    (root / "app" / "static").mkdir(parents=True)
    (root / "app" / "manifest.webmanifest").write_text("{}", encoding="utf-8")
    (root / "app" / "static" / "app.js").write_text("// app", encoding="utf-8")
    (root / "styles.css").write_text("body {}", encoding="utf-8")
    (root / "app" / "index.html").write_text(
        '<link rel="manifest" href="./manifest.webmanifest">'
        '<script src="./static/app.js"></script>',
        encoding="utf-8",
    )
    (root / "index.html").write_text(
        '<a href="#top">top</a>'
        '<a href="./app/?lang=en">en</a>'
        '<a href="./app/?lang=uk">uk</a>'
        '<a href="./styles.css">css</a>'
        '<a href="https://example.com/source">external</a>'
        '<a href="mailto:someone@example.com">mail</a>',
        encoding="utf-8",
    )

    assert build_static.validate_internal_links(root) == 5


def test_internal_link_validation_rejects_broken_link_and_names_it(tmp_path):
    root = tmp_path / "bundle"
    (root / "app").mkdir(parents=True)
    (root / "app" / "index.html").write_text("<p>app</p>", encoding="utf-8")
    (root / "index.html").write_text(
        '<a href="./app/typo/?lang=en">broken</a>', encoding="utf-8"
    )

    with pytest.raises(build_static.BuildError, match="broken internal link") as excinfo:
        build_static.validate_internal_links(root)
    message = str(excinfo.value)
    assert "./app/typo/?lang=en" in message
    assert "index.html" in message


def test_build_fails_when_site_link_is_broken_and_writes_no_partial_artifact(tmp_path, monkeypatch):
    broken_site = tmp_path / "site"
    shutil.copytree(PROJECT_ROOT / "site", broken_site)
    index_path = broken_site / "index.html"
    source = index_path.read_text(encoding="utf-8")
    assert 'href="./app/?lang=en"' in source
    index_path.write_text(
        source.replace('href="./app/?lang=en"', 'href="./app/missing/?lang=en"', 1),
        encoding="utf-8",
    )
    monkeypatch.setattr(build_static, "SITE_DIR", broken_site)

    out = tmp_path / "broken-dist"
    with pytest.raises(build_static.BuildError, match="broken internal link") as excinfo:
        build_static.build(
            version=BUILD_VERSION,
            out=out,
            cache_dir=build_static.DEFAULT_CACHE_DIR,
            site_url="https://example.test",
        )
    message = str(excinfo.value)
    assert "./app/missing/?lang=en" in message
    assert "index.html" in message
    assert not out.exists()
    assert not list(tmp_path.glob(".broken-dist.build-*"))
