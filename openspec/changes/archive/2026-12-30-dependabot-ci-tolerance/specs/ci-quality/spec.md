## MODIFIED Requirements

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
