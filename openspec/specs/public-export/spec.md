# public-export Specification

## Purpose
Defines what the repository may expose publicly: tracked files carry no private infrastructure or agent-tooling detail, and a repeatable checker plus export allowlist proves the exported tree is clean.

## Requirements

### Requirement: Tracked files carry no private infrastructure or agent-tooling detail
Tracked repository files SHALL carry no RFC1918 address, private-key header, owner-specific hostname, deploy-account command or private agent-tooling directory name outside the paths deferred to cutover (`openspec/changes/`, `data/`, `docker-compose.yml`, agent configuration directories).

#### Scenario: Sanitized public documents contain no private infrastructure strings
- **WHEN** `README.md`, `README.uk.md`, `AGENTS.md` and `docs/deployment.md` are scanned
- **THEN** none contains an RFC1918 address, `ssh ` or `scp ` command, `/opt/` host path, Cloudflare Access team domain, personal `workers.dev` hostname, legacy Pages project name or internal skill name

#### Scenario: Docker ignore file names no private agent directory
- **WHEN** `.dockerignore` is read
- **THEN** it lists no private agent-tooling directory entry

### Requirement: Public-clean checker scans paths and contents
`scripts/check_public_clean.py` SHALL scan a directory tree — relative file paths and file contents, case-insensitively — and exit non-zero listing each hit as `path` or `file:line`, matching generic RFC1918 address and private-key-header patterns plus newline-separated literals from the `PUBLIC_DENYLIST` environment variable (blank lines and `#` comments ignored).

#### Scenario: Generic address pattern hit fails the scan
- **WHEN** a scanned file contains an RFC1918 IPv4 address
- **THEN** the checker exits non-zero and reports the relative file path and line number

#### Scenario: Private-key header fails the scan
- **WHEN** a scanned file contains a private-key header line
- **THEN** the checker exits non-zero and reports the hit

#### Scenario: Denylist content hit fails the scan
- **WHEN** `PUBLIC_DENYLIST` holds a literal and a scanned file contains it
- **THEN** the checker exits non-zero and reports the file and line without echoing the literal value

#### Scenario: Denylist path hit fails the scan
- **WHEN** a literal from `PUBLIC_DENYLIST` appears in a relative file path
- **THEN** the checker exits non-zero and reports the path

#### Scenario: Clean tree exits zero
- **WHEN** the scanned tree contains no generic pattern and no denylist literal
- **THEN** the checker exits zero

### Requirement: Export mode fails fast without the owner denylist
With `--require-denylist`, `scripts/check_public_clean.py` SHALL exit non-zero with a clear error naming `PUBLIC_DENYLIST` when the variable is unset, empty or holds only blank/comment lines, and MUST NOT fall back to generic-only scanning in that mode.

#### Scenario: Missing or empty denylist aborts export mode
- **WHEN** the checker runs with `--require-denylist` and `PUBLIC_DENYLIST` is unset, empty or comments-only
- **THEN** it exits non-zero naming `PUBLIC_DENYLIST` before scanning

#### Scenario: Export mode runs the full scan when the denylist is supplied
- **WHEN** the checker runs with `--require-denylist` and a non-empty `PUBLIC_DENYLIST`
- **THEN** it scans generic patterns and every denylist literal and exits zero only on a clean tree

### Requirement: Export allowlist enumerates public paths
The repository SHALL carry `scripts/public-export.txt` listing the repo-relative paths copied into the public repository, excluding `openspec/changes/`, `data/`, `docker-compose.yml`, `.agents/skills/.openspec-target` and any top-level dot-directory other than `.github` and `.agents/skills/openspec-*`.

#### Scenario: Allowlist excludes deferred paths
- **WHEN** `scripts/public-export.txt` is parsed (blank lines and `#` comments ignored)
- **THEN** no entry is `openspec/changes/`, `data/`, `docker-compose.yml`, `.agents/skills/.openspec-target` or inside a top-level dot-directory other than `.github` or `.agents/skills/openspec-*`

#### Scenario: Allowlist test covers the exclusions
- **WHEN** `tests/` runs
- **THEN** a test parses `scripts/public-export.txt` and fails if any excluded path is listed

### Requirement: AGENTS.md keeps coding rules and a generic Deploy section
`AGENTS.md` SHALL keep its language, UI, workflow, tests and boundaries rules unchanged; its Deploy section SHALL only state that releases are cut by pushing a `v*` tag and link `docs/deployment.md`, with no host address, internal skill name or agent-role reference.

#### Scenario: Deploy section names the tag release flow
- **WHEN** `AGENTS.md` is read
- **THEN** its Deploy section states that releases are cut by pushing a `v*` tag and links `docs/deployment.md`

#### Scenario: Non-deploy rules stay verbatim
- **WHEN** `AGENTS.md` is compared with the previous revision
- **THEN** the Language, UI conventions, Workflow, Tests and Boundaries sections are byte-identical and only the Deploy section changed

#### Scenario: AGENTS.md carries no private infrastructure detail
- **WHEN** `AGENTS.md` is scanned
- **THEN** it contains no RFC1918 address, internal skill name or host path

### Requirement: Public-clean checker can scan only the export allowlist
`scripts/check_public_clean.py` SHALL accept `--allowlist <file>` to restrict the scan to the entries of an export allowlist file (files, directory trees and `prefix*/` globs), keeping the existing path, content and denylist rules and exit codes.

#### Scenario: Only allowlisted paths are scanned
- **WHEN** the checker runs with `--allowlist scripts/public-export.txt` on a tree where a non-allowlisted file contains a hit
- **THEN** that file is ignored and the run exits zero on an otherwise clean allowlisted tree

#### Scenario: Allowlist directories and globs are expanded
- **WHEN** an allowlist entry is a directory (trailing `/`) or a `prefix*/` glob
- **THEN** every file under the matching directory or matching directories is scanned

#### Scenario: Denylist requirement still applies with the allowlist
- **WHEN** `--allowlist` is combined with `--require-denylist` and `PUBLIC_DENYLIST` is unset or empty
- **THEN** the checker exits non-zero naming `PUBLIC_DENYLIST` before scanning

#### Scenario: Missing allowlist entry is a usage error
- **WHEN** an allowlist entry resolves to no file or directory in the tree
- **THEN** the checker exits non-zero with a clear error naming the missing entry

### Requirement: Public export emits a fresh single-commit tree
`scripts/export_public.py` — a private pre-cutover tool, excluded from the export together with its `tests/test_export_public.py` — SHALL copy the export allowlist into an empty `--dest`, generate a pull-based `docker-compose.yml`, rewrite workflow branch filters to `main`, and fail on any public-clean or gitleaks hit.

#### Scenario: Allowlist copy skips private and generated paths
- **WHEN** the exporter runs into an empty `--dest`
- **THEN** the tree contains the allowlisted files but no `scripts/export_public.py`, `tests/test_export_public.py`, `openspec/changes/`, `data/`, `dist/`, `__pycache__` or source `docker-compose.yml`

#### Scenario: Agent tooling never leaks through a generic rule
- **WHEN** the exported tree is self-checked
- **THEN** any top-level dot-directory other than `.github` and `.agents` fails the export, and `.agents` may contain only `skills/openspec-*`

#### Scenario: Generated compose pins the new registry path
- **WHEN** the exported `docker-compose.yml` is read
- **THEN** it references `ghcr.io/oleksii-klots/gart-gym-tracker:<version>` with an explicit semver tag, declares no `build:` directive and keeps the runtime contract (container name, port 8099, `./data:/data`, `GYM_DB_PATH`, healthcheck)

#### Scenario: Workflow branch filters become main-only
- **WHEN** the exported `.github/workflows/ci.yml` and `security.yml` are read
- **THEN** their push branch filter is `branches: [main]` and no `master` token remains in any exported workflow

#### Scenario: Scan hits abort the export
- **WHEN** the exported tree contains an RFC1918 address, a denylist literal or a gitleaks finding
- **THEN** the exporter exits non-zero and reports the hit without echoing the literal, and an unset `PUBLIC_DENYLIST` exits non-zero naming it

#### Scenario: A non-empty destination is refused
- **WHEN** `--dest` points at an existing non-empty directory
- **THEN** the exporter exits non-zero naming `--dest` and writes nothing
