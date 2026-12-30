"""Open-source repository hygiene contract (repo-hygiene spec, #155).

Pins the community files a public repository needs: verbatim MIT LICENSE,
third-party notices that separate Unlicense exercise data from GART's own
illustrations, CONTRIBUTING, CODE_OF_CONDUCT, SECURITY, CHANGELOG, the editor /
issue / pull-request / Dependabot configuration and the public export allowlist.
"""

from __future__ import annotations

import configparser
import re
from pathlib import Path

import pytest
import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent

LICENSE_PATH = PROJECT_ROOT / "LICENSE"
NOTICES_PATH = PROJECT_ROOT / "THIRD_PARTY_NOTICES.md"
CONTRIBUTING_PATH = PROJECT_ROOT / "CONTRIBUTING.md"
COC_PATH = PROJECT_ROOT / "CODE_OF_CONDUCT.md"
SECURITY_PATH = PROJECT_ROOT / "SECURITY.md"
CHANGELOG_PATH = PROJECT_ROOT / "CHANGELOG.md"
EDITORCONFIG_PATH = PROJECT_ROOT / ".editorconfig"
README_PATH = PROJECT_ROOT / "README.md"
ISSUE_TEMPLATE_DIR = PROJECT_ROOT / ".github" / "ISSUE_TEMPLATE"
PR_TEMPLATE_PATH = PROJECT_ROOT / ".github" / "PULL_REQUEST_TEMPLATE.md"
DEPENDABOT_PATH = PROJECT_ROOT / ".github" / "dependabot.yml"
ALLOWLIST_PATH = PROJECT_ROOT / "scripts" / "public-export.txt"
REQUIREMENTS_DEV_PATH = PROJECT_ROOT / "requirements-dev.txt"

REPO_URL = "https://github.com/oleksii-klots/gart-gym-tracker"
SECURITY_POLICY_URL = f"{REPO_URL}/security/policy"

COMMUNITY_FILES = {
    "LICENSE": LICENSE_PATH,
    "THIRD_PARTY_NOTICES.md": NOTICES_PATH,
    "CONTRIBUTING.md": CONTRIBUTING_PATH,
    "CODE_OF_CONDUCT.md": COC_PATH,
    "SECURITY.md": SECURITY_PATH,
    "CHANGELOG.md": CHANGELOG_PATH,
    ".editorconfig": EDITORCONFIG_PATH,
    ".github/ISSUE_TEMPLATE/bug_report.yml": ISSUE_TEMPLATE_DIR / "bug_report.yml",
    ".github/ISSUE_TEMPLATE/feature_request.yml": ISSUE_TEMPLATE_DIR / "feature_request.yml",
    ".github/ISSUE_TEMPLATE/config.yml": ISSUE_TEMPLATE_DIR / "config.yml",
    ".github/PULL_REQUEST_TEMPLATE.md": PR_TEMPLATE_PATH,
    ".github/dependabot.yml": DEPENDABOT_PATH,
}

MIT_BODY = """Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE."""

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
ISSUE_FORM_TYPES = {"markdown", "textarea", "input", "dropdown", "checkboxes"}
ISSUE_FORM_FIELDS = {
    "bug_report.yml": {
        "what-happened",
        "steps",
        "expected",
        "actual",
        "version",
        "environment",
        "device",
        "logs",
    },
    "feature_request.yml": {"problem", "solution", "alternatives", "context"},
}
ISSUE_FORM_LABELS = {"bug_report.yml": "bug", "feature_request.yml": "enhancement"}


def _read(path: Path) -> str:
    assert path.is_file(), f"{path.relative_to(PROJECT_ROOT)} is missing"
    return path.read_text(encoding="utf-8")


def _load_yaml(path: Path):
    assert path.is_file(), f"{path.relative_to(PROJECT_ROOT)} is missing"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


# ------------------------------------------------------------------ presence
@pytest.mark.parametrize("relative_path", sorted(COMMUNITY_FILES))
def test_community_file_exists_and_is_not_empty(relative_path):
    path = COMMUNITY_FILES[relative_path]
    assert path.is_file(), f"{relative_path} is missing"
    assert path.stat().st_size > 0, f"{relative_path} is empty"


# ------------------------------------------------------------------- LICENSE
def test_license_is_verbatim_mit_with_copyright_line():
    text = _read(LICENSE_PATH)
    expected = f"MIT License\n\nCopyright (c) 2026 Oleksii Klots\n\n{MIT_BODY}\n"
    assert text == expected


def test_readme_license_section_links_license_and_notices():
    readme = _read(README_PATH)
    assert "\n## License & third-party notices\n" in readme
    section = readme[readme.rindex("## License & third-party notices"):]
    assert "[LICENSE](LICENSE)" in section
    assert "[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)" in section
    # the relative links resolve to real repository files
    assert (PROJECT_ROOT / "LICENSE").is_file()
    assert (PROJECT_ROOT / "THIRD_PARTY_NOTICES.md").is_file()


# -------------------------------------------------------- third-party notices
def test_third_party_notices_name_free_exercise_db_and_unlicense():
    text = _read(NOTICES_PATH)
    assert "free-exercise-db" in text
    assert "https://github.com/yuhonas/free-exercise-db" in text
    assert "Unlicense" in text
    for vendored in (
        "scripts/fedb/exercises.json",
        "scripts/fedb/import_manifest.json",
        "scripts/fedb/ua_names.json",
        "scripts/fedb/instructions_uk.json",
    ):
        assert vendored in text, vendored
    assert "876" in text and "296" in text


def test_third_party_notices_state_illustrations_are_original_artwork():
    text = _read(NOTICES_PATH)
    assert "original" in text.lower()
    assert "AI-generated" in text
    assert "static/exercises/" in text and "site/assets/exercises/" in text
    assert "348" in text and "12" in text
    assert "not upstream free-exercise-db photos" in text
    assert "does not apply to these illustrations" in text


def test_third_party_notices_record_no_other_bundled_third_party_assets():
    text = _read(NOTICES_PATH)
    assert "No bundled web fonts" in text
    assert "No vendored JavaScript libraries" in text
    assert "requirements.txt" in text
    assert "[LICENSE](LICENSE)" in text


# ----------------------------------------------------------------- CONTRIBUTING
def test_contributing_documents_setup_and_test_commands():
    text = _read(CONTRIBUTING_PATH)
    assert "[AGENTS.md](AGENTS.md)" in text
    assert ".venv" in text
    assert "pip install -r requirements.txt -r requirements-dev.txt" in text
    assert "env -u VIRTUAL_ENV -u PYTHONPATH .venv/bin/python -m pytest -p no:warnings" in text
    assert "node --check static/app.js" in text


def test_contributing_documents_workflow_rules():
    text = _read(CONTRIBUTING_PATH)
    assert "openspec/specs/" in text
    assert "openspec/changes/<name>/" in text
    assert "openspec validate" in text
    assert "static/i18n.js" in text and "backend/i18n.py" in text
    assert "CACHE_NAME" in text and "static/sw.js" in text
    assert "tests/test_localization.py" in text
    assert "CHANGELOG.md" in text and "Unreleased" in text
    assert "`en`" in text and "`uk`" in text


# ------------------------------------------------------------- CODE_OF_CONDUCT
def test_code_of_conduct_adopts_contributor_covenant_2_1():
    text = _read(COC_PATH)
    assert "Contributor Covenant" in text
    assert "version 2.1" in text
    assert "Community Impact Guidelines" in text


def test_code_of_conduct_routes_reports_through_github_without_email():
    text = _read(COC_PATH)
    assert "GitHub private reporting" in text
    assert "Security" in text and "Report a" in text
    assert "oleksii-klots" in text
    assert "mailto:" not in text.lower()
    assert EMAIL_RE.search(text) is None, "CODE_OF_CONDUCT.md must not carry an email address"


# -------------------------------------------------------------------- SECURITY
def test_security_states_supported_versions_and_reporting_route():
    text = _read(SECURITY_PATH)
    assert "`1.x`" in text
    assert "Report a vulnerability" in text
    assert "Security" in text
    assert "public issue" in text


def test_security_documents_self_hosted_and_ai_key_scope():
    text = _read(SECURITY_PATH)
    assert "no authentication" in text
    assert "reverse proxy" in text
    assert "GYM_AI_*" in text
    assert "Static site and offline PWA" in text


# ----------------------------------------------------- issue / PR templates
@pytest.mark.parametrize("form_name", sorted(ISSUE_FORM_FIELDS))
def test_issue_form_parses_as_yaml_with_typed_body(form_name):
    data = _load_yaml(ISSUE_TEMPLATE_DIR / form_name)
    assert isinstance(data, dict), form_name
    assert isinstance(data.get("name"), str) and data["name"].strip()
    assert isinstance(data.get("description"), str) and data["description"].strip()
    assert ISSUE_FORM_LABELS[form_name] in data.get("labels", [])
    body = data.get("body")
    assert isinstance(body, list) and body
    for item in body:
        assert isinstance(item, dict)
        assert item.get("type") in ISSUE_FORM_TYPES, item
        assert isinstance(item.get("attributes"), dict), item
    typed = {item["id"]: item for item in body if "id" in item}
    assert set(typed) == ISSUE_FORM_FIELDS[form_name]
    for item in typed.values():
        assert item["attributes"].get("label"), item


def test_bug_report_form_covers_version_environment_and_optional_logs():
    body = _load_yaml(ISSUE_TEMPLATE_DIR / "bug_report.yml")["body"]
    typed = {item["id"]: item for item in body if "id" in item}
    assert any(item["type"] == "markdown" for item in body)
    assert typed["version"]["type"] == "input"
    assert typed["environment"]["type"] == "dropdown"
    assert len(typed["environment"]["attributes"].get("options", [])) >= 2
    assert typed["logs"]["type"] == "textarea"
    assert typed["logs"].get("validations", {}).get("required") is False


def test_issue_template_config_disables_blank_issues_and_links_security_policy():
    data = _load_yaml(ISSUE_TEMPLATE_DIR / "config.yml")
    assert data["blank_issues_enabled"] is False
    links = data.get("contact_links")
    assert isinstance(links, list) and links
    for entry in links:
        assert isinstance(entry, dict)
        for key in ("name", "url", "about"):
            assert isinstance(entry.get(key), str) and entry[key].strip(), (key, entry)
    assert any(entry["url"] == SECURITY_POLICY_URL for entry in links)


def test_pull_request_template_lists_review_checklist():
    text = _read(PR_TEMPLATE_PATH)
    assert text.count("- [ ]") >= 6
    assert "pytest" in text
    assert "node --check static/app.js" in text
    assert "CACHE_NAME" in text
    assert "`en`" in text and "`uk`" in text
    assert "CHANGELOG.md" in text and "Unreleased" in text
    assert "OpenSpec" in text and "openspec/changes/" in text


# ------------------------------------------------------------------ CHANGELOG
def test_changelog_follows_keep_a_changelog_with_unreleased_and_1_0_0():
    text = _read(CHANGELOG_PATH)
    assert "Keep a Changelog" in text
    assert "Semantic Versioning" in text
    assert "## [Unreleased]" in text
    assert "## [1.0.0] - 2026-12-29" in text
    assert "### Added" in text


def test_changelog_1_0_0_summarises_product_features_without_release_log():
    text = _read(CHANGELOG_PATH)
    assert "[1.0.0]" in text
    section = text[text.index("## [1.0.0]"):]
    assert "### Added" in section
    bullets = [line for line in section.splitlines() if line.startswith("- ")]
    assert len(bullets) >= 6
    lowered = section.lower()
    for feature in (
        "generator",
        "session log",
        "exercise library",
        "english and ukrainian",
        "offline pwa",
        "ai coach",
        "history digest",
        "docker",
        "cloudflare workers",
    ):
        assert feature in lowered, feature
    # not the internal release log and no infrastructure detail
    assert re.search(r"\b0\.1\.\d+\b", section) is None
    for internal in ("ghcr.io", "wrangler", "github actions", "release workflow", "pipeline"):
        assert internal not in lowered, internal


# ------------------------------------------------------------------ editorconfig
def test_editorconfig_declares_root_and_repository_style():
    text = _read(EDITORCONFIG_PATH)
    assert text.startswith("root = true\n")
    assert text.index("root = true") < text.index("[")
    # `root = true` precedes the first section header: parse under a synthetic preamble section.
    parser = configparser.ConfigParser()
    parser.read_string("[__preamble__]\n" + text)
    assert parser["__preamble__"]["root"] == "true"
    general = parser["*"]
    assert general["charset"] == "utf-8"
    assert general["end_of_line"] == "lf"
    assert general["insert_final_newline"] == "true"
    assert general["trim_trailing_whitespace"] == "true"
    python = parser["*.py"]
    assert python["indent_style"] == "space"
    assert python["indent_size"] == "4"
    web = parser["*.{js,css,html,json,yml,yaml}"]
    assert web["indent_style"] == "space"
    assert web["indent_size"] == "2"
    assert parser["*.md"]["trim_trailing_whitespace"] == "false"
    assert parser["Makefile"]["indent_style"] == "tab"


# ------------------------------------------------------------------- Dependabot
def test_dependabot_configures_three_ecosystems_weekly_with_groups():
    data = _load_yaml(DEPENDABOT_PATH)
    assert data["version"] == 2
    updates = data.get("updates")
    assert isinstance(updates, list) and len(updates) == 3
    by_ecosystem = {entry["package-ecosystem"]: entry for entry in updates}
    assert set(by_ecosystem) == {"pip", "github-actions", "docker"}
    for ecosystem, entry in by_ecosystem.items():
        assert entry["directory"] == "/", ecosystem
        assert entry["schedule"]["interval"] == "weekly", ecosystem
        group = entry["groups"]["minor-and-patch"]
        assert set(group["update-types"]) == {"minor", "patch"}, ecosystem


# -------------------------------------------------------- export allowlist
def _allowlist_entries() -> list[str]:
    entries = []
    for raw in _read(ALLOWLIST_PATH).splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        entries.append(line)
    return entries


def test_public_export_allowlist_lists_new_public_files():
    entries = set(_allowlist_entries())
    for relative_path in (
        "README.uk.md",
        "LICENSE",
        "THIRD_PARTY_NOTICES.md",
        "CONTRIBUTING.md",
        "CODE_OF_CONDUCT.md",
        "SECURITY.md",
        "CHANGELOG.md",
        ".editorconfig",
    ):
        assert relative_path in entries, relative_path
    assert ".github/" in entries, "the templates and Dependabot config ship under .github/"


def test_requirements_dev_pins_pyyaml_for_issue_form_validation():
    lines = [line.strip() for line in _read(REQUIREMENTS_DEV_PATH).splitlines() if line.strip()]
    assert "pyyaml==6.0.3" in lines
