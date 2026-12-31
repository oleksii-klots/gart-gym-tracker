# Change: Dependabot pull requests and version-comment tolerance in CI (#182)

## Why

On the fresh public repository `oleksii-klots/gart-gym-tracker` two first-day CI behaviours block
Dependabot pull requests for reasons unrelated to the dependency bump:

- Dependabot pull requests never receive repository secrets, so the `public-clean` job hits the
  same-repository fail-fast branch ("PUBLIC_DENYLIST secret is missing") although the run carries no
  owner secrets at all — it deserves the same generic-only scan as a fork pull request.
- `tests/test_ci_quality_security.py::test_release_pipeline_pins_new_third_party_actions_with_version_comments`
  hard-codes the exact `# vX.Y.Z` comment for `docker/setup-qemu-action`, `anchore/sbom-action` and
  `actions/attest-build-provenance`, so a correct Dependabot pin bump (`# v4.4.0`) fails the suite
  even though the `ci-quality` spec only asks for a `# v?X.Y.Z` release-tag comment.

## What Changes

- `.github/workflows/security.yml` `public-clean` job: when `PUBLIC_DENYLIST` is empty, a
  `pull_request` from `dependabot[bot]` falls back to the generic-only allowlist scan exactly like a
  fork pull request; every other same-repository event without the secret still fails fast.
- `tests/test_ci_quality_security.py`: the release-pipeline pin test validates each pinned action
  line with the shared `_uses_line_errors` helper (40-hex SHA + `# v?X.Y.Z` comment) instead of
  hard-coded version strings; the public-clean branch tests gain a Dependabot case.
- Spec delta: MODIFIED `ci-quality` requirement "Public-clean check runs in CI over the export
  allowlist" (Dependabot pull requests join the generic-only fallback).

## Out of scope

- No change to the release pipeline, the deploy workflows, or the denylist itself.
