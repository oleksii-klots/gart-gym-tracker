"""Deployment guard: production runs the published GHCR image, pinned to a release tag.

No YAML dependency on purpose — CI installs only ``requirements.txt`` +
``requirements-dev.txt``, so the compose file is read as text and checked with
regexes. These guards encode the ``deployment`` capability spec:
the compose file must be pull-based (no ``build:``) and pin an explicit
semver release tag, ``X.Y.Z`` or ``vX.Y.Z`` (never the mutable ``latest``).
"""

from __future__ import annotations

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
COMPOSE_PATH = PROJECT_ROOT / "docker-compose.yml"

PUBLISHED_REGISTRIES = (
    "ghcr.io/oleksii-klots/gym-tracker",       # pre-cutover private pin
    "ghcr.io/oleksii-klots/gart-gym-tracker",  # exported / public pin
)
SEMVER_TAG = re.compile(r"^v?\d+\.\d+\.\d+$")


def compose_text() -> str:
    assert COMPOSE_PATH.is_file(), f"missing {COMPOSE_PATH}"
    return COMPOSE_PATH.read_text(encoding="utf-8")


def image_reference() -> str:
    matches = re.findall(r"^\s+image:\s*(\S+)\s*$", compose_text(), flags=re.MULTILINE)
    assert len(matches) == 1, f"expected exactly one image reference, got {matches}"
    return matches[0]


def test_compose_has_no_build_directive():
    build_lines = [
        line
        for line in compose_text().splitlines()
        if re.match(r"^\s*build\s*:", line)
    ]
    assert build_lines == [], f"compose must not build on the host: {build_lines}"


def test_compose_pins_published_registry_image():
    reference = image_reference()
    repository, _, tag = reference.rpartition(":")
    assert repository in PUBLISHED_REGISTRIES, f"unexpected image repository: {reference}"
    assert SEMVER_TAG.match(tag), f"image must pin an X.Y.Z or vX.Y.Z release tag, got {tag!r}"


def test_compose_never_pins_latest():
    reference = image_reference()
    assert not reference.endswith(":latest"), f"latest is a mutable tag: {reference}"


def test_compose_keeps_runtime_contract():
    text = compose_text()
    assert re.search(r"^\s+container_name:\s*gym-tracker\s*$", text, flags=re.MULTILINE)
    assert '"8099:8099"' in text
    assert "./data:/data" in text
    assert re.search(r"^\s+GYM_DB_PATH:\s*/data/gym\.db\s*$", text, flags=re.MULTILINE)
    assert re.search(r"^\s+healthcheck:\s*$", text, flags=re.MULTILINE)
    assert "urllib.request.urlopen" in text


def test_deploy_docs_cover_login_pull_upgrade_rollback():
    readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    self_hosting = (PROJECT_ROOT / "docs" / "self-hosting.md").read_text(encoding="utf-8")
    deployment = (PROJECT_ROOT / "docs" / "deployment.md").read_text(encoding="utf-8")
    combined = "\n".join((readme, self_hosting, deployment))
    for required in (
        "docker login ghcr.io",
        "read:packages",
        "docker compose pull",
        "docker compose up -d",
    ):
        assert required in combined, f"deploy docs missing {required!r}"
    assert "no login" in combined.lower(), (
        "deploy docs must state the public registry image needs no login"
    )
    assert "docker compose up --build -d" not in readme, (
        "the primary deploy path must not build on the host"
    )
    assert "docker compose up --build -d" not in self_hosting, (
        "the self-hosting guide must not build on the host"
    )


def test_readme_documents_generic_self_hosting_section():
    readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    self_hosting = (PROJECT_ROOT / "docs" / "self-hosting.md").read_text(encoding="utf-8")
    combined = "\n".join((readme, self_hosting))
    assert "## Self-hosting" in readme
    assert "## Self-hosting" in self_hosting
    assert "[docs/self-hosting.md](docs/self-hosting.md)" in readme
    assert "[Rollback to a previous tag](#rollback-to-a-previous-tag)" in combined
    for required in (
        "### Quick start (Docker Compose)",
        "### Registry access",
        "### Data volume",
        "### Backup & restore",
        "### Upgrade (tag re-pin)",
        "### Rollback to a previous tag",
        "### HTTPS and PWA install",
        "`./data` is bind-mounted to `/data`",
        "/data/gym.db",
        "secure context",
        "`read:packages`",
    ):
        assert required in combined, f"self-hosting docs missing {required!r}"


def test_readme_has_no_private_infrastructure_detail():
    rfc1918 = re.compile(
        r"\b(?:10(?:\.\d{1,3}){3}|172\.(?:1[6-9]|2\d|3[01])(?:\.\d{1,3}){2}|192\.168(?:\.\d{1,3}){2})\b"
    )
    paths = [PROJECT_ROOT / "README.md", *sorted((PROJECT_ROOT / "docs").glob("*.md"))]
    for path in paths:
        text = path.read_text(encoding="utf-8")
        assert rfc1918.search(text) is None, f"{path.name} must not contain an RFC1918 address"
        assert "ssh " not in text, f"{path.name} must not contain an ssh command"
        assert "scp " not in text, f"{path.name} must not contain an scp command"
        assert "/opt/" not in text, f"{path.name} must not contain a host path"
        assert "homelab" not in text.lower(), f"{path.name} must not name private infrastructure"
        assert re.search(r"docker login ghcr\.io\s+-u\b", text) is None, (
            f"{path.name} must not pin a registry login account name"
        )
