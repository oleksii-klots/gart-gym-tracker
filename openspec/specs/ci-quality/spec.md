# ci-quality Specification

## Purpose
Defines the repository's CI quality and security gates: pinned GitHub Actions, a pull-request and tag quality job, public-clean and secret scanning, and dependency, image and filesystem vulnerability checks that fail the build on findings.

## Requirements

### Requirement: Quality workflow runs on pull requests, main or master pushes and release tags
`.github/workflows/ci.yml` SHALL trigger on `pull_request` and on pushes to the default branch — `branches: [main]` in the exported public tree, `branches: [main, master]` in the pre-cutover private source — expose its `build` job as a callable reusable workflow via `workflow_call`, and run the full quality check set on every trigger; tag pushes are handled by `release.yml`.

#### Scenario: Pull requests and branch pushes run the quality job
- **WHEN** a pull request is opened or a commit is pushed to the default branch (`main`, or `master` in the pre-cutover source)
- **THEN** the `build` quality job runs

#### Scenario: Release tag pushes also run the quality job
- **WHEN** a `v*` tag is pushed
- **THEN** `release.yml` calls this workflow as its quality gate (with `secrets: inherit`) and the `build` quality job runs before any image, scan, publish or deploy job

#### Scenario: The quality workflow is callable as a reusable workflow
- **WHEN** `ci.yml` is parsed
- **THEN** its `on:` block declares `workflow_call` and `release.yml` calls it with `uses: ./.github/workflows/ci.yml` and `secrets: inherit`

#### Scenario: Quality job runs the whole check set
- **WHEN** the `build` job steps are inspected
- **THEN** they run pytest with coverage, `ruff check`, `node --check static/app.js`, `node --test tests/*.test.js` and the static-site build dry run with an explicit `--site-url`

#### Scenario: Tag pushes do not trigger the standalone quality workflow
- **WHEN** `ci.yml`'s `push` triggers are inspected
- **THEN** `push.tags` is absent, so a `v*` tag runs `release.yml` instead of a separate `ci.yml` run

### Requirement: Pytest coverage is published to the job summary and Codecov
The quality job SHALL run pytest with coverage via `pytest-cov`, write the coverage percentage into `$GITHUB_STEP_SUMMARY`, and upload the coverage report through `codecov/codecov-action` with the `CODECOV_TOKEN` secret only when that secret is non-empty; no failing coverage threshold SHALL be enforced.

#### Scenario: Coverage summary lands in the job summary
- **WHEN** the quality job finishes the pytest step
- **THEN** a coverage percentage is written to `$GITHUB_STEP_SUMMARY`

#### Scenario: Codecov upload is conditional on the token
- **WHEN** `CODECOV_TOKEN` is set
- **THEN** the Codecov step uploads the coverage report with `fail_ci_if_error: false`; when the secret is empty (fork pull request) the step is skipped and does not fail the run

#### Scenario: No coverage threshold fails the run
- **WHEN** the coverage steps are inspected
- **THEN** no `--cov-fail-under` threshold is configured

### Requirement: Ruff lint gate uses the committed ruff configuration
The quality job SHALL run `ruff check` over the repository using the committed `ruff.toml` configuration, and the workflow SHALL NOT run `ruff format --check` while the codebase does not conform to ruff formatting.

#### Scenario: Ruff step and configuration exist
- **WHEN** `ci.yml` and `ruff.toml` are inspected
- **THEN** the quality job runs `ruff check .` and `ruff.toml` sets the rule selection (`E4`, `E7`, `E9`, `F`) and `target-version = "py312"`

#### Scenario: Format check is not enforced
- **WHEN** any workflow file is inspected
- **THEN** it contains no `ruff format --check` step

### Requirement: Security workflow runs four core gates on pull requests and default-branch pushes
The workflow `.github/workflows/security.yml` SHALL trigger on `pull_request`, on pushes to the default branch (`branches: [main]` exported, `[main, master]` pre-cutover), on a weekly `schedule` and on `workflow_call` (so `release.yml` reuses it as a gate), and SHALL provide the `public-clean`, `trivy-fs`, `trivy-image` and `gitleaks` jobs plus the guarded public-only jobs.

#### Scenario: Security workflow triggers
- **WHEN** `security.yml` is parsed
- **THEN** it declares `pull_request`, `push` with a branch list containing `main` (optionally also `master` in the pre-cutover source), a weekly `schedule` and `workflow_call`

#### Scenario: Every security gate is present
- **WHEN** the `security.yml` job keys are read
- **THEN** `public-clean`, `trivy-fs`, `trivy-image` and `gitleaks` exist

#### Scenario: Release pipeline reuses the security workflow
- **WHEN** `release.yml` is parsed
- **THEN** it calls `uses: ./.github/workflows/security.yml` with `secrets: inherit` and its image job needs that gate job

### Requirement: Public-clean check runs in CI over the export allowlist
The `public-clean` job SHALL run `scripts/check_public_clean.py --allowlist scripts/public-export.txt` with `--require-denylist` whenever `PUBLIC_DENYLIST` is non-empty; only for fork pull requests (`head.repo.full_name != github.repository`) or `dependabot[bot]` pull requests without the secret SHALL it fall back to generic-only scanning, and any other same-repository event with a missing secret SHALL fail fast.

#### Scenario: Same-repository event uses the owner denylist
- **WHEN** the `public-clean` job runs with `PUBLIC_DENYLIST` supplied from `secrets.PUBLIC_DENYLIST`
- **THEN** it runs the checker with `--allowlist scripts/public-export.txt --require-denylist`

#### Scenario: Fork pull request runs generic patterns only
- **WHEN** the event is a pull request whose head repository differs from `github.repository` and `PUBLIC_DENYLIST` is empty
- **THEN** the job runs the checker with `--allowlist scripts/public-export.txt` and without `--require-denylist`

#### Scenario: Dependabot pull request runs generic patterns only
- **WHEN** the event is a pull request from `dependabot[bot]` and `PUBLIC_DENYLIST` is empty
- **THEN** the job runs the checker with `--allowlist scripts/public-export.txt` and without `--require-denylist`

#### Scenario: Same-repository event without the secret fails fast
- **WHEN** the event is a push, a schedule run or a same-repository pull request from any other actor and `PUBLIC_DENYLIST` is empty
- **THEN** the job exits non-zero with an error naming the missing secret instead of downgrading to a generic-only scan

### Requirement: Trivy filesystem and image scans fail on HIGH and CRITICAL findings
`security.yml` SHALL run a Trivy filesystem scan (`vuln`, `secret`, `misconfig`) and a Trivy image scan of a locally built image, both failing on `CRITICAL,HIGH` with `ignore-unfixed` and printing the table output before failing; the image MUST NOT be pushed. The filesystem scan steps SHALL pass `trivyignores: .trivyignore`.

#### Scenario: Filesystem scan policy
- **WHEN** the `trivy-fs` job is inspected
- **THEN** its scan carries `scanners: vuln,secret,misconfig`, `severity: CRITICAL,HIGH`, `ignore-unfixed: true` and `exit-code: 1`

#### Scenario: Filesystem scans read the committed ignore file
- **WHEN** the `trivy-fs` job is inspected
- **THEN** both filesystem scan steps set `trivyignores: .trivyignore`

#### Scenario: Image scan builds locally and never pushes
- **WHEN** the `trivy-image` job is inspected
- **THEN** it builds a local image with `docker build --build-arg GYM_VERSION=ci -t gym-tracker:ci .` (no `push: true`, no registry login) and scans it with the same severity, ignore-unfixed and exit-code policy

#### Scenario: SARIF upload runs before the failing table scan
- **WHEN** either Trivy job runs on a public repository
- **THEN** the public-only SARIF scan (`exit-code: 0`) and its upload step run before the table scan (`exit-code: 1`), so findings are uploaded before the job fails

#### Scenario: Table output is printed before failing
- **WHEN** either Trivy job runs
- **THEN** the table-format scan runs and prints its findings in the job log before exiting non-zero

### Requirement: Gitleaks scans the checkout history for secrets
`security.yml` SHALL run gitleaks over a full-history checkout (`fetch-depth: 0`) and fail on any finding; allowlisted exceptions SHALL live only in `.gitleaks.toml`. The `gitleaks` job SHALL declare job-level `permissions` with `contents: read` and `pull-requests: read` so the action can list a pull request's commits.

#### Scenario: Full history checkout for gitleaks
- **WHEN** the `gitleaks` job is inspected
- **THEN** its checkout step sets `fetch-depth: 0` and the gitleaks action runs and fails on any finding

#### Scenario: Gitleaks job can read pull-request commits
- **WHEN** the `gitleaks` job is inspected
- **THEN** its job-level `permissions` include `contents: read` and `pull-requests: read`

### Requirement: Scanner exception files carry a reason and a review-by date
Every entry in `.trivyignore` and every allowlist entry in `.gitleaks.toml` SHALL carry `reason:` and `review-by: YYYY-MM-DD` comments and a test SHALL enforce that format. `.trivyignore` SHALL ship with exactly one reviewed exception — Trivy `DS-0002` (`Dockerfile` declares no `USER`) — and `.gitleaks.toml` SHALL ship with no active exceptions.

#### Scenario: Missing reason or review date fails the test
- **WHEN** an exception entry lacks a `reason:` or `review-by: YYYY-MM-DD` comment
- **THEN** the test fails

#### Scenario: Shipped trivyignore carries one reviewed DS-0002 entry
- **WHEN** `.trivyignore` is read in this change
- **THEN** it contains exactly one active entry naming `DS-0002`, preceded by `# reason:` and `# review-by: YYYY-MM-DD` comments

#### Scenario: Gitleaks allowlist ships empty
- **WHEN** `.gitleaks.toml` is read in this change
- **THEN** it contains no active allowlist entries

### Requirement: Public-only security integrations stay guarded while the repository is private
Trivy SARIF upload, CodeQL (`python` and `javascript`), dependency review on pull requests and OpenSSF Scorecard (`publish_results: true`, weekly plus default-branch push) SHALL be defined in `security.yml` and guarded with `if: github.event.repository.private == false`, so they are skipped, not failed, while the repository is private.

#### Scenario: Every public-only job or step carries the guard
- **WHEN** `security.yml` is parsed
- **THEN** the SARIF upload steps, the `codeql`, `dependency-review` and `scorecard` jobs carry the `github.event.repository.private == false` condition

#### Scenario: CodeQL covers both languages
- **WHEN** the `codeql` job is inspected
- **THEN** the init step names `python` and `javascript`

#### Scenario: Scorecard publishes results
- **WHEN** the `scorecard` job is inspected
- **THEN** it sets `publish_results: true` and runs on the weekly schedule and default-branch pushes

### Requirement: Workflows declare least-privilege permissions, pin actions and cancel superseded runs
Every workflow SHALL declare top-level `permissions: contents: read` and elevate per job only where needed, pin every third-party action to a full 40-hex commit SHA with a `# v?X.Y.Z` release-tag comment, and define a `concurrency` group; `ci.yml` and `security.yml` SHALL cancel superseded pull-request runs, while `deploy-site.yml` and `release.yml` SHALL use non-cancelling groups.

#### Scenario: Top-level permissions in every workflow
- **WHEN** every `.github/workflows/*.yml` file is parsed
- **THEN** each declares top-level `permissions` with `contents: read`

#### Scenario: No tag-pinned actions remain
- **WHEN** every `uses:` value in every workflow is inspected
- **THEN** each third-party action reference carries a full 40-hex commit SHA and a `# v?X.Y.Z` version comment (release tags without a leading `v`, e.g. `# 0.33.1`, are written as-is), and local `./` references are allowed

#### Scenario: Superseded pull-request runs are cancelled
- **WHEN** `ci.yml` and `security.yml` are inspected
- **THEN** both declare a `concurrency` group with `cancel-in-progress` gated on pull-request events

#### Scenario: Site-only deploy workflow has a non-cancelling group
- **WHEN** `deploy-site.yml` is inspected
- **THEN** it declares a `concurrency` group without `cancel-in-progress` (and `release.yml` declares `release-${{ github.ref }}` with `cancel-in-progress: false`)

### Requirement: Tests enforce workflow hygiene
A test SHALL fail when any workflow uses an unpinned `uses:` reference, lacks top-level `permissions`, or when a public-only job or step lacks the repository-visibility guard.

#### Scenario: Unpinned action fails the test
- **WHEN** a workflow contains `uses: owner/action@v1`
- **THEN** the workflow-hygiene test fails

#### Scenario: Missing top-level permissions fails the test
- **WHEN** a workflow has no top-level `permissions` block
- **THEN** the workflow-hygiene test fails

#### Scenario: Missing visibility guard fails the test
- **WHEN** a public-only job or step lacks the `github.event.repository.private == false` condition
- **THEN** the workflow-hygiene test fails

### Requirement: Commit identity guard rejects internal-only e-mail domains
The CI `build` job SHALL run `scripts/check_commit_identities.py` on every event and fail when a commit's author or committer e-mail uses an internal-only domain: `localhost` or `*.localhost`, a bare hostname without a dot, or a `.lan`, `.local`, `.internal`, `.localdomain` or `.home.arpa` suffix. Public domains SHALL pass.

#### Scenario: Internal author e-mail fails the guard
- **WHEN** a commit in the checked range has an author e-mail whose domain is `buildbox.lan` (or another internal-only name)
- **THEN** the script prints a GitHub error annotation naming the commit and the offending role and exits non-zero, failing the build job

#### Scenario: Internal committer e-mail fails the guard even with a public author
- **WHEN** a commit's author e-mail is public but its committer e-mail uses an internal-only domain
- **THEN** the script still reports the committer e-mail and exits non-zero

#### Scenario: Public domains pass
- **WHEN** every commit in the range carries a public e-mail such as `43756606+oleksii-klots@users.noreply.github.com`, `49699333+dependabot[bot]@users.noreply.github.com` or `dev@example.com`
- **THEN** the script exits zero and prints the number of clean commits

#### Scenario: Repository history stays clean
- **WHEN** the test suite scans this repository
- **THEN** `scripts/check_commit_identities.py --repo .` exits zero over the whole history reachable from `HEAD`

### Requirement: Commit identity guard scans the pull-request range with full history
The CI checkout SHALL fetch full history (`fetch-depth: 0`), and the guard SHALL scan `github.event.pull_request.base.sha..github.event.pull_request.head.sha` on pull requests and the whole history reachable from `HEAD` on pushes and reusable-workflow calls.

#### Scenario: Pull requests scan only the pull-request commits
- **WHEN** the event is a pull request
- **THEN** the guard is invoked with `--range "$PR_BASE..$PR_HEAD"` taken from the event payload, and the checkout step uses `fetch-depth: 0` and `persist-credentials: false` so the base commit is available
