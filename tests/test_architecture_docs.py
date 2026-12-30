"""Architecture overview, ADR set and their links (public-docs spec).

Contract tests for the standalone architecture documentation: section order, the three Mermaid
diagrams, module/data-model coverage read from the tree, the MADR template on every record, the
ADR index, public-clean rules, the entry links and relative-link resolution.
"""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
ADR = DOCS / "adr"
ARCHITECTURE = DOCS / "architecture.md"
DOCS_INDEX = DOCS / "README.md"
README = ROOT / "README.md"
CONTRIBUTING = ROOT / "CONTRIBUTING.md"

LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
H2_RE = re.compile(r"^## (.+)$", re.MULTILINE)

EXPECTED_SECTIONS = [
    "Context and goals",
    "System components",
    "Runtime modes",
    "Release flow",
    "Backend modules",
    "Frontend modules",
    "Data model",
    "Internationalization",
    "Versioning",
    "Testing strategy",
    "Spec-driven workflow",
    "Where to go next",
]

REQUIRED_ADR_HEADINGS = [
    "Status",
    "Context",
    "Decision",
    "Consequences",
    "Alternatives considered",
]

# Public-clean rules for the new documents. Private agent-tooling names beyond the generic
# `.agents` directory are not repeated here; the public-clean checker enforces the owner
# denylist at export time.
_ARCHIVE_PATH = "openspec/" + "changes/" + "archive"
_OLD_SLUG = "oleksii-klots/" + "gym-tracker"
_ISSUE_REF = re.compile(r"#\d{2,4}\b")
_SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b(password|passwd|secret|token|api[_-]?key)\b\s*[:=]\s*\S"
)
_FORBIDDEN_PATTERNS = [
    ("archive path", re.compile(re.escape(_ARCHIVE_PATH))),
    ("old repository slug", re.compile(re.escape(_OLD_SLUG))),
    ("blob master link", re.compile(r"blob/master")),
    ("tree master link", re.compile(r"tree/master")),
    ("rfc1918 address", re.compile(r"\b10(?:\.\d{1,3}){3}\b")),
    ("rfc1918 address", re.compile(r"\b192\.168(?:\.\d{1,3}){2}\b")),
    ("rfc1918 address", re.compile(r"\b172\.(?:1[6-9]|2\d|3[01])(?:\.\d{1,3}){2}\b")),
    ("host path", re.compile(r"/opt/")),
    ("workers dev hostname", re.compile(r"workers\.dev")),
    ("agent tooling directory", re.compile(r"(?<![\w.-])\.agents(?:\b|/)")),
    ("issue reference", _ISSUE_REF),
]


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _section(text: str, heading: str) -> str:
    marker = f"\n## {heading}\n"
    assert marker in text, heading
    body = text.split(marker, 1)[1]
    return body.split("\n## ", 1)[0]


def _local_targets(text: str) -> list[str]:
    targets: list[str] = []
    for raw in LINK_RE.findall(text):
        stripped = raw.strip()
        target = stripped.split()[0].strip("<>") if stripped else raw
        if target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        path = unquote(target.split("#", 1)[0])
        if path:
            targets.append(path)
    return targets


def _mermaid_blocks(text: str) -> list[str]:
    return [block.strip() for block in re.findall(r"```mermaid\n(.*?)```", text, re.DOTALL)]


def _backend_modules() -> list[str]:
    return sorted(p.stem for p in (ROOT / "backend").glob("*.py") if p.stem != "__init__")


def _static_scripts() -> list[str]:
    return sorted(p.name for p in (ROOT / "static").glob("*.js"))


def _db_tables() -> list[str]:
    source = _text(ROOT / "backend" / "db.py")
    names = set(re.findall(r"CREATE TABLE IF NOT EXISTS\s+([a-z_]+)", source))
    names.update(re.findall(r'table="([a-z_]+)"', source))
    # `*_new` tables are temporary copies built inside a schema migration, not live tables.
    return sorted(name for name in names if not name.endswith("_new"))


def _adr_files() -> list[Path]:
    return sorted(ADR.glob("[0-9][0-9][0-9][0-9]-*.md"))


def _capability_names() -> list[str]:
    return sorted(p.name for p in (ROOT / "openspec" / "specs").iterdir() if p.is_dir())


def test_architecture_overview_has_the_required_sections_in_order():
    assert ARCHITECTURE.is_file()
    text = _text(ARCHITECTURE)
    assert text.startswith("# GART architecture\n")
    assert H2_RE.findall(text) == EXPECTED_SECTIONS


def test_architecture_overview_contains_three_mermaid_diagrams():
    blocks = _mermaid_blocks(_text(ARCHITECTURE))
    assert len(blocks) == 3
    for block in blocks:
        assert block.startswith("flowchart ")
        subgraphs = len(re.findall(r"^\s*subgraph\b", block, re.MULTILINE))
        ends = len(re.findall(r"^\s*end\s*$", block, re.MULTILINE))
        assert subgraphs == ends

    component, runtime, release = blocks
    for needle in (
        "backend",
        "SQLite",
        "service worker",
        "Pyodide",
        "Cloudflare Workers Static Assets",
    ):
        assert needle.lower() in component.lower(), needle

    assert len(re.findall(r"^\s*subgraph\b", runtime, re.MULTILINE)) == 2

    for job in ("guard", "quality", "security", "image", "scan", "publish", "deploy-site"):
        assert job in release, job


def test_architecture_overview_covers_modules_data_model_i18n_versioning_testing_and_specs():
    text = _text(ARCHITECTURE)

    backend = _section(text, "Backend modules")
    modules = _backend_modules()
    assert len(modules) >= 9
    for module in modules:
        assert f"`{module}.py`" in backend, module

    frontend = _section(text, "Frontend modules")
    scripts = _static_scripts()
    assert len(scripts) >= 7
    for script in scripts:
        assert f"`{script}`" in frontend, script

    data_model = _section(text, "Data model")
    tables = _db_tables()
    assert len(tables) >= 9
    for table in tables:
        assert f"`{table}`" in data_model, table

    for token in ("GYM_VERSION", "settings.language", "openspec/specs/", "pytest", "node --test"):
        assert token in text, token

    workflow = _section(text, "Spec-driven workflow")
    for capability in _capability_names():
        assert capability in workflow, capability


def test_adr_files_follow_the_madr_template():
    files = _adr_files()
    assert len(files) >= 11
    for path in files:
        text = _text(path)
        number = path.name[:4]
        lines = text.splitlines()
        assert lines[0].startswith(f"# {number}. "), path.name
        assert re.findall(r"^## (.+)$", text, re.MULTILINE) == REQUIRED_ADR_HEADINGS, path.name

        status = _section(text, "Status").strip()
        assert status == "Accepted" or re.fullmatch(r"Superseded by \d{4}", status), (
            path.name,
            status,
        )

        alternatives = _section(text, "Alternatives considered")
        items = [
            line
            for line in alternatives.splitlines()
            if re.match(r"^\s*(?:[-*]|\d+\.)\s+\S", line)
        ]
        assert len(items) >= 2, path.name


def test_adr_index_lists_every_record_and_nothing_else():
    index = _text(ADR / "README.md")
    records = sorted(path.name for path in _adr_files())
    linked = [
        target
        for target in _local_targets(index)
        if re.fullmatch(r"\d{4}-[a-z0-9-]+\.md", target)
    ]
    assert len(linked) == len(set(linked))
    assert sorted(linked) == records

    numbers = [int(name[:4]) for name in linked]
    assert numbers == sorted(set(numbers))
    assert len([number for number in numbers if number != 0]) >= 10


def test_architecture_docs_and_adrs_are_public_clean():
    sources = [ARCHITECTURE, *sorted(ADR.glob("*.md"))]
    for source in sources:
        text = _text(source)
        for label, pattern in _FORBIDDEN_PATTERNS:
            assert pattern.search(text) is None, f"{source.name}: {label}"
        for line in text.splitlines():
            for match in _SECRET_ASSIGNMENT.finditer(line):
                prefix = line[max(0, match.start() - 7):match.start()]
                if re.search(r"GYM_[A-Z0-9_]*$", prefix):
                    continue
                raise AssertionError(f"{source.name}: secret-shaped assignment")


def test_readme_contributing_and_docs_index_link_the_architecture_and_adrs():
    architecture_section = _section(_text(README), "Architecture")
    assert "[docs/architecture.md](docs/architecture.md)" in architecture_section
    assert "[docs/adr/README.md](docs/adr/README.md)" in architecture_section
    assert "land with the public release" not in architecture_section
    assert "openspec/specs/" in architecture_section

    contributing = _text(CONTRIBUTING)
    assert "](docs/architecture.md)" in contributing

    index = _text(DOCS_INDEX)
    assert "](architecture.md)" in index
    assert "](adr/README.md)" in index


def test_architecture_and_adr_relative_links_resolve():
    sources = [ARCHITECTURE, *sorted(ADR.glob("*.md"))]
    broken: list[str] = []
    for source in sources:
        for target in _local_targets(_text(source)):
            resolved = (source.parent / target).resolve()
            if not resolved.exists():
                broken.append(f"{source.relative_to(ROOT)} -> {target}")
    assert broken == []
