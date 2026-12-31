## ADDED Requirements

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
