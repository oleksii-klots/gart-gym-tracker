"""Build the combined Cloudflare Workers Static Assets bundle under ``<out>/``.

The bundle contains the bilingual Welcome & Docs site at ``/`` (copied from
``site/`` with ``{{GYM_VERSION}}`` replaced by the validated release tag and
``{{PUBLIC_SITE_URL}}`` replaced by the validated public site origin) and
the self-contained offline app under ``/app/``. It also emits a Cloudflare
Workers Static Assets ``_headers`` file and enforces Workers limits before publishing:

  _headers                   Cloudflare Workers Static Assets cache + service worker headers
  index.html                 docs page (version baked into badge + Docker tag)
  styles.css, site.js        docs assets
  app/                       offline Pyodide PWA from #91:
    index.html               app shell with ``window.__GYM_RUNTIME__ = "local"``
                             and the baked ``GYM_VERSION``
    manifest.webmanifest     ``/app/``-scoped PWA manifest
    sw.js                    ``/app/``-scoped service worker (precaches shell,
                             runtime and starter DB; exercise photos stay lazy)
    starter-gym.db           curated exercise library (see ``import_exercises``)
    static/                  frontend assets incl. the 696 WebP exercise frames
    backend/*.py             the application modules loaded by the worker
    runtime/                 pinned Pyodide runtime + package wheels + PyPI
                             wheels + manifest.json (worker contract) and
                             lock.json (versions + sha256; no source URLs)

The release version and the public site origin are mandatory: ``--version <tag>``
and ``--site-url URL`` (or the ``PUBLIC_SITE_URL`` environment variable) have no
fallback, matching ``Dockerfile`` and ``backend/main.py``. Missing or blank
values exit non-zero before any artifact is written. Downloaded binaries are
cached outside the repo
(``--cache-dir`` / ``$GYM_STATIC_BUILD_CACHE``, default
``~/.cache/gym-tracker-offline-runtime``); only ``scripts/build_static.py`` and
the small pinned ``scripts/offline_runtime_lock.json`` live in git.

Version-drift guard: wheel versions pinned in the lock must match the direct
requirements in ``requirements.txt`` (``fastapi``, ``httpx``; ``uvicorn`` is
explicitly excluded because the worker calls ``backend.main.app`` in-process
and never runs a uvicorn server loop), every transitive constraint recorded
from the wheels' metadata (e.g. FastAPI's ``starlette`` requirement) must be
satisfied by the pinned closure, and the same constraints are re-derived from
the downloaded wheels at build time. A direct requirement may instead be
``pyodide_bundled`` (currently ``pillow``): Pyodide ships that package as a
prebuilt wheel listed in ``pyodide.package_files``, not as a pure-Python entry
in ``wheels``, so its version in the lock may trail ``requirements.txt`` —
application code must stay compatible with both versions. A ``pyodide_bundled``
name must appear in ``pyodide.packages``, have a ``package_files`` entry, and
must not also be pinned in ``wheels``.

Workers Static Assets limits: Cloudflare Workers Static Assets rejects files of
25 MiB or larger and caps a deployment at 20,000 files, so every emitted file must be strictly smaller than
25 MiB (``MAX_FILE_BYTES``) and the emitted file count must stay below
``MAX_FILE_COUNT`` (20,000). Internal ``href``/``src`` links in emitted HTML
must resolve to files or routes inside the bundle.

Usage:
    env -u VIRTUAL_ENV -u PYTHONPATH .venv/bin/python scripts/build_static.py \
        --version v0.1.54 --site-url https://example.test --out dist/pages
"""

from __future__ import annotations

import argparse
import email.parser
import hashlib
import html
from html.parser import HTMLParser
from email.message import Message
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend import db  # noqa: E402
from scripts import import_exercises as import_exercises_module  # noqa: E402

STATIC_DIR = PROJECT_ROOT / "static"
SITE_DIR = PROJECT_ROOT / "site"
BACKEND_DIR = PROJECT_ROOT / "backend"
LOCK_PATH = PROJECT_ROOT / "scripts" / "offline_runtime_lock.json"
REQUIREMENTS_PATH = PROJECT_ROOT / "requirements.txt"

# Cloudflare Workers Static Assets per-file limit: 25 MiB. Every emitted file must be strictly
# smaller than this limit, so the comparison is ``>=`` on the failure side.
MAX_FILE_BYTES = 25 * 1024 * 1024

# Cloudflare Workers Static Assets hard limit: 20,000 files per deployment. The build guards at
# the same ceiling: ``>= MAX_FILE_COUNT`` emitted files fails the build.
MAX_FILE_COUNT = 20_000

VERSION_PLACEHOLDER = "{{GYM_VERSION}}"
SITE_URL_PLACEHOLDER = "{{PUBLIC_SITE_URL}}"
SITE_HTML_SUFFIXES = {".html", ".htm"}

# Cloudflare Workers Static Assets ``_headers`` rules (design decision 2).
NO_CACHE_PATHS = (
    "/",
    "/index.html",
    "/styles.css",
    "/site.js",
    "/app/",
    "/app/index.html",
    "/app/sw.js",
    "/app/manifest.webmanifest",
    "/app/static/*.js",
    "/app/static/*.css",
)
IMMUTABLE_CACHE_PATHS = (
    "/app/static/exercises/*",
    "/app/runtime/*",
)
IMMUTABLE_CACHE_CONTROL = "public, max-age=31536000, immutable"

DEFAULT_CACHE_DIR = Path(
    os.environ.get(
        "GYM_STATIC_BUILD_CACHE",
        str(Path.home() / ".cache" / "gym-tracker-offline-runtime"),
    )
)

VERSION_TAG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
FILE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")

# The pinned core exercise the generator refuses to invent; the starter DB must
# already carry it so a first launch can generate immediately.
CORE_EXERCISE_NAME = "Скручування"
CORE_EXERCISE_NAME_EN = "Crunches"
CORE_EXERCISE_SOURCE_ID = "Crunches"


class BuildError(RuntimeError):
    """Raised for every build failure; the CLI reports it and exits non-zero."""


# --------------------------------------------------------------- small helpers
def normalize_name(name: str) -> str:
    """PEP 503-style normalized distribution name (``typing_extensions`` -> ``typing-extensions``)."""
    return re.sub(r"[-_.]+", "-", str(name)).strip().lower()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _version_key(value: str) -> tuple[int, ...]:
    match = re.match(r"^v?(\d+(?:\.\d+)*)", str(value).strip())
    if not match:
        raise BuildError(f"cannot compare version {value!r}: expected a numeric release version")
    return tuple(int(part) for part in match.group(1).split("."))


def _compare_versions(left: str, right: str) -> int:
    a = _version_key(left)
    b = _version_key(right)
    width = max(len(a), len(b))
    a = a + (0,) * (width - len(a))
    b = b + (0,) * (width - len(b))
    return (a > b) - (a < b)


def _prefix_matches(version: str, prefix: tuple[int, ...]) -> bool:
    parts = _version_key(version)
    parts = parts + (0,) * max(0, len(prefix) - len(parts))
    return parts[: len(prefix)] == prefix


def satisfies(version: str, specifier: str) -> bool:
    """Evaluate a comma-separated PEP 440 specifier set (no pre-release support needed here)."""
    spec = (specifier or "").strip()
    if not spec:
        return True
    for clause in spec.split(","):
        clause = clause.strip()
        if not clause:
            continue
        match = re.fullmatch(r"(===|~=|==|!=|<=|>=|<|>)\s*(\S+)", clause)
        if not match:
            raise BuildError(f"unsupported version specifier clause: {clause!r}")
        operator, raw = match.groups()
        if operator in ("==", "!=") and raw.endswith(".*"):
            prefix = _version_key(raw[:-2])
            equal = _prefix_matches(version, prefix)
            if (operator == "==") != equal:
                return False
            continue
        comparison = _compare_versions(version, raw)
        if operator == "==" and comparison != 0:
            return False
        if operator == "!=" and comparison == 0:
            return False
        if operator == "<" and comparison >= 0:
            return False
        if operator == "<=" and comparison > 0:
            return False
        if operator == ">" and comparison <= 0:
            return False
        if operator == ">=" and comparison < 0:
            return False
        if operator == "~=":
            base = _version_key(raw)
            if comparison < 0:
                return False
            if len(base) > 1 and not _prefix_matches(version, base[:-1]):
                return False
    return True


# ------------------------------------------------------------- version parsing
def validate_version(value: str | None) -> str:
    """Return the trimmed release tag or fail fast; there is no fallback version."""
    if value is None:
        raise BuildError(
            "--version is required: pass the release tag (e.g. --version v0.1.54). "
            "There is no fallback version."
        )
    version = str(value).strip()
    if not version:
        raise BuildError(
            "--version must not be blank: pass the release tag (e.g. --version v0.1.54). "
            "There is no fallback version."
        )
    if not VERSION_TAG_RE.fullmatch(version):
        raise BuildError(
            f"--version {value!r} is not a valid release tag: use letters, digits, '.', '_', '+' or '-' "
            "(for example v0.1.54)."
        )
    return version


def validate_site_url(value: str | None) -> str:
    """Return the trimmed public site origin without a trailing slash or fail fast.

    ``--site-url`` (or the ``PUBLIC_SITE_URL`` environment variable) is required
    because ``site/index.html`` carries the ``{{PUBLIC_SITE_URL}}`` placeholder;
    there is no fallback value.
    """
    if value is None or not str(value).strip():
        raise BuildError(
            "--site-url is required (or set PUBLIC_SITE_URL): pass the public site origin "
            "(e.g. --site-url https://example.test). There is no fallback."
        )
    raw = str(value).strip()
    url = raw.rstrip("/")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise BuildError(
            f"--site-url {value!r} is not a valid http(s) URL with a host "
            "(for example https://example.test)."
        )
    return url


def resolve_site_url(site_url: str | None) -> str:
    """Resolve ``site_url`` or fall back to the ``PUBLIC_SITE_URL`` env var, then validate."""
    raw = site_url if site_url is not None else os.environ.get("PUBLIC_SITE_URL")
    return validate_site_url(raw)


def parse_requirements(text: str) -> dict[str, str]:
    """Parse ``requirements.txt`` into {normalized name: exact version}."""
    pins: dict[str, str] = {}
    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        match = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9._-]*)\s*==\s*([^\s;#]+)", line)
        if not match:
            raise BuildError(
                f"requirements.txt line {lineno} must pin an exact version (name==version): {raw.strip()!r}"
            )
        name = normalize_name(match.group(1))
        if name in pins:
            raise BuildError(f"requirements.txt pins {name} more than once (line {lineno})")
        pins[name] = match.group(2)
    return pins


# ---------------------------------------------------------------- runtime lock
def _validate_asset_entry(entry: dict, *, label: str, require_url: bool) -> None:
    if not isinstance(entry, dict):
        raise BuildError(f"runtime lock {label} entry must be an object")
    filename = entry.get("file")
    if not isinstance(filename, str) or not FILE_NAME_RE.fullmatch(filename):
        raise BuildError(f"runtime lock {label} has an invalid file name: {filename!r}")
    sha = entry.get("sha256")
    if not isinstance(sha, str) or not SHA256_RE.fullmatch(sha):
        raise BuildError(f"runtime lock {label} {filename} has an invalid sha256: {sha!r}")
    size = entry.get("size")
    if not isinstance(size, int) or size <= 0:
        raise BuildError(f"runtime lock {label} {filename} has an invalid size: {size!r}")
    if require_url:
        url = entry.get("url")
        if not isinstance(url, str) or not url.startswith(("https://", "http://")):
            raise BuildError(f"runtime lock {label} {filename} needs an http(s) source URL")


def validate_lock_shape(lock: dict) -> None:
    if not isinstance(lock, dict):
        raise BuildError("runtime lock must be a JSON object")
    if lock.get("schema") != 1:
        raise BuildError(f"unsupported runtime lock schema: {lock.get('schema')!r}")
    pyodide = lock.get("pyodide")
    if not isinstance(pyodide, dict):
        raise BuildError("runtime lock is missing the pyodide section")
    if not isinstance(pyodide.get("version"), str) or not pyodide["version"].strip():
        raise BuildError("runtime lock is missing the Pyodide version")
    if not isinstance(pyodide.get("base_url"), str) or not pyodide["base_url"].endswith("/"):
        raise BuildError("runtime lock pyodide.base_url must end with '/'")
    packages = pyodide.get("packages")
    if not isinstance(packages, list) or not packages or not all(isinstance(p, str) and p for p in packages):
        raise BuildError("runtime lock pyodide.packages must be a non-empty list of names")
    if "sqlite3" not in packages:
        raise BuildError("runtime lock pyodide.packages must include 'sqlite3'")
    if not isinstance(pyodide.get("python"), str) or not _version_key(pyodide["python"]):
        raise BuildError("runtime lock pyodide.python is missing")

    seen_files: set[str] = set()
    for section in ("runtime_files", "package_files"):
        entries = pyodide.get(section)
        if not isinstance(entries, list) or not entries:
            raise BuildError(f"runtime lock pyodide.{section} must be a non-empty list")
        for entry in entries:
            _validate_asset_entry(entry, label=f"pyodide.{section}", require_url=False)
            if entry["file"] in seen_files:
                raise BuildError(f"runtime lock lists {entry['file']} twice")
            seen_files.add(entry["file"])
    if "pyodide-lock.json" not in seen_files:
        raise BuildError("runtime lock pyodide.runtime_files must include pyodide-lock.json")

    names: set[str] = set()
    for entry in pyodide["package_files"]:
        if not isinstance(entry.get("name"), str) or not entry["name"].strip():
            raise BuildError("runtime lock pyodide.package_files entries need a name")
        normalized = normalize_name(entry["name"])
        if normalized in names:
            raise BuildError(f"runtime lock pyodide.package_files lists {normalized} twice")
        names.add(normalized)

    wheels = lock.get("wheels")
    if not isinstance(wheels, list) or not wheels:
        raise BuildError("runtime lock wheels must be a non-empty list")
    wheel_names: set[str] = set()
    for entry in wheels:
        _validate_asset_entry(entry, label="wheels", require_url=True)
        if not isinstance(entry.get("name"), str) or not entry["name"].strip():
            raise BuildError("runtime lock wheel entries need a name")
        if not isinstance(entry.get("version"), str) or not entry["version"].strip():
            raise BuildError("runtime lock wheel entries need a version")
        normalized = normalize_name(entry["name"])
        if normalized in wheel_names:
            raise BuildError(f"runtime lock wheels lists {normalized} twice")
        wheel_names.add(normalized)
        if entry["file"] in seen_files:
            raise BuildError(f"runtime lock lists {entry['file']} twice")
        seen_files.add(entry["file"])
        if not entry["file"].endswith("-py3-none-any.whl") and not entry["file"].endswith("-py2.py3-none-any.whl"):
            raise BuildError(f"runtime lock wheel {entry['file']} is not a pure-Python (none-any) wheel")

    direct = lock.get("direct_requirements")
    if not isinstance(direct, dict):
        raise BuildError("runtime lock is missing direct_requirements")
    if not isinstance(direct.get("bundled"), list) or not direct["bundled"]:
        raise BuildError("runtime lock direct_requirements.bundled must be a non-empty list")
    if "pyodide_bundled" in direct:
        pyodide_bundled = direct["pyodide_bundled"]
        if not isinstance(pyodide_bundled, list) or not all(
            isinstance(name, str) and name.strip() for name in pyodide_bundled
        ):
            raise BuildError(
                "runtime lock direct_requirements.pyodide_bundled must be a list of names"
            )
    excluded = direct.get("excluded")
    if not isinstance(excluded, dict):
        raise BuildError("runtime lock direct_requirements.excluded must be an object")
    for name, reason in excluded.items():
        if not isinstance(name, str) or not reason or not str(reason).strip():
            raise BuildError(f"runtime lock excluded requirement {name!r} must carry a reason")

    constraints = lock.get("constraints")
    if not isinstance(constraints, list) or not constraints:
        raise BuildError("runtime lock constraints must be a non-empty list")
    for constraint in constraints:
        if not isinstance(constraint, dict):
            raise BuildError("runtime lock constraint entries must be objects")
        for key in ("package", "required_by", "specifier"):
            if not isinstance(constraint.get(key), str):
                raise BuildError(f"runtime lock constraint is missing {key}: {constraint!r}")


def load_lock(path: Path = LOCK_PATH) -> dict:
    try:
        lock = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise BuildError(f"runtime lock could not be read at {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise BuildError(f"runtime lock at {path} is not valid JSON: {exc}") from exc
    validate_lock_shape(lock)
    return lock


def effective_versions(lock: dict) -> dict[str, str]:
    """Final package versions after wheel installs override Pyodide-bundled packages."""
    versions = {
        normalize_name(entry["name"]): entry["version"]
        for entry in lock["pyodide"]["package_files"]
    }
    pyodide_names = set(versions)
    wheel_names = set()
    for entry in lock["wheels"]:
        normalized = normalize_name(entry["name"])
        wheel_names.add(normalized)
        versions[normalized] = entry["version"]
    overrides = sorted(pyodide_names & wheel_names)
    recorded = sorted(normalize_name(name) for name in lock.get("overrides", []))
    if overrides != recorded:
        raise BuildError(
            "runtime lock overrides drifted: wheels override Pyodide packages "
            f"{overrides} but the lock records {recorded}"
        )
    return versions


def validate_version_lock(requirements: dict[str, str], lock: dict) -> None:
    """Fail on drift between requirements.txt, the pinned wheels and wheel metadata constraints."""
    validate_lock_shape(lock)
    direct = lock["direct_requirements"]
    bundled = {normalize_name(name) for name in direct["bundled"]}
    pyodide_bundled = {
        normalize_name(name) for name in direct.get("pyodide_bundled", [])
    }
    excluded = {normalize_name(name): reason for name, reason in direct["excluded"].items()}
    wheel_versions = {normalize_name(w["name"]): w["version"] for w in lock["wheels"]}
    pyodide_packages = {
        normalize_name(name) for name in lock["pyodide"]["packages"]
    }
    package_file_names = {
        normalize_name(entry["name"]) for entry in lock["pyodide"]["package_files"]
    }

    for name in sorted(pyodide_bundled):
        if name not in requirements:
            raise BuildError(
                f"version drift: the runtime lock marks {name} as pyodide_bundled "
                "but requirements.txt does not pin it"
            )
        if name not in pyodide_packages:
            raise BuildError(
                f"version drift: the runtime lock marks {name} as pyodide_bundled "
                "but pyodide.packages does not list it"
            )
        if name not in package_file_names:
            raise BuildError(
                f"version drift: the runtime lock marks {name} as pyodide_bundled "
                "but pyodide.package_files pins no file for it"
            )
        if name in wheel_versions:
            raise BuildError(
                f"version drift: {name} is marked pyodide_bundled in the runtime lock "
                "but a wheels entry also pins it"
            )

    for name in sorted(bundled):
        if name not in requirements:
            raise BuildError(
                f"version drift: the runtime lock bundles {name} but requirements.txt does not pin it"
            )
        if name not in wheel_versions:
            raise BuildError(
                f"version drift: the runtime lock bundles {name} but pins no wheel for it"
            )
        if wheel_versions[name] != requirements[name]:
            raise BuildError(
                f"version drift: requirements.txt pins {name}=={requirements[name]} "
                f"but the runtime lock pins {name}=={wheel_versions[name]} "
                "(update scripts/offline_runtime_lock.json with the matching wheel and sha256)"
            )

    for name, version in sorted(requirements.items()):
        if name in bundled or name in pyodide_bundled:
            continue
        if name in excluded:
            if not str(excluded[name]).strip():
                raise BuildError(f"excluded dependency {name} must carry a reason")
            continue
        raise BuildError(
            f"version drift: requirements.txt pins {name}=={version} but the runtime lock neither "
            "bundles it nor explicitly excludes it"
        )

    for name in sorted(excluded):
        if name in wheel_versions:
            raise BuildError(
                f"version drift: {name} is marked excluded in the runtime lock but a wheel is pinned for it"
            )

    versions = effective_versions(lock)
    for constraint in lock["constraints"]:
        package = normalize_name(constraint["package"])
        if package not in versions:
            raise BuildError(
                f"version drift: {constraint['required_by']} requires {package} but the runtime "
                "closure does not provide it"
            )
        if not satisfies(versions[package], constraint["specifier"]):
            raise BuildError(
                f"version drift: {constraint['required_by']} requires "
                f"{package}{constraint['specifier']} but the runtime lock pins {package}=={versions[package]}"
            )


# ------------------------------------------------------ wheel metadata checks
def _marker_matches(marker: str, python_version: str) -> bool:
    marker = marker.strip()
    if not marker:
        return True
    if "extra" in marker:
        return False
    match = re.fullmatch(r"python_version\s*(<=|>=|==|!=|<|>)\s*['\"]([^'\"]+)['\"]", marker)
    if not match:
        return False
    operator, target = match.groups()
    comparison = _compare_versions(python_version, target)
    return {
        ">=": comparison >= 0,
        "<=": comparison <= 0,
        "==": comparison == 0,
        "!=": comparison != 0,
        "<": comparison < 0,
        ">": comparison > 0,
    }[operator]


def _wheel_metadata(path: Path) -> Message:
    try:
        with zipfile.ZipFile(path) as archive:
            metadata_names = [n for n in archive.namelist() if n.endswith(".dist-info/METADATA")]
            if len(metadata_names) != 1:
                raise BuildError(f"wheel {path.name} does not hold exactly one METADATA file")
            return email.parser.Parser().parsestr(archive.read(metadata_names[0]).decode("utf-8"))
    except zipfile.BadZipFile as exc:
        raise BuildError(f"wheel {path.name} is not a valid zip archive: {exc}") from exc


def derive_wheel_constraints(lock: dict, wheel_paths: dict[str, Path]) -> list[dict[str, str]]:
    """Re-derive the lock constraints from the downloaded wheels' METADATA."""
    python_version = lock["pyodide"]["python"]
    labelled: list[tuple[str, Path]] = []
    for entry in lock["wheels"]:
        labelled.append((f"{normalize_name(entry['name'])} {entry['version']}", wheel_paths[entry["file"]]))
    for entry in lock["pyodide"]["package_files"]:
        labelled.append(
            (
                f"{normalize_name(entry['name'])} {entry['version']} (pyodide)",
                wheel_paths[entry["file"]],
            )
        )

    derived: list[dict[str, str]] = []
    for label, path in labelled:
        meta = _wheel_metadata(path)
        name = normalize_name(meta.get("Name", ""))
        version = str(meta.get("Version", "")).strip()
        if not name or not version:
            raise BuildError(f"wheel {path.name} metadata is missing Name/Version")
        for raw in meta.get_all("Requires-Dist") or []:
            requirement = raw.strip()
            if ";" in requirement:
                spec, marker = requirement.split(";", 1)
                if not _marker_matches(marker, python_version):
                    continue
                requirement = spec.strip()
            match = re.match(r"^([A-Za-z0-9_.-]+)\s*(.*)$", requirement)
            if not match:
                raise BuildError(f"wheel {path.name} has an unparseable Requires-Dist: {raw!r}")
            package = normalize_name(match.group(1))
            specifier = match.group(2).strip()
            derived.append({"package": package, "required_by": label, "specifier": specifier})
    return derived


def verify_downloaded_wheels(lock: dict, wheel_paths: dict[str, Path]) -> None:
    """Check wheel identity and re-derive the constraints recorded in the lock."""
    expected_entries: list[tuple[str, str, str]] = []
    for entry in lock["wheels"]:
        expected_entries.append((entry["file"], normalize_name(entry["name"]), entry["version"]))
    for entry in lock["pyodide"]["package_files"]:
        expected_entries.append((entry["file"], normalize_name(entry["name"]), entry["version"]))

    for filename, expected_name, expected_version in expected_entries:
        path = wheel_paths.get(filename)
        if path is None or not path.is_file():
            raise BuildError(f"pinned wheel {filename} was not staged")
        if sha256_file(path) != next(
            e["sha256"]
            for e in lock["wheels"] + lock["pyodide"]["package_files"]
            if e["file"] == filename
        ):
            raise BuildError(f"pinned wheel {filename} sha256 mismatch")
        meta = _wheel_metadata(path)
        actual_name = normalize_name(meta.get("Name", ""))
        actual_version = str(meta.get("Version", "")).strip()
        if actual_name != expected_name or actual_version != expected_version:
            raise BuildError(
                f"version drift: wheel {filename} contains {actual_name} {actual_version} "
                f"but the runtime lock pins {expected_name} {expected_version}"
            )

    derived = derive_wheel_constraints(lock, wheel_paths)
    lock_constraints = [
        {
            "package": normalize_name(c["package"]),
            "required_by": c["required_by"],
            "specifier": c["specifier"],
        }
        for c in lock["constraints"]
    ]

    def sort_key(item: dict[str, str]) -> tuple[str, str, str]:
        return (item["package"], item["required_by"], item["specifier"])

    if sorted((c["package"], c["required_by"], c["specifier"]) for c in derived) != sorted(
        (c["package"], c["required_by"], c["specifier"]) for c in lock_constraints
    ):
        missing = sorted(
            set((c["package"], c["required_by"], c["specifier"]) for c in derived)
            - set((c["package"], c["required_by"], c["specifier"]) for c in lock_constraints)
        )
        extra = sorted(
            set((c["package"], c["required_by"], c["specifier"]) for c in lock_constraints)
            - set((c["package"], c["required_by"], c["specifier"]) for c in derived)
        )
        raise BuildError(
            "version drift: runtime lock constraints do not match the downloaded wheel metadata; "
            f"missing={missing} extra={extra}. Regenerate scripts/offline_runtime_lock.json."
        )


# --------------------------------------------------------------- download cache
def fetch_asset(
    url: str,
    filename: str,
    expected_sha256: str,
    expected_size: int | None,
    cache_dir: Path,
    subdir: str,
) -> Path:
    """Return a verified cached copy of ``filename``, downloading it only when absent."""
    if not FILE_NAME_RE.fullmatch(filename):
        raise BuildError(f"refusing to cache a file with an invalid name: {filename!r}")
    target_dir = Path(cache_dir) / subdir
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / filename

    def verified(path: Path) -> bool:
        if not path.is_file():
            return False
        if expected_size is not None and path.stat().st_size != expected_size:
            return False
        return sha256_file(path) == expected_sha256

    if verified(target):
        return target
    if target.exists():
        target.unlink()

    partial = target.with_name(target.name + ".part")
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "gym-tracker-build-static"})
        with urllib.request.urlopen(request, timeout=180) as response, open(partial, "wb") as handle:
            shutil.copyfileobj(response, handle)
        if expected_size is not None and partial.stat().st_size != expected_size:
            raise BuildError(
                f"downloaded {filename} has size {partial.stat().st_size}, expected {expected_size}"
            )
        actual = sha256_file(partial)
        if actual != expected_sha256:
            raise BuildError(
                f"downloaded {filename} sha256 mismatch: expected {expected_sha256}, got {actual}"
            )
        partial.replace(target)
    except BuildError:
        partial.unlink(missing_ok=True)
        raise
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        partial.unlink(missing_ok=True)
        raise BuildError(f"could not download {filename} from {url}: {exc}") from exc
    return target


# ------------------------------------------------------------- starter database
def build_starter_database(db_path: Path) -> dict[str, int]:
    """Create the first-launch database: schema, curated library, single DELETE file."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    conn = db.connect(db_path)
    try:
        mode = conn.execute("PRAGMA journal_mode = DELETE").fetchone()[0]
        if str(mode).lower() != "delete":
            raise BuildError(f"starter database could not switch to journal_mode=DELETE (got {mode!r})")
        db.init_db(conn)

        manifest, dataset, ua_names = import_exercises_module.load_sources(
            import_exercises_module.DATA_DIR
        )
        instructions_uk = import_exercises_module.load_instruction_translations(
            import_exercises_module.DATA_DIR
        )
        import_exercises_module.import_exercises(
            conn,
            manifest=manifest,
            dataset=dataset,
            ua_names=ua_names,
            instructions_uk=instructions_uk,
        )
        conn.commit()
        conn.execute("VACUUM")
        conn.commit()

        core = conn.execute(
            "SELECT 1 FROM exercises WHERE name = ? AND name_en = ? AND source_id = ? AND active = 1",
            (CORE_EXERCISE_NAME, CORE_EXERCISE_NAME_EN, CORE_EXERCISE_SOURCE_ID),
        ).fetchone()
        if core is None:
            raise BuildError(
                "starter database is missing the pinned core exercise "
                f"'{CORE_EXERCISE_NAME}' / '{CORE_EXERCISE_NAME_EN}' (source_id {CORE_EXERCISE_SOURCE_ID!r})"
            )
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise BuildError(f"starter database failed PRAGMA integrity_check: {integrity!r}")
        journal = str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower()
        if journal != "delete":
            raise BuildError(f"starter database journal_mode must be DELETE, got {journal!r}")

        total_exercises = conn.execute("SELECT COUNT(*) FROM exercises").fetchone()[0]
        active_exercises = conn.execute(
            "SELECT COUNT(*) FROM exercises WHERE active = 1"
        ).fetchone()[0]
        curated_exercises = conn.execute(
            "SELECT COUNT(*) FROM exercises WHERE source_id IS NOT NULL"
        ).fetchone()[0]
        templates = conn.execute("SELECT COUNT(*) FROM workout_templates").fetchone()[0]
        if total_exercises <= 0 or active_exercises <= 0 or curated_exercises <= 0:
            raise BuildError("starter database has no exercise library after the curated import")
    except sqlite3.Error as exc:
        raise BuildError(f"could not build the starter database: {exc}") from exc
    finally:
        conn.close()

    sidecars = [
        db_path.with_name(db_path.name + suffix)
        for suffix in ("-wal", "-shm", "-journal")
    ]
    leftovers = [path.name for path in sidecars if path.exists()]
    if leftovers:
        raise BuildError(
            f"starter database left SQLite sidecar files {leftovers}; it must be a single self-contained file"
        )
    if db_path.stat().st_size == 0:
        raise BuildError("starter database file is empty")

    return {
        "exercises": total_exercises,
        "active_exercises": active_exercises,
        "curated_exercises": curated_exercises,
        "templates": templates,
        "bytes": db_path.stat().st_size,
    }


# ----------------------------------------------------------- generated shell
def render_index_html(source_html: str, version: str) -> str:
    """Rewrite root-absolute asset URLs and inject the local runtime marker/version."""
    html = source_html
    if "window.__GYM_RUNTIME__" in html:
        raise BuildError("static/index.html already declares window.__GYM_RUNTIME__; refusing to override it")
    if "local-runtime.js" in html:
        raise BuildError("static/index.html already loads local-runtime.js; the built copy must add it")
    if "{{GYM_VERSION}}" not in html:
        raise BuildError("static/index.html has no {{GYM_VERSION}} placeholder to substitute")
    html = html.replace("{{GYM_VERSION}}", version)
    if "{{GYM_VERSION}}" in html:
        raise BuildError("static/index.html still contains the {{GYM_VERSION}} placeholder")
    app_script = f'<script src="./static/app.js?v={version}" defer></script>'
    before_rewrite_app = f'<script src="/static/app.js?v={version}" defer></script>'
    if app_script not in html and before_rewrite_app not in html:
        raise BuildError(
            "static/index.html does not load the versioned /static/app.js; cannot place the local runtime"
        )

    html, replacements = re.subn(r'((?:href|src)=")/(?!/)', r"\1./", html)
    if replacements == 0:
        raise BuildError("static/index.html has no root-absolute asset URLs to rewrite")
    if re.search(r'(?:href|src)="/(?!/)', html):
        raise BuildError("static/index.html still contains root-absolute asset URLs after rewriting")

    marker = (
        "  <script>\n"
        '    window.__GYM_RUNTIME__ = "local";\n'
        f"    window.GYM_VERSION = {json.dumps(version)};\n"
        "    /* Stale-client self-heal (#102): an old cache-first service worker can\n"
        "       pair this fresh HTML with cached old runtime/app files. Compare the\n"
        "       baked version with the runtime manifest before any subresource boot;\n"
        "       on mismatch drop the app caches, nudge the worker registration and\n"
        "       reload once under the sessionStorage guard. Fetch/API failure falls\n"
        "       through to the normal boot so offline startups keep working. */\n"
        "    window.__GYM_VERSION_GUARD__ = (function () {\n"
        '      var markerKey = "gymTracker.versionReload";\n'
        '      var cachePrefix = "gym-tracker-app-";\n'
        '      var expected = typeof window.GYM_VERSION === "string" ? window.GYM_VERSION : "";\n'
        '      if (!expected || typeof fetch !== "function") return Promise.resolve(false);\n'
        "      var storage = null;\n"
        "      try { storage = window.sessionStorage || null; } catch (err) { storage = null; }\n"
        "      if (!storage) return Promise.resolve(false);\n"
        "      var cacheStorage = typeof caches !== \"undefined\" && caches\n"
        '        && typeof caches.keys === "function" && typeof caches.delete === "function"\n'
        "        ? caches : null;\n"
        "      if (!cacheStorage) return Promise.resolve(false);\n"
        "      function readMarker() {\n"
        "        try {\n"
        '          if (typeof storage.getItem === "function") return storage.getItem(markerKey);\n'
        "          var value = storage[markerKey];\n"
        '          return typeof value === "string" ? value : null;\n'
        "        } catch (err) { return null; }\n"
        "      }\n"
        "      function writeMarker(value) {\n"
        "        try {\n"
        '          if (typeof storage.setItem === "function") storage.setItem(markerKey, value);\n'
        "          else storage[markerKey] = value;\n"
        "          return true;\n"
        "        } catch (err) { return false; }\n"
        "      }\n"
        "      function clearMarker() {\n"
        "        try {\n"
        '          if (typeof storage.removeItem === "function") storage.removeItem(markerKey);\n'
        "          else delete storage[markerKey];\n"
        "        } catch (err) { /* clearing the marker is best effort */ }\n"
        "      }\n"
        "      function clearAppCaches() {\n"
        "        return cacheStorage.keys().then(function (keys) {\n"
        "          var stale = keys.filter(function (key) {\n"
        '            return typeof key === "string" && key.indexOf(cachePrefix) === 0;\n'
        "          });\n"
        "          return Promise.all(stale.map(function (key) { return cacheStorage.delete(key); }));\n"
        "        }).catch(function () { /* cache cleanup is best effort */ });\n"
        "      }\n"
        "      function nudgeServiceWorker() {\n"
        "        try {\n"
        '          if (navigator.serviceWorker && typeof navigator.serviceWorker.getRegistration === "function") {\n'
        "            Promise.resolve(navigator.serviceWorker.getRegistration()).then(function (registration) {\n"
        '              if (registration && typeof registration.update === "function") {\n'
        "                try { Promise.resolve(registration.update()).catch(function () { /* best effort */ }); }\n"
        "                catch (err) { /* best effort */ }\n"
        "              }\n"
        "            }).catch(function () { /* best effort */ });\n"
        "          }\n"
        "        } catch (err) { /* service-worker update is best effort */ }\n"
        "      }\n"
        '      return fetch("./runtime/manifest.json", { cache: "no-store" })\n'
        "        .then(function (response) {\n"
        "          if (!response || !response.ok) return false;\n"
        "          return response.json();\n"
        "        })\n"
        "        .then(function (manifest) {\n"
        '          var manifestVersion = manifest && typeof manifest.version === "string" ? manifest.version : "";\n'
        "          if (!manifestVersion) return false;\n"
        "          if (manifestVersion === expected) { clearMarker(); return false; }\n"
        "          if (readMarker() === manifestVersion) return false;\n"
        "          return clearAppCaches().then(function () {\n"
        "            if (!writeMarker(manifestVersion)) return false;\n"
        "            nudgeServiceWorker();\n"
        '            if (!window.location || typeof window.location.reload !== "function") return false;\n'
        "            window.location.reload();\n"
        "            return true;\n"
        "          });\n"
        "        })\n"
        "        .catch(function () { return false; });\n"
        "    })();\n"
        "  </script>\n"
        '  <script src="./static/local-runtime.js" defer></script>\n'
    )
    timer_anchor = f'  <script src="./static/timer.js?v={version}" defer></script>'
    if timer_anchor in html:
        html = html.replace(timer_anchor, marker + timer_anchor, 1)
    else:
        html = html.replace(app_script, marker + app_script, 1)
    if html.count('src="./static/local-runtime.js"') != 1:
        raise BuildError("failed to inject exactly one local-runtime.js script tag")
    if html.index('window.__GYM_RUNTIME__ = "local"') > html.index('src="./static/local-runtime.js"'):
        raise BuildError("runtime marker must precede the local-runtime.js script tag")
    if html.index('src="./static/local-runtime.js"') > html.index(f'src="./static/app.js?v={version}"'):
        raise BuildError("local-runtime.js must load before app.js")
    return html


def render_manifest(template_text: str, version: str) -> str:
    try:
        manifest = json.loads(template_text)
    except json.JSONDecodeError as exc:
        raise BuildError(f"static/manifest.webmanifest is not valid JSON: {exc}") from exc
    if not isinstance(manifest, dict):
        raise BuildError("static/manifest.webmanifest must be a JSON object")
    manifest["start_url"] = "/app/"
    manifest["scope"] = "/app/"
    manifest["version"] = version
    icons = manifest.get("icons")
    if not isinstance(icons, list) or not icons:
        raise BuildError("static/manifest.webmanifest has no icons")
    scoped_icons = []
    for icon in icons:
        if not isinstance(icon, dict):
            raise BuildError("manifest icon entries must be objects")
        src = icon.get("src")
        if not isinstance(src, str) or not src.startswith("/static/"):
            raise BuildError(f"manifest icon src must be under /static/: {src!r}")
        scoped = dict(icon)
        scoped["src"] = "/app" + src
        scoped_icons.append(scoped)
    manifest["icons"] = scoped_icons
    return json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"


def render_build_info(version: str) -> str:
    """Shell build-version script for the ``/app/`` bundle.

    The Docker image writes the same file from ``$GYM_VERSION``. Keeping the
    running shell's tag beside the precached scripts (not in the network-first
    HTML) makes the footer and update banner agree with the JS actually
    executing.
    """
    return (
        "/* Generated by scripts/build_static.py: the running shell's release tag. */\n"
        f"window.__GYM_BUILD_VERSION__ = {json.dumps(version)};\n"
    )


def render_service_worker(
    version: str,
    backend_names: list[str],
    runtime_files: list[dict],
    package_files: list[dict],
    wheel_entries: list[dict],
) -> str:
    """Generate the /app/-scoped service worker precache list and fetch strategy."""
    shell: list[str] = [
        "./",
        "./index.html",
        "./manifest.webmanifest",
        "./static/app.js",
        "./static/draft.js",
        "./static/i18n.js",
        "./static/timer.js",
        "./static/styles.css",
        "./static/build-info.js",
        "./static/local-runtime.js",
        "./static/local-worker.js",
        "./static/icons/logo.png",
        "./static/icons/icon-192.png",
        "./static/icons/icon-512.png",
        "./static/icons/icon-maskable-512.png",
        "./starter-gym.db",
    ]
    shell.extend(f"./backend/{name}" for name in backend_names)
    shell.extend(["./runtime/manifest.json", "./runtime/lock.json"])
    shell.extend(f"./runtime/{entry['file']}" for entry in runtime_files)
    shell.extend(f"./runtime/{entry['file']}" for entry in package_files)
    shell.extend(f"./runtime/wheels/{entry['file']}" for entry in wheel_entries)
    if any("static/exercises" in entry for entry in shell):
        raise BuildError("service worker precache must never include exercise photos")

    shell_lines = ",\n".join(f'  "{entry}"' for entry in shell)
    network_first = [
        "./",
        "./index.html",
        "./manifest.webmanifest",
        "./runtime/manifest.json",
        "./runtime/lock.json",
        "./static/app.js",
        "./static/draft.js",
        "./static/i18n.js",
        "./static/timer.js",
        "./static/styles.css",
        "./static/build-info.js",
        "./static/local-runtime.js",
        "./static/local-worker.js",
    ]
    network_first.extend(f"./backend/{name}" for name in backend_names)
    network_first_lines = ",\n".join(
        f'  new URL("{entry}", SCOPE_URL).pathname' for entry in network_first
    )
    return f"""/* GART offline app service worker — generated by scripts/build_static.py.
 * Scope: /app/. Version: {version}. Zero external network references.
 */
const APP_VERSION = {json.dumps(version)};
const CACHE_PREFIX = "gym-tracker-app-";
const CACHE_NAME = CACHE_PREFIX + APP_VERSION;
const SCOPE_URL = new URL("./", self.location.href);
const EXERCISES_PREFIX = new URL("./static/exercises/", self.location.href).pathname;

const SHELL = [
{shell_lines},
];

// Version-sensitive shell files. A reload right after a release must never mix
// new HTML with an old app/manifest/backend, so these prefer the network and
// refresh the active cache on success; offline falls back to the cached copy.
const NETWORK_FIRST = new Set([
{network_first_lines},
]);

self.addEventListener("install", (event) => {{
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then((cache) => cache.addAll(SHELL))
      .then(() => self.skipWaiting())
  );
}});

self.addEventListener("activate", (event) => {{
  event.waitUntil(
    (async () => {{
      const keys = await caches.keys();
      const stale = keys.filter((key) => key.indexOf(CACHE_PREFIX) === 0 && key !== CACHE_NAME);
      const replacingOlderShell = stale.length > 0;

      await Promise.all(stale.map((key) => caches.delete(key)));
      await self.clients.claim();

      if (!replacingOlderShell) return;

      const clients = await self.clients.matchAll({{ type: "window", includeUncontrolled: true }});
      clients.forEach((client) => client.postMessage({{ type: "sw-updated" }}));
    }})()
  );
}});

self.addEventListener("fetch", (event) => {{
  const request = event.request;
  if (request.method !== "GET") return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  // The local runtime answers /api/* inside the worker; never cache API responses.
  if (url.pathname.startsWith("/api/")) {{
    return;
  }}

  // Navigations: try the network, fall back to the cached app shell (offline).
  if (request.mode === "navigate") {{
    event.respondWith(
      fetch(request)
        .then((response) => {{
          if (response && response.status === 200) {{
            const copy = response.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(request, copy));
          }}
          return response;
        }})
        .catch(() => caches.match(request).then((cached) => cached
          || caches.match(new URL("./index.html", SCOPE_URL).href)))
    );
    return;
  }}

  // Version-sensitive shell files: network-first (bypass the browser HTTP cache
  // because /app/runtime/* is served immutable), cache fallback when offline.
  if (NETWORK_FIRST.has(url.pathname)) {{
    event.respondWith(
      fetch(request, {{ cache: "no-store" }})
        .then((response) => {{
          if (response && response.status === 200) {{
            const copy = response.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(request, copy));
          }}
          return response;
        }})
        .catch(() => caches.match(request, {{ ignoreSearch: true }}))
    );
    return;
  }}

  // Exercise photos stay lazy cache-first: never install-precached, populated on
  // first view (696 WebP frames are too large for a single install transaction).
  if (url.pathname.startsWith(EXERCISES_PREFIX)) {{
    event.respondWith(
      caches.match(request).then((cached) => {{
        if (cached) return cached;
        return fetch(request).then((response) => {{
          if (response && response.status === 200) {{
            const copy = response.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(request, copy));
          }}
          return response;
        }});
      }})
    );
    return;
  }}

  // Runtime files, wheels, starter DB and icons: cache-first, refresh in background.
  event.respondWith(
    caches.match(request).then((cached) => {{
      const network = fetch(request)
        .then((response) => {{
          if (response && response.status === 200) {{
            const copy = response.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(request, copy));
          }}
          return response;
        }})
        .catch(() => cached);
      return cached || network;
    }})
  );
}});
"""


def _strip_source_urls(lock: dict) -> dict:
    """Emitted lock manifest: versions + hashes only, no network URLs."""
    return {
        "schema": lock["schema"],
        "pyodide": {
            "version": lock["pyodide"]["version"],
            "python": lock["pyodide"]["python"],
            "packages": list(lock["pyodide"]["packages"]),
            "runtime_files": [
                {"file": e["file"], "size": e["size"], "sha256": e["sha256"]}
                for e in lock["pyodide"]["runtime_files"]
            ],
            "package_files": [
                {
                    "name": e["name"],
                    "version": e["version"],
                    "file": e["file"],
                    "size": e["size"],
                    "sha256": e["sha256"],
                }
                for e in lock["pyodide"]["package_files"]
            ],
        },
        "wheels": [
            {
                "name": e["name"],
                "version": e["version"],
                "file": e["file"],
                "size": e["size"],
                "sha256": e["sha256"],
            }
            for e in lock["wheels"]
        ],
        "direct_requirements": {
            "bundled": list(lock["direct_requirements"]["bundled"]),
            "excluded": dict(lock["direct_requirements"]["excluded"]),
        },
        "overrides": list(lock.get("overrides", [])),
        "constraints": [dict(c) for c in lock["constraints"]],
    }


# ------------------------------------------------------------------ size guard
def enforce_file_size_cap(root: Path, max_bytes: int = MAX_FILE_BYTES) -> tuple[str, int]:
    """Fail when any emitted file is not strictly smaller than ``max_bytes``."""
    if max_bytes <= 0:
        raise BuildError(f"file size cap must be positive, got {max_bytes}")
    largest_name = ""
    largest_size = -1
    for path in sorted(Path(root).rglob("*")):
        if not path.is_file():
            continue
        size = path.stat().st_size
        if size >= max_bytes:
            limit_label = "25 MiB" if max_bytes == MAX_FILE_BYTES else f"{max_bytes} bytes"
            raise BuildError(
                f"emitted file {path.relative_to(root)} is {size} bytes ({size / (1024 * 1024):.2f} MiB), "
                f"which is not strictly smaller than the {limit_label} per-file limit "
                "(Cloudflare Workers Static Assets rejects files of 25 MiB or more)"
            )
        if size > largest_size:
            largest_name = str(path.relative_to(root))
            largest_size = size
    if largest_size < 0:
        raise BuildError(f"{root} contains no files")
    return largest_name, largest_size


def summarize_tree(root: Path) -> dict:
    files = [path for path in sorted(Path(root).rglob("*")) if path.is_file()]
    if not files:
        raise BuildError(f"{root} contains no files")
    total_bytes = sum(path.stat().st_size for path in files)
    largest = max(files, key=lambda path: path.stat().st_size)
    return {
        "files": len(files),
        "total_bytes": total_bytes,
        "max_file": str(largest.relative_to(root)),
        "max_file_bytes": largest.stat().st_size,
    }


def enforce_file_count_limit(root: Path, max_files: int = MAX_FILE_COUNT) -> int:
    """Fail when the emitted tree reaches the guarded Cloudflare file count."""
    if max_files <= 0:
        raise BuildError(f"file count limit must be positive, got {max_files}")
    count = sum(1 for path in Path(root).rglob("*") if path.is_file())
    if count == 0:
        raise BuildError(f"{root} contains no files")
    if count >= max_files:
        raise BuildError(
            f"emitted file count is {count}, which reaches the guarded limit of {max_files} files "
            "(Cloudflare Workers Static Assets rejects deployments at 20,000 files)"
        )
    return count


# ------------------------------------------------------------- site + headers
def stage_site(
    site_dir: Path, dest_root: Path, version: str, site_url: str
) -> dict:
    """Copy ``site/`` to the bundle root with the version and public site URL injected."""
    site_dir = Path(site_dir)
    if not site_dir.is_dir():
        raise BuildError(f"site directory is missing: {site_dir}")
    index_template = site_dir / "index.html"
    if not index_template.is_file():
        raise BuildError(f"site/index.html is missing from {site_dir}")
    index_text = index_template.read_text(encoding="utf-8")
    if VERSION_PLACEHOLDER not in index_text:
        raise BuildError(
            f"site/index.html contains no {VERSION_PLACEHOLDER} placeholder; "
            f"cannot bake release version {version}"
        )
    if SITE_URL_PLACEHOLDER not in index_text:
        raise BuildError(
            f"site/index.html contains no {SITE_URL_PLACEHOLDER} placeholder; "
            "cannot bake the public site URL"
        )

    escaped_version = html.escape(version, quote=True)
    escaped_site_url = html.escape(site_url, quote=True)
    emitted: list[str] = []
    placeholders = 0
    site_url_placeholders = 0
    for source in sorted(site_dir.rglob("*")):
        if not source.is_file():
            continue
        relative = source.relative_to(site_dir)
        if any(part in {"__pycache__", ".DS_Store"} for part in relative.parts):
            continue
        destination = dest_root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        if source.suffix.lower() in SITE_HTML_SUFFIXES:
            markup = source.read_text(encoding="utf-8")
            placeholders += markup.count(VERSION_PLACEHOLDER)
            site_url_placeholders += markup.count(SITE_URL_PLACEHOLDER)
            markup = markup.replace(VERSION_PLACEHOLDER, escaped_version)
            markup = markup.replace(SITE_URL_PLACEHOLDER, escaped_site_url)
            if VERSION_PLACEHOLDER in markup:
                raise BuildError(f"emitted {relative} still contains {VERSION_PLACEHOLDER}")
            if SITE_URL_PLACEHOLDER in markup:
                raise BuildError(f"emitted {relative} still contains {SITE_URL_PLACEHOLDER}")
            destination.write_text(markup, encoding="utf-8")
        else:
            shutil.copy2(source, destination)
        emitted.append(str(relative))

    emitted_index = dest_root / "index.html"
    emitted_index_text = emitted_index.read_text(encoding="utf-8")
    if VERSION_PLACEHOLDER in emitted_index_text:
        raise BuildError(f"emitted index.html still contains {VERSION_PLACEHOLDER}")
    if SITE_URL_PLACEHOLDER in emitted_index_text:
        raise BuildError(f"emitted index.html still contains {SITE_URL_PLACEHOLDER}")
    return {
        "files": emitted,
        "placeholders": placeholders,
        "site_url_placeholders": site_url_placeholders,
    }


def render_headers() -> str:
    """Return the Cloudflare Workers Static Assets ``_headers`` file for the combined bundle."""
    blocks: list[str] = []
    for path in NO_CACHE_PATHS:
        lines = [path, "  Cache-Control: no-cache"]
        if path == "/app/sw.js":
            lines.append("  Service-Worker-Allowed: /app/")
        blocks.append("\n".join(lines))
    for path in IMMUTABLE_CACHE_PATHS:
        blocks.append(f"{path}\n  Cache-Control: {IMMUTABLE_CACHE_CONTROL}")
    return "\n\n".join(blocks) + "\n"


# ------------------------------------------------------------ internal links
class _LinkCollector(HTMLParser):
    """Collects ``href``/``src`` attribute values from emitted HTML."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str, str]] = []

    def _collect(self, tag: str, attrs) -> None:
        for name, value in attrs:
            if name.lower() in {"href", "src"} and value is not None:
                self.links.append((tag, name.lower(), value))

    def handle_starttag(self, tag, attrs):
        self._collect(tag, attrs)

    def handle_startendtag(self, tag, attrs):
        self._collect(tag, attrs)


def _is_link_checked_html(root: Path, path: Path) -> bool:
    """HTML pages to link-check: docs at ``/`` and the generated app shell.

    ``app/static/`` is a byte-for-byte copy of ``static/`` (including the raw
    ``static/index.html`` template with root-absolute URLs for the Docker
    build); it is a source asset, never served as a page, so the rendered
    ``app/index.html`` is the app HTML entrypoint validated here.
    """
    relative = path.relative_to(root)
    if len(relative.parts) >= 2 and relative.parts[0] == "app" and relative.parts[1] == "static":
        return False
    return path.suffix.lower() in SITE_HTML_SUFFIXES


def validate_internal_links(root: Path) -> int:
    """Fail when any internal HTML ``href``/``src`` does not resolve under ``root``."""
    root = Path(root).resolve()
    html_files = [
        path
        for path in sorted(root.rglob("*"))
        if path.is_file() and _is_link_checked_html(root, path)
    ]
    if not html_files:
        raise BuildError(f"{root} contains no HTML files to validate links against")

    checked = 0
    for html_path in html_files:
        collector = _LinkCollector()
        collector.feed(html_path.read_text(encoding="utf-8"))
        collector.close()
        relative_html = html_path.relative_to(root)
        for tag, attr, raw in collector.links:
            value = raw.strip()
            if not value or value.startswith("#") or value.startswith("//"):
                continue
            parts = urlsplit(value)
            if parts.scheme or parts.netloc:
                continue
            target_path = unquote(parts.path)
            if not target_path:
                # Query-only link (e.g. ?lang=uk) points at the current document.
                continue
            if target_path.startswith("/"):
                candidate = root / target_path.lstrip("/")
            else:
                candidate = html_path.parent / target_path
            resolved = candidate.resolve()
            if resolved != root and root not in resolved.parents:
                raise BuildError(
                    f"broken internal link {attr}={raw!r} in {relative_html}: target escapes the bundle"
                )
            if target_path.endswith("/") or resolved == root or resolved.is_dir():
                if not (resolved / "index.html").is_file():
                    raise BuildError(
                        f"broken internal link {attr}={raw!r} in {relative_html}: "
                        f"route {target_path or '/'} has no index.html"
                    )
            elif not resolved.is_file():
                raise BuildError(
                    f"broken internal link {attr}={raw!r} in {relative_html}: "
                    f"target {target_path} was not emitted"
                )
            checked += 1
    return checked


def _publish_tree(staging_root: Path, out_path: Path) -> None:
    """Replace ``out_path`` with the fully built staging tree."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        if out_path.is_dir():
            shutil.rmtree(out_path)
        else:
            out_path.unlink()
    os.chmod(staging_root, 0o755)
    os.replace(staging_root, out_path)


# ------------------------------------------------------------------ the build
def build(
    version: str,
    out: Path,
    cache_dir: Path | None = None,
    max_file_bytes: int = MAX_FILE_BYTES,
    max_files: int = MAX_FILE_COUNT,
    site_url: str | None = None,
) -> dict:
    """Build the combined ``<out>/`` bundle (docs at ``/`` + app at ``/app/``)."""
    tag = validate_version(version)
    resolved_site_url = resolve_site_url(site_url)
    if max_file_bytes <= 0:
        raise BuildError(f"file size cap must be positive, got {max_file_bytes}")
    if max_files <= 0:
        raise BuildError(f"file count limit must be positive, got {max_files}")
    if out is None or not str(out).strip():
        raise BuildError("--out must not be blank")
    out_path = Path(out).resolve()
    cache_path = Path(cache_dir) if cache_dir is not None else DEFAULT_CACHE_DIR

    # Fail fast on any static drift before touching the filesystem or the network.
    lock = load_lock(LOCK_PATH)
    try:
        requirements_text = REQUIREMENTS_PATH.read_text(encoding="utf-8")
    except OSError as exc:
        raise BuildError(f"requirements.txt could not be read: {exc}") from exc
    validate_version_lock(parse_requirements(requirements_text), lock)

    if not STATIC_DIR.is_dir():
        raise BuildError(f"static directory is missing: {STATIC_DIR}")
    if not SITE_DIR.is_dir():
        raise BuildError(f"site directory is missing: {SITE_DIR}")
    if not (SITE_DIR / "index.html").is_file():
        raise BuildError(f"site/index.html is missing from {SITE_DIR}")
    if not BACKEND_DIR.is_dir():
        raise BuildError(f"backend directory is missing: {BACKEND_DIR}")
    backend_sources = sorted(BACKEND_DIR.glob("*.py"))
    if not any(path.name == "main.py" for path in backend_sources):
        raise BuildError(f"backend/main.py is missing from {BACKEND_DIR}")
    backend_names = [path.name for path in backend_sources]

    out_path.parent.mkdir(parents=True, exist_ok=True)
    staging_root = Path(tempfile.mkdtemp(prefix=f".{out_path.name}.build-", dir=str(out_path.parent)))
    app_dir = staging_root / "app"
    try:
        app_dir.mkdir()

        # 0. Root docs site + Cloudflare Workers Static Assets headers.
        site_stats = stage_site(SITE_DIR, staging_root, tag, resolved_site_url)
        (staging_root / "_headers").write_text(render_headers(), encoding="utf-8")

        # 1. Frontend assets (incl. the 696 WebP exercise frames).
        shutil.copytree(
            STATIC_DIR,
            app_dir / "static",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"),
        )
        source_webp = len(list((STATIC_DIR / "exercises").rglob("*.webp")))
        copied_webp = len(list((app_dir / "static" / "exercises").rglob("*.webp")))
        if copied_webp != source_webp:
            raise BuildError(
                f"exercise photo copy is incomplete: {copied_webp} WebP files copied, {source_webp} expected"
            )

        # 2. Backend modules the worker mounts at /backend/.
        (app_dir / "backend").mkdir()
        for source in backend_sources:
            shutil.copy2(source, app_dir / "backend" / source.name)

        # 3. Starter database (schema + curated library, single DELETE file).
        starter_stats = build_starter_database(app_dir / "starter-gym.db")

        # 4. Runtime: pinned Pyodide core, Pyodide packages and pure-Python wheels.
        runtime_dir = app_dir / "runtime"
        wheels_dir = runtime_dir / "wheels"
        runtime_dir.mkdir()
        wheels_dir.mkdir()
        pyodide_subdir = f"pyodide-v{lock['pyodide']['version']}/full"
        base_url = lock["pyodide"]["base_url"]

        wheel_paths: dict[str, Path] = {}
        for entry in lock["pyodide"]["runtime_files"]:
            cached = fetch_asset(
                base_url + entry["file"],
                entry["file"],
                entry["sha256"],
                entry["size"],
                cache_path,
                pyodide_subdir,
            )
            dest = runtime_dir / entry["file"]
            shutil.copy2(cached, dest)
            if sha256_file(dest) != entry["sha256"]:
                raise BuildError(f"staged runtime file {entry['file']} failed sha256 verification")
        for entry in lock["pyodide"]["package_files"]:
            cached = fetch_asset(
                base_url + entry["file"],
                entry["file"],
                entry["sha256"],
                entry["size"],
                cache_path,
                pyodide_subdir,
            )
            dest = runtime_dir / entry["file"]
            shutil.copy2(cached, dest)
            wheel_paths[entry["file"]] = dest
        for entry in lock["wheels"]:
            cached = fetch_asset(
                entry["url"],
                entry["file"],
                entry["sha256"],
                entry["size"],
                cache_path,
                "wheels",
            )
            dest = wheels_dir / entry["file"]
            shutil.copy2(cached, dest)
            wheel_paths[entry["file"]] = dest

        verify_downloaded_wheels(lock, wheel_paths)

        runtime_manifest = {
            "version": tag,
            "packages": list(lock["pyodide"]["packages"]),
            "wheels": [f"wheels/{entry['file']}" for entry in lock["wheels"]],
            "backend": backend_names,
        }
        (runtime_dir / "manifest.json").write_text(
            json.dumps(runtime_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        (runtime_dir / "lock.json").write_text(
            json.dumps(_strip_source_urls(lock), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        # 5. Generated app shell, /app/-scoped manifest and service worker.
        try:
            source_index = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
            source_manifest = (STATIC_DIR / "manifest.webmanifest").read_text(encoding="utf-8")
        except OSError as exc:
            raise BuildError(f"static shell template is missing: {exc}") from exc
        (app_dir / "index.html").write_text(
            render_index_html(source_index, tag), encoding="utf-8"
        )
        (app_dir / "manifest.webmanifest").write_text(
            render_manifest(source_manifest, tag), encoding="utf-8"
        )
        (app_dir / "static" / "build-info.js").write_text(
            render_build_info(tag), encoding="utf-8"
        )
        (app_dir / "sw.js").write_text(
            render_service_worker(
                tag,
                backend_names,
                lock["pyodide"]["runtime_files"],
                lock["pyodide"]["package_files"],
                lock["wheels"],
            ),
            encoding="utf-8",
        )

        # 6. Cloudflare Workers Static Assets guards before anything is published: every file
        # strictly < 25 MiB, file count below 20,000, zero broken internal links.
        largest_name, largest_size = enforce_file_size_cap(staging_root, max_file_bytes)
        file_count = enforce_file_count_limit(staging_root, max_files)
        links_checked = validate_internal_links(staging_root)
        if links_checked == 0:
            raise BuildError("emitted HTML has no internal links to validate")

        # 7. Publish atomically: the whole <out>/ tree is replaced.
        _publish_tree(staging_root, out_path)

        app_target = out_path / "app"
        app_summary = summarize_tree(app_target)
        bundle_summary = summarize_tree(out_path)
        if bundle_summary["files"] != file_count:
            raise BuildError(
                f"published bundle has {bundle_summary['files']} files, expected {file_count}"
            )
        summary = dict(app_summary)
        summary.update(
            {
                "version": tag,
                "site_url": resolved_site_url,
                "out": str(out_path),
                "app_out": str(app_target),
                "bundle": bundle_summary,
                "site": site_stats,
                "links_checked": links_checked,
                "starter_db": starter_stats,
                "largest_checked": largest_name,
                "largest_checked_bytes": largest_size,
                "cache_dir": str(cache_path),
            }
        )
        return summary
    finally:
        shutil.rmtree(staging_root, ignore_errors=True)


# ------------------------------------------------------------------------ CLI
def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Build the combined Cloudflare Workers Static Assets bundle under <out>/: bilingual docs at / "
            "(version injected from --version) and the self-contained offline app at /app/ "
            "(Pyodide runtime, pinned wheels, starter DB, /app/-scoped manifest and SW)."
        )
    )
    parser.add_argument(
        "--version",
        default=None,
        help="release tag baked into the bundle (required, e.g. v0.1.54; no fallback)",
    )
    parser.add_argument(
        "--site-url",
        default=None,
        help=(
            "public site origin baked into the docs canonical/og:url tags "
            "(required unless PUBLIC_SITE_URL is set; a trailing '/' is stripped)"
        ),
    )
    parser.add_argument(
        "--out",
        required=True,
        help="output directory; docs are written to <out>/ and the offline app to <out>/app/",
    )
    parser.add_argument(
        "--cache-dir",
        default=None,
        help=(
            "download cache directory "
            "(default: $GYM_STATIC_BUILD_CACHE or ~/.cache/gym-tracker-offline-runtime)"
        ),
    )
    parser.add_argument(
        "--max-file-bytes",
        type=int,
        default=MAX_FILE_BYTES,
        help="per-file size limit, strict (default: 25 MiB = 26214400 bytes)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        version = validate_version(args.version)
        if not str(args.out).strip():
            raise BuildError("--out must not be blank")
        cache_dir = Path(args.cache_dir) if args.cache_dir else DEFAULT_CACHE_DIR
        summary = build(
            version=version,
            out=Path(args.out),
            cache_dir=cache_dir,
            max_file_bytes=args.max_file_bytes,
            site_url=args.site_url,
        )
    except BuildError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    bundle = summary["bundle"]
    print(
        f"built {summary['out']} ({summary['version']}): "
        f"{bundle['files']} files, {bundle['total_bytes'] / (1024 * 1024):.2f} MiB total, "
        f"largest {bundle['max_file']} {bundle['max_file_bytes'] / (1024 * 1024):.2f} MiB, "
        f"{summary['links_checked']} internal links checked, "
        f"starter DB {summary['starter_db']['exercises']} exercises "
        f"({summary['starter_db']['curated_exercises']} curated)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
