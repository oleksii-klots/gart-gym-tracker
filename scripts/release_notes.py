"""Extract the GitHub Release body from the CHANGELOG section for a release tag.

Usage:
    python scripts/release_notes.py --tag v0.1.88 > release-notes.md

The tag must be ``vMAJOR.MINOR.PATCH``. The script prints the body of the
``## [MAJOR.MINOR.PATCH]`` section of ``CHANGELOG.md`` (up to the next
``## [...]`` heading, trailing blank lines stripped) and exits 0. Any missing
section, empty body, unreadable file or non-semver tag is reported on stderr
with a non-zero exit code and nothing on stdout.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CHANGELOG = PROJECT_ROOT / "CHANGELOG.md"

TAG_RE = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
SECTION_HEADING_RE = re.compile(r"^## \[")


class ReleaseNotesError(RuntimeError):
    """Raised for every release-notes failure; the CLI reports it and exits non-zero."""


def validate_tag(tag: str | None) -> str:
    """Return the trimmed ``vX.Y.Z`` tag or fail fast naming the offending value."""
    value = "" if tag is None else str(tag).strip()
    if not TAG_RE.fullmatch(value):
        raise ReleaseNotesError(
            f"--tag {tag!r} is not a semver release tag vX.Y.Z (for example --tag v0.1.88)"
        )
    return value


def extract_release_notes(tag: str | None, changelog_text: str) -> str:
    """Return the body of the ``## [<version>]`` section for ``tag``."""
    validated = validate_tag(tag)
    version = validated[1:]
    heading_re = re.compile(rf"^## \[{re.escape(version)}\]")

    lines = changelog_text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if heading_re.match(line):
            start = index
            break
    if start is None:
        raise ReleaseNotesError(
            f"CHANGELOG.md has no '## [{version}]' section for tag {validated}"
        )

    body: list[str] = []
    for line in lines[start + 1:]:
        if SECTION_HEADING_RE.match(line):
            break
        body.append(line)
    while body and not body[0].strip():
        body.pop(0)
    while body and not body[-1].strip():
        body.pop()
    notes = "\n".join(body)
    if not notes.strip():
        raise ReleaseNotesError(
            f"CHANGELOG.md section '## [{version}]' for tag {validated} is empty"
        )
    return notes


def load_changelog(path: Path) -> str:
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise ReleaseNotesError(f"could not read changelog file {path}: {exc}") from exc


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Print the CHANGELOG.md section body for a vX.Y.Z release tag."
    )
    parser.add_argument("--tag", required=True, help="release tag (vMAJOR.MINOR.PATCH)")
    parser.add_argument(
        "--changelog",
        default=None,
        help="path to CHANGELOG.md (default: the repository root CHANGELOG.md)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    changelog_path = Path(args.changelog) if args.changelog else DEFAULT_CHANGELOG
    try:
        text = load_changelog(changelog_path)
        notes = extract_release_notes(args.tag, text)
    except ReleaseNotesError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(notes)
    return 0


if __name__ == "__main__":
    sys.exit(main())
