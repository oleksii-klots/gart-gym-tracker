# Tasks: Dependabot pull requests and version-comment tolerance in CI (#182)

- [x] 1.1 `.github/workflows/security.yml` `public-clean` branch: `dependabot[bot]` pull request with
  empty `PUBLIC_DENYLIST` → generic-only allowlist scan; other same-repository events still fail
  fast.
  — Evidence: security.yml public-clean branch reads `[ "${{ github.actor }}" = "dependabot[bot]" ]` inside the pull_request condition; bash syntax test passes.
- [x] 1.2 `tests/test_ci_quality_security.py`: `_render_public_clean`/`_run_public_clean_branch`
  take an `actor`; new Dependabot fallback test; fork fallback assertion updated to the new message.
  — Evidence: `test_public_clean_dependabot_pull_request_without_secret_falls_back_to_generic_scan` plus the 3 existing branch tests pass.
- [x] 1.3 `test_release_pipeline_pins_new_third_party_actions_with_version_comments` validates each
  pin through `_uses_line_errors` (40-hex SHA + `# v?X.Y.Z`) instead of hard-coded versions.
  — Evidence: test passes on the current pins; a bumped comment (`# v4.4.0`) no longer fails.
- [x] 2.1 pytest (full suite), ruff, node tests, `openspec validate --all --strict`.
  — Evidence: pytest `1748 passed`, ruff `All checks passed!`, node `232/232`, openspec valid (18 specs + 1 active change).
