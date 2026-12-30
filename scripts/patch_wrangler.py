"""Rewrite the Worker ``name`` in ``wrangler.json`` at deploy time.

Usage:
    python scripts/patch_wrangler.py --name <worker> [--path wrangler.json]

The repository's committed ``wrangler.json`` keeps the default name ``gart``;
the deploy jobs patch it from the ``CF_WORKER_NAME`` repository variable so a
fork deploys to its own Worker without editing the committed file. Every other
key is preserved, formatted with ``indent=2`` and a trailing newline.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

DEFAULT_PATH = Path("wrangler.json")
WORKER_NAME_RE = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?$")
MAX_WORKER_NAME_LENGTH = 63


class WranglerPatchError(RuntimeError):
    """Raised for every patch failure; the CLI reports it and exits non-zero."""


def validate_worker_name(name: str | None) -> str:
    """Return the validated Worker name or fail fast naming ``--name``."""
    if name is None:
        raise WranglerPatchError("--name is required: pass the Cloudflare Worker name")
    value = str(name)
    if not value:
        raise WranglerPatchError("--name must not be empty: pass the Cloudflare Worker name")
    if len(value) > MAX_WORKER_NAME_LENGTH:
        raise WranglerPatchError(
            f"--name {value!r} is too long: a Worker name may be at most "
            f"{MAX_WORKER_NAME_LENGTH} characters"
        )
    if not WORKER_NAME_RE.fullmatch(value):
        raise WranglerPatchError(
            f"--name {value!r} is not a valid Worker name: use lowercase letters, digits and "
            "inner hyphens (must start and end with a letter or digit)"
        )
    return value


def patch_wrangler(path: Path, name: str | None) -> dict:
    """Rewrite ``name`` in the JSON file at ``path`` in place; return the parsed config."""
    worker_name = validate_worker_name(name)
    config_path = Path(path)
    try:
        raw = config_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise WranglerPatchError(f"could not read wrangler config {config_path}: {exc}") from exc
    try:
        config = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise WranglerPatchError(
            f"wrangler config {config_path} is not valid JSON: {exc}"
        ) from exc
    if not isinstance(config, dict):
        raise WranglerPatchError(f"wrangler config {config_path} must be a JSON object")
    config["name"] = worker_name
    try:
        config_path.write_text(
            json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    except OSError as exc:
        raise WranglerPatchError(f"could not write wrangler config {config_path}: {exc}") from exc
    return config


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Patch the Worker name in wrangler.json for a deploy."
    )
    parser.add_argument("--name", default=None, help="Cloudflare Worker name to write")
    parser.add_argument(
        "--path",
        default=str(DEFAULT_PATH),
        help="path to wrangler.json (default: wrangler.json)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        patch_wrangler(Path(args.path), args.name)
    except WranglerPatchError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"patched {args.path}: name = {args.name!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
