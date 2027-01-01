# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.0.1] - 2027-01-01

### Added

- Open-source repository hygiene: MIT `LICENSE`, third-party notices, contributing and security
  policies, code of conduct, issue and pull-request templates, changelog, `.editorconfig` and
  Dependabot configuration.

- Social preview banner: `site/assets/social-preview.png` (1280x640, generated from the logo by
  `scripts/make_social_preview.py`) plus Open Graph / Twitter card tags on the landing page.

- Commit identity guard in CI: `scripts/check_commit_identities.py` rejects commit author and
  committer e-mails with internal-only domains (bare hostnames, `localhost`, `.lan`, `.local`,
  `.internal`, `.localdomain`, `.home.arpa`); the `ci.yml` checkout now fetches the full history
  and runs the guard on every event.

### Changed

- Refreshed `README.md` and `README.uk.md` with a warmer, feature-first introduction, emoji
  highlights, and framing that positions the built-in 2-day split as a starter example alongside
  customizable workout templates and Custom Day; updated `docs/development.md`,
  `docs/configuration.md`, and `docs/deployment.md` to match.
- Dependency refresh from Dependabot: `fastapi` 0.169.1, `uvicorn` 0.58.0 and `pyyaml` 6.0.5,
  with the bundled FastAPI wheel (size, sha256, URL) and its `typing-extensions` constraint
  (`>=4.13.0`) refreshed in `scripts/offline_runtime_lock.json`.
- GitHub Actions pins raised to their current majors: `actions/checkout` 7.0.1,
  `docker/build-push-action` 7.4.0, `docker/setup-buildx-action` 4.4.1,
  `docker/setup-qemu-action` 4.4.0 and `docker/login-action` 4.8.0.
- Landing-site and README screenshots refreshed from the current app UI: the eight images under
  `site/assets/screens/{en,uk}/` (`workout`, `session`, `history`, `catalog`, 780x1688) now show the
  brand header, the session `Log sets` / `Add note` controls, the history `Period digest` card and
  the `Coach` action on exercise cards.

## [0.1.90] - 2026-12-29

### Added

- Architecture overview in `docs/architecture.md`: context and goals, three Mermaid diagrams
  (components, runtime modes, release flow), module map, data model, i18n, versioning, testing
  and the spec-driven workflow.
- Architecture Decision Records in `docs/adr/`: a numbered MADR record per decision plus the
  index `docs/adr/README.md`; the README, CONTRIBUTING and docs index link the overview and the
  records.

## [0.1.89] - 2026-12-29

### Changed

- Public documentation is bilingual: an English `README.md` with badges, screenshots, quick start,
  self-hosting, configuration, deployment and development sections, a general-information-only
  Ukrainian `README.uk.md`, and an indexed `docs/` guide set (`self-hosting`, `configuration`,
  `deployment`, `development`).
- Public links now point at `oleksii-klots/gart-gym-tracker` on branch `main`.

## [0.1.88] - 2026-12-29

### Changed

- Tag releases now run in a dedicated `release.yml` pipeline: quality and security gates first,
  a multi-arch (`linux/amd64`, `linux/arm64`) container image, a Trivy scan of the pushed digest,
  an SPDX SBOM asset and release notes generated from this changelog.
- The Worker name and public site URL come from repository variables and site republishes are
  triggered on demand (`deploy-site.yml`) instead of `site-v*` tags.

## [1.0.0] - 2026-12-29

### Added

- Adaptive strength-workout generator: day split, per-muscle-group counts, compound-first ordering,
  rotation window and allowed repeats.
- Session log: record workouts with date, duration, calories and per-exercise completion.
- Exercise library: 296 curated exercises from the free-exercise-db dataset with bilingual names
  and instructions and 348 AI-generated watercolor illustration pairs.
- Bilingual interface in English and Ukrainian (`en` / `uk`), switchable at runtime.
- Offline PWA and in-browser runtime at `/app/`, plus a landing site deployed to Cloudflare Workers.
- Optional AI coach answering questions about the current workout and training history.
- History digest over 14-, 30- and 90-day windows: cadence, completion, tonnage and muscle balance.
- Self-hosting via Docker and the published container image.
- Public 1.0.0 release, with the architecture overview and the architecture decision records in
  `docs/architecture.md` and `docs/adr/`.
