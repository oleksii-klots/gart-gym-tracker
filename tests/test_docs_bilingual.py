from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
README_UK = ROOT / "README.uk.md"
DOCS = ROOT / "docs"
REPO_SLUG = "oleksii-klots/gart-gym-tracker"
OLD_SLUG = "oleksii-klots/gym-tracker"

IMAGE_RE = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
H2_RE = re.compile(r"^## (.+)$", re.MULTILINE)


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _h2(text: str) -> list[str]:
    return H2_RE.findall(text)


def _local_targets(text: str) -> list[str]:
    targets: list[str] = []
    for raw in LINK_RE.findall(text):
        target = raw.strip().strip("<>").split()[0] if raw.strip() else raw
        if target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        path = unquote(target.split("#", 1)[0])
        if path:
            targets.append(path)
    return targets


def test_readme_opens_with_title_language_switch_before_first_section():
    lines = _text(README).splitlines()
    assert lines[0] == "# GART: Gym Tracker & Coach"
    assert lines[2] == "English | [Українська](README.uk.md)"
    assert lines[2].index("README.uk.md") < _text(README).index("\n## ")


def test_readme_badge_row_uses_the_public_repo_and_main_branch():
    lines = _text(README).splitlines()
    badge_row = lines[4]
    assert badge_row.startswith("[![CI](")
    assert badge_row.count("[![") == 9
    for badge in (
        f"https://github.com/{REPO_SLUG}/actions/workflows/ci.yml/badge.svg?branch=main",
        f"https://github.com/{REPO_SLUG}/actions/workflows/security.yml/badge.svg?branch=main&label=CodeQL",
        f"https://api.securityscorecards.dev/projects/github.com/{REPO_SLUG}/badge",
        f"https://codecov.io/gh/{REPO_SLUG}/branch/main/graph/badge.svg",
        "https://img.shields.io/badge/license-MIT-blue",
        f"https://img.shields.io/github/v/release/{REPO_SLUG}",
        "https://img.shields.io/badge/GHCR-ghcr.io%2Foleksii--klots%2Fgart--gym--tracker-2496ED?logo=docker&logoColor=white",
        "https://img.shields.io/badge/python-3.12-blue?logo=python&logoColor=white",
        "https://img.shields.io/badge/live%20demo-gart.codecraft.pp.ua-22c55e",
    ):
        assert badge in badge_row, badge
    badge_text = "\n".join(lines[:12])
    assert OLD_SLUG not in badge_text
    assert "?branch=master" not in badge_text
    assert f"https://github.com/{REPO_SLUG}/releases" in badge_row
    assert f"https://github.com/{REPO_SLUG}/pkgs/container/gart-gym-tracker" in badge_row


def test_readme_screenshots_are_english_and_exist_under_site_assets():
    images = [i for i in IMAGE_RE.findall(_text(README)) if not i.startswith(("http://", "https://"))]
    assert len(images) == 4
    for image in images:
        assert image.startswith("site/assets/screens/en/"), image
        assert (ROOT / image).is_file(), image
    basenames = {Path(image).name for image in images}
    assert basenames == {"session.png", "workout.png", "history.png", "catalog.png"}


def test_readme_sections_follow_the_documented_order():
    assert _h2(_text(README)) == [
        "Features",
        "Live demo",
        "Quick start",
        "Self-hosting",
        "Configuration",
        "Deploy your own copy",
        "Architecture",
        "Development",
        "Contributing",
        "Security",
        "License & third-party notices",
    ]


def test_readme_configuration_table_lists_every_variable_and_no_silent_fallback():
    readme = _text(README)
    config = readme.split("\n## Configuration\n", 1)[1].split("\n## Deploy your own copy\n", 1)[0]
    for variable in (
        "GYM_DB_PATH",
        "GYM_VERSION",
        "GYM_AI_PROVIDER",
        "GYM_AI_BASE_URL",
        "GYM_AI_MODEL",
        "GYM_AI_API_KEY",
        "GYM_AI_TIMEOUT_S",
        "GYM_AI_TEMPERATURE",
    ):
        assert f"`{variable}`" in config, variable
    assert "| Variable | Default | Meaning |" in config
    assert "No silent fallback" in config
    assert "silently default" in config
    assert "[docs/configuration.md](docs/configuration.md)" in config
    # no fallback to an unset or missing version
    assert "none — required" in config


def test_readme_quick_start_pins_the_public_image_and_documents_compose_pull_up():
    readme = _text(README)
    quick = readme.split("\n## Quick start\n", 1)[1].split("\n## Self-hosting\n", 1)[0]
    assert "image: ghcr.io/oleksii-klots/gart-gym-tracker:vX.Y.Z" in quick
    assert "docker compose pull" in quick
    assert "docker compose up -d" in quick
    assert "docker run" in quick and "ghcr.io/oleksii-klots/gart-gym-tracker:vX.Y.Z" in quick
    assert "vX.Y.Z" in quick and ":latest" not in quick
    assert "./data:/data" in quick or "- ./data:/data" in quick
    assert "GYM_DB_PATH: /data/gym.db" in quick
    lowered = quick.lower()
    assert "public" in lowered and "no login" in lowered
    assert "package is private" not in lowered
    assert "once with a" not in lowered
    assert "read:packages" in quick


def test_readme_links_the_self_hosting_and_development_guides():
    readme = _text(README)
    for target in (
        "docs/self-hosting.md",
        "docs/configuration.md",
        "docs/deployment.md",
        "docs/development.md",
        "CONTRIBUTING.md",
        "CODE_OF_CONDUCT.md",
        "AGENTS.md",
        "SECURITY.md",
        "LICENSE",
        "THIRD_PARTY_NOTICES.md",
    ):
        assert f"]({target})" in readme, target
    architecture = readme.split("\n## Architecture\n", 1)[1].split("\n## Development\n", 1)[0]
    assert "openspec/specs/workout-ui/spec.md" in architecture
    assert "openspec/specs/deployment/spec.md" in architecture


def test_ukrainian_readme_is_general_information_only():
    uk = _text(README_UK)
    lines = uk.splitlines()
    assert lines[0] == "# GART: Трекер і тренер"
    assert "[English](README.md)" in lines[2]
    assert _h2(uk) == [
        "Що таке GART",
        "Можливості",
        "Як відкрити застосунок",
        "Встановлення на телефон",
        "Приватність і дані",
        "Посилання",
    ]
    assert "https://gart.codecraft.pp.ua" in uk
    assert "### iPhone" in uk and "### Android" in uk
    images = IMAGE_RE.findall(uk)
    assert len(images) == 4
    for image in images:
        assert image.startswith("site/assets/screens/uk/"), image
        assert (ROOT / image).is_file(), image
    assert "```" not in uk
    lowered = uk.lower()
    for token in ("docker", "curl", "ghcr.io", "pip ", "npm ", "pytest", "uvicorn", "python3"):
        assert token not in lowered, token
    assert "GYM_" not in uk
    assert re.search(r"\b[A-Z][A-Z0-9_]{2,}=", uk) is None
    assert "/api/" not in uk
    assert "backend/" not in uk and "static/" not in uk


def test_docs_index_links_every_markdown_guide_and_nothing_else():
    index = _text(DOCS / "README.md")
    targets = _local_targets(index)
    expected = sorted(p.name for p in DOCS.glob("*.md") if p.name != "README.md")
    guide_targets = sorted(t for t in targets if t.endswith(".md") and "/" not in t)
    assert guide_targets == expected
    for name in expected:
        assert (DOCS / name).is_file(), name
    assert "../README.md" in index and "../README.uk.md" in index
    assert "design-language.md" in targets and "design-language-audit.md" in targets


def test_every_relative_markdown_link_in_public_docs_and_readmes_resolves():
    sources = [README, README_UK, *sorted(DOCS.glob("*.md"))]
    broken: list[str] = []
    for source in sources:
        for target in _local_targets(_text(source)):
            resolved = (source.parent / target).resolve()
            if not resolved.exists():
                broken.append(f"{source.relative_to(ROOT)} -> {target}")
    assert broken == []


def test_public_docs_reference_only_the_new_repository_on_main():
    sources = [README, README_UK, *sorted(DOCS.glob("*.md"))]
    for source in sources:
        text = _text(source)
        assert OLD_SLUG not in text, source.name
        assert "blob/master" not in text, source.name
        assert "tree/master" not in text, source.name
        assert "?branch=master" not in text, source.name
    site = _text(ROOT / "site" / "index.html")
    assert OLD_SLUG not in site
    assert site.count(REPO_SLUG) >= 5
    assert "blob/master" not in site
    assert f"{REPO_SLUG}/blob/main/LICENSE" in site
    assert "ghcr.io/oleksii-klots/gart-gym-tracker:{{GYM_VERSION}}" in site
    static_index = _text(ROOT / "static" / "index.html")
    assert OLD_SLUG not in static_index
    assert f"https://github.com/{REPO_SLUG}" in static_index
    issue_config = _text(ROOT / ".github" / "ISSUE_TEMPLATE" / "config.yml")
    assert OLD_SLUG not in issue_config
    assert f"https://github.com/{REPO_SLUG}/security/policy" in issue_config


def test_docs_guide_set_documents_self_hosting_configuration_development_and_deployment():
    self_hosting = _text(DOCS / "self-hosting.md")
    for required in (
        "## Self-hosting",
        "### Quick start (Docker Compose)",
        "### Registry access",
        "### Data volume",
        "### Backup & restore",
        "### Restore",
        "### Upgrade (tag re-pin)",
        "### Rollback to a previous tag",
        "### HTTPS and PWA install",
        "### Rollback to a previous tag",
        "ghcr.io/oleksii-klots/gart-gym-tracker",
    ):
        assert required in self_hosting, required
    assert "ghcr.io/oleksii-klots/gym-tracker" not in self_hosting

    configuration = _text(DOCS / "configuration.md")
    for variable in (
        "GYM_DB_PATH",
        "GYM_VERSION",
        "GYM_AI_PROVIDER",
        "GYM_AI_BASE_URL",
        "GYM_AI_MODEL",
        "GYM_AI_API_KEY",
        "GYM_AI_TIMEOUT_S",
        "GYM_AI_TEMPERATURE",
    ):
        assert variable in configuration, variable
    assert "No silent fallback" in configuration
    assert "silently default" in configuration
    assert "settings.language" in configuration

    development = _text(DOCS / "development.md")
    for required in (
        "## Run locally",
        "## Tests and checks",
        "## Project layout",
        "## Exercise library import",
        "## API route overview",
        "pytest",
        "node --test tests/*.test.js",
        "GYM_VERSION",
        "/api/workouts/generate",
    ):
        assert required in development, required
    assert "data/gym.db" in development

    deployment = _text(DOCS / "deployment.md")
    assert deployment.startswith("# Deploy your own copy (Cloudflare Workers)\n")
    assert "Cloudflare Pages" not in deployment
    assert "wrangler.json" in deployment


def test_export_allowlist_includes_the_ukrainian_readme():
    allowlist = _text(ROOT / "scripts" / "public-export.txt")
    entries = [line.strip() for line in allowlist.splitlines() if line.strip() and not line.strip().startswith("#")]
    assert "README.md" in entries
    assert "README.uk.md" in entries
    assert "docs/" in entries


def test_no_shell_or_source_asset_references_the_master_branch():
    for path in [
        ROOT / "README.md",
        ROOT / "README.uk.md",
        *sorted(DOCS.glob("*.md")),
        ROOT / "site" / "index.html",
        ROOT / "static" / "index.html",
        ROOT / "static" / "app.js",
    ]:
        text = _text(path)
        assert not re.search(r"\b(?:blob|tree|branch=)master\b", text), path.relative_to(ROOT)
        assert "gh run list --branch master" not in text, path.relative_to(ROOT)
    assert "## License & third-party notices" in _text(README)
