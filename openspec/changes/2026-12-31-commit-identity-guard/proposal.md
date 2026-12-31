# Change: Commit identity guard rejects internal-only e-mail domains in CI

## Why

After the v1.0.0 cutover the re-created `main` history was rewritten because three commits authored by an
agent carried the internal host e-mail `root@hermes.lan`. Nothing in CI would have caught that: the
repository is public, so a commit identity with an internal-only domain is a leak that survives the merge
and stays in the public history forever.

## What Changes

- New `scripts/check_commit_identities.py`: reads `git log` for a revision range (or the whole history
  reachable from `HEAD`), inspects the author and committer e-mail of every commit and exits non-zero when
  a domain is internal-only — a bare hostname without a dot, `localhost` / `*.localhost`, or one of the
  private-use suffixes `.lan`, `.local`, `.internal`, `.localdomain`, `.home.arpa`. Public domains
  (`*.users.noreply.github.com`, `github.com`, any registrable domain) pass, so outside contributors and
  GitHub bots are never blocked.
- `.github/workflows/ci.yml` `build` job: the checkout step fetches full history
  (`fetch-depth: 0`, `persist-credentials: false`) and a new step runs the guard — on pull requests over
  `base.sha..head.sha`, on every other event over the whole history of `HEAD`.
- `tests/test_commit_identity_guard.py`: unit cases for the domain rules, throwaway git repositories with
  an internal author / committer, the `--range` behaviour, the exit-2 git error path, the `ci.yml` wiring
  and a scan of this repository's own history.
- Spec delta: `ci-quality` gains the requirement "Commit identity guard rejects internal-only e-mail
  domains".

## Out of scope

- No allow-list of contributor e-mails (a public contributor address must never fail the build).
- No change to the existing identity settings of the repository or to the denylist secret.
