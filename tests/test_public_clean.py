"""Public-clean checker and public export allowlist contract (public-export spec, #154).

The checker is exercised against throwaway trees with synthetic literals only —
addresses, hosts and denylist values are assembled from fragments so this test
file itself stays clean when the checker runs over the repository.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CHECKER = PROJECT_ROOT / "scripts" / "check_public_clean.py"
ALLOWLIST = PROJECT_ROOT / "scripts" / "public-export.txt"


def run_checker(root: Path, denylist: str | None = None, *extra: str):
    env = {key: value for key, value in os.environ.items() if key != "PUBLIC_DENYLIST"}
    if denylist is not None:
        env["PUBLIC_DENYLIST"] = denylist
    return subprocess.run(
        [sys.executable, str(CHECKER), str(root), *extra],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_checker_generic_rfc1918_hit_exits_nonzero_and_reports_file_and_line(tmp_path):
    address = "10." + "1.2.3"
    (tmp_path / "notes.md").write_text(f"ok line\nhost {address}\n", encoding="utf-8")
    result = run_checker(tmp_path)
    assert result.returncode == 1
    assert "notes.md:2: rfc1918" in result.stdout
    assert address not in result.stdout


def test_checker_private_key_header_hit_exits_nonzero(tmp_path):
    header = "-----BEGIN " + "RSA PRIVATE KEY" + "-----"
    (tmp_path / "key.txt").write_text(f"{header}\n", encoding="utf-8")
    result = run_checker(tmp_path)
    assert result.returncode == 1
    assert "key.txt:1: private-key" in result.stdout
    assert header not in result.stdout


def test_checker_denylist_content_hit_reports_file_line_kind_without_echoing_literal(tmp_path):
    literal = "synthetic-" + "internal-host.example"
    (tmp_path / "config.txt").write_text(f"before\nurl = https://{literal}/x\nafter\n", encoding="utf-8")
    result = run_checker(tmp_path, literal)
    assert result.returncode == 1
    assert "config.txt:2: denylist#1" in result.stdout
    assert literal not in result.stdout


def test_checker_denylist_path_hit_reports_path_kind_without_echoing_literal(tmp_path):
    literal = "corp-" + "internal"
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / f"{literal}.txt").write_text("clean content\n", encoding="utf-8")
    result = run_checker(tmp_path, literal)
    assert result.returncode == 1
    assert "denylist#1" in result.stdout
    assert literal not in result.stdout
    assert "sub/<denylist#1>.txt: denylist#1" in result.stdout


def test_checker_clean_tree_exits_zero(tmp_path):
    (tmp_path / "README.md").write_text("# Title\n\nNothing private here.\n", encoding="utf-8")
    result = run_checker(tmp_path, "unused-" + "literal-value")
    assert result.returncode == 0
    assert result.stdout == ""


def test_checker_ignores_blank_and_comment_lines_in_denylist(tmp_path):
    literal = "synthetic-" + "token-value"
    (tmp_path / "notes.txt").write_text(f"value: {literal}\n", encoding="utf-8")
    result = run_checker(tmp_path, f"# comment\n\n   \n{literal}\n")
    assert result.returncode == 1
    assert "notes.txt:1: denylist#1" in result.stdout


@pytest.mark.parametrize("value", [None, "", "   \n\n", "# comment\n# another\n"])
def test_checker_require_denylist_rejects_missing_empty_or_comments_only(tmp_path, value):
    (tmp_path / "clean.txt").write_text("nothing to see\n", encoding="utf-8")
    result = run_checker(tmp_path, value, "--require-denylist")
    assert result.returncode != 0
    assert "PUBLIC_DENYLIST" in result.stdout + result.stderr


def test_checker_require_denylist_scans_when_denylist_is_supplied(tmp_path):
    literal = "synthetic-" + "org.example"
    (tmp_path / "clean.txt").write_text("nothing to see\n", encoding="utf-8")
    clean = run_checker(tmp_path, literal, "--require-denylist")
    assert clean.returncode == 0
    (tmp_path / "clean.txt").write_text(f"{literal}\n", encoding="utf-8")
    hit = run_checker(tmp_path, literal, "--require-denylist")
    assert hit.returncode == 1
    assert "clean.txt:1: denylist#1" in hit.stdout


# ----------------------------------------------------------------- allowlist
def _allowlist_entries() -> list[str]:
    assert ALLOWLIST.is_file(), "scripts/public-export.txt is missing"
    entries = []
    for raw in ALLOWLIST.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        entries.append(line)
    return entries


def test_public_export_allowlist_parses_to_entries():
    entries = _allowlist_entries()
    assert entries, "allowlist must list at least one path"
    assert len(entries) == len(set(entries)), "allowlist entries must be unique"


def test_public_export_allowlist_excludes_deferred_paths():
    entries = _allowlist_entries()
    excluded = {
        "openspec/" + "changes/",
        "openspec/" + "changes",
        "data/",
        "data",
        "docker-" + "compose.yml",
        ".agents/skills/" + ".openspec-target",
    }
    assert not excluded & set(entries), f"allowlist must not list {sorted(excluded & set(entries))}"

    for entry in entries:
        starts_dot = entry.startswith(".")
        if not starts_dot:
            continue
        # Dotfiles at the top level (.dockerignore, .gitignore) are files, allowed.
        if "/" not in entry and not entry.endswith("/"):
            continue
        top = entry.lstrip("./").split("/", 1)[0]
        if top == "github":
            continue
        if entry.startswith(".agents/skills/openspec-"):
            continue
        assert False, f"allowlist lists a dot-directory outside the allowed set: {entry}"


def test_public_export_allowlist_lists_public_tree():
    entries = set(_allowlist_entries())
    for required in (
        ".github/",
        "AGENTS.md",
        ".agents/skills/openspec-*/",
        "Dockerfile",
        ".dockerignore",
        ".gitignore",
        "requirements.txt",
        "requirements-dev.txt",
        "pytest.ini",
        "ruff.toml",
        ".trivyignore",
        ".gitleaks.toml",
        "README.md",
        "README.uk.md",
        "docs/",
        "openspec/config.yaml",
        "openspec/specs/",
        "backend/",
        "site/",
        "static/",
        "scripts/",
        "tests/",
        "wrangler.json",
    ):
        assert required in entries, f"allowlist missing {required!r}"
    assert "docker-" + "compose.yml" not in entries


def test_public_export_allowlist_entries_exist_in_repository():
    for entry in _allowlist_entries():
        relative = entry.rstrip("/")
        if relative.endswith("*"):
            parent = PROJECT_ROOT / Path(relative).parent
            assert parent.is_dir(), f"allowlist parent missing: {entry}"
            assert any(parent.glob(Path(relative).name)), f"allowlist glob matches nothing: {entry}"
            continue
        target = PROJECT_ROOT / relative
        assert target.exists(), f"allowlist entry does not exist: {entry}"
        if entry.endswith("/"):
            assert target.is_dir(), f"allowlist entry must be a directory: {entry}"


def test_checker_generic_patterns_are_absent_from_allowlisted_sources():
    # The checker source itself must not contain an RFC1918 literal or a key header.
    script = CHECKER.read_text(encoding="utf-8")
    assert not re.search(r"192\.168\.\d+\.\d+", script)
    assert "-----BEGIN " not in script.replace("-----BEGIN [", "")


# --------------------------------------------------- --allowlist (public-export spec)
def _allowlist_file(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "export-allowlist.txt"
    path.write_text(text, encoding="utf-8")
    return path


def test_checker_allowlist_ignores_non_allowlisted_file_with_hit(tmp_path):
    tree = tmp_path / "tree"
    tree.mkdir()
    (tree / "public.md").write_text("clean public file\n", encoding="utf-8")
    private_hit = "10." + "9.8.7"
    (tree / "private.md").write_text(f"host {private_hit}\n", encoding="utf-8")
    allowlist = _allowlist_file(tmp_path, "# comment\n\npublic.md\n")

    result = run_checker(tree, None, "--allowlist", str(allowlist))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "private.md" not in result.stdout
    assert result.stdout == ""


def test_checker_allowlist_expands_directories_and_last_segment_globs(tmp_path):
    tree = tmp_path / "tree"
    (tree / "docs" / "nested").mkdir(parents=True)
    (tree / "skills" / "openspec-alpha").mkdir(parents=True)
    (tree / "skills" / "other-skill").mkdir(parents=True)
    address = "10." + "7.7.7"
    (tree / "docs" / "nested" / "note.md").write_text(f"host {address}\n", encoding="utf-8")
    (tree / "skills" / "openspec-alpha" / "SKILL.md").write_text(
        f"host {address}\n", encoding="utf-8"
    )
    (tree / "skills" / "other-skill" / "SKILL.md").write_text(
        f"host {address}\n", encoding="utf-8"
    )
    allowlist = _allowlist_file(tmp_path, "docs/\nskills/openspec-*/\n")

    result = run_checker(tree, None, "--allowlist", str(allowlist))
    assert result.returncode == 1
    assert "docs/nested/note.md:1: rfc1918" in result.stdout
    assert "skills/openspec-alpha/SKILL.md:1: rfc1918" in result.stdout
    assert "other-skill" not in result.stdout


@pytest.mark.parametrize("value", [None, "", "   \n\n", "# comment\n"])
def test_checker_allowlist_still_requires_denylist_before_scanning(tmp_path, value):
    tree = tmp_path / "tree"
    tree.mkdir()
    address = "10." + "6.6.6"
    (tree / "public.md").write_text(f"host {address}\n", encoding="utf-8")
    allowlist = _allowlist_file(tmp_path, "public.md\n")

    result = run_checker(tree, value, "--allowlist", str(allowlist), "--require-denylist")
    assert result.returncode == 2
    output = result.stdout + result.stderr
    assert "PUBLIC_DENYLIST" in output
    assert "rfc1918" not in result.stdout


@pytest.mark.parametrize("missing_entry", ["missing.txt", "missing-dir/", "skills/nope-*/"])
def test_checker_allowlist_missing_entry_exits_2_and_names_entry(tmp_path, missing_entry):
    tree = tmp_path / "tree"
    (tree / "skills" / "openspec-present").mkdir(parents=True)
    (tree / "public.md").write_text("clean\n", encoding="utf-8")
    allowlist = _allowlist_file(tmp_path, f"public.md\n{missing_entry}\n")

    result = run_checker(tree, None, "--allowlist", str(allowlist))
    assert result.returncode == 2
    output = result.stdout + result.stderr
    assert missing_entry in output
    assert "error:" in output

