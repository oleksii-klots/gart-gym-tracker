# repo-hygiene Specification

## Purpose
This capability defines the public-facing repository hygiene of GART: the MIT licence and its landing-site links, third-party notices, community policy files, GitHub templates and upkeep configuration, changelog, and the tests and export allowlist that keep them in place.

## Requirements

### Requirement: MIT LICENSE and public licence links resolve to it
The repository root SHALL contain a verbatim MIT `LICENSE` with the copyright line `Copyright (c) 2026 Oleksii Klots`; the `README.md` License section SHALL link to `LICENSE` and `THIRD_PARTY_NOTICES.md`, and every landing-site MIT label SHALL link to the repository `LICENSE` file.

#### Scenario: LICENSE carries the MIT text and holder
- **WHEN** `LICENSE` is read
- **THEN** it starts with `MIT License`, contains `Copyright (c) 2026 Oleksii Klots`, and carries the standard permission and warranty notices

#### Scenario: README links to the licence and notices
- **WHEN** `README.md` is read
- **THEN** a `License` section links to `LICENSE` and to `THIRD_PARTY_NOTICES.md`

#### Scenario: Landing MIT labels link to the licence
- **WHEN** `site/index.html` is read
- **THEN** every element carrying `data-i18n="footer.license"` (the footer and the mobile-sheet label) is a link to the repository `LICENSE` file

### Requirement: Third-party notices separate Unlicense data from original illustrations
`THIRD_PARTY_NOTICES.md` SHALL name the vendored free-exercise-db snapshot (upstream URL, Unlicense, the vendored files) and SHALL state that the exercise and site illustrations are original GART artwork, not upstream photos; it SHALL record that no other third-party code, fonts or assets are bundled.

#### Scenario: Notices name the vendored snapshot and its licence
- **WHEN** `THIRD_PARTY_NOTICES.md` is read
- **THEN** it names `free-exercise-db`, the Unlicense, the upstream repository URL and the vendored exercise-data files

#### Scenario: Notices state the illustrations are original artwork
- **WHEN** `THIRD_PARTY_NOTICES.md` is read
- **THEN** it states that the exercise and site illustrations are original GART artwork and that the upstream Unlicense does not cover any images

#### Scenario: Audit records no other bundled third-party assets
- **WHEN** `THIRD_PARTY_NOTICES.md` is read
- **THEN** it records that no fonts, JavaScript libraries or other third-party assets are bundled

### Requirement: CONTRIBUTING.md documents setup and the contribution workflow
`CONTRIBUTING.md` SHALL document local development setup (`.venv`, the `AGENTS.md` test commands), the OpenSpec workflow, the bilingual copy rule, the `CACHE_NAME` bump rule, pull-request expectations and the `CHANGELOG.md` rule, and link `AGENTS.md`.

#### Scenario: Setup and test commands documented
- **WHEN** `CONTRIBUTING.md` is read
- **THEN** it describes the virtualenv setup, the pytest command, `node --check static/app.js` and links `AGENTS.md`

#### Scenario: Workflow rules documented
- **WHEN** `CONTRIBUTING.md` is read
- **THEN** it covers OpenSpec changes, the bilingual `en`/`uk` copy rule, the `CACHE_NAME` bump rule, PR expectations and the CHANGELOG `Unreleased` rule

### Requirement: CODE_OF_CONDUCT.md adopts Contributor Covenant 2.1 without a personal email
`CODE_OF_CONDUCT.md` SHALL carry the Contributor Covenant version 2.1 text and SHALL route reports through GitHub private reporting or the maintainer GitHub profile, with no personal email address.

#### Scenario: Covenant version named
- **WHEN** `CODE_OF_CONDUCT.md` is read
- **THEN** it names Contributor Covenant version 2.1 and the Community Impact Guidelines

#### Scenario: Reporting stays on GitHub with no email
- **WHEN** `CODE_OF_CONDUCT.md` is read
- **THEN** it names GitHub private reporting and the maintainer profile, and contains no email address or `mailto:` link

### Requirement: SECURITY.md states supported versions and the private reporting route
`SECURITY.md` SHALL state the supported version line (the latest `1.x` release), the private reporting route through GitHub vulnerability reporting, and scope notes for self-hosted instances and optional AI coach key handling.

#### Scenario: Supported versions stated
- **WHEN** `SECURITY.md` is read
- **THEN** it states that the latest `1.x` line is supported

#### Scenario: Reporting route and scope notes stated
- **WHEN** `SECURITY.md` is read
- **THEN** it directs reports to GitHub private vulnerability reporting and notes the self-hosted without-auth default and the `GYM_AI_*` key handling

### Requirement: Issue forms and pull-request template exist and parse
`.github/ISSUE_TEMPLATE/` SHALL contain parseable YAML forms `bug_report.yml`, `feature_request.yml` and `config.yml` (blank issues disabled, a security-policy contact link), and `.github/PULL_REQUEST_TEMPLATE.md` SHALL list the review checklist: tests, `node --check`, `CACHE_NAME`, both languages, CHANGELOG entry, OpenSpec change link.

#### Scenario: Issue forms parse as YAML
- **WHEN** the three files in `.github/ISSUE_TEMPLATE/` are parsed with a YAML parser
- **THEN** each parses and the two forms carry `name`, `description` and a `body` list with typed fields

#### Scenario: Blank issues disabled with a security contact link
- **WHEN** `.github/ISSUE_TEMPLATE/config.yml` is parsed
- **THEN** `blank_issues_enabled` is `false` and `contact_links` points to the security policy

#### Scenario: Pull-request template lists the checklist
- **WHEN** `.github/PULL_REQUEST_TEMPLATE.md` is read
- **THEN** it lists tests, `node --check`, `CACHE_NAME`, both languages, CHANGELOG entry and the OpenSpec change link

### Requirement: CHANGELOG.md follows Keep a Changelog with Unreleased and 1.0.0 sections
`CHANGELOG.md` SHALL follow Keep a Changelog 1.1.0 with Semantic Versioning headings, an `[Unreleased]` section and a `[1.0.0]` section that summarises the initial public release as product features rather than the internal release log.

#### Scenario: Changelog structure present
- **WHEN** `CHANGELOG.md` is read
- **THEN** it names Keep a Changelog and Semantic Versioning, carries `[Unreleased]` and `[1.0.0]` headings and `### Added` bullets

#### Scenario: 1.0.0 summarises the product
- **WHEN** the `[1.0.0]` section is read
- **THEN** it summarises the product's features without internal release-log entries or infrastructure detail

### Requirement: Editor and Dependabot configuration match repository conventions
`.editorconfig` SHALL set UTF-8, LF line endings, a final newline and four-space Python versus two-space JS/CSS/HTML/JSON/YAML indentation; `.github/dependabot.yml` SHALL configure weekly `pip`, `github-actions` and `docker` updates with grouped minor and patch updates.

#### Scenario: EditorConfig states the repository style
- **WHEN** `.editorconfig` is parsed as INI
- **THEN** `root = true`, UTF-8, LF, final newline and the Python four-space and JS/CSS/HTML two-space sections are present

#### Scenario: Dependabot covers the three ecosystems weekly with groups
- **WHEN** `.github/dependabot.yml` is parsed with a YAML parser
- **THEN** it declares `version: 2` and weekly `pip`, `github-actions` and `docker` updates, each with grouped minor and patch update types

### Requirement: Tests and the export allowlist cover the community files
A test SHALL assert the presence and key content of every community file, parse the issue forms and the Dependabot YAML, and check the landing footer licence link; `scripts/public-export.txt` SHALL list every new public file.

#### Scenario: Presence test fails on a missing community file
- **WHEN** the repository-hygiene test runs against the tree
- **THEN** it asserts each community file exists and carries its required content

#### Scenario: YAML files are validated in the test suite
- **WHEN** the test suite runs
- **THEN** the issue forms and `.github/dependabot.yml` are parsed with a YAML parser

#### Scenario: Export allowlist lists the new public files
- **WHEN** `scripts/public-export.txt` is parsed
- **THEN** it includes `LICENSE`, `THIRD_PARTY_NOTICES.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, `CHANGELOG.md` and `.editorconfig`
