"""Release-notes extraction contract (deployment spec, #157).

``scripts/release_notes.py --tag vX.Y.Z`` prints the body of the ``## [X.Y.Z]``
section of ``CHANGELOG.md`` (up to the next ``## [`` heading, trailing blank
lines stripped) and exits 0. A missing section, empty body, unreadable file or
non-semver tag is reported on stderr with a non-zero exit code and nothing on
stdout.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from scripts import release_notes

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_PATH = PROJECT_ROOT / "scripts" / "release_notes.py"

SAMPLE_CHANGELOG = """# Changelog

## [Unreleased]

### Added

- Future work.

## [0.1.88] - 2026-12-29

### Changed

- Tag releases now run in `release.yml`.
- Site republishes use `deploy-site.yml`.

## [0.1.87] - 2026-12-28

### Fixed

- Older fix.
"""


def test_extract_release_notes_returns_the_version_section_body():
    notes = release_notes.extract_release_notes("v0.1.88", SAMPLE_CHANGELOG)
    assert notes == (
        "### Changed\n\n"
        "- Tag releases now run in `release.yml`.\n"
        "- Site republishes use `deploy-site.yml`."
    )


def test_extract_release_notes_accepts_a_heading_with_date_suffix_and_plain_heading():
    dated = release_notes.extract_release_notes("v0.1.87", SAMPLE_CHANGELOG)
    assert dated == "### Fixed\n\n- Older fix."
    plain = "# Changelog\n\n## [2.0.0]\n\n- Plain heading.\n\n## [1.9.0] - 2026-01-01\n"
    assert release_notes.extract_release_notes("v2.0.0", plain) == "- Plain heading."


def test_extract_release_notes_stops_at_the_next_section_and_strips_trailing_blanks():
    notes = release_notes.extract_release_notes("v0.1.88", SAMPLE_CHANGELOG)
    assert "Older fix" not in notes
    assert "## [0.1.87]" not in notes
    assert not notes.endswith("\n")


def test_extract_release_notes_errors_when_the_section_is_missing_and_names_the_tag():
    with pytest.raises(release_notes.ReleaseNotesError) as excinfo:
        release_notes.extract_release_notes("v9.9.9", SAMPLE_CHANGELOG)
    message = str(excinfo.value)
    assert "v9.9.9" in message
    assert "9.9.9" in message


def test_extract_release_notes_errors_when_the_section_body_is_empty():
    changelog = "# Changelog\n\n## [0.1.89] - 2026-12-29\n\n\n## [1.0.0] - 2026-12-29\n\n- x\n"
    with pytest.raises(release_notes.ReleaseNotesError) as excinfo:
        release_notes.extract_release_notes("v0.1.89", changelog)
    assert "v0.1.89" in str(excinfo.value)
    assert "empty" in str(excinfo.value)


@pytest.mark.parametrize("tag", ["0.1.88", "v0.1", "vnext", "v1.2.3.4", "v1.2.3-rc1", ""])
def test_extract_release_notes_rejects_non_semver_tags_and_names_the_tag(tag):
    with pytest.raises(release_notes.ReleaseNotesError) as excinfo:
        release_notes.extract_release_notes(tag, SAMPLE_CHANGELOG)
    assert tag in str(excinfo.value) or repr(tag) in str(excinfo.value)


def test_cli_prints_the_new_changelog_section_for_v0_1_88(capsys):
    code = release_notes.main(["--tag", "v0.1.88"])
    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert "### Changed" in captured.out
    assert "release.yml" in captured.out
    assert "deploy-site.yml" in captured.out
    assert "## [0.1.88]" not in captured.out
    assert "## [1.0.0]" not in captured.out
    assert captured.err == ""


def test_cli_missing_section_exits_nonzero_naming_the_tag_with_empty_stdout(capsys):
    code = release_notes.main(["--tag", "v9.9.9"])
    captured = capsys.readouterr()
    assert code != 0
    assert captured.out == ""
    assert "v9.9.9" in captured.err


def test_cli_unreadable_changelog_exits_nonzero_naming_the_file(tmp_path, capsys):
    missing = tmp_path / "does-not-exist-CHANGELOG.md"
    code = release_notes.main(["--tag", "v0.1.88", "--changelog", str(missing)])
    captured = capsys.readouterr()
    assert code != 0
    assert captured.out == ""
    assert "does-not-exist-CHANGELOG.md" in captured.err


def test_cli_non_semver_tag_exits_nonzero_with_empty_stdout(capsys):
    code = release_notes.main(["--tag", "v0.1"])
    captured = capsys.readouterr()
    assert code != 0
    assert captured.out == ""
    assert "v0.1" in captured.err


def test_cli_subprocess_on_the_repository_changelog_prints_v0_1_88():
    result = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--tag", "v0.1.88"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "release.yml" in result.stdout
    assert "multi-arch" in result.stdout
    assert result.stderr == ""
