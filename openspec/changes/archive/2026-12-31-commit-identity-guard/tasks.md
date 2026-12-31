# Tasks: Commit identity guard

- [x] 1.1 `scripts/check_commit_identities.py`: domain rule (`localhost`, `*.localhost`, bare hostname,
  `.lan`, `.local`, `.internal`, `.localdomain`, `.home.arpa`), `git log` reader, `--all` / `--range` /
  `--repo` CLI, exit codes 0/1/2.
  — Evidence: script runs clean on this repository and reports `::error::commit …` for an internal identity.
- [x] 1.2 `.github/workflows/ci.yml`: checkout gains `fetch-depth: 0` + `persist-credentials: false`; new
  step `Commit identity guard` runs the script (`--range` on pull requests, `--all` otherwise).
  — Evidence: `tests/test_commit_identity_guard.py::test_ci_build_job_runs_the_guard_with_full_history_and_hosted_range_for_pull_requests` passes.
- [x] 1.3 `tests/test_commit_identity_guard.py`: public/internal email cases, throwaway git repositories
  (internal author, internal committer, clean repo), `--range`, exit-2 error, ci.yml wiring, repository
  history scan.
- [x] 2.1 pytest, ruff, `openspec validate --all --strict`.
  — Evidence: `pytest 1769 passed`, `ruff check .` clean (new files), `openspec validate --all --strict` → 19 passed / 0 failed.
