#!/usr/bin/env python3
"""Commit identity guard: refuse internal-only e-mail domains in commit identities.

Reads ``git log`` for the requested revision range (or the whole history
reachable from HEAD) and inspects the author and the committer e-mail of every
commit. An address is refused when its domain is internal:

* ``localhost`` or anything under ``.localhost``;
* a bare hostname without a dot (such as ``buildbox`` in ``root@buildbox``);
* one of the private-use suffixes ``.lan``, ``.local``, ``.internal``,
  ``.localdomain`` and ``.home.arpa``.

Public domains (``users.noreply.github.com``, ``github.com``, any registrable
domain) pass, so outside contributors and GitHub bots are never blocked.

Exit codes: 0 = clean, 1 = internal identity found, 2 = usage or git error.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

INTERNAL_SUFFIXES = (
    ".lan",
    ".local",
    ".internal",
    ".localdomain",
    ".home.arpa",
)

FIELD_SEPARATOR = "\x1f"


class GitError(Exception):
    """Raised when ``git log`` cannot be read."""


def email_problem(email: str) -> str | None:
    """Return why ``email`` is refused, or ``None`` when it is acceptable."""
    value = (email or "").strip().lower()
    if not value:
        return "empty e-mail"
    if "@" not in value:
        return "not an e-mail address"
    domain = value.rsplit("@", 1)[1].strip("<>").rstrip(".")
    if not domain:
        return "missing domain"
    if domain == "localhost" or domain.endswith(".localhost"):
        return "localhost domain"
    if "." not in domain:
        return "bare hostname domain"
    for suffix in INTERNAL_SUFFIXES:
        if domain.endswith(suffix):
            return "private-use %s domain" % suffix
    return None


def iter_commits(repo: str, rev_range: str | None) -> Iterator[tuple[str, str, str, str]]:
    """Yield ``(sha, author_email, committer_email, subject)`` for the range."""
    command = [
        "git",
        "-C",
        repo,
        "log",
        "--format=" + FIELD_SEPARATOR.join(["%H", "%ae", "%ce", "%s"]),
    ]
    command.append(rev_range or "HEAD")
    proc = subprocess.run(command, capture_output=True, text=True)
    if proc.returncode != 0:
        raise GitError(proc.stderr.strip() or "git log failed")
    for line in proc.stdout.splitlines():
        parts = line.split(FIELD_SEPARATOR)
        if len(parts) != 4:
            continue
        yield parts[0], parts[1], parts[2], parts[3]


def scan(repo: str, rev_range: str | None) -> tuple[int, list[str]]:
    """Scan the range and return ``(commits_scanned, findings)``."""
    scanned = 0
    findings: list[str] = []
    for sha, author_email, committer_email, subject in iter_commits(repo, rev_range):
        scanned += 1
        for role, email in (("author", author_email), ("committer", committer_email)):
            problem = email_problem(email)
            if problem:
                findings.append(
                    "::error::commit %s (%s): %s e-mail %s rejected — %s"
                    % (sha[:12], subject, role, email, problem)
                )
    return scanned, findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Refuse internal-only e-mail domains in commit identities.",
    )
    parser.add_argument(
        "--repo",
        default=".",
        help="Path to the git repository (default: current directory).",
    )
    parser.add_argument(
        "--range",
        dest="rev_range",
        default=None,
        help="Revision range such as BASE..HEAD (default: the whole history of HEAD).",
    )
    parser.add_argument(
        "--all",
        dest="scan_all",
        action="store_true",
        help="Scan the whole history reachable from HEAD (the default).",
    )
    args = parser.parse_args(argv)
    rev_range = None if args.scan_all else args.rev_range
    repo = str(Path(args.repo).resolve())
    try:
        scanned, findings = scan(repo, rev_range)
    except GitError as exc:
        print("check_commit_identities: %s" % exc, file=sys.stderr)
        return 2
    for finding in findings:
        print(finding)
    if findings:
        print(
            "commit identity guard: %d problem(s) in %d commit(s)" % (len(findings), scanned)
        )
        return 1
    print("commit identity guard: %d commit(s) clean" % scanned)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
