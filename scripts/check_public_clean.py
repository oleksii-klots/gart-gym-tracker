#!/usr/bin/env python3
"""Public-clean scan for a repository tree.

Walks a directory recursively (or only the entries of an export allowlist with
``--allowlist``) and checks every relative POSIX path and every line of every
text file, case-insensitively, against generic patterns (RFC1918 IPv4
addresses and private-key headers) and newline-separated literals from the
``PUBLIC_DENYLIST`` environment variable.

Exit codes: 0 = clean, 1 = hits found, 2 = usage or environment error.

Denylist literals are never echoed: each hit prints the path (or ``path:line``)
plus the pattern kind (``rfc1918``, ``private-key``, ``denylist#N``), and a
literal that appears in a relative path is masked in the reported path.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

SKIP_DIRS = {".git", ".venv", "node_modules", "__pycache__", "dist", "data"}

_OCTET = r"(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)"
RFC1918 = re.compile(
    r"\b(?:10(?:\.%s){3}"
    r"|172\.(?:1[6-9]|2\d|3[01])(?:\.%s){2}"
    r"|192\.168(?:\.%s){2})\b" % (_OCTET, _OCTET, _OCTET)
)
PRIVATE_KEY_HEADER = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----", re.IGNORECASE)

GENERIC_PATTERNS = (
    ("rfc1918", RFC1918),
    ("private-key", PRIVATE_KEY_HEADER),
)

GLOB_CHARS = ("*", "?", "[")


class AllowlistError(Exception):
    """Raised when an allowlist entry resolves to no file or directory."""

    def __init__(self, entry: str):
        super().__init__(entry)
        self.entry = entry


def parse_denylist(raw: str | None) -> list[str]:
    """Return the denylist literals from an env value, dropping blanks/comments."""
    if raw is None:
        return []
    entries: list[str] = []
    for line in raw.splitlines():
        entry = line.strip()
        if not entry or entry.startswith("#"):
            continue
        entries.append(entry)
    return entries


def parse_allowlist(path: Path) -> list[str]:
    """Return the allowlist entries from a file, dropping blanks/comments."""
    entries: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        entry = line.strip()
        if not entry or entry.startswith("#"):
            continue
        entries.append(entry)
    return entries


def mask_literals(text: str, denylist: list[str]) -> str:
    """Replace denylist literals in displayed text with their index placeholder."""
    masked = text
    for index, literal in enumerate(denylist, start=1):
        masked = re.sub(
            re.escape(literal),
            f"<denylist#{index}>",
            masked,
            flags=re.IGNORECASE,
        )
    return masked


def check_path(rel_path: str, denylist: list[str]) -> list[tuple[str, str]]:
    hits: list[tuple[str, str]] = []
    display = mask_literals(rel_path, denylist)
    for kind, pattern in GENERIC_PATTERNS:
        if pattern.search(rel_path):
            hits.append((display, kind))
    lowered = rel_path.lower()
    for index, literal in enumerate(denylist, start=1):
        if literal.lower() in lowered:
            hits.append((display, f"denylist#{index}"))
    return hits


def check_content(rel_path: str, text: str, denylist: list[str]) -> list[tuple[str, str]]:
    hits: list[tuple[str, str]] = []
    display_path = mask_literals(rel_path, denylist)
    for lineno, line in enumerate(text.splitlines(), start=1):
        for kind, pattern in GENERIC_PATTERNS:
            if pattern.search(line):
                hits.append((f"{display_path}:{lineno}", kind))
        lowered = line.lower()
        for index, literal in enumerate(denylist, start=1):
            if literal.lower() in lowered:
                hits.append((f"{display_path}:{lineno}", f"denylist#{index}"))
    return hits


def iter_tree_files(directory: Path) -> list[Path]:
    """Return every regular, non-symlink file under *directory* (skip-listed dirs excluded)."""
    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(directory, followlinks=False):
        current = Path(dirpath)
        dirnames[:] = sorted(
            name
            for name in dirnames
            if name not in SKIP_DIRS and not os.path.islink(current / name)
        )
        for name in sorted(filenames):
            file_path = current / name
            if os.path.islink(file_path) or not file_path.is_file():
                continue
            files.append(file_path)
    return files


def _match_allowlist_entry(root: Path, entry: str) -> list[Path]:
    """Resolve one allowlist entry relative to *root*; trailing / requires a directory."""
    relative = entry.rstrip("/")
    wants_dir = entry.endswith("/")
    if any(char in relative for char in GLOB_CHARS):
        matches = sorted(root.glob(relative))
    else:
        candidate = root / relative
        matches = [candidate] if candidate.exists() else []
    if wants_dir:
        matches = [match for match in matches if match.is_dir()]
    return matches


def expand_allowlist(root: Path, entries: list[str]) -> list[Path]:
    """Expand allowlist entries to the unique files they cover under *root*."""
    files: list[Path] = []
    seen: set[Path] = set()
    for entry in entries:
        matches = _match_allowlist_entry(root, entry)
        if not matches:
            raise AllowlistError(entry)
        for match in matches:
            if os.path.islink(match):
                continue
            if match.is_dir():
                candidates = iter_tree_files(match)
            elif match.is_file():
                candidates = [match]
            else:
                continue
            for file_path in candidates:
                if file_path in seen:
                    continue
                seen.add(file_path)
                files.append(file_path)
    return files


def scan_files(root: Path, files: list[Path], denylist: list[str]) -> list[tuple[str, str]]:
    hits: list[tuple[str, str]] = []
    for file_path in files:
        rel_path = file_path.relative_to(root).as_posix()
        hits.extend(check_path(rel_path, denylist))
        try:
            data = file_path.read_bytes()
        except OSError:
            continue
        if b"\x00" in data[:8192]:
            continue
        hits.extend(check_content(rel_path, data.decode("utf-8", errors="replace"), denylist))
    return hits


def scan(root: Path, denylist: list[str]) -> list[tuple[str, str]]:
    return scan_files(root, iter_tree_files(root), denylist)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Scan a tree for public-export leaks (RFC1918 addresses, private keys, denylist literals)."
    )
    parser.add_argument(
        "root",
        nargs="?",
        default=str(Path(__file__).resolve().parent.parent),
        help="directory to scan (default: repository root)",
    )
    parser.add_argument(
        "--require-denylist",
        action="store_true",
        help="fail with exit 2 when PUBLIC_DENYLIST is unset, empty or comments-only",
    )
    parser.add_argument(
        "--allowlist",
        metavar="PATH",
        help="scan only the files listed in this export allowlist (blank lines and # comments ignored)",
    )
    args = parser.parse_args(argv)

    denylist = parse_denylist(os.environ.get("PUBLIC_DENYLIST"))
    if args.require_denylist and not denylist:
        print(
            "error: PUBLIC_DENYLIST is required with --require-denylist "
            "but is unset, empty or comments-only",
            file=sys.stderr,
        )
        return 2

    root = Path(args.root)
    if not root.is_dir():
        print(f"error: not a directory: {args.root}", file=sys.stderr)
        return 2
    root = root.resolve()

    if args.allowlist:
        try:
            entries = parse_allowlist(Path(args.allowlist))
        except OSError as exc:
            print(f"error: cannot read allowlist {args.allowlist}: {exc}", file=sys.stderr)
            return 2
        try:
            files = expand_allowlist(root, entries)
        except AllowlistError as exc:
            print(
                f"error: allowlist entry not found under {root}: {exc.entry}",
                file=sys.stderr,
            )
            return 2
        hits = scan_files(root, files, denylist)
    else:
        hits = scan(root, denylist)

    for where, kind in hits:
        print(f"{where}: {kind}")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
